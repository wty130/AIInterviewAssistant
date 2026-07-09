import { useState, useEffect } from 'react'
import {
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
} from '@mui/material'
import type { InterviewDifficulty } from '../types/interview'
import type { Resume } from '../types/resume'

const DEFAULT_TARGET_ROLE = 'Python 后端开发'
const DEFAULT_DIFFICULTY: InterviewDifficulty = '中等'
const DEFAULT_QUESTION_COUNT = 3

interface InterviewSetupDialogProps {
  resume: Resume | null
  open: boolean
  isSubmitting: boolean
  onClose: () => void
  onSubmit: (values: {
    targetRole: string
    difficulty: InterviewDifficulty
    questionCount: number
  }) => void | Promise<void>
}

export function InterviewSetupDialog({
  resume,
  open,
  isSubmitting,
  onClose,
  onSubmit,
}: InterviewSetupDialogProps) {
  const [targetRole, setTargetRole] = useState(DEFAULT_TARGET_ROLE)
  const [difficulty, setDifficulty] = useState<InterviewDifficulty>(DEFAULT_DIFFICULTY)
  const [questionCount, setQuestionCount] = useState(DEFAULT_QUESTION_COUNT)

  function resetForm() {
    setTargetRole(DEFAULT_TARGET_ROLE)
    setDifficulty(DEFAULT_DIFFICULTY)
    setQuestionCount(DEFAULT_QUESTION_COUNT)
  }

  useEffect(() => {
    if (open) {
      setTargetRole(DEFAULT_TARGET_ROLE)
      setDifficulty(DEFAULT_DIFFICULTY)
      setQuestionCount(DEFAULT_QUESTION_COUNT)
    }
  }, [open, resume?.id])

  function handleClose() {
    resetForm()
    onClose()
  }

  async function handleSubmit() {
    await onSubmit({
      targetRole: targetRole.trim() || DEFAULT_TARGET_ROLE,
      difficulty,
      questionCount,
    })
  }

  return (
    <Dialog open={open} onClose={isSubmitting ? undefined : handleClose} fullWidth maxWidth="sm">
      <DialogTitle>开始模拟面试</DialogTitle>
      <DialogContent>
        <Stack spacing={3} sx={{ pt: 1 }}>
          <TextField
            label="简历"
            value={resume?.name ?? ''}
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
          <FormControl fullWidth>
            <InputLabel id="interview-question-count-label">题目数量</InputLabel>
            <Select
              labelId="interview-question-count-label"
              label="题目数量"
              value={questionCount}
              onChange={(event) => setQuestionCount(Number(event.target.value))}
            >
              <MenuItem value={3}>3 题</MenuItem>
              <MenuItem value={4}>4 题</MenuItem>
              <MenuItem value={5}>5 题</MenuItem>
            </Select>
          </FormControl>
        </Stack>
      </DialogContent>
      <DialogActions>
        <Button onClick={handleClose} disabled={isSubmitting}>取消</Button>
        <Button onClick={handleSubmit} disabled={isSubmitting || !resume} variant="contained">
          创建面试
        </Button>
      </DialogActions>
    </Dialog>
  )
}
