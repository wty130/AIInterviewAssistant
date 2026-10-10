import { useEffect, useMemo, useState } from 'react'
import {
  Alert,
  Box,
  Button,
  Chip,
  CircularProgress,
  Dialog,
  DialogActions,
  DialogContent,
  DialogContentText,
  DialogTitle,
  LinearProgress,
  Paper,
  TextField,
  Typography,
} from '@mui/material'
import AssessmentRoundedIcon from '@mui/icons-material/AssessmentRounded'
import CheckCircleRoundedIcon from '@mui/icons-material/CheckCircleRounded'
import GroupsRoundedIcon from '@mui/icons-material/GroupsRounded'
import KeyboardVoiceRoundedIcon from '@mui/icons-material/KeyboardVoiceRounded'
import SendRoundedIcon from '@mui/icons-material/SendRounded'
import { finishInterview, generateInterviewQuestions, getInterviewSession, submitInterviewAnswer } from '../../api/interview'
import type { InterviewAnswer, InterviewDetail, InterviewQuestion, InterviewStage } from '../../types/interview'
import { isKnowledgeSession, rubricLabels } from './interviewDisplay'

// The stage timer is a pacing hint; past this it would only show how long ago the interview was left.
const MAX_STAGE_TIMER_MINUTES = 180
const TIMER_TICK_MS = 30_000

interface MockInterviewSessionProps {
  sessionId: string
  onOpenReport: (sessionId: string) => void
  onBackToRecords: () => void
  onBackToLibrary: () => void
  onBackToKnowledge: () => void
}

