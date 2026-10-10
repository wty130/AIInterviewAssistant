import type {
  CreateInterviewPayload,
  InterviewAnswer,
  InterviewDetail,
  InterviewQuestion,
  InterviewReport,
  InterviewSession,
  InterviewSkill,
  StagePlanItem,
} from '../types/interview'
import { downloadFile, postJson, requestJson, type ApiErrorMessages, type FileDownload } from './http'

const INTERVIEW_API_URL = '/api/interviews'

const messages: ApiErrorMessages = {
  unreachable: '面试接口请求失败，请检查后端服务是否正常',
  fallback: '面试接口请求失败，请稍后重试',
}

export function listInterviewSkills(): Promise<InterviewSkill[]> {
  return requestJson<InterviewSkill[]>(`${INTERVIEW_API_URL}/skills`, undefined, messages)
}

export function getStagePlan(params: {
  durationMinutes: number
  followUpCount: number
  skillId: string | null
  hasResume: boolean
  hasKnowledge: boolean
}): Promise<StagePlanItem[]> {
  const query = new URLSearchParams({
    duration_minutes: String(params.durationMinutes),
    follow_up_count: String(params.followUpCount),
    has_resume: String(params.hasResume),
    has_knowledge: String(params.hasKnowledge),
  })
  if (params.skillId) query.set('skill_id', params.skillId)
  return requestJson<StagePlanItem[]>(`${INTERVIEW_API_URL}/stage-plan?${query}`, undefined, messages)
}

export function createInterviewSession(payload: CreateInterviewPayload): Promise<InterviewSession> {
  return postJson<InterviewSession>(INTERVIEW_API_URL, payload, messages)
}

export function listInterviewSessions(): Promise<InterviewSession[]> {
  return requestJson<InterviewSession[]>(INTERVIEW_API_URL, undefined, messages)
}

export function getInterviewSession(sessionId: string): Promise<InterviewDetail> {
  return requestJson<InterviewDetail>(`${INTERVIEW_API_URL}/${sessionId}`, undefined, messages)
}

export function getInterviewReport(sessionId: string): Promise<InterviewReport> {
  return requestJson<InterviewReport>(`${INTERVIEW_API_URL}/${sessionId}/report`, undefined, messages)
}

export function fetchInterviewReportPdf(sessionId: string): Promise<FileDownload> {
  return downloadFile(`${INTERVIEW_API_URL}/${sessionId}/report.pdf`, '面试复盘报告.pdf', messages)
}

export function generateInterviewQuestions(sessionId: string): Promise<InterviewQuestion[]> {
  return requestJson<InterviewQuestion[]>(
    `${INTERVIEW_API_URL}/${sessionId}/questions/generate`,
    { method: 'POST' },
    messages,
  )
}

export function evaluateInterviewAnswer(
  sessionId: string,
  payload: {
    question_id: string
    answer_text: string
  },
): Promise<InterviewAnswer> {
  return postJson<InterviewAnswer>(`${INTERVIEW_API_URL}/${sessionId}/answers/evaluate`, payload, messages)
}
