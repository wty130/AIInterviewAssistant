import { useEffect, useState } from 'react'
import { Alert, Box, Button, Chip, CircularProgress, Divider, LinearProgress, Paper, Typography } from '@mui/material'
import AssessmentRoundedIcon from '@mui/icons-material/AssessmentRounded'
import CheckCircleRoundedIcon from '@mui/icons-material/CheckCircleRounded'
import DownloadRoundedIcon from '@mui/icons-material/DownloadRounded'
import { saveFile } from '../../api/http'
import { fetchInterviewReportPdf, getInterviewReport, regenerateInterviewReport } from '../../api/interview'
import type { InterviewReport } from '../../types/interview'
import { rubricLabels } from './interviewDisplay'

const REPORT_POINTS_PREVIEW_COUNT = 5
const REPORT_POLL_INTERVAL_MS = 3000

function isReportInProgress(report: InterviewReport | null) {
  return report?.status === 'pending' || report?.status === 'running'
}

interface InterviewReportViewProps {
  sessionId: string
  onBack: () => void
}

/** Review report for one finished session; the parent remounts it (via `key`) per session. */
export function InterviewReportView({ sessionId, onBack }: InterviewReportViewProps) {
  const [report, setReport] = useState<InterviewReport | null>(null)
  const [isLoading, setIsLoading] = useState(true)
  const [isExporting, setIsExporting] = useState(false)
  const [isRegenerating, setIsRegenerating] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const isInProgress = isReportInProgress(report)

  useEffect(() => {
    let cancelled = false
    getInterviewReport(sessionId)
      .then((nextReport) => {
        if (!cancelled) setReport(nextReport)
      })
      .catch((err: unknown) => {
        if (!cancelled) setError(err instanceof Error ? err.message : '加载复盘报告失败')
      })
      .finally(() => {
        if (!cancelled) setIsLoading(false)
      })
    return () => {
      cancelled = true
    }
  }, [sessionId])

  // The answers are evaluated in the background; check back until the report is ready or failed.
  useEffect(() => {
    if (!isInProgress) return
    let cancelled = false
    const timer = window.setTimeout(() => {
      getInterviewReport(sessionId)
        .then((nextReport) => {
          if (!cancelled) setReport(nextReport)
        })
        .catch((err: unknown) => {
          if (!cancelled) setError(err instanceof Error ? err.message : '加载复盘报告失败')
        })
    }, REPORT_POLL_INTERVAL_MS)
    return () => {
      cancelled = true
      window.clearTimeout(timer)
    }
  }, [isInProgress, report, sessionId])

  async function handleRegenerate() {
    setIsRegenerating(true)
    setError(null)
    try {
      setReport(await regenerateInterviewReport(sessionId))
    } catch (err) {
      setError(err instanceof Error ? err.message : '重新生成报告失败')
    } finally {
      setIsRegenerating(false)
    }
  }

  async function handleExport() {
    if (!report || isExporting) return

    setIsExporting(true)
    setError(null)
    try {
      saveFile(await fetchInterviewReportPdf(report.session_id))
    } catch (err) {
      setError(err instanceof Error ? err.message : '导出复盘报告失败')
    } finally {
      setIsExporting(false)
    }
  }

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
            disabled={report?.status !== 'ready' || isExporting}
            startIcon={isExporting ? <CircularProgress color="inherit" size={16} /> : <DownloadRoundedIcon />}
            onClick={() => void handleExport()}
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

      {!isLoading && isInProgress && (
        <Paper className="interview-record-state">
          <CircularProgress size={26} />
          <Typography>AI 正在分批评估你的回答并生成复盘报告，通常需要几十秒...</Typography>
        </Paper>
      )}

      {!isLoading && report?.status === 'failed' && (
        <Alert
          severity="error"
          action={
            <Button color="inherit" size="small" disabled={isRegenerating} onClick={() => void handleRegenerate()}>
              重新生成
            </Button>
          }
        >
          复盘报告生成失败：{report.error || '未知错误'}
        </Alert>
      )}

      {!isLoading && report?.status === 'ready' && (
        <>
          {report.degraded_count > 0 && (
            <Alert
              severity="warning"
              action={
                <Button color="inherit" size="small" disabled={isRegenerating} onClick={() => void handleRegenerate()}>
                  重新生成
                </Button>
              }
            >
              有 {report.degraded_count} 题因模型评估失败未计分，未计入平均分。可以稍后重新生成报告。
            </Alert>
          )}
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

          {report.overall_feedback && (
            <Paper className="interview-report-card">
              <Typography variant="h6">综合评价</Typography>
              <Typography>{report.overall_feedback}</Typography>
            </Paper>
          )}

          {report.category_scores.length > 0 && (
            <Paper className="interview-report-card">
              <Typography variant="h6">分类得分</Typography>
              <Box className="interview-rubric">
                {report.category_scores.map((item) => (
                  <Box className="interview-rubric__row" key={item.category}>
                    <Box className="interview-rubric__label">
                      <Typography component="span">{item.category}（{item.count} 题）</Typography>
                      <Typography component="strong">{item.score}</Typography>
                    </Box>
                    <LinearProgress variant="determinate" value={Math.max(0, Math.min(100, item.score))} />
                  </Box>
                ))}
              </Box>
            </Paper>
          )}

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
                    <Chip
                      size="small"
                      label={item.unscored ? '不计分' : item.degraded ? '评估失败' : `${item.score ?? '-'} 分`}
                      color={item.degraded ? 'warning' : item.unscored ? 'default' : 'primary'}
                    />
                  </Box>
                  <Typography className="interview-report-question__title">{item.question}</Typography>
                  <Box className="interview-report-answer">
                    <Typography component="strong">你的回答</Typography>
                    <Typography>{item.answer_text || '暂无回答记录'}</Typography>
                  </Box>
                  <Typography color="text.secondary">{item.feedback || '暂无反馈'}</Typography>
                  {item.reference_answer && (
                    <Box className="interview-report-answer">
                      <Typography component="strong">参考答案</Typography>
                      <Typography>{item.reference_answer}</Typography>
                      {item.key_points.length > 0 && (
                        <Box className="interview-report-tags">
                          {item.key_points.map((point) => (
                            <Chip key={point} size="small" label={point} variant="outlined" />
                          ))}
                        </Box>
                      )}
                    </Box>
                  )}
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
