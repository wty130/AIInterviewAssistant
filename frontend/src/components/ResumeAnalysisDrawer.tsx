import { useEffect, useState } from 'react'
import { Box, Button, Chip, Drawer, IconButton, Typography, LinearProgress, Paper, CircularProgress, Fade } from '@mui/material'
import CloseIcon from '@mui/icons-material/Close'
import DownloadRoundedIcon from '@mui/icons-material/DownloadRounded'
import ErrorOutlineRoundedIcon from '@mui/icons-material/ErrorOutlineRounded'
import AutoFixHighIcon from '@mui/icons-material/AutoFixHigh'
import ReactECharts from 'echarts-for-react'

import { analyzeResumeStream, fetchResumeAnalysisReportPdf, getResumeAnalysis } from '../api/resume'
import type { ResumeAnalysisResult } from '../types/resume'
import styles from './ResumeAnalysisDrawer.module.scss'

interface ResumeAnalysisDrawerProps {
  open: boolean
  onClose: () => void
  resumeId: string | null
  mode: 'view' | 'analyze' | null
  onAnalysisComplete?: (id: string, score: number) => void
}

export function ResumeAnalysisDrawer({ open, onClose, resumeId, mode, onAnalysisComplete }: ResumeAnalysisDrawerProps) {
  const [isLoading, setIsLoading] = useState(false)
  const [isStreaming, setIsStreaming] = useState(false)
  const [streamText, setStreamText] = useState('')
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
    if (!open || !resumeId || !mode) return

    setIsLoading(true)
    setError(null)
    setAnalysis(null)
    setIsExporting(false)
    setUsage(null)
    setStreamText('')

    if (mode === 'view') {
      getResumeAnalysis(resumeId)
        .then(res => {
          if (!res.result_json) throw new Error('分析数据为空')
          setAnalysis(res.result_json as ResumeAnalysisResult)
          setUsage(res.usage_json)
        })
        .catch(err => setError(err.message))
        .finally(() => setIsLoading(false))
    } else if (mode === 'analyze') {
      setIsStreaming(true)
      setIsLoading(false)
      
      let currentStreamText = ''
      
      analyzeResumeStream(
        resumeId,
        (chunk) => {
          currentStreamText += chunk
          setStreamText(currentStreamText)
        },
        () => {
          if (!currentStreamText.trim()) {
            setError('AI 分析没有返回任何内容，请检查模型名称、模型权限或稍后重试。')
          }
          setIsStreaming(false)
        },
        (err) => {
          setError(err.message)
          setIsStreaming(false)
        }
      )
    }
  }, [open, resumeId, mode])

  useEffect(() => {
    if (!isStreaming && streamText && mode === 'analyze' && !error && !analysis) {
      if (streamText.includes('[FATAL ERROR:') || streamText.includes('[ERROR:')) {
        setError(streamText)
        return
      }
      try {
        let cleanText = streamText.substring(streamText.indexOf('{'))
        let parsed = null
        // 暴力向后匹配有效的 JSON，防止大模型末尾输出了多余的闭合括号或乱码
        for (let i = cleanText.length; i > 0; i--) {
          if (cleanText[i - 1] === '}') {
            try {
              parsed = JSON.parse(cleanText.substring(0, i))
              break
            } catch (e) {
              // 继续尝试更内部的 }
            }
          }
        }
        
        if (!parsed) throw new Error('无法从返回结果中提取有效的 JSON')
        
        setAnalysis(parsed)
        if (resumeId) {
          void getResumeAnalysis(resumeId)
            .then((res) => setUsage(res.usage_json))
            .catch(() => {
              setUsage(null)
            })
        }
        if (onAnalysisComplete && resumeId) {
          onAnalysisComplete(resumeId, parsed.overallScore)
        }
      } catch (err) {
        setError('解析 AI 数据失败: ' + String(err) + '\n\n' + streamText.substring(0, 500))
      }
    }
  }, [isStreaming, streamText, mode, error, resumeId, onAnalysisComplete])

  const formatRadarLabel = (name: string) => {
    if (name.length <= 6) return name
    return name.match(/.{1,4}/g)?.join('\n') ?? name
  }

  const getRadarOption = () => {
    if (!analysis || !analysis.dimensions) return {}
    return {
      radar: {
        indicator: analysis.dimensions.map(d => ({ name: formatRadarLabel(d.name), max: 100 })),
        shape: 'polygon',
        splitNumber: 4,
        axisName: {
          color: '#64748b',
          fontSize: 12,
          lineHeight: 16,
          width: 72,
          overflow: 'break',
        },
        radius: '58%',
        center: ['50%', '54%']
      },
      series: [{
        type: 'radar',
        data: [{ value: analysis.dimensions.map(d => d.score), name: '得分', areaStyle: { color: 'rgba(99, 102, 241, 0.2)' }, lineStyle: { color: '#6366f1' }, itemStyle: { color: '#6366f1' } }]
      }]
    }
  }

  const handleExportReport = async () => {
    if (!resumeId || isExporting) return

    setIsExporting(true)
    setError(null)
    try {
      const report = await fetchResumeAnalysisReportPdf(resumeId)
      const url = URL.createObjectURL(report.blob)
      const link = document.createElement('a')
      link.href = url
      link.download = report.filename
      document.body.appendChild(link)
      link.click()
      link.remove()
      window.setTimeout(() => URL.revokeObjectURL(url), 0)
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err))
    } finally {
      setIsExporting(false)
    }
  }

  // 动态生成扫描文案
  const getScanningText = () => {
    const len = streamText.length
    if (len < 100) return '正在通读简历全文，提取关键信息...'
    if (len < 400) return '正在多维度对比行业标准...'
    if (len < 800) return '正在深度挖掘项目亮点与核心优势...'
    if (len < 1200) return '正在评估不足并生成改进建议...'
    return '正在为您量身定制面试题库，即将完成...'
  }

  return (
    <Drawer 
      anchor="right" 
      open={open} 
      onClose={onClose} 
      sx={{ '& .MuiDrawer-paper': { width: '80%', maxWidth: 'none', backgroundColor: '#f8fafc' } }}
    >
      <Box className={styles.header}>
        <Typography variant="h6">AI 简历分析报告</Typography>
        <Box className={styles.headerActions}>
          {analysis && !isLoading && !isStreaming && !error && (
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
        
        {isStreaming && (
          <Fade in={true}>
            <Box className={styles.centerContainer}>
              <Box className={styles.scanningIconContainer}>
                <AutoFixHighIcon className={styles.scanningIcon} />
                <CircularProgress size={120} thickness={2} className={styles.scanningProgress} />
              </Box>
              <Typography variant="h6" sx={{ mt: 4, mb: 1, color: 'primary.main', fontWeight: 'bold' }}>
                AI 正在深度分析中
              </Typography>
              <Typography variant="body1" color="text.secondary">
                {getScanningText()}
              </Typography>
              <Typography variant="caption" sx={{ mt: 3, color: 'text.disabled' }}>
                已处理 {streamText.length} 个字符序列...
              </Typography>
            </Box>
          </Fade>
        )}

        {!isLoading && !isStreaming && error && (
          <Box className={styles.centerContainer}>
            <ErrorOutlineRoundedIcon color="error" sx={{ fontSize: 48, mb: 2 }} />
            <Typography color="error" sx={{ whiteSpace: 'pre-wrap', maxWidth: '80%', wordBreak: 'break-all' }}>{error}</Typography>
          </Box>
        )}

        {!isLoading && !isStreaming && analysis && !error && (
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
                      <ReactECharts option={getRadarOption()} style={{ height: '100%', width: '100%' }} />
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
    </Drawer>
  )
}
