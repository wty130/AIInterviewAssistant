import type { Resume, ResumeAnalysis } from '../types/resume'
import { formatDate } from '../utils/format'
import { downloadFile, requestJson, type ApiErrorMessages, type FileDownload } from './http'

/** Resume as returned by the backend. */
interface ResumeResponse {
  id: string
  file_name: string
  file_path: string
  file_size: number
  overall_score?: number | null
  status: Resume['status']
  created_at: string
  analysis_attempts?: number
  analysis_error?: string | null
}

export interface ResumeUploadResult {
  resume: Resume
  /** True when a resume with identical content already existed; that resume is returned. */
  duplicate: boolean
}

const RESUME_API_URL = '/api/resumes'

const messages: ApiErrorMessages = {
  unreachable: '简历接口请求失败，请检查后端服务是否正常',
  fallback: '简历接口请求失败，请稍后重试',
}

export async function uploadResume(file: File): Promise<ResumeUploadResult> {
  const formData = new FormData()
  formData.append('file', file)

  const result = await requestJson<{ resume: ResumeResponse; duplicate: boolean }>(
    RESUME_API_URL,
    { method: 'POST', body: formData },
    messages,
  )
  return { resume: mapResume(result.resume), duplicate: result.duplicate }
}

export async function listResumes(): Promise<Resume[]> {
  const resumes = await requestJson<ResumeResponse[]>(RESUME_API_URL, undefined, messages)
  return resumes.map(mapResume)
}

export async function deleteResume(resumeId: string): Promise<void> {
  await requestJson<null>(`${RESUME_API_URL}/${resumeId}`, { method: 'DELETE' }, messages)
}

/** Queue a background analysis; returns the resume in its queued state. */
export async function queueResumeAnalysis(resumeId: string): Promise<Resume> {
  const resume = await requestJson<ResumeResponse>(`${RESUME_API_URL}/${resumeId}/analyze`, { method: 'POST' }, messages)
  return mapResume(resume)
}

export function getResumeAnalysis(resumeId: string): Promise<ResumeAnalysis> {
  return requestJson<ResumeAnalysis>(`${RESUME_API_URL}/${resumeId}/analysis`, undefined, messages)
}

export function fetchResumeAnalysisReportPdf(resumeId: string): Promise<FileDownload> {
  return downloadFile(`${RESUME_API_URL}/${resumeId}/analysis/report.pdf`, '简历分析报告.pdf', messages)
}

function mapResume(resume: ResumeResponse): Resume {
  return {
    id: resume.id,
    name: resume.file_name,
    date: formatDate(resume.created_at),
    score: resume.overall_score ?? null,
    status: resume.status,
    filePath: resume.file_path,
    fileSize: resume.file_size,
    analysisAttempts: resume.analysis_attempts ?? 0,
    analysisError: resume.analysis_error ?? null,
  }
}
