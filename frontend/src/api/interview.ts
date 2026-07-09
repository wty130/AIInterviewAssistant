import type {
  CreateInterviewPayload,
  InterviewAnswer,
  InterviewDetail,
  InterviewQuestion,
  InterviewReport,
  InterviewSession,
} from '../types/interview'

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

const INTERVIEW_API_URL = '/api/interviews'

export interface InterviewReportDownload {
  blob: Blob
  filename: string
}

export async function createInterviewSession(payload: CreateInterviewPayload): Promise<InterviewSession> {
  const response = await fetch(INTERVIEW_API_URL, {
    method: 'POST',
    headers: {
      'Content-Type': 'application/json',
    },
    body: JSON.stringify(payload),
  })

  const result = (await response.json().catch(() => null)) as
    | ApiResponse<InterviewSession>
    | ApiErrorResponse
    | null

  if (!response.ok || !isApiSuccess(result)) {
    throw new Error(resolveInterviewError(result))
  }

  return result.data
}

export async function listInterviewSessions(): Promise<InterviewSession[]> {
  const response = await fetch(INTERVIEW_API_URL)

  const result = (await response.json().catch(() => null)) as
    | ApiResponse<InterviewSession[]>
    | ApiErrorResponse
    | null

  if (!response.ok || !isApiSuccess(result) || !Array.isArray(result.data)) {
    throw new Error(resolveInterviewError(result))
  }

  return result.data
}

export async function getInterviewSession(sessionId: string): Promise<InterviewDetail> {
  const response = await fetch(`${INTERVIEW_API_URL}/${sessionId}`)

  const result = (await response.json().catch(() => null)) as
    | ApiResponse<InterviewDetail>
    | ApiErrorResponse
    | null

  if (!response.ok || !isApiSuccess(result)) {
    throw new Error(resolveInterviewError(result))
  }

  return result.data
}

export async function getInterviewReport(sessionId: string): Promise<InterviewReport> {
  const response = await fetch(`${INTERVIEW_API_URL}/${sessionId}/report`)

  const result = (await response.json().catch(() => null)) as
    | ApiResponse<InterviewReport>
    | ApiErrorResponse
    | null

  if (!response.ok || !isApiSuccess(result)) {
    throw new Error(resolveInterviewError(result))
  }

  return result.data
}

export async function fetchInterviewReportPdf(sessionId: string): Promise<InterviewReportDownload> {
  const response = await fetch(`${INTERVIEW_API_URL}/${sessionId}/report.pdf`)

  if (!response.ok) {
    const result = (await response.json().catch(() => null)) as ApiErrorResponse | null
    throw new Error(resolveInterviewError(result))
  }

  return {
    blob: await response.blob(),
    filename: resolveDownloadFilename(response.headers.get('content-disposition')),
  }
}

export async function generateInterviewQuestions(sessionId: string): Promise<InterviewQuestion[]> {
  const response = await fetch(`${INTERVIEW_API_URL}/${sessionId}/questions/generate`, {
    method: 'POST',
  })

  const result = (await response.json().catch(() => null)) as
    | ApiResponse<InterviewQuestion[]>
    | ApiErrorResponse
    | null

  if (!response.ok || !isApiSuccess(result) || !Array.isArray(result.data)) {
    throw new Error(resolveInterviewError(result))
  }

  return result.data
}

export async function evaluateInterviewAnswer(
  sessionId: string,
  payload: {
    question_id: string
    answer_text: string
  },
): Promise<InterviewAnswer> {
  const response = await fetch(`${INTERVIEW_API_URL}/${sessionId}/answers/evaluate`, {
    method: 'POST',
    headers: {
      'Content-Type': 'application/json',
    },
    body: JSON.stringify(payload),
  })

  const result = (await response.json().catch(() => null)) as
    | ApiResponse<InterviewAnswer>
    | ApiErrorResponse
    | null

  if (!response.ok || !isApiSuccess(result)) {
    throw new Error(resolveInterviewError(result))
  }

  return result.data
}

function isApiSuccess<T>(result: ApiResponse<T> | ApiErrorResponse | null): result is ApiResponse<T> {
  return Boolean(result && result.code === 0 && 'data' in result)
}

function resolveInterviewError(result: ApiResponse<unknown> | ApiErrorResponse | null): string {
  if (!result) {
    return '面试接口请求失败，请检查后端服务是否正常'
  }

  if (result.message) {
    return result.message
  }

  const detail = 'detail' in result ? result.detail : undefined
  if (typeof detail === 'string') {
    return detail
  }

  const firstDetail = detail?.find((item) => item.msg)
  return firstDetail?.msg || '面试接口请求失败，请稍后重试'
}

function resolveDownloadFilename(contentDisposition: string | null): string {
  if (!contentDisposition) {
    return '面试复盘报告.pdf'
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
  return fallbackMatch?.[1] || '面试复盘报告.pdf'
}
