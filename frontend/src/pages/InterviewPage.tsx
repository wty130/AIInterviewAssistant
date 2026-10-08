import { useEffect, useMemo, useState } from 'react'
import {
  Alert,
  Box,
  Button,
  Chip,
  CircularProgress,
  Divider,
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
import AssessmentRoundedIcon from '@mui/icons-material/AssessmentRounded'
import CheckCircleRoundedIcon from '@mui/icons-material/CheckCircleRounded'
import ChevronRightRoundedIcon from '@mui/icons-material/ChevronRightRounded'
import DownloadRoundedIcon from '@mui/icons-material/DownloadRounded'
import GroupsRoundedIcon from '@mui/icons-material/GroupsRounded'
import KeyboardVoiceRoundedIcon from '@mui/icons-material/KeyboardVoiceRounded'
import SearchRoundedIcon from '@mui/icons-material/SearchRounded'
import SendRoundedIcon from '@mui/icons-material/SendRounded'
import TrendingUpRoundedIcon from '@mui/icons-material/TrendingUpRounded'
import {
  evaluateInterviewAnswer,
  fetchInterviewReportPdf,
  generateInterviewQuestions,
  getInterviewReport,
  getInterviewSession,
  listInterviewSessions,
} from '../api/interview'
import { listResumes } from '../api/resume'
import type { InterviewAnswer, InterviewDetail, InterviewReport, InterviewSession, RubricKey } from '../types/interview'
import type { Resume } from '../types/resume'
import '../styles/interview.scss'

interface InterviewPageProps {
  sessionId: string | null
  onBackToLibrary: () => void
  onBackToKnowledge: () => void
  onBackToRecords: () => void
  onSessionSelected: (sessionId: string) => void
}

// Only the dimensions present in a score are rendered, so one list serves both rubrics.
const rubricLabels: ReadonlyArray<readonly [RubricKey, string]> = [
  ['relevance', '相关性'],
  ['accuracy', '准确性'],
  ['principleDepth', '原理深度'],
  ['technicalDepth', '技术深度'],
  ['structure', '结构表达'],
  ['projectSpecificity', '项目真实性'],
  ['measurableOutcome', '量化结果'],
]

const REPORT_POINTS_PREVIEW_COUNT = 5

const statusLabels: Record<string, string> = {
  created: '已创建',
  questioning: '生成题目中',
  answering: '进行中',
  finished: '已完成',
  failed: '失败',
}

export function InterviewPage({
  sessionId,
  onBackToLibrary,
  onBackToKnowledge,
  onBackToRecords,
  onSessionSelected,
}: InterviewPageProps) {
  const [sessions, setSessions] = useState<InterviewSession[]>([])
  const [resumes, setResumes] = useState<Resume[]>([])
  const [recordQuery, setRecordQuery] = useState('')
  const [isRecordsLoading, setIsRecordsLoading] = useState(false)
  const [recordsError, setRecordsError] = useState<string | null>(null)
  const [reportSessionId, setReportSessionId] = useState<string | null>(null)
  const [report, setReport] = useState<InterviewReport | null>(null)
  const [isReportLoading, setIsReportLoading] = useState(false)
  const [isReportExporting, setIsReportExporting] = useState(false)
  const [reportError, setReportError] = useState<string | null>(null)

  const [session, setSession] = useState<InterviewDetail | null>(null)
  const [activeAnswer, setActiveAnswer] = useState<InterviewAnswer | null>(null)
  const [answerText, setAnswerText] = useState('')
  const [isLoading, setIsLoading] = useState(false)
  const [isGenerating, setIsGenerating] = useState(false)
  const [isSubmitting, setIsSubmitting] = useState(false)
  const [error, setError] = useState<string | null>(null)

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

  const completedCount = sessions.filter((item) => item.status === 'finished').length
  const scoredSessions = sessions.filter((item) => typeof item.overall_score === 'number')
  const averageScore = scoredSessions.length
    ? Math.round(scoredSessions.reduce((sum, item) => sum + (item.overall_score ?? 0), 0) / scoredSessions.length)
    : null

  const currentQuestion = useMemo(() => {
    if (!session || session.questions.length === 0) return null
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

  useEffect(() => {
    if (sessionId) {
      void loadSession(sessionId)
      return
    }

    setSession(null)
    setActiveAnswer(null)
    setAnswerText('')
    void loadRecords()
  }, [sessionId])

  useEffect(() => {
    if (!reportSessionId) {
      setReport(null)
      setReportError(null)
      return
    }

    void loadReport(reportSessionId)
  }, [reportSessionId])

  async function loadRecords() {
    setIsRecordsLoading(true)
    setRecordsError(null)

    try {
      const [nextSessions, nextResumes] = await Promise.all([
        listInterviewSessions(),
        listResumes(),
      ])
      setSessions(nextSessions)
      setResumes(nextResumes)
    } catch (err) {
      setRecordsError(err instanceof Error ? err.message : '加载面试记录失败')
    } finally {
      setIsRecordsLoading(false)
    }
  }

  async function loadSession(nextSessionId: string) {
    setIsLoading(true)
    setError(null)

    try {
      const detail = await getInterviewSession(nextSessionId)
      setSession(detail)
      setActiveAnswer(detail.answers[detail.answers.length - 1] ?? null)
    } catch (err) {
      setError(err instanceof Error ? err.message : '加载面试失败')
    } finally {
      setIsLoading(false)
    }
  }

  async function loadReport(nextSessionId: string) {
    setIsReportLoading(true)
    setReportError(null)

    try {
      const nextReport = await getInterviewReport(nextSessionId)
      setReport(nextReport)
    } catch (err) {
      setReportError(err instanceof Error ? err.message : '加载复盘报告失败')
    } finally {
      setIsReportLoading(false)
    }
  }

  async function handleExportReport() {
    if (!report || isReportExporting) return

    setIsReportExporting(true)
    setReportError(null)

    try {
      const download = await fetchInterviewReportPdf(report.session_id)
      const url = URL.createObjectURL(download.blob)
      const link = document.createElement('a')
      link.href = url
      link.download = download.filename
      document.body.appendChild(link)
      link.click()
      link.remove()
      window.setTimeout(() => URL.revokeObjectURL(url), 0)
    } catch (err) {
      setReportError(err instanceof Error ? err.message : '导出复盘报告失败')
    } finally {
      setIsReportExporting(false)
    }
  }

  async function handleGenerateQuestions() {
    if (!sessionId) return

    setIsGenerating(true)
    setError(null)

    try {
      await generateInterviewQuestions(sessionId)
      await loadSession(sessionId)
    } catch (err) {
      setError(err instanceof Error ? err.message : '生成面试题失败')
    } finally {
      setIsGenerating(false)
    }
  }

  async function handleSubmitAnswer() {
    if (!sessionId || !currentQuestion || !answerText.trim()) return

    const submittedAnswerText = answerText.trim()
    setIsSubmitting(true)
    setError(null)

    try {
      const answer = await evaluateInterviewAnswer(sessionId, {
        question_id: currentQuestion.id,
        answer_text: submittedAnswerText,
      })
      setActiveAnswer(answer)
      await loadSession(sessionId)
      setAnswerText('')
    } catch (err) {
      setError(err instanceof Error ? err.message : '提交答案失败')
    } finally {
      setIsSubmitting(false)
    }
  }

  if (reportSessionId) {
    return (
      <InterviewReportView
        report={report}
        isLoading={isReportLoading}
        isExporting={isReportExporting}
        error={reportError}
        onExport={handleExportReport}
        onBack={() => {
          setReportSessionId(null)
          onBackToRecords()
        }}
      />
    )
  }

  if (!sessionId) {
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
          <TextField
            className="interview-records-search"
            placeholder="搜索简历名称..."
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
                        {isKnowledgeSession(item) ? '知识库面试' : '简历面试'} · {item.target_role}
                      </Typography>
                    </Box>
                  </TableCell>
                  <TableCell>
                    <Chip
                      size="small"
                      label={item.follow_up_count ? `${item.question_count} 题 · 每题追问 ${item.follow_up_count}` : `${item.question_count} 题`}
                    />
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
                      <Button
                        size="small"
                        variant="outlined"
                        disabled={item.status !== 'finished'}
                        startIcon={<AssessmentRoundedIcon />}
                        onClick={() => setReportSessionId(item.id)}
                      >
                        查看复盘
                      </Button>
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
                <Button variant="outlined" onClick={onBackToLibrary}>去简历库开始面试</Button>
                <Button variant="outlined" onClick={onBackToKnowledge}>去知识库开始面试</Button>
              </Box>
            </Box>
          )}
        </Paper>
      </Box>
    )
  }

  if (isLoading && !session) {
    return (
      <Box className="interview-center">
        <CircularProgress />
        <Typography>正在加载面试...</Typography>
      </Box>
    )
  }

  if (!session) {
    return null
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
      </Paper>

      {session.questions.length === 0 ? (
        <Paper className="mock-question-card interview-generate-panel" aria-busy={isGenerating}>
          {isGenerating && <LinearProgress className="interview-generate-panel__progress" />}
          <Box className="mock-question-card__content">
            <Typography variant="h6">生成面试题</Typography>
            <Typography color="text.secondary">
              {isKnowledgeSession(session)
                ? `题目会从「${session.source_title ?? '所选知识库'}」中随机选取资料片段，结合目标岗位和难度生成。`
                : '题目会基于简历摘要、AI 简历分析报告、目标岗位和难度生成。'}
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

                {activeAnswer && (
                  <Box className="mock-feedback">
                    <Chip label={`上一题评分：${activeAnswer.score ?? '-'}/100`} color="primary" />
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
                <Typography variant="h6">本轮面试题目已全部提交</Typography>
                {typeof session.overall_score === 'number' && (
                  <Chip label={`本轮平均分：${session.overall_score}/100`} color="primary" />
                )}
                <Typography color="text.secondary">后续会在复盘报告中汇总薄弱点和练习建议。</Typography>
                <Button
                  variant="outlined"
                  startIcon={<AssessmentRoundedIcon />}
                  onClick={() => setReportSessionId(session.id)}
                >
                  查看复盘报告
                </Button>
                {activeAnswer && (
                  <Box className="mock-feedback">
                    <Chip label={`最后一题评分：${activeAnswer.score ?? '-'}/100`} color="primary" />
                    <Typography>{activeAnswer.feedback || '暂无反馈'}</Typography>
                    {activeAnswer.follow_up_question && !session.follow_up_count && (
                      <Alert severity="info">追问：{activeAnswer.follow_up_question}</Alert>
                    )}
                  </Box>
                )}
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
                {isSubmitting ? '评分中' : '提交'}
              </Button>
              <Button variant="outlined" disabled>提前交卷</Button>
            </Box>
          </Box>
        </Paper>
      )}

      <Box className="mock-interview-footer">
        <Button variant="outlined" onClick={onBackToRecords}>返回面试记录</Button>
        {isKnowledgeSession(session) ? (
          <Button variant="outlined" onClick={onBackToKnowledge}>返回知识库</Button>
        ) : (
          <Button variant="outlined" onClick={onBackToLibrary}>返回简历库</Button>
        )}
      </Box>
    </Box>
  )
}

interface InterviewReportViewProps {
  report: InterviewReport | null
  isLoading: boolean
  isExporting: boolean
  error: string | null
  onExport: () => void
  onBack: () => void
}

function InterviewReportView({ report, isLoading, isExporting, error, onExport, onBack }: InterviewReportViewProps) {
  return (
    <Box className="interview-report-page">
      <Box className="interview-records-header">
        <Box className="interview-title">
          <Box className="interview-title__icon">
            <AssessmentRoundedIcon />
          </Box>
          <Box>
            <Typography variant="h4" component="h1">面试复盘报告</Typography>
            <Typography color="text.secondary">汇总整场面试的评分、薄弱点和练习方向</Typography>
          </Box>
        </Box>
        <Box className="interview-report-header-actions">
          <Button
            variant="contained"
            disabled={!report || isExporting}
            startIcon={isExporting ? <CircularProgress color="inherit" size={16} /> : <DownloadRoundedIcon />}
            onClick={onExport}
          >
            {isExporting ? '导出中' : '导出 PDF'}
          </Button>
          <Button variant="outlined" onClick={onBack}>返回面试记录</Button>
        </Box>
      </Box>

      {error && <Alert severity="error">{error}</Alert>}

      {isLoading && (
        <Box className="interview-record-state">
          <CircularProgress size={26} />
          <Typography>正在加载复盘报告...</Typography>
        </Box>
      )}

      {!isLoading && report && (
        <>
          <Box className="interview-report-summary">
            <Paper className="interview-stat-card">
              <Box className="interview-stat-card__icon purple"><AssessmentRoundedIcon /></Box>
              <Box>
                <Typography component="strong">{report.overall_score ?? '-'}</Typography>
                <Typography color="text.secondary">本轮平均分</Typography>
              </Box>
            </Paper>
            <Paper className="interview-stat-card">
              <Box className="interview-stat-card__icon green"><CheckCircleRoundedIcon /></Box>
              <Box>
                <Typography component="strong">{report.answered_count}/{report.question_count}</Typography>
                <Typography color="text.secondary">已完成题目</Typography>
              </Box>
            </Paper>
            <Paper className="interview-report-summary__text">
              <Typography>{report.summary}</Typography>
            </Paper>
          </Box>

          <Paper className="interview-report-card">
            <Typography variant="h6">能力维度</Typography>
            <Box className="interview-rubric">
              {rubricLabels.map(([key, label]) => {
                const score = report.rubric_averages[key]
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
          </Paper>

          <Box className="interview-report-grid">
            <Paper className="interview-report-card">
              <Typography variant="h6">主要亮点</Typography>
              <ReportPointList items={report.strengths} emptyText="暂无明确亮点记录" tone="success" />
            </Paper>
            <Paper className="interview-report-card">
              <Typography variant="h6">薄弱点</Typography>
              <ReportPointList items={report.weaknesses} emptyText="暂无明确薄弱点记录" tone="warning" />
            </Paper>
            <Paper className="interview-report-card">
              <Typography variant="h6">练习主题</Typography>
              <ReportTagList items={report.practice_topics} emptyText="暂无推荐练习主题" color="primary" />
            </Paper>
          </Box>

          <Paper className="interview-report-card">
            <Typography variant="h6">逐题复盘</Typography>
            <Box className="interview-report-question-list">
              {report.question_reviews.map((item, index) => (
                <Box className="interview-report-question" key={item.question_id}>
                  <Box className="interview-report-question__header">
                    <Box className="interview-report-question__title-group">
                      <Typography component="strong">第 {index + 1} 题</Typography>
                      {item.is_follow_up && <Chip size="small" color="secondary" label="追问" />}
                    </Box>
                    <Chip size="small" label={`${item.score ?? '-'} 分`} color="primary" />
                  </Box>
                  <Typography className="interview-report-question__title">{item.question}</Typography>
                  <Box className="interview-report-answer">
                    <Typography component="strong">你的回答</Typography>
                    <Typography>{item.answer_text || '暂无回答记录'}</Typography>
                  </Box>
                  <Typography color="text.secondary">{item.feedback || '暂无反馈'}</Typography>
                  {item.follow_up_question && (
                    <Alert severity="info">延伸思考：{item.follow_up_question}</Alert>
                  )}
                  {index < report.question_reviews.length - 1 && <Divider />}
                </Box>
              ))}
            </Box>
          </Paper>
        </>
      )}
    </Box>
  )
}

interface ReportPointListProps {
  items: string[]
  emptyText: string
  tone: 'success' | 'warning'
}

/** Sentence-length points shown in full; long lists collapse to a preview with an expand toggle. */
function ReportPointList({ items, emptyText, tone }: ReportPointListProps) {
  const [expanded, setExpanded] = useState(false)
  if (items.length === 0) {
    return <Typography color="text.secondary">{emptyText}</Typography>
  }

  const visibleItems = expanded ? items : items.slice(0, REPORT_POINTS_PREVIEW_COUNT)
  const hiddenCount = items.length - REPORT_POINTS_PREVIEW_COUNT
  return (
    <Box className={`interview-report-points ${tone}`}>
      <Box component="ul">
        {visibleItems.map((item) => (
          <li key={item}>{item}</li>
        ))}
      </Box>
      {hiddenCount > 0 && (
        <Button size="small" onClick={() => setExpanded((current) => !current)}>
          {expanded ? '收起' : `展开全部（还有 ${hiddenCount} 条）`}
        </Button>
      )}
    </Box>
  )
}

interface ReportTagListProps {
  items: string[]
  emptyText: string
  color: 'primary' | 'success' | 'warning'
}

function ReportTagList({ items, emptyText, color }: ReportTagListProps) {
  if (items.length === 0) {
    return <Typography color="text.secondary">{emptyText}</Typography>
  }

  return (
    <Box className="interview-report-tags">
      {items.map((item) => (
        <Chip key={item} label={item} color={color} variant="outlined" />
      ))}
    </Box>
  )
}

function isKnowledgeSession(session: InterviewSession) {
  return session.knowledge_base_ids.length > 0
}

function getSourceName(session: InterviewSession, resumeNameById: Map<string, string>) {
  if (isKnowledgeSession(session)) return session.source_title || '知识库'
  return (session.resume_id && resumeNameById.get(session.resume_id)) || '未知简历'
}

function formatDate(value: string): string {
  const date = new Date(value)
  if (Number.isNaN(date.getTime())) return '-'
  return date.toLocaleDateString('zh-CN').replace(/\//g, '/')
}
