export interface Page<T> {
  items: T[]
  total: number
  page: number
  page_size: number
}

export interface Conversation {
  id: string
  title: string
  created_at: string
  updated_at: string
  message_count: number
  last_message_preview: string | null
}

export interface Message {
  id: string
  role: 'user' | 'assistant'
  content: string
  details: Partial<ChatResponse> | null
  created_at: string
}

export interface ConversationDetail extends Conversation {
  messages: Message[]
}

export type DocStatus = 'pending' | 'processing' | 'indexed' | 'failed'

export interface DocumentItem {
  id: string
  filename: string
  content_type: 'pdf' | 'docx' | 'txt' | 'md'
  size_bytes: number
  status: DocStatus
  error: string | null
  page_count: number | null
  chunk_count: number
  char_count: number
  uploaded_at: string
  indexed_at: string | null
  preview?: string | null
}

export type MemoryCategory =
  | 'user_preference'
  | 'study_work_context'
  | 'project_info'
  | 'response_format'
  | 'other'

export interface MemoryItem {
  id: string
  content: string
  category: MemoryCategory
  source: 'manual' | 'auto'
  created_at: string | null
  updated_at: string | null
  score?: number | null
}

export interface Citation {
  source_id: string
  label: string
  document_id: string
  document_name: string
  page_number: number | null
  chunk_index: number
  snippet: string
  similarity: number
}

export interface RetrievalSource {
  source_id: string
  document_id: string
  document_name: string
  page_number: number | null
  chunk_index: number
  similarity: number
  distance: number
  text: string
  cited: boolean
}

export interface RetrievalAttempt {
  attempt: number
  query: string
  filters: Record<string, unknown>
  num_results: number
  num_above_threshold: number
  top_similarity: number | null
  quality: 'good' | 'weak' | 'none' | 'skipped'
  note: string | null
}

export interface Confidence {
  confidence_level: 'high' | 'medium' | 'low'
  confidence_score: number
  evidence_sufficiency: 'sufficient' | 'partial' | 'insufficient' | 'not_applicable'
  missing_information: string[]
  decision: 'answer' | 'answer_with_caveat' | 'retry' | 'clarify'
  explanation: string
  signals: Record<string, unknown>
}

export interface RewritePlan {
  original_query: string
  rewritten_query: string
  intent: string
  resolved_references: { phrase: string; resolved_to: string; source: string }[]
  time_constraints: { start_date: string | null; end_date: string | null; applies_to: string | null }
  metadata_filters: { content_types: string[]; document_names: string[]; page_numbers: number[] }
  selected_document_ids: string[]
  search_keywords: string[]
  clarification_needed: boolean
  clarification_reason: string | null
}

export interface ChatResponse {
  answer: string
  answer_type: 'grounded' | 'general_knowledge' | 'clarification' | 'insufficient_evidence' | 'conversation_recall' | 'general_chat'
  citations: Citation[]
  confidence: Confidence
  original_query: string
  rewritten_query: string
  rewrite_applied: boolean
  rewrite_plan: RewritePlan | null
  intent: string
  memory_used: boolean
  memories_used: { id: string; content: string; category: string }[]
  retrieval_sources: RetrievalSource[]
  retrieval_attempts: RetrievalAttempt[]
  retry_count: number
  clarification_needed: boolean
  clarification_question: string | null
  reasoning_summary: string[]
  warnings: string[]
  conversation_id: string
  message_id: string
  user_message_id: string
}

export interface ProviderStatus {
  llm: { provider: string; model: string; configured: boolean; detail: string }
  embeddings: { provider: string; model: string; ready: boolean; detail?: string }
  vector_store: { provider: string; ready: boolean; collection: string; total_chunks: number | null }
  memory: { requested: string; active: string; ready: boolean; detail: string }
}

export interface DashboardStats {
  total_documents: number
  indexed_documents: number
  failed_documents: number
  conversations: number
  messages: number
  saved_memories: number | null
  recent_conversations: { id: string; title: string; updated_at: string }[]
  recent_documents: { id: string; filename: string; status: DocStatus; content_type: string; uploaded_at: string }[]
  providers: ProviderStatus
}

export interface RuntimeSettings {
  gemini_model: string
  retrieval_top_k: number
  similarity_threshold: number
  confidence_threshold: number
  max_retrieval_retries: number
  chunk_size: number
  chunk_overlap: number
  enable_query_rewriting: boolean
  enable_memory: boolean
  enable_metadata_filters: boolean
}

export interface SettingsView {
  runtime: RuntimeSettings
  allowed_models: string[]
  read_only: Record<string, string | number | boolean>
  notes: string[]
}
