import type { Resume } from '../types/resume'
import { formatUploadDate } from '../utils/resume'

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

export interface UploadedResume {
  id: string
  file_name: string
  file_path: string
  file_size: number
  overall_score?: number | null
  status: Resume['status']
  created_at: string
}

const RESUME_API_URL = '/api/resumes'

export async function uploadResume(file: File): Promise<UploadedResume> {
  const formData = new FormData()
  formData.append('file', file)

  const response = await fetch(RESUME_API_URL, {
    method: 'POST',
    body: formData,
  })

  const result = (await response.json().catch(() => null)) as
    | ApiResponse<UploadedResume>
    | ApiErrorResponse
    | null

  if (!response.ok || !isUploadSuccess(result)) {
    throw new Error(resolveUploadError(result))
  }

  return result.data
}

export async function listResumes(): Promise<Resume[]> {
  const response = await fetch(RESUME_API_URL)

  const result = (await response.json().catch(() => null)) as
    | ApiResponse<UploadedResume[]>
    | ApiErrorResponse
    | null

  if (!response.ok || !isResumeListSuccess(result)) {
    throw new Error(resolveUploadError(result))
  }

  return result.data.map(mapResume)
}

export async function getResumeDetail(resumeId: string): Promise<UploadedResume & { content_text?: string }> {
  const response = await fetch(`${RESUME_API_URL}/${resumeId}`)

  const result = (await response.json().catch(() => null)) as
    | ApiResponse<UploadedResume & { content_text?: string }>
    | ApiErrorResponse
    | null

  if (!response.ok || !isResumeDetailSuccess(result)) {
    throw new Error(resolveUploadError(result))
  }

  return result.data
}

export async function deleteResume(resumeId: string): Promise<void> {
  const response = await fetch(`${RESUME_API_URL}/${resumeId}`, {
    method: 'DELETE',
  })

  const result = (await response.json().catch(() => null)) as ApiResponse<null> | ApiErrorResponse | null

  if (!response.ok || !isEmptySuccess(result)) {
    throw new Error(resolveUploadError(result))
  }
}

import type { ResumeAnalysis } from '../types/resume'

export async function analyzeResume(resumeId: string): Promise<ResumeAnalysis> {
  const response = await fetch(`${RESUME_API_URL}/${resumeId}/analyze`, {
    method: 'POST',
  })

  const result = (await response.json().catch(() => null)) as
    | ApiResponse<ResumeAnalysis>
    | ApiErrorResponse
    | null

  if (!response.ok || !(result && result.code === 0 && 'data' in result)) {
    throw new Error(resolveUploadError(result))
  }

  return result.data as ResumeAnalysis
}

export async function analyzeResumeStream(
  resumeId: string,
  onMessage: (chunk: string) => void,
  onComplete: () => void,
  onError: (error: Error) => void
) {
  try {
    const response = await fetch(`${RESUME_API_URL}/${resumeId}/analyze/stream`, {
      method: 'POST',
    })

    if (!response.ok || !response.body) {
      throw new Error('分析流启动失败，请检查服务状态')
    }

    const reader = response.body.getReader()
    const decoder = new TextDecoder('utf-8')

    while (true) {
      const { value, done } = await reader.read()
      if (done) break
      
      const chunk = decoder.decode(value, { stream: true })
      onMessage(chunk)
    }
    
    // flush
    const finalChunk = decoder.decode()
    if (finalChunk) {
      onMessage(finalChunk)
    }
    
    onComplete()
  } catch (err) {
    onError(err instanceof Error ? err : new Error(String(err)))
  }
}

export async function getResumeAnalysis(resumeId: string): Promise<ResumeAnalysis> {
  const response = await fetch(`${RESUME_API_URL}/${resumeId}/analysis`)

  const result = (await response.json().catch(() => null)) as
    | ApiResponse<ResumeAnalysis>
    | ApiErrorResponse
    | null

  if (!response.ok || !(result && result.code === 0 && 'data' in result)) {
    throw new Error(resolveUploadError(result))
  }

  return result.data as ResumeAnalysis
}

export interface ResumeAnalysisReportDownload {
  blob: Blob
  filename: string
}

export async function fetchResumeAnalysisReportPdf(resumeId: string): Promise<ResumeAnalysisReportDownload> {
  const response = await fetch(`${RESUME_API_URL}/${resumeId}/analysis/report.pdf`)

  if (!response.ok) {
    const result = (await response.json().catch(() => null)) as ApiErrorResponse | null
    throw new Error(resolveUploadError(result))
  }

  return {
    blob: await response.blob(),
    filename: resolveDownloadFilename(response.headers.get('content-disposition')),
  }
}

function isUploadSuccess(
  result: ApiResponse<UploadedResume> | ApiErrorResponse | null,
): result is ApiResponse<UploadedResume> {
  return Boolean(result && result.code === 0 && 'data' in result && result.data)
}

function isResumeListSuccess(
  result: ApiResponse<UploadedResume[]> | ApiErrorResponse | null,
): result is ApiResponse<UploadedResume[]> {
  return Boolean(result && result.code === 0 && 'data' in result && Array.isArray(result.data))
}

function isResumeDetailSuccess(
  result: ApiResponse<UploadedResume & { content_text?: string }> | ApiErrorResponse | null,
): result is ApiResponse<UploadedResume & { content_text?: string }> {
  return Boolean(result && result.code === 0 && 'data' in result && result.data && !Array.isArray(result.data))
}

function isEmptySuccess(result: ApiResponse<null> | ApiErrorResponse | null): result is ApiResponse<null> {
  return Boolean(result && result.code === 0)
}

function resolveUploadError(result: ApiResponse<UploadedResume> | ApiErrorResponse | null): string {
  if (!result) {
    return '上传失败，请检查后端服务是否正常'
  }

  if (result.message) {
    return result.message
  }

  const detail = 'detail' in result ? result.detail : undefined

  if (typeof detail === 'string') {
    return detail
  }

  const firstDetail = detail?.find((item) => item.msg)
  return firstDetail?.msg || '上传失败，请稍后重试'
}

function resolveDownloadFilename(contentDisposition: string | null): string {
  if (!contentDisposition) {
    return '简历分析报告.pdf'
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
  return fallbackMatch?.[1] || '简历分析报告.pdf'
}

function mapResume(resume: UploadedResume): Resume {
  return {
    id: resume.id,
    name: resume.file_name,
    date: formatUploadDate(resume.created_at),
    score: resume.overall_score ?? null,
    status: resume.status,
    filePath: resume.file_path,
    fileSize: resume.file_size,
  }
}
