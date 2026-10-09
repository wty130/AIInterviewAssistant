import CheckCircleOutlineRoundedIcon from '@mui/icons-material/CheckCircleOutlineRounded'
import DeleteOutlineRoundedIcon from '@mui/icons-material/DeleteOutlineRounded'
import DescriptionOutlinedIcon from '@mui/icons-material/DescriptionOutlined'
import AutoAwesomeIcon from '@mui/icons-material/AutoAwesome'
import AssessmentIcon from '@mui/icons-material/Assessment'
import RecordVoiceOverIcon from '@mui/icons-material/RecordVoiceOver'
import ReplayRoundedIcon from '@mui/icons-material/ReplayRounded'
import { Box, Chip, CircularProgress, IconButton, LinearProgress, TableCell, TableRow, Tooltip, Typography, Button } from '@mui/material'
import type { Resume, ResumeStatus } from '../types/resume'
import { getScoreTone } from '../utils/resume'

const statusLabels: Record<ResumeStatus, string> = {
  uploaded: '已上传',
  parsing: '解析中',
  parsed: '待分析',
  queued: '排队中',
  analyzing: '分析中',
  analyzed: '已分析',
  failed: '失败',
}

interface ResumeRowProps {
  resume: Resume
  isDeleting: boolean
  onRemove: (id: string) => void | Promise<void>
  onAnalyze?: (id: string) => void | Promise<void>
  onViewAnalysis?: (id: string) => void
  onStartInterview?: (id: string) => void
}

export function ResumeRow({ resume, isDeleting, onRemove, onAnalyze, onViewAnalysis, onStartInterview }: ResumeRowProps) {
  const tone = resume.score === null ? null : getScoreTone(resume.score)
  const isCompleted = resume.status === 'analyzed'
  const isPending = resume.status === 'queued' || resume.status === 'analyzing'
  const statusLabel =
    resume.status === 'analyzing' && resume.analysisAttempts > 1
      ? `分析中（第 ${resume.analysisAttempts} 次）`
      : statusLabels[resume.status]

  return (
    <TableRow className="resume-row">
      <TableCell>
        <Box className="resume-name">
          <Box className="file-icon">
            <DescriptionOutlinedIcon />
          </Box>
          <Typography component="strong" title={resume.name}>
            {resume.name}
          </Typography>
        </Box>
      </TableCell>
      <TableCell>
        <Typography component="time">{resume.date}</Typography>
      </TableCell>
      <TableCell>
        {resume.score === null ? (
          <Typography className="score-empty" component="span">
            -
          </Typography>
        ) : (
          <Box className="score-cell">
            <LinearProgress
              className={`score-progress ${tone}`}
              variant="determinate"
              value={resume.score}
            />
            <Typography component="strong">{resume.score}</Typography>
          </Box>
        )}
      </TableCell>
      <TableCell>
        <Tooltip
          title={resume.status === 'failed' && resume.analysisError ? `已自动重试仍失败：${resume.analysisError}` : ''}
          disableHoverListener={resume.status !== 'failed' || !resume.analysisError}
        >
          <Chip
            className={`status-pill ${resume.status}`}
            icon={
              isCompleted ? (
                <CheckCircleOutlineRoundedIcon />
              ) : isPending ? (
                <CircularProgress size={12} color="inherit" />
              ) : undefined
            }
            label={statusLabel}
          />
        </Tooltip>
      </TableCell>
      <TableCell align="right">
        <Box className="row-actions" sx={{ display: 'flex', gap: 1, alignItems: 'center', justifyContent: 'flex-end' }}>
          {resume.status === 'parsed' && onAnalyze && (
            <Button size="small" variant="outlined" startIcon={<AutoAwesomeIcon />} sx={{ whiteSpace: 'nowrap', minWidth: 'max-content' }} onClick={() => onAnalyze(resume.id)}>
              AI 分析
            </Button>
          )}
          {resume.status === 'failed' && onAnalyze && (
            <Button size="small" variant="outlined" color="error" startIcon={<ReplayRoundedIcon />} sx={{ whiteSpace: 'nowrap', minWidth: 'max-content', borderRadius: 2 }} onClick={() => onAnalyze(resume.id)}>
              重新分析
            </Button>
          )}
          {resume.status === 'analyzed' && onViewAnalysis && (
             <Button size="small" variant="contained" color="primary" disableElevation startIcon={<AssessmentIcon />} sx={{ whiteSpace: 'nowrap', minWidth: 'max-content', borderRadius: 2 }} onClick={() => onViewAnalysis(resume.id)}>
               查看报告
             </Button>
          )}
          {resume.status === 'analyzed' && onStartInterview && (
            <Button size="small" variant="outlined" startIcon={<RecordVoiceOverIcon />} sx={{ whiteSpace: 'nowrap', minWidth: 'max-content', borderRadius: 2 }} onClick={() => onStartInterview(resume.id)}>
              开始面试
            </Button>
          )}
          <IconButton
            className="icon-button"
            disabled={isDeleting}
            onClick={() => onRemove(resume.id)}
            aria-label={`删除 ${resume.name}`}
            title="删除"
          >
            <DeleteOutlineRoundedIcon />
          </IconButton>
        </Box>
      </TableCell>
    </TableRow>
  )
}
