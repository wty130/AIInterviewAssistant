import type { UploadFileItem } from '../types/upload'

const ACCEPTED_EXTENSIONS = ['pdf', 'doc', 'docx', 'txt']
const MAX_FILE_SIZE_BYTES = 10 * 1024 * 1024

export const resumeAccept = '.pdf,.doc,.docx,.txt'

export function createUploadItem(file: File): UploadFileItem {
  const validationError = validateResumeFile(file)

  return {
    id: `${file.name}-${file.lastModified}-${crypto.randomUUID()}`,
    file,
    name: file.name,
    size: file.size,
    status: validationError ? 'error' : 'ready',
    message: validationError,
  }
}

export function validateResumeFile(file: File): string | undefined {
  const extension = file.name.split('.').pop()?.toLowerCase()

  if (!extension || !ACCEPTED_EXTENSIONS.includes(extension)) {
    return '仅支持 PDF、DOC、DOCX、TXT 格式'
  }

  if (file.size > MAX_FILE_SIZE_BYTES) {
    return '文件不能超过 10MB'
  }

  return undefined
}

export function formatFileSize(size: number): string {
  if (size < 1024) return `${size} B`
  if (size < 1024 * 1024) return `${(size / 1024).toFixed(1)} KB`
  return `${(size / 1024 / 1024).toFixed(1)} MB`
}
