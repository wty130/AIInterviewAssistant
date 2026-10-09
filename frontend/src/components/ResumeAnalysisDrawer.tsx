import { lazy, Suspense, useEffect, useState } from 'react'
import { Box, Button, Chip, Drawer, IconButton, Typography, LinearProgress, Paper, CircularProgress, Fade } from '@mui/material'
import CloseIcon from '@mui/icons-material/Close'
import DownloadRoundedIcon from '@mui/icons-material/DownloadRounded'
import ErrorOutlineRoundedIcon from '@mui/icons-material/ErrorOutlineRounded'

import { saveFile } from '../api/http'
import { fetchResumeAnalysisReportPdf, getResumeAnalysis } from '../api/resume'
import type { ResumeAnalysisResult } from '../types/resume'
import styles from './ResumeAnalysisDrawer.module.scss'

// ECharts is only needed once a report is shown, so it is split out of the main bundle.
const ScoreRadarChart = lazy(() => import('./ScoreRadarChart'))

interface ResumeAnalysisDrawerProps {
  open: boolean
  onClose: () => void
  resumeId: string | null
}

/** Shows a finished analysis; analyses themselves run in the background and are tracked in the resume list. */
export function ResumeAnalysisDrawer({ open, onClose, resumeId }: ResumeAnalysisDrawerProps) {
  return (
    <Drawer
      anchor="right"
      open={open}
      onClose={onClose}
      sx={{ '& .MuiDrawer-paper': { width: '80%', maxWidth: 'none', backgroundColor: '#f8fafc' } }}
    >
      {/* Drawer children unmount when closed, so each opening loads the report afresh. */}
      {resumeId && <AnalysisReport key={resumeId} resumeId={resumeId} onClose={onClose} />}
    </Drawer>
  )
}

