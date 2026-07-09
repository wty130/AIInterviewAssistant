import type { KnowledgeBase, KnowledgeDocument, RagChatResult } from '../types/knowledge'

interface ApiResponse<T> {
  code: number
  message: string
  data: T
}

interface ApiErrorResponse {
  code?: number
  message?: string
  detail?: string | Array<{ msg?: string }>
}

interface KnowledgeDocumentDownload {
  blob: Blob
  filename: string
}

const API_URL = '/api'

export async function createKnowledgeBase(payload: {
  name: string
  description?: string
}): Promise<KnowledgeBase> {
  const response = await fetch(`${API_URL}/knowledge-bases`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(payload),
  })

  const result = (await response.json().catch(() => null)) as
    | ApiResponse<KnowledgeBase>
    | ApiErrorResponse
    | null

  if (!response.ok || !isApiSuccess(result)) {
    throw new Error(resolveKnowledgeError(result))
  }

  return result.data
}

export async function listKnowledgeBases(): Promise<KnowledgeBase[]> {
  const response = await fetch(`${API_URL}/knowledge-bases`)

  const result = (await response.json().catch(() => null)) as
    | ApiResponse<KnowledgeBase[]>
    | ApiErrorResponse
    | null

  if (!response.ok || !isApiSuccess(result) || !Array.isArray(result.data)) {
    throw new Error(resolveKnowledgeError(result))
  }

  return result.data
}

export async function uploadKnowledgeDocument(
  knowledgeBaseId: string,
  file: File,
): Promise<KnowledgeDocument> {
  const formData = new FormData()
  formData.append('file', file)

  const response = await fetch(`${API_URL}/knowledge-bases/${knowledgeBaseId}/documents`, {
    method: 'POST',
    body: formData,
  })

  const result = (await response.json().catch(() => null)) as
    | ApiResponse<KnowledgeDocument>
    | ApiErrorResponse
    | null

  if (!response.ok || !isApiSuccess(result)) {
    throw new Error(resolveKnowledgeError(result))
  }

  return result.data
}

export async function listKnowledgeDocuments(
  knowledgeBaseId: string,
  signal?: AbortSignal,
): Promise<KnowledgeDocument[]> {
  const response = await fetch(`${API_URL}/knowledge-bases/${knowledgeBaseId}/documents`, { signal })

  const result = (await response.json().catch(() => null)) as
    | ApiResponse<KnowledgeDocument[]>
    | ApiErrorResponse
    | null

  if (!response.ok || !isApiSuccess(result) || !Array.isArray(result.data)) {
    throw new Error(resolveKnowledgeError(result))
  }

  return result.data
}

export async function downloadKnowledgeDocument(documentId: string): Promise<KnowledgeDocumentDownload> {
  const response = await fetch(`${API_URL}/knowledge-documents/${documentId}/download`)

  if (!response.ok) {
    const result = (await response.json().catch(() => null)) as ApiErrorResponse | null
    throw new Error(resolveKnowledgeError(result))
  }

  return {
    blob: await response.blob(),
    filename: resolveDownloadFilename(response.headers.get('content-disposition')),
  }
}

export async function deleteKnowledgeDocument(documentId: string): Promise<void> {
  const response = await fetch(`${API_URL}/knowledge-documents/${documentId}`, {
    method: 'DELETE',
  })

  const result = (await response.json().catch(() => null)) as ApiResponse<null> | ApiErrorResponse | null

  if (!response.ok || !isApiSuccess(result)) {
    throw new Error(resolveKnowledgeError(result))
  }
}

export async function reindexKnowledgeDocument(documentId: string): Promise<KnowledgeDocument> {
  const response = await fetch(`${API_URL}/knowledge-documents/${documentId}/reindex`, {
    method: 'POST',
  })

  const result = (await response.json().catch(() => null)) as
    | ApiResponse<KnowledgeDocument>
    | ApiErrorResponse
    | null

  if (!response.ok || !isApiSuccess(result)) {
    throw new Error(resolveKnowledgeError(result))
  }

  return result.data
}

export async function chatWithKnowledgeBase(payload: {
  knowledge_base_id: string
  conversation_id?: string
  question: string
  document_ids?: string[]
}): Promise<RagChatResult> {
  const response = await fetch(`${API_URL}/rag/chat`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(payload),
  })

  const result = (await response.json().catch(() => null)) as
    | ApiResponse<RagChatResult>
    | ApiErrorResponse
    | null

  if (!response.ok || !isApiSuccess(result)) {
    throw new Error(resolveKnowledgeError(result))
  }

  return result.data
}

export async function chatWithKnowledgeBaseStream(
  payload: {
    knowledge_base_id: string
    conversation_id?: string
    question: string
    document_ids?: string[]
  },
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

function isApiSuccess<T>(result: ApiResponse<T> | ApiErrorResponse | null): result is ApiResponse<T> {
  return Boolean(result && result.code === 0 && 'data' in result)
}

function resolveKnowledgeError(result: ApiResponse<unknown> | ApiErrorResponse | null): string {
  if (!result) {
    return '知识库接口请求失败，请检查后端服务是否正常'
  }

  if (result.message) {
    return result.message
  }

  const detail = 'detail' in result ? result.detail : undefined
  if (typeof detail === 'string') {
    return detail
  }

  const firstDetail = detail?.find((item) => item.msg)
  return firstDetail?.msg || '知识库接口请求失败，请稍后重试'
}

function resolveDownloadFilename(contentDisposition: string | null): string {
  if (!contentDisposition) {
    return 'knowledge-document'
  }

  const encodedMatch = contentDisposition.match(/filename\*=UTF-8''([^;]+)/i)
  if (encodedMatch?.[1]) {
    try {
      return decodeURIComponent(encodedMatch[1])
    } catch {
      return encodedMatch[1]
    }
  }

  const fallbackMatch = contentDisposition.match(/filename="([^"]+)"/i)
  return fallbackMatch?.[1] || 'knowledge-document'
}
