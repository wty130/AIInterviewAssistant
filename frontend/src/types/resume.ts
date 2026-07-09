export type ResumeStatus = 'uploaded' | 'parsing' | 'parsed' | 'analyzing' | 'analyzed' | 'failed'

export interface Resume {
  id: string
  name: string
  date: string
  score: number | null
  status: ResumeStatus
  filePath: string
  fileSize: number
}

export interface ResumeDimension {
  name: string
  score: number
  comment: string
}

export interface InterviewQuestion {
  question: string
  reason: string
}

export interface ResumeSuggestion {
  priority: '高优先级' | '中优先级' | '低优先级'
  type: string
  title: string
  detail: string
}

export interface ResumeAnalysisResult {
  overallScore: number
  summary: string
  dimensions: ResumeDimension[]
  strengths: string[]
  suggestions: ResumeSuggestion[]
  interviewQuestions: InterviewQuestion[]
}

export interface ResumeAnalysis {
  id: string
  resume_id: string
  overall_score: number | null
  result_json: ResumeAnalysisResult | null
  usage_json: {
    prompt_tokens?: number
    completion_tokens?: number
    total_tokens?: number
    reasoning_tokens?: number
    input_tokens?: number
    output_tokens?: number
  } | null
  error_message: string | null
  created_at: string
}

export type ScoreTone = 'good' | 'warn' | 'danger'