/** Answering view for one session; the parent remounts it (via `key`) when the session changes. */
export function MockInterviewSession({
  sessionId,
  onOpenReport,
  onBackToRecords,
  onBackToLibrary,
  onBackToKnowledge,
}: MockInterviewSessionProps) {
  const [session, setSession] = useState<InterviewDetail | null>(null)
  const [activeAnswer, setActiveAnswer] = useState<InterviewAnswer | null>(null)
  const [answerText, setAnswerText] = useState('')
  const [isLoading, setIsLoading] = useState(true)
  const [isGenerating, setIsGenerating] = useState(false)
  const [isSubmitting, setIsSubmitting] = useState(false)
  const [isFinishDialogOpen, setIsFinishDialogOpen] = useState(false)
  const [isFinishing, setIsFinishing] = useState(false)
  const [error, setError] = useState<string | null>(null)

  function applySession(detail: InterviewDetail) {
    setSession(detail)
    setActiveAnswer(detail.answers[detail.answers.length - 1] ?? null)
  }

  useEffect(() => {
    let cancelled = false
    getInterviewSession(sessionId)
      .then((detail) => {
        if (cancelled) return
        setSession(detail)
        setActiveAnswer(detail.answers[detail.answers.length - 1] ?? null)
      })
      .catch((err: unknown) => {
        if (!cancelled) setError(err instanceof Error ? err.message : '加载面试失败')
      })
      .finally(() => {
        if (!cancelled) setIsLoading(false)
      })
    return () => {
      cancelled = true
    }
  }, [sessionId])

  const currentQuestion = useMemo(() => {
    // A finished interview (possibly ended early) has no current question.
    if (!session || session.questions.length === 0 || session.status === 'finished') return null
    return session.questions.find(
      (question) => !session.answers.some((answer) => answer.question_id === question.id),
    ) ?? null
  }, [session])

  const progressTotal = Math.max(session?.questions.length || session?.question_count || 1, 1)
  const activeQuestionNumber = currentQuestion
    ? Math.min(session?.answers.length ? session.answers.length + 1 : 1, progressTotal)
    : progressTotal
  const progressPercent = currentQuestion
    ? Math.round((activeQuestionNumber / progressTotal) * 100)
    : session?.questions.length ? 100 : 0

  async function handleGenerateQuestions() {
    setIsGenerating(true)
    setError(null)

    try {
      await generateInterviewQuestions(sessionId)
      applySession(await getInterviewSession(sessionId))
    } catch (err) {
      setError(err instanceof Error ? err.message : '生成面试题失败')
    } finally {
      setIsGenerating(false)
    }
  }

  async function handleSubmitAnswer() {
    if (!currentQuestion || !answerText.trim()) return

    const submittedAnswerText = answerText.trim()
    setIsSubmitting(true)
    setError(null)

    try {
      await submitInterviewAnswer(sessionId, {
        question_id: currentQuestion.id,
        answer_text: submittedAnswerText,
      })
      applySession(await getInterviewSession(sessionId))
      setAnswerText('')
    } catch (err) {
      setError(err instanceof Error ? err.message : '提交答案失败')
    } finally {
      setIsSubmitting(false)
    }
  }

  async function handleFinishEarly() {
    setIsFinishing(true)
    setError(null)
    try {
      await finishInterview(sessionId)
      setIsFinishDialogOpen(false)
      onOpenReport(sessionId)
    } catch (err) {
      setError(err instanceof Error ? err.message : '提前交卷失败')
    } finally {
      setIsFinishing(false)
    }
  }

  if (isLoading) {
    return (
      <Box className="interview-center">
        <CircularProgress />
        <Typography>正在加载面试...</Typography>
      </Box>
    )
  }

  if (!session) {
    return (
      <Box className="interview-center">
        <Alert severity="error">{error ?? '面试不存在或已被删除'}</Alert>
        <Button variant="outlined" onClick={onBackToRecords}>返回面试记录</Button>
      </Box>
    )
  }

  return (
    <Box className="mock-interview-page">
      <Box className="mock-interview-hero">
        <Box className="mock-interview-hero__icon">
          <KeyboardVoiceRoundedIcon />
        </Box>
        <Typography variant="h4" component="h1">模拟面试</Typography>
        <Typography color="text.secondary">认真回答每个问题，展示您的实力</Typography>
      </Box>

      {error && <Alert severity="error">{error}</Alert>}

      <Paper className="mock-progress-card">
        <Box className="mock-progress-card__meta">
          <Typography component="strong">题目 {activeQuestionNumber} / {progressTotal}</Typography>
          <Typography color="text.secondary">{progressPercent}%</Typography>
        </Box>
        <LinearProgress variant="determinate" value={progressPercent} />
        <StageProgress session={session} currentQuestion={currentQuestion} />
      </Paper>

      {session.questions.length === 0 ? (
        <Paper className="mock-question-card interview-generate-panel" aria-busy={isGenerating}>
          {isGenerating && <LinearProgress className="interview-generate-panel__progress" />}
          <Box className="mock-question-card__content">
            <Typography variant="h6">生成面试题</Typography>
            <Typography color="text.secondary">
              {getGenerationHint(session)}
            </Typography>
            {isGenerating && (
              <Alert severity="info" className="interview-generate-panel__status">
                正在调用 AI 生成定制题目，通常需要几秒到一分钟，请保持当前页面打开。
              </Alert>
            )}
            <Button
              variant="contained"
              onClick={handleGenerateQuestions}
              disabled={isGenerating}
              startIcon={isGenerating ? <CircularProgress color="inherit" size={16} /> : undefined}
            >
              {isGenerating ? '正在生成题目' : 'AI 生成面试题'}
            </Button>
          </Box>
        </Paper>
      ) : (
        <Paper className="mock-question-card">
          <Box className="mock-question-card__content">
            {currentQuestion ? (
              <>
                <Box className="mock-interviewer-line">
                  <Box className="mock-interviewer-line__avatar"><GroupsRoundedIcon /></Box>
                  <Box>
                    <Box className="mock-interviewer-line__meta">
                      <Typography component="strong">面试官</Typography>
                      <Chip size="small" label={`${session.target_role} · ${session.difficulty}`} />
                      {currentQuestion.is_follow_up && <Chip size="small" color="secondary" label="追问" />}
                    </Box>
                    <Typography className="mock-question-bubble">
                      {currentQuestion.question}
                    </Typography>
                  </Box>
                </Box>

                {activeAnswer && activeAnswer.score === null && (
                  <Alert severity="info">
                    {activeAnswer.feedback ??
                      (activeAnswer.follow_up_question
                        ? '面试官根据你刚才的回答追问了一个问题。'
                        : '上一题已提交。所有回答会在面试结束后统一评分，并生成复盘报告。')}
                  </Alert>
                )}
                {activeAnswer && activeAnswer.score !== null && (
                  <Box className="mock-feedback">
                    <Chip label={formatScoreLabel('上一题', activeAnswer.score)} color="primary" />
                    {activeAnswer.rubric_scores_json && (
                      <Box className="interview-rubric">
                        {rubricLabels.map(([key, label]) => {
                          const score = activeAnswer.rubric_scores_json?.[key]
                          if (typeof score !== 'number') return null
                          return (
                            <Box className="interview-rubric__row" key={key}>
                              <Box className="interview-rubric__label">
                                <Typography component="span">{label}</Typography>
                                <Typography component="strong">{score}</Typography>
                              </Box>
                              <LinearProgress variant="determinate" value={Math.max(0, Math.min(100, score))} />
                            </Box>
                          )
                        })}
                      </Box>
                    )}
                    <Typography>{activeAnswer.feedback || '暂无反馈'}</Typography>
                    {/* Pre-generated follow-ups are asked as real questions, so the AI's suggestion would only confuse. */}
                    {activeAnswer.follow_up_question && !session.follow_up_count && (
                      <Alert severity="info">追问：{activeAnswer.follow_up_question}</Alert>
                    )}
                  </Box>
                )}
              </>
            ) : (
              <Box className="mock-complete-state">
                <CheckCircleRoundedIcon />
                <Typography variant="h6">本轮面试已结束</Typography>
                {typeof session.overall_score === 'number' ? (
                  <Chip label={`本轮平均分：${session.overall_score}/100`} color="primary" />
                ) : (
                  <Typography color="text.secondary">AI 正在统一评估你的回答，生成复盘报告，通常需要几十秒。</Typography>
                )}
                <Button
                  variant="outlined"
                  startIcon={<AssessmentRoundedIcon />}
                  onClick={() => onOpenReport(session.id)}
                >
                  查看复盘报告
                </Button>
              </Box>
            )}
          </Box>

          <Box className="mock-answer-bar">
            <TextField
              placeholder="输入你的回答...（Ctrl/Cmd + Enter 提交）"
              value={answerText}
              onChange={(event) => setAnswerText(event.target.value)}
              onKeyDown={(event) => {
                if ((event.ctrlKey || event.metaKey) && event.key === 'Enter') {
                  event.preventDefault()
                  void handleSubmitAnswer()
                }
              }}
              multiline
              minRows={3}
              fullWidth
              disabled={isSubmitting || !currentQuestion}
            />
            <Box className="mock-answer-actions">
              <Button
                variant="contained"
                onClick={handleSubmitAnswer}
                disabled={isSubmitting || !answerText.trim() || !currentQuestion}
                startIcon={isSubmitting ? <CircularProgress color="inherit" size={16} /> : <SendRoundedIcon />}
              >
                {isSubmitting ? '面试官思考中' : '提交'}
              </Button>
              <Button
                variant="outlined"
                disabled={isSubmitting || !currentQuestion || session.answers.length === 0}
                onClick={() => setIsFinishDialogOpen(true)}
              >
                提前交卷
              </Button>
            </Box>
          </Box>
        </Paper>
      )}

      <Dialog open={isFinishDialogOpen} onClose={isFinishing ? undefined : () => setIsFinishDialogOpen(false)}>
        <DialogTitle>提前交卷</DialogTitle>
        <DialogContent>
          <DialogContentText>
            还有 {session.questions.length - session.answers.length} 题未作答。交卷后只评估已回答的题目，并生成复盘报告，之后不能再继续作答。
          </DialogContentText>
        </DialogContent>
        <DialogActions>
          <Button onClick={() => setIsFinishDialogOpen(false)} disabled={isFinishing}>继续答题</Button>
          <Button variant="contained" onClick={() => void handleFinishEarly()} disabled={isFinishing}>
            {isFinishing ? '交卷中' : '确认交卷'}
          </Button>
        </DialogActions>
      </Dialog>

      <Box className="mock-interview-footer">
        <Button variant="outlined" onClick={onBackToRecords}>返回面试记录</Button>
        {isKnowledgeSession(session) && <Button variant="outlined" onClick={onBackToKnowledge}>返回知识库</Button>}
        {session.resume_id && <Button variant="outlined" onClick={onBackToLibrary}>返回简历库</Button>}
      </Box>
    </Box>
  )
}

