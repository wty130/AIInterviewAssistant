import { useEffect, useMemo, useState } from 'react'
import {
  Alert,
  Box,
  Button,
  Chip,
  CircularProgress,
  IconButton,
  InputAdornment,
  LinearProgress,
  Paper,
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableRow,
  TextField,
  Typography,
} from '@mui/material'
import AddRoundedIcon from '@mui/icons-material/AddRounded'
import AssessmentRoundedIcon from '@mui/icons-material/AssessmentRounded'
import PlayArrowRoundedIcon from '@mui/icons-material/PlayArrowRounded'
import ReplayRoundedIcon from '@mui/icons-material/ReplayRounded'
import CheckCircleRoundedIcon from '@mui/icons-material/CheckCircleRounded'
import ChevronRightRoundedIcon from '@mui/icons-material/ChevronRightRounded'
import GroupsRoundedIcon from '@mui/icons-material/GroupsRounded'
import SearchRoundedIcon from '@mui/icons-material/SearchRounded'
import TrendingUpRoundedIcon from '@mui/icons-material/TrendingUpRounded'
import { createInterviewSession, listInterviewSessions, restartInterview } from '../../api/interview'
import { listResumes } from '../../api/resume'
import type { InterviewSession } from '../../types/interview'
import type { Resume } from '../../types/resume'
import { formatDate } from '../../utils/format'
import { InterviewSetupDialog } from '../InterviewSetupDialog'
import { toCreatePayload, type InterviewSetupValues } from '../../utils/interviewSetup'
import { getQuestionCountLabel, getSessionKindLabel, getSourceName, statusLabels } from './interviewDisplay'

interface InterviewRecordsProps {
  onSessionSelected: (sessionId: string) => void
  onOpenReport: (sessionId: string) => void
  onBackToLibrary: () => void
  onBackToKnowledge: () => void
}

