import {
  Alert,
  Box,
  Button,
  CircularProgress,
  Paper,
  Table,
  TableBody,
  TableCell,
  TableContainer,
  TableHead,
  TableRow,
  Typography,
} from '@mui/material'
import type { Resume } from '../types/resume'
import { EmptyResumeState } from './EmptyResumeState'
import { ResumeRow } from './ResumeRow'

interface ResumeTableProps {
  resumes: Resume[]
  hasResumes: boolean
  isLoading: boolean
  deletingResumeId: string | null
  error: string | null
  onRetry: () => void
  onRemoveResume: (id: string) => void | Promise<void>
  onAnalyzeResume?: (id: string) => void | Promise<void>
  onViewAnalysis?: (id: string) => void
  onStartInterview?: (id: string) => void
}

export function ResumeTable({
  resumes,
  hasResumes,
  isLoading,
  deletingResumeId,
  error,
  onRetry,
  onRemoveResume,
  onAnalyzeResume,
  onViewAnalysis,
  onStartInterview,
}: ResumeTableProps) {
  const isEmpty = resumes.length === 0
  const shouldShowEmptyState = !isLoading && !error && isEmpty

  return (
    <TableContainer
      component={Paper}
      className={`resume-card ${shouldShowEmptyState ? 'is-empty' : ''}`}
      aria-label="简历列表"
    >
      <Table>
        <TableHead className="table-header">
          <TableRow>
            <TableCell>简历名称</TableCell>
            <TableCell>上传日期</TableCell>
            <TableCell>AI 评分</TableCell>
            <TableCell>面试状态</TableCell>
            <TableCell aria-hidden="true" align="right" />
          </TableRow>
        </TableHead>

        <TableBody className="table-body">
          {resumes.map((resume) => (
            <ResumeRow
              key={resume.id}
              resume={resume}
              isDeleting={deletingResumeId === resume.id}
              onRemove={onRemoveResume}
              onAnalyze={onAnalyzeResume}
              onViewAnalysis={onViewAnalysis}
              onStartInterview={onStartInterview}
            />
          ))}
        </TableBody>
      </Table>

      {isLoading && (
        <Box className="table-state">
          <CircularProgress size={26} />
          <Typography component="span">正在加载简历...</Typography>
        </Box>
      )}

      {error && (
        <Box className="table-state">
          <Alert severity="error" action={<Button onClick={onRetry}>重试</Button>}>
            {error}
          </Alert>
        </Box>
      )}

      {shouldShowEmptyState && <EmptyResumeState hasResumes={hasResumes} />}
    </TableContainer>
  )
}
