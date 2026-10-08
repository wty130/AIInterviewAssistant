/** One uploaded file is one knowledge base; knowledge bases are grouped by an optional category. */
export interface KnowledgeBase {
  id: string
  name: string
  category: string | null
  file_name: string
  file_path: string
  file_size: number
  status: 'uploaded' | 'parsing' | 'parsed' | 'failed' | string
  embedding_status: 'pending' | 'running' | 'succeeded' | 'failed' | string
  embedding_error: string | null
  embedding_retry_count: number
  embedding_dimension: number | null
  last_embedded_at: string | null
  chunk_count: number
  question_count: number
  created_at: string
  updated_at: string
}

export interface KnowledgeBaseUploadResult {
  knowledge_base: KnowledgeBase
  /** True when the same file content already existed; the existing knowledge base is returned. */
  duplicate: boolean
}

export interface RagSource {
  knowledge_base_id?: string | null
  knowledge_base_name?: string | null
  document_id: string
  document_name: string
  chunk_id: string
  chunk_index: number
  chunk_type?: string | null
  score?: number | null
  question?: string | null
  snippet: string
}

export interface RagAnswerSection {
  heading: string
  bullets: string[]
}

export interface RagAnswerJson {
  title: string
  summary: string | null
  sections: RagAnswerSection[]
  next_steps: string[]
}

export interface RagChatResult {
  conversation_id: string
  knowledge_base_ids: string[]
  question: string
  answer: string
  answer_json?: RagAnswerJson | null
  has_evidence: boolean
  degraded: boolean
  answer_source: 'llm' | 'local_fallback' | 'retrieval' | 'error' | string
  error_type: string | null
  sources: RagSource[]
}

export interface RagMessage {
  id: string
  conversation_id: string
  role: 'user' | 'assistant'
  content: string
  sources: RagSource[]
  created_at: string
}