function AnalysisReport({ resumeId, onClose }: { resumeId: string; onClose: () => void }) {
  const [isLoading, setIsLoading] = useState(true)
  const [analysis, setAnalysis] = useState<ResumeAnalysisResult | null>(null)
  const [isExporting, setIsExporting] = useState(false)
  const [usage, setUsage] = useState<{
    prompt_tokens?: number
    completion_tokens?: number
    total_tokens?: number
    reasoning_tokens?: number
    input_tokens?: number
    output_tokens?: number
  } | null>(null)
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    let cancelled = false
    getResumeAnalysis(resumeId)
      .then(res => {
        if (!res.result_json) throw new Error('分析数据为空')
        if (cancelled) return
        setAnalysis(res.result_json as ResumeAnalysisResult)
        setUsage(res.usage_json)
      })
      .catch(err => {
        if (!cancelled) setError(err instanceof Error ? err.message : String(err))
      })
      .finally(() => {
        if (!cancelled) setIsLoading(false)
      })
    return () => {
      cancelled = true
    }
  }, [resumeId])

  const handleExportReport = async () => {
    if (isExporting) return

    setIsExporting(true)
    setError(null)
    try {
      saveFile(await fetchResumeAnalysisReportPdf(resumeId))
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err))
    } finally {
      setIsExporting(false)
    }
  }

  return (
    <>
      <Box className={styles.header}>
        <Typography variant="h6">AI 简历分析报告</Typography>
        <Box className={styles.headerActions}>
          {analysis && !isLoading && !error && (
            <Button
              size="small"
              variant="outlined"
              startIcon={isExporting ? <CircularProgress size={14} /> : <DownloadRoundedIcon />}
              onClick={handleExportReport}
              disabled={isExporting}
            >
              {isExporting ? '导出中' : '导出 PDF'}
            </Button>
          )}
          <IconButton onClick={onClose} size="small"><CloseIcon /></IconButton>
        </Box>
      </Box>

      <Box className={styles.content}>
        {isLoading && (
          <Box className={styles.centerContainer}>
            <CircularProgress />
            <Typography sx={{ mt: 2 }}>正在加载报告...</Typography>
          </Box>
        )}
        
        {!isLoading && error && (
          <Box className={styles.centerContainer}>
            <ErrorOutlineRoundedIcon color="error" sx={{ fontSize: 48, mb: 2 }} />
            <Typography color="error" sx={{ whiteSpace: 'pre-wrap', maxWidth: '80%', wordBreak: 'break-all' }}>{error}</Typography>
          </Box>
        )}

        {!isLoading && analysis && !error && (
          <Fade in={true}>
            <Box className={styles.reportGrid}>
              {/* 左侧主内容列：核心评价 + 改进建议 */}
              <Box className={styles.mainColumn}>
                  <Paper elevation={0} className={styles.card}>
                    <Typography variant="subtitle1" sx={{ fontWeight: 'bold' }} gutterBottom>核心评价</Typography>
                    <Typography variant="body2" sx={{ mb: 3, lineHeight: 1.8 }}>{analysis.summary}</Typography>
                    
                    <Typography variant="subtitle2" sx={{ mb: 2 }}>优势亮点</Typography>
                    <Box className={styles.chips}>
                      {analysis.strengths?.map((s, i) => (
                        <Chip key={i} label={s} color="success" variant="outlined" sx={{ mb: 1, mr: 1 }} />
                      ))}
                    </Box>
                  </Paper>

                  <Box>
                    <Typography variant="subtitle1" sx={{ mb: 2, fontWeight: 'bold' }}>改进建议 ({analysis.suggestions?.length || 0}条)</Typography>
                    {analysis.suggestions?.map((sug, idx) => (
                      <Paper key={idx} elevation={0} className={`${styles.suggestionCard} ${styles[sug.priority === '高优先级' ? 'high' : sug.priority === '中优先级' ? 'medium' : 'low']}`}>
                        <Box sx={{ display: 'flex', alignItems: 'center', mb: 1 }}>
                          <Chip size="small" label={sug.type} sx={{ mr: 1 }} color={sug.priority === '高优先级' ? 'error' : sug.priority === '中优先级' ? 'warning' : 'info'} />
                          <Typography variant="subtitle2" sx={{ fontWeight: 'bold' }}>{sug.title}</Typography>
                        </Box>
                        <Typography variant="body2" color="text.secondary">{sug.detail}</Typography>
                      </Paper>
                    ))}
                  </Box>
              </Box>

              {/* 右侧副内容列：总分 + 雷达图 */}
              <Box className={styles.sideColumn}>
                  <Paper elevation={0} className={styles.card}>
                    <Box sx={{ display: 'flex', justifyContent: 'center', mb: 3 }}>
                      <Box className={styles.scoreBox} sx={{ width: '100%', textAlign: 'center' }}>
                        <Typography variant="caption" color="text.secondary">AI 综合评分</Typography>
                        <Typography variant="h2" color="primary" sx={{ fontWeight: 'bold' }}>{analysis.overallScore}<Typography variant="caption" component="span" color="text.secondary">/100</Typography></Typography>
                      </Box>
                    </Box>

                    {usage && (
                      <Box sx={{ mb: 3 }}>
                        <Typography variant="subtitle1" gutterBottom sx={{ fontWeight: 'bold' }}>Token 消耗</Typography>
                        <Box sx={{ display: 'grid', gap: 1 }}>
                          <Typography variant="body2" color="text.secondary">
                            输入：{usage.prompt_tokens ?? usage.input_tokens ?? '-'}
                          </Typography>
                          <Typography variant="body2" color="text.secondary">
                            输出：{usage.completion_tokens ?? usage.output_tokens ?? '-'}
                          </Typography>
                          {usage.reasoning_tokens !== undefined && (
                            <Typography variant="body2" color="text.secondary">
                              推理：{usage.reasoning_tokens}
                            </Typography>
                          )}
                          <Typography variant="body2" sx={{ fontWeight: 'bold' }}>
                            总计：{usage.total_tokens ?? '-'}
                          </Typography>
                        </Box>
                      </Box>
                    )}

                    <Typography variant="subtitle1" gutterBottom sx={{ mt: 2, fontWeight: 'bold' }}>多维度评分</Typography>
                    <Box className={styles.radarChart}>
                      <Suspense fallback={<CircularProgress size={24} />}>
                        <ScoreRadarChart dimensions={analysis.dimensions ?? []} />
                      </Suspense>
                    </Box>
                    <Box sx={{ mt: 2 }}>
                      {analysis.dimensions?.map((d, i) => (
                        <Box key={i} sx={{ mb: 2 }}>
                          <Box sx={{ display: 'flex', justifyContent: 'space-between', mb: 0.5 }}>
                            <Typography variant="body2">{d.name}</Typography>
                            <Typography variant="body2" sx={{ fontWeight: 'bold' }}>{d.score}/100</Typography>
                          </Box>
                          <LinearProgress variant="determinate" value={d.score} sx={{ height: 6, borderRadius: 3 }} />
                        </Box>
                      ))}
                    </Box>
                  </Paper>
              </Box>
            </Box>
          </Fade>
        )}
      </Box>
    </>
  )
}
