export type InterviewDifficulty = '简单' | '中等' | '困难'
export type InterviewStatus = 'created' | 'questioning' | 'answering' | 'finished' | 'failed'

export interface InterviewSession {
  id: string
  resume_id: string
  target_role: string
  difficulty: InterviewDifficulty | string
  question_count: number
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
  rubric_scores_json?: {
    relevance?: number
    structure?: number
    technicalDepth?: number
    projectSpecificity?: number
    measurableOutcome?: number
  } | null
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
  question: string
  answer_text: string
  category: string
  score: number | null
  feedback: string | null
  strengths: string[]
  weaknesses: string[]
  follow_up_question: string | null
  rubric_scores: {
    relevance?: number
    structure?: number
    technicalDepth?: number
    projectSpecificity?: number
    measurableOutcome?: number
  }
}

export interface InterviewReport {
  id: string
  session_id: string
  overall_score: number | null
  answered_count: number
  question_count: number
  rubric_averages: {
    relevance?: number
    structure?: number
    technicalDepth?: number
    projectSpecificity?: number
    measurableOutcome?: number
  }
  strengths: string[]
  weaknesses: string[]
  follow_up_questions: string[]
  practice_topics: string[]
  question_reviews: InterviewQuestionReview[]
  summary: string
  created_at: string
  updated_at: string
}

export interface CreateInterviewPayload {
  resume_id: string
  target_role: string
  difficulty: InterviewDifficulty
  question_count: number
}
