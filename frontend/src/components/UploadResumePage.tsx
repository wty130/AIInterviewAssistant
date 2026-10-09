import type { ChangeEvent, DragEvent } from 'react'
import { useRef, useState } from 'react'
import CheckCircleOutlineRoundedIcon from '@mui/icons-material/CheckCircleOutlineRounded'
import CloseRoundedIcon from '@mui/icons-material/CloseRounded'
import CloudUploadRoundedIcon from '@mui/icons-material/CloudUploadRounded'
import DescriptionOutlinedIcon from '@mui/icons-material/DescriptionOutlined'
import ErrorOutlineRoundedIcon from '@mui/icons-material/ErrorOutlineRounded'
import {
  Alert,
  Box,
  Button,
  Chip,
  IconButton,
  LinearProgress,
  Paper,
  Stack,
  Typography,
} from '@mui/material'
import { uploadResume } from '../api/resume'
import type { UploadFileItem } from '../types/upload'
import { formatFileSize } from '../utils/format'
import { createUploadItem, resumeAccept } from '../utils/upload'

const statusCopy: Record<UploadFileItem['status'], string> = {
  ready: '待上传',
  uploading: '上传中',
  done: '已完成',
  error: '上传失败',
}

interface UploadResumePageProps {
  onUploaded: () => void | Promise<void>
}

export function UploadResumePage({ onUploaded }: UploadResumePageProps) {
  const inputRef = useRef<HTMLInputElement | null>(null)
  const [files, setFiles] = useState<UploadFileItem[]>([])
  const [isDragging, setIsDragging] = useState(false)

  const canUpload = files.some((file) => file.status === 'ready')

  function appendFiles(fileList: FileList | File[]) {
    const nextFiles = Array.from(fileList).map(createUploadItem)
    setFiles((currentFiles) => [...currentFiles, ...nextFiles])
  }

  function handleInputChange(event: ChangeEvent<HTMLInputElement>) {
    if (event.target.files) {
      appendFiles(event.target.files)
      event.target.value = ''
    }
  }

  function handleDrop(event: DragEvent<HTMLDivElement>) {
    event.preventDefault()
    setIsDragging(false)
    appendFiles(event.dataTransfer.files)
  }

  function handleDragOver(event: DragEvent<HTMLDivElement>) {
    event.preventDefault()
    setIsDragging(true)
  }

  function removeFile(id: string) {
    setFiles((currentFiles) => currentFiles.filter((file) => file.id !== id))
  }

  async function uploadOneFile(file: UploadFileItem) {
    setFiles((currentFiles) =>
      currentFiles.map((item) =>
        item.id === file.id ? { ...item, status: 'uploading', message: '正在上传到后端' } : item,
      ),
    )

    try {
      const { resume, duplicate } = await uploadResume(file.file)
      setFiles((currentFiles) =>
        currentFiles.map((item) =>
          item.id === file.id
            ? {
                ...item,
                status: 'done',
                message: duplicate
                  ? `已存在相同内容的简历「${resume.name}」，未重复上传`
                  : '已上传，正在后台自动分析',
              }
            : item,
        ),
      )
      // Stay on this page for duplicates so the notice is visible; new resumes show up in the library.
      if (!duplicate) {
        await onUploaded()
      }
    } catch (error) {
      const message = error instanceof Error ? error.message : '上传失败'
      setFiles((currentFiles) =>
        currentFiles.map((item) =>
          item.id === file.id ? { ...item, status: 'error', message } : item,
        ),
      )
    }
  }

  function startUpload() {
    const readyFiles = files.filter((file) => file.status === 'ready')
    readyFiles.forEach((file) => {
      void uploadOneFile(file)
    })
  }

  return (
    <Stack className="upload-page" spacing={3}>
      <Paper
        className={`upload-dropzone ${isDragging ? 'is-dragging' : ''}`}
        onDrop={handleDrop}
        onDragOver={handleDragOver}
        onDragLeave={() => setIsDragging(false)}
      >
        <Box className="upload-dropzone-icon">
          <CloudUploadRoundedIcon />
        </Box>
        <Typography component="h2">拖拽简历到这里，或选择文件上传</Typography>
        <Typography component="p">支持 PDF、DOC、DOCX、TXT，单个文件不超过 10MB</Typography>
        <Stack direction="row" spacing={2} className="upload-actions">
          <Button variant="contained" onClick={() => inputRef.current?.click()}>
            选择简历
          </Button>
          <Button variant="outlined" disabled={!canUpload} onClick={startUpload}>
            开始上传
          </Button>
        </Stack>
        <input
          ref={inputRef}
          type="file"
          accept={resumeAccept}
          multiple
          hidden
          onChange={handleInputChange}
        />
      </Paper>

      <Alert severity="info" className="upload-tip">
        当前已接入后端上传接口。文件会保存到 backend/storage/resumes，上传记录会显示在简历库。
      </Alert>

      <Paper className="upload-list">
        <Box className="upload-list-header">
          <Typography component="h2">待处理文件</Typography>
          <Typography component="span">{files.length} 个文件</Typography>
        </Box>

        {files.length === 0 ? (
          <Box className="upload-empty">
            <Typography component="strong">还没有选择简历</Typography>
            <Typography component="span">选择文件后会在这里显示上传状态。</Typography>
          </Box>
        ) : (
          <Stack className="upload-file-list">
            {files.map((file) => (
              <Box className="upload-file-item" key={file.id}>
                <Box className="upload-file-icon">
                  <DescriptionOutlinedIcon />
                </Box>
                <Box className="upload-file-main">
                  <Box className="upload-file-title">
                    <Typography component="strong" title={file.name}>
                      {file.name}
                    </Typography>
                    <Chip
                      className={`upload-status ${file.status}`}
                      icon={
                        file.status === 'done' ? (
                          <CheckCircleOutlineRoundedIcon />
                        ) : file.status === 'error' ? (
                          <ErrorOutlineRoundedIcon />
                        ) : undefined
                      }
                      label={statusCopy[file.status]}
                    />
                  </Box>
                  <Typography component="span">
                    {formatFileSize(file.size)}
                    {file.message ? ` · ${file.message}` : ''}
                  </Typography>
                  {file.status === 'uploading' && <LinearProgress />}
                </Box>
                <IconButton aria-label={`移除 ${file.name}`} onClick={() => removeFile(file.id)}>
                  <CloseRoundedIcon />
                </IconButton>
              </Box>
            ))}
          </Stack>
        )}
      </Paper>
    </Stack>
  )
}
