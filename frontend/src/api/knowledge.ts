import type { KnowledgeBase, KnowledgeBaseUploadResult, RagChatResult } from '../types/knowledge'
import { downloadFile, postJson, requestJson, type ApiErrorMessages, type FileDownload } from './http'

interface RagChatPayload {
  knowledge_base_ids: string[]
  conversation_id?: string
  question: string
}

const API_URL = '/api'

const messages: ApiErrorMessages = {
  unreachable: '知识库接口请求失败，请检查后端服务是否正常',
  fallback: '知识库接口请求失败，请稍后重试',
}

export function listKnowledgeBases(signal?: AbortSignal): Promise<KnowledgeBase[]> {
  return requestJson<KnowledgeBase[]>(`${API_URL}/knowledge-bases`, { signal }, messages)
}

export function uploadKnowledgeBase(
  file: File,
  options: { name?: string; category?: string } = {},
): Promise<KnowledgeBaseUploadResult> {
  const formData = new FormData()
  formData.append('file', file)
  if (options.name?.trim()) formData.append('name', options.name.trim())
  if (options.category?.trim()) formData.append('category', options.category.trim())

  return requestJson<KnowledgeBaseUploadResult>(
    `${API_URL}/knowledge-bases/upload`,
    { method: 'POST', body: formData },
    messages,
  )
}

/** `category: ''` clears the category. Omitted fields are left unchanged. */
export function updateKnowledgeBase(
  knowledgeBaseId: string,
  payload: { name?: string; category?: string },
): Promise<KnowledgeBase> {
  return postJson<KnowledgeBase>(`${API_URL}/knowledge-bases/${knowledgeBaseId}`, payload, messages, 'PATCH')
}

export function downloadKnowledgeBase(knowledgeBaseId: string, defaultFilename = 'knowledge-base'): Promise<FileDownload> {
  return downloadFile(`${API_URL}/knowledge-bases/${knowledgeBaseId}/download`, defaultFilename, messages)
}

export async function deleteKnowledgeBase(knowledgeBaseId: string): Promise<void> {
  await requestJson<null>(`${API_URL}/knowledge-bases/${knowledgeBaseId}`, { method: 'DELETE' }, messages)
}

/** Queue reprocessing; the returned knowledge base is in its "parsing" state. */
export function reindexKnowledgeBase(knowledgeBaseId: string): Promise<KnowledgeBase> {
  return requestJson<KnowledgeBase>(`${API_URL}/knowledge-bases/${knowledgeBaseId}/reindex`, { method: 'POST' }, messages)
}

export async function chatWithKnowledgeBaseStream(
  payload: RagChatPayload,
  handlers: {
    onToken?: (chunk: string) => void
    onMeta?: (meta: {
      conversation_id?: string
      question: string
      has_evidence: boolean
      degraded?: boolean
      answer_source?: string
      error_type?: string | null
    }) => void
  } = {},
): Promise<RagChatResult> {
  const response = await fetch(`${API_URL}/rag/chat/stream`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(payload),
  })

  if (!response.ok || !response.body) {
    throw new Error('知识库流式问答启动失败，请检查后端服务状态')
  }

  const reader = response.body.getReader()
  const decoder = new TextDecoder('utf-8')
  let buffer = ''
  let finalResult: RagChatResult | null = null

  while (true) {
    const { value, done } = await reader.read()
    if (done) break

    buffer += decoder.decode(value, { stream: true })
    const parsed = consumeSseBuffer(buffer)
    buffer = parsed.remainder
    for (const event of parsed.events) {
      if (event.event === 'meta') {
        handlers.onMeta?.(
          event.data as {
            conversation_id?: string
            question: string
            has_evidence: boolean
            degraded?: boolean
            answer_source?: string
            error_type?: string | null
          },
        )
      } else if (event.event === 'token') {
        handlers.onToken?.(resolveMarkdownDelta(event.data))
      } else if (event.event === 'done') {
        finalResult = event.data as RagChatResult
      } else if (event.event === 'error') {
        throw new Error(String(event.data || '知识库流式问答失败'))
      }
    }
  }

  const finalChunk = decoder.decode()
  if (finalChunk) {
    buffer += finalChunk
  }
  if (buffer.trim()) {
    const parsed = consumeSseBuffer(`${buffer}\n\n`)
    for (const event of parsed.events) {
      if (event.event === 'token') {
        handlers.onToken?.(resolveMarkdownDelta(event.data))
      } else if (event.event === 'done') {
        finalResult = event.data as RagChatResult
      } else if (event.event === 'error') {
        throw new Error(String(event.data || '知识库流式问答失败'))
      }
    }
  }

  if (!finalResult) {
    throw new Error('知识库流式问答未返回完整结果')
  }

  return finalResult
}

function resolveMarkdownDelta(data: unknown): string {
  if (typeof data === 'string') return data
  if (data && typeof data === 'object' && 'markdown_delta' in data) {
    return String((data as { markdown_delta?: unknown }).markdown_delta ?? '')
  }
  return ''
}

function consumeSseBuffer(buffer: string): {
  events: Array<{ event: string; data: unknown }>
  remainder: string
} {
  const normalized = buffer.replace(/\r\n/g, '\n')
  const blocks = normalized.split('\n\n')
  const remainder = blocks.pop() ?? ''
  const events = blocks.map(parseSseBlock).filter((event): event is { event: string; data: unknown } => Boolean(event))
  return { events, remainder }
}

function parseSseBlock(block: string): { event: string; data: unknown } | null {
  const lines = block.split('\n')
  const event = lines.find((line) => line.startsWith('event:'))?.slice(6).trim() || 'message'
  const dataText = lines
    .filter((line) => line.startsWith('data:'))
    .map((line) => line.slice(5).trimStart())
    .join('\n')

  if (!dataText) return { event, data: null }

  try {
    return { event, data: JSON.parse(dataText) }
  } catch {
    return { event, data: dataText }
  }
}
