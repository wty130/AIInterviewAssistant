import type {
  CreateInterviewPayload,
  InterviewAnswer,
  InterviewDetail,
  InterviewQuestion,
  InterviewReport,
  InterviewSession,
  InterviewSkill,
  StagePlanItem,
  VoiceCall,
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

/** Record an answer; answers are scored together once the interview is finished. */
export function submitInterviewAnswer(
  sessionId: string,
  payload: {
    question_id: string
    answer_text: string
  },
): Promise<InterviewAnswer> {
  return postJson<InterviewAnswer>(`${INTERVIEW_API_URL}/${sessionId}/answers`, payload, messages)
}

/** End the interview, possibly before every question is answered, and start building the report. */
export function finishInterview(sessionId: string): Promise<InterviewSession> {
  return requestJson<InterviewSession>(`${INTERVIEW_API_URL}/${sessionId}/finish`, { method: 'POST' }, messages)
}

/** A new interview with the same settings and sources; its questions avoid the ones already practiced. */
export function restartInterview(sessionId: string): Promise<InterviewSession> {
  return requestJson<InterviewSession>(`${INTERVIEW_API_URL}/${sessionId}/restart`, { method: 'POST' }, messages)
}

export function getVoiceInterviewConfig(): Promise<{ enabled: boolean }> {
  return requestJson<{ enabled: boolean }>('/api/interviews/voice/config', undefined, messages)
}

/** Start the interviewer agent and get the room to join; a new call replaces any earlier one. */
export function startVoiceInterview(sessionId: string): Promise<VoiceCall> {
  return requestJson<VoiceCall>(`${INTERVIEW_API_URL}/${sessionId}/voice/start`, { method: 'POST' }, messages)
}

/** Stop the interviewer agent; with finish, also end the interview and start the report. */
export function stopVoiceInterview(sessionId: string, finish: boolean): Promise<void> {
  return requestJson<void>(
    `${INTERVIEW_API_URL}/${sessionId}/voice/stop?finish=${finish}`,
    // keepalive lets the request finish when it is sent while the page is being closed.
    { method: 'POST', keepalive: true },
    messages,
  )
}

export function regenerateInterviewReport(sessionId: string): Promise<InterviewReport> {
  return requestJson<InterviewReport>(`${INTERVIEW_API_URL}/${sessionId}/report/regenerate`, { method: 'POST' }, messages)
}