export function InterviewRecords({
  onSessionSelected,
  onOpenReport,
  onBackToLibrary,
  onBackToKnowledge,
}: InterviewRecordsProps) {
  const [sessions, setSessions] = useState<InterviewSession[]>([])
  const [resumes, setResumes] = useState<Resume[]>([])
  const [recordQuery, setRecordQuery] = useState('')
  const [isRecordsLoading, setIsRecordsLoading] = useState(true)
  const [recordsError, setRecordsError] = useState<string | null>(null)
  const [isSetupOpen, setIsSetupOpen] = useState(false)
  const [isCreating, setIsCreating] = useState(false)
  const [createError, setCreateError] = useState<string | null>(null)
  const [restartingId, setRestartingId] = useState<string | null>(null)

  useEffect(() => {
    let cancelled = false
    Promise.all([listInterviewSessions(), listResumes()])
      .then(([nextSessions, nextResumes]) => {
        if (cancelled) return
        setSessions(nextSessions)
        setResumes(nextResumes)
      })
      .catch((err: unknown) => {
        if (!cancelled) setRecordsError(err instanceof Error ? err.message : '加载面试记录失败')
      })
      .finally(() => {
        if (!cancelled) setIsRecordsLoading(false)
      })
    return () => {
      cancelled = true
    }
  }, [])

  const resumeNameById = useMemo(() => {
    return new Map(resumes.map((resume) => [resume.id, resume.name]))
  }, [resumes])

  const filteredSessions = useMemo(() => {
    const keyword = recordQuery.trim().toLowerCase()
    if (!keyword) return sessions
    return sessions.filter((item) => {
      return `${getSourceName(item, resumeNameById)} ${item.target_role}`.toLowerCase().includes(keyword)
    })
  }, [recordQuery, resumeNameById, sessions])

  async function handleCreateSkillInterview(values: InterviewSetupValues) {
    setIsCreating(true)
    setCreateError(null)
    try {
      const session = await createInterviewSession(toCreatePayload(values))
      setIsSetupOpen(false)
      onSessionSelected(session.id)
    } catch (err) {
      setCreateError(err instanceof Error ? err.message : '创建面试失败')
    } finally {
      setIsCreating(false)
    }
  }

  async function handleRestart(sessionId: string) {
    setRestartingId(sessionId)
    setRecordsError(null)
    try {
      const session = await restartInterview(sessionId)
      onSessionSelected(session.id)
    } catch (err) {
      setRecordsError(err instanceof Error ? err.message : '重新面试失败')
    } finally {
      setRestartingId(null)
    }
  }

  const completedCount = sessions.filter((item) => item.status === 'finished').length
  const scoredSessions = sessions.filter((item) => typeof item.overall_score === 'number')
  const averageScore = scoredSessions.length
    ? Math.round(scoredSessions.reduce((sum, item) => sum + (item.overall_score ?? 0), 0) / scoredSessions.length)
    : null

  return (
    <Box className="interview-records-page">
      <Box className="interview-records-header">
        <Box className="interview-title">
          <Box className="interview-title__icon">
            <GroupsRoundedIcon />
          </Box>
          <Box>
            <Typography variant="h4" component="h1">面试记录</Typography>
            <Typography color="text.secondary">查看和管理所有模拟面试记录</Typography>
          </Box>
        </Box>
        <Box className="interview-records-header__actions">
          <Button variant="contained" startIcon={<AddRoundedIcon />} onClick={() => setIsSetupOpen(true)}>
            开始模拟面试
          </Button>
          <TextField
            className="interview-records-search"
            placeholder="搜索面试来源..."
            value={recordQuery}
            onChange={(event) => setRecordQuery(event.target.value)}
            size="small"
            slotProps={{
              input: {
                startAdornment: (
                  <InputAdornment position="start">
                    <SearchRoundedIcon fontSize="small" />
                  </InputAdornment>
                ),
              },
            }}
          />
        </Box>
      </Box>

      <Box className="interview-record-stats">
        <Paper className="interview-stat-card">
          <Box className="interview-stat-card__icon purple"><GroupsRoundedIcon /></Box>
          <Box>
            <Typography component="strong">{sessions.length}</Typography>
            <Typography color="text.secondary">面试总数</Typography>
          </Box>
        </Paper>
        <Paper className="interview-stat-card">
          <Box className="interview-stat-card__icon green"><CheckCircleRoundedIcon /></Box>
          <Box>
            <Typography component="strong">{completedCount}</Typography>
            <Typography color="text.secondary">已完成</Typography>
          </Box>
        </Paper>
        <Paper className="interview-stat-card">
          <Box className="interview-stat-card__icon indigo"><TrendingUpRoundedIcon /></Box>
          <Box>
            <Typography component="strong">{averageScore ?? '-'}</Typography>
            <Typography color="text.secondary">平均分数</Typography>
          </Box>
        </Paper>
      </Box>

      <Paper className="interview-record-table">
        {recordsError && <Alert severity="error">{recordsError}</Alert>}
        <Table>
          <TableHead>
            <TableRow>
              <TableCell>面试来源</TableCell>
              <TableCell>题目数</TableCell>
              <TableCell>状态</TableCell>
              <TableCell>得分</TableCell>
              <TableCell>创建时间</TableCell>
              <TableCell align="right">操作</TableCell>
            </TableRow>
          </TableHead>
          <TableBody>
            {filteredSessions.map((item) => (
              <TableRow key={item.id} hover>
                <TableCell>
                  <Box className="interview-record-name">
                    <Typography component="strong">{getSourceName(item, resumeNameById)}</Typography>
                    <Typography component="span">
                      {getSessionKindLabel(item)} · {item.target_role}
                    </Typography>
                  </Box>
                </TableCell>
                <TableCell>
                  <Chip size="small" label={getQuestionCountLabel(item)} />
                </TableCell>
                <TableCell>
                  <Chip
                    className={`interview-status ${item.status}`}
                    size="small"
                    label={statusLabels[item.status] ?? item.status}
                  />
                </TableCell>
                <TableCell>
                  {typeof item.overall_score === 'number' ? (
                    <Box className="interview-score-inline">
                      <LinearProgress variant="determinate" value={item.overall_score} />
                      <Typography component="strong">{item.overall_score}</Typography>
                    </Box>
                  ) : (
                    <Typography color="text.secondary">-</Typography>
                  )}
                </TableCell>
                <TableCell>{formatDate(item.created_at)}</TableCell>
                <TableCell align="right">
                  <Box className="interview-record-actions">
                    {item.status === 'finished' ? (
                      <>
                        <Button
                          size="small"
                          variant="outlined"
                          startIcon={<AssessmentRoundedIcon />}
                          onClick={() => onOpenReport(item.id)}
                        >
                          查看复盘
                        </Button>
                        <Button
                          size="small"
                          variant="text"
                          disabled={restartingId !== null}
                          startIcon={restartingId === item.id ? <CircularProgress color="inherit" size={14} /> : <ReplayRoundedIcon />}
                          onClick={() => void handleRestart(item.id)}
                        >
                          重新面试
                        </Button>
                      </>
                    ) : (
                      <Button
                        size="small"
                        variant="contained"
                        startIcon={<PlayArrowRoundedIcon />}
                        onClick={() => onSessionSelected(item.id)}
                      >
                        继续面试
                      </Button>
                    )}
                    <IconButton aria-label="打开面试" onClick={() => onSessionSelected(item.id)}>
                      <ChevronRightRoundedIcon />
                    </IconButton>
                  </Box>
                </TableCell>
              </TableRow>
            ))}
          </TableBody>
        </Table>

        {isRecordsLoading && (
          <Box className="interview-record-state">
            <CircularProgress size={26} />
            <Typography>正在加载面试记录...</Typography>
          </Box>
        )}

        {!isRecordsLoading && !recordsError && filteredSessions.length === 0 && (
          <Box className="interview-record-state">
            <Typography color="text.secondary">暂无面试记录</Typography>
            <Box className="interview-record-state__actions">
              <Button variant="contained" onClick={() => setIsSetupOpen(true)}>开始专项面试</Button>
              <Button variant="outlined" onClick={onBackToLibrary}>去简历库开始面试</Button>
              <Button variant="outlined" onClick={onBackToKnowledge}>去知识库开始面试</Button>
            </Box>
          </Box>
        )}
      </Paper>

      <InterviewSetupDialog
        source={null}
        open={isSetupOpen}
        isSubmitting={isCreating}
        error={createError}
        onClose={() => {
          if (isCreating) return
          setIsSetupOpen(false)
          setCreateError(null)
        }}
        onSubmit={handleCreateSkillInterview}
      />
    </Box>
  )
}
