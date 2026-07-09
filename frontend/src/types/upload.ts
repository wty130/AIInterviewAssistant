export type UploadStatus = 'ready' | 'uploading' | 'done' | 'error'

export interface UploadFileItem {
  id: string
  file: File
  name: string
  size: number
  status: UploadStatus
  message?: string
}
