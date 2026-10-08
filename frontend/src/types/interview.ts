export type InterviewDifficulty = '简单' | '中等' | '困难'
export type InterviewStatus = 'created' | 'questioning' | 'answering' | 'finished' | 'failed'

/** Resume interviews use the first five dimensions; knowledge interviews swap in accuracy and principleDepth. */
export type RubricKey =
  | 'relevance'
  | 'structure'
  | 'technicalDepth'
  | 'projectSpecificity'
  | 'measurableOutcome'
  | 'accuracy'
  | 'principleDepth'

export type RubricScores = Partial<Record<RubricKey, number>>

export interface InterviewSession {
  id: string
  /** Set for resume-based interviews; knowledge base interviews use knowledge_base_ids instead. */
  resume_id: string | null
  knowledge_base_ids: string[]
  /** Knowledge base names captured when the interview was created. */
  source_title: string | null
  target_role: string
  difficulty: InterviewDifficulty | string
  /** Main questions; each is followed by follow_up_count follow-up questions. */
  question_count: number
  follow_up_count: number
  status: InterviewStatus | string
  current_question_index: number
  overall_score: number | null
  summary: string | null
  created_at: string
  updated_at: string
}

export interface InterviewQuestion {
  id: string
  session_id: string
  /** Set on follow-ups: the main question they dig into. */
  parent_question_id: string | null
  is_follow_up: boolean
  question: string
  category: string
  difficulty: string
  reference_points_json: unknown
  sort_order: number
  created_at: string
}

export interface InterviewAnswer {
  id: string
  session_id: string
  question_id: string
  answer_text: string
  score: number | null
  feedback: string | null
  rubric_scores_json?: RubricScores | null
  strengths_json: unknown
  weaknesses_json: unknown
  follow_up_question: string | null
  created_at: string
}

export interface InterviewDetail extends InterviewSession {
  questions: InterviewQuestion[]
  answers: InterviewAnswer[]
}

export interface InterviewQuestionReview {
  question_id: string
  is_follow_up: boolean
  question: string
  answer_text: string
  category: string
  score: number | null
  feedback: string | null
  strengths: string[]
  weaknesses: string[]
  follow_up_question: string | null
  rubric_scores: RubricScores
}

export interface InterviewReport {
  id: string
  session_id: string
  overall_score: number | null
  answered_count: number
  question_count: number
  rubric_averages: RubricScores
  strengths: string[]
  weaknesses: string[]
  follow_up_questions: string[]
  practice_topics: string[]
  question_reviews: InterviewQuestionReview[]
  summary: string
  created_at: string
  updated_at: string
}

/** Provide either resume_id or knowledge_base_ids. */
export interface CreateInterviewPayload {
  resume_id?: string
  knowledge_base_ids?: string[]
  target_role: string
  difficulty: InterviewDifficulty
  question_count: number
  follow_up_count?: number
}
