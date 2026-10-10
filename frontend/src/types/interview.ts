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

export type InterviewStage = 'intro' | 'technical' | 'project' | 'reverse'
/** text: typed answers; voice: a real-time call where the interviewer speaks the questions. */
export type InterviewMode = 'text' | 'voice'

/** What the browser needs to join the RTC room of a voice interview. */
export interface VoiceCall {
  app_id: string
  room_id: string
  user_id: string
  token: string
  agent_user_id: string
}

/** One stage of a duration-planned interview. */
export interface StagePlanItem {
  stage: InterviewStage
  label: string
  minutes: number
  question_count: number
}

/** An interview direction defined by a SKILL.md file on the backend. */
export interface InterviewSkill {
  id: string
  name: string
  description: string
  target_role: string
  categories: Array<{ label: string; weight: number }>
}

export interface InterviewSession {
  id: string
  /** Interview direction; may be combined with a resume or knowledge bases. */
  skill_id: string | null
  mode: InterviewMode | string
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
  /** Set for interviews planned by duration; stage_plan is empty otherwise. */
  duration_minutes: number | null
  stage_plan: StagePlanItem[]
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
  /** Empty on questions created before interviews had stages. */
  stage: InterviewStage | null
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
  stage: InterviewStage | null
  reference_answer: string
  key_points: string[]
  /** The model could not score this answer; it is left out of the averages. */
  degraded: boolean
  /** Self introduction and the candidate's questions are not scored. */
  unscored: boolean
}

export type InterviewReportStatus = 'pending' | 'running' | 'ready' | 'failed'

export interface InterviewReport {
  id: string
  session_id: string
  /** Reports are evaluated in the background after the interview: poll until ready or failed. */
  status: InterviewReportStatus | string
  error: string | null
  overall_score: number | null
  answered_count: number
  question_count: number
  degraded_count: number
  rubric_averages: RubricScores
  category_scores: Array<{ category: string; score: number; count: number }>
  overall_feedback: string
  strengths: string[]
  weaknesses: string[]
  follow_up_questions: string[]
  practice_topics: string[]
  question_reviews: InterviewQuestionReview[]
  summary: string
  created_at: string
  updated_at: string
}

/** Provide a skill_id (with duration_minutes), or exactly one of resume_id and knowledge_base_ids. */
export interface CreateInterviewPayload {
  skill_id?: string
  mode?: InterviewMode
  duration_minutes?: number
  resume_id?: string
  knowledge_base_ids?: string[]
  target_role: string
  difficulty: InterviewDifficulty
  /** Ignored when duration_minutes is set: the stage plan decides the number of questions. */
  question_count?: number
  follow_up_count?: number
}