function getGenerationHint(session: InterviewDetail) {
  const plan = session.stage_plan.length
    ? `本场共 ${session.duration_minutes} 分钟：${session.stage_plan.map((item) => `${item.label} ${item.minutes} 分钟`).join('、')}。`
    : ''
  if (session.skill_id) {
    return `题目会按「${session.source_title ?? '所选方向'}」的考察范围和难度分布生成，并避开你最近练过的题。${plan}`
  }
  if (isKnowledgeSession(session)) {
    return `题目会从「${session.source_title ?? '所选知识库'}」中随机选取资料片段，结合目标岗位和难度生成。${plan}`
  }
  return `题目会基于简历摘要、AI 简历分析报告、目标岗位和难度生成。${plan}`
}

function formatScoreLabel(prefix: string, score: number | null) {
  return score === null ? `${prefix}不计分` : `${prefix}评分：${score}/100`
}

function StageProgress({ session, currentQuestion }: { session: InterviewDetail; currentQuestion: InterviewQuestion | null }) {
  const now = useNow(TIMER_TICK_MS)
  const currentStage = currentQuestion?.stage
  if (!session.stage_plan.length || !currentStage) return null

  const plan = session.stage_plan.find((item) => item.stage === currentStage)
  const elapsedMinutes = Math.max(0, Math.floor((now - getStageStartedAt(session, currentStage)) / 60_000))
  return (
    <Box className="mock-stage-progress">
      <Box className="mock-stage-progress__stages">
        {session.stage_plan.map((item) => (
          <Chip
            key={item.stage}
            size="small"
            label={`${item.label} ${item.minutes} 分钟`}
            color={item.stage === currentStage ? 'primary' : 'default'}
            variant={item.stage === currentStage ? 'filled' : 'outlined'}
          />
        ))}
      </Box>
      {plan && elapsedMinutes < MAX_STAGE_TIMER_MINUTES && (
        <Typography variant="body2" color={elapsedMinutes > plan.minutes ? 'warning.main' : 'text.secondary'}>
          本阶段已用 {elapsedMinutes} 分钟 / 建议 {plan.minutes} 分钟
        </Typography>
      )}
    </Box>
  )
}

/** A stage starts when the last question before it was answered, or when the questions were generated. */
function getStageStartedAt(session: InterviewDetail, stage: InterviewStage) {
  const firstQuestion = session.questions.find((question) => question.stage === stage)
  if (!firstQuestion) return Date.now()
  const sortOrderById = new Map(session.questions.map((question) => [question.id, question.sort_order]))
  const previousAnswerTimes = session.answers
    .filter((answer) => (sortOrderById.get(answer.question_id) ?? Infinity) < firstQuestion.sort_order)
    .map((answer) => new Date(answer.created_at).getTime())
  return previousAnswerTimes.length ? Math.max(...previousAnswerTimes) : new Date(firstQuestion.created_at).getTime()
}

function useNow(intervalMs: number) {
  const [now, setNow] = useState(() => Date.now())
  useEffect(() => {
    const timer = window.setInterval(() => setNow(Date.now()), intervalMs)
    return () => window.clearInterval(timer)
  }, [intervalMs])
  return now
}
