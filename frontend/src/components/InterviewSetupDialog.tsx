import { useState, useEffect } from 'react'
import {
  Alert,
  Button,
  Dialog,
  DialogActions,
  DialogContent,
  DialogTitle,
  FormControl,
  InputLabel,
  MenuItem,
  Select,
  Stack,
  TextField,
  Typography,
} from '@mui/material'
import type { InterviewDifficulty } from '../types/interview'

const DEFAULT_TARGET_ROLE = 'Python 后端开发'
const DEFAULT_DIFFICULTY: InterviewDifficulty = '中等'
const DEFAULT_QUESTION_COUNT = 6
const DEFAULT_FOLLOW_UP_COUNT = 1
const QUESTION_COUNT_OPTIONS = [3, 6, 8, 10, 12]
const FOLLOW_UP_COUNT_OPTIONS = [0, 1, 2]

/** What the interview questions are generated from, e.g. a resume or a set of knowledge bases. */
export interface InterviewSource {
  label: string
  name: string
}

interface InterviewSetupDialogProps {
  source: InterviewSource | null
  open: boolean
  isSubmitting: boolean
  error?: string | null
  onClose: () => void
  onSubmit: (values: {
    targetRole: string
    difficulty: InterviewDifficulty
    questionCount: number
    followUpCount: number
  }) => void | Promise<void>
}

export function InterviewSetupDialog({
  source,
  open,
  isSubmitting,
  error,
  onClose,
  onSubmit,
}: InterviewSetupDialogProps) {
  const [targetRole, setTargetRole] = useState(DEFAULT_TARGET_ROLE)
  const [difficulty, setDifficulty] = useState<InterviewDifficulty>(DEFAULT_DIFFICULTY)
  const [questionCount, setQuestionCount] = useState(DEFAULT_QUESTION_COUNT)
  const [followUpCount, setFollowUpCount] = useState(DEFAULT_FOLLOW_UP_COUNT)

  function resetForm() {
    setTargetRole(DEFAULT_TARGET_ROLE)
    setDifficulty(DEFAULT_DIFFICULTY)
    setQuestionCount(DEFAULT_QUESTION_COUNT)
    setFollowUpCount(DEFAULT_FOLLOW_UP_COUNT)
  }

  useEffect(() => {
    if (open) {
      setTargetRole(DEFAULT_TARGET_ROLE)
      setDifficulty(DEFAULT_DIFFICULTY)
      setQuestionCount(DEFAULT_QUESTION_COUNT)
      setFollowUpCount(DEFAULT_FOLLOW_UP_COUNT)
    }
  }, [open, source?.name])

  function handleClose() {
    resetForm()
    onClose()
  }

  async function handleSubmit() {
    await onSubmit({
      targetRole: targetRole.trim() || DEFAULT_TARGET_ROLE,
      difficulty,
      questionCount,
      followUpCount,
    })
  }

  return (
    <Dialog open={open} onClose={isSubmitting ? undefined : handleClose} fullWidth maxWidth="sm">
      <DialogTitle>开始模拟面试</DialogTitle>
      <DialogContent>
        <Stack spacing={3} sx={{ pt: 1 }}>
          {error && <Alert severity="error">{error}</Alert>}
          <TextField
            label={source?.label ?? '面试来源'}
            value={source?.name ?? ''}
            disabled
            fullWidth
          />
          <TextField
            label="目标岗位"
            value={targetRole}
            onChange={(event) => setTargetRole(event.target.value)}
            fullWidth
          />
          <FormControl fullWidth>
            <InputLabel id="interview-difficulty-label">难度</InputLabel>
            <Select
              labelId="interview-difficulty-label"
              label="难度"
              value={difficulty}
              onChange={(event) => setDifficulty(event.target.value as InterviewDifficulty)}
            >
              <MenuItem value="简单">简单</MenuItem>
              <MenuItem value="中等">中等</MenuItem>
              <MenuItem value="困难">困难</MenuItem>
            </Select>
          </FormControl>
          <Stack direction={{ xs: 'column', sm: 'row' }} spacing={2}>
            <FormControl fullWidth>
              <InputLabel id="interview-question-count-label">主问题数</InputLabel>
              <Select
                labelId="interview-question-count-label"
                label="主问题数"
                value={questionCount}
                onChange={(event) => setQuestionCount(Number(event.target.value))}
              >
                {QUESTION_COUNT_OPTIONS.map((count) => (
                  <MenuItem key={count} value={count}>{count} 题</MenuItem>
                ))}
              </Select>
            </FormControl>
            <FormControl fullWidth>
              <InputLabel id="interview-follow-up-count-label">每题追问</InputLabel>
              <Select
                labelId="interview-follow-up-count-label"
                label="每题追问"
                value={followUpCount}
                onChange={(event) => setFollowUpCount(Number(event.target.value))}
              >
                {FOLLOW_UP_COUNT_OPTIONS.map((count) => (
                  <MenuItem key={count} value={count}>{count === 0 ? '不追问' : `${count} 个`}</MenuItem>
                ))}
              </Select>
            </FormControl>
          </Stack>
          <Typography variant="body2" color="text.secondary">
            共 {questionCount * (1 + followUpCount)} 题
            {followUpCount > 0 && `（${questionCount} 道主问题，每题后接 ${followUpCount} 个层层深入的追问，追问也要作答并计分）`}
          </Typography>
        </Stack>
      </DialogContent>
      <DialogActions>
        <Button onClick={handleClose} disabled={isSubmitting}>取消</Button>
        <Button onClick={handleSubmit} disabled={isSubmitting || !source} variant="contained">
          创建面试
        </Button>
      </DialogActions>
    </Dialog>
  )
}
