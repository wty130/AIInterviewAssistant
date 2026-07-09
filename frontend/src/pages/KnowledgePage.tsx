import { useCallback, useEffect, useMemo, useState, type ChangeEvent, type ReactNode } from 'react'
import ArticleRoundedIcon from '@mui/icons-material/ArticleRounded'
import ChatBubbleOutlineRoundedIcon from '@mui/icons-material/ChatBubbleOutlineRounded'
import CloudUploadRoundedIcon from '@mui/icons-material/CloudUploadRounded'
import DeleteOutlineRoundedIcon from '@mui/icons-material/DeleteOutlineRounded'
import DownloadRoundedIcon from '@mui/icons-material/DownloadRounded'
import Inventory2RoundedIcon from '@mui/icons-material/Inventory2Rounded'
import SearchRoundedIcon from '@mui/icons-material/SearchRounded'
import SyncRoundedIcon from '@mui/icons-material/SyncRounded'
import {
  Alert,
  Box,
  Button,
  Dialog,
  DialogActions,
  DialogContent,
  DialogContentText,
  DialogTitle,
  IconButton,
  InputAdornment,
  LinearProgress,
  MenuItem,
  Paper,
  TextField,
  Tooltip,
  Typography,
} from '@mui/material'
import {
  createKnowledgeBase,
  deleteKnowledgeDocument,
  downloadKnowledgeDocument,
  listKnowledgeBases,
  listKnowledgeDocuments,
  reindexKnowledgeDocument,
  uploadKnowledgeDocument,
} from '../api/knowledge'
import type { KnowledgeBase, KnowledgeDocument } from '../types/knowledge'

interface KnowledgePageProps {
  onOpenAssistant?: () => void
}

interface KnowledgeDocumentRow extends KnowledgeDocument {
  baseName: string
}

type SortMode = 'latest' | 'name' | 'chunks'

const knowledgeDocumentAccept =
  '.pdf,.docx,.txt,.md,.markdown,application/pdf,application/vnd.openxmlformats-officedocument.wordprocessingml.document,text/plain,text/markdown,text/x-markdown'

export function KnowledgePage({ onOpenAssistant }: KnowledgePageProps) {
  const [bases, setBases] = useState<KnowledgeBase[]>([])
  const [documentsByBaseId, setDocumentsByBaseId] = useState<Record<string, KnowledgeDocument[]>>({})
  const [uploadBaseId, setUploadBaseId] = useState('')
  const [filterBaseId, setFilterBaseId] = useState('all')
  const [sortMode, setSortMode] = useState<SortMode>('latest')
  const [query, setQuery] = useState('')
  const [isLoading, setIsLoading] = useState(false)
  const [isUploading, setIsUploading] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [deleteTarget, setDeleteTarget] = useState<KnowledgeDocumentRow | null>(null)
  const [isDeleting, setIsDeleting] = useState(false)
  const [reindexingDocumentId, setReindexingDocumentId] = useState<string | null>(null)

  const visibleBases = useMemo(
    () => bases.filter((base) => (documentsByBaseId[base.id]?.length ?? base.document_count) > 0),
    [bases, documentsByBaseId],
  )

  const allDocuments = useMemo<KnowledgeDocumentRow[]>(() => {
    return bases.flatMap((base) =>
      (documentsByBaseId[base.id] ?? []).map((document) => ({
        ...document,
        baseName: base.name,
      })),
    )
  }, [bases, documentsByBaseId])

  const filteredDocuments = useMemo(() => {
    const keyword = query.trim().toLowerCase()
    const rows = allDocuments.filter((document) => {
      const matchesBase = filterBaseId === 'all' || document.knowledge_base_id === filterBaseId
      const matchesKeyword =
        !keyword ||
        document.file_name.toLowerCase().includes(keyword) ||
        document.baseName.toLowerCase().includes(keyword)
      return matchesBase && matchesKeyword
    })

    return [...rows].sort((left, right) => {
      if (sortMode === 'name') {
        return left.file_name.localeCompare(right.file_name)
      }
      if (sortMode === 'chunks') {
        return right.chunk_count - left.chunk_count
      }
      return new Date(right.created_at).getTime() - new Date(left.created_at).getTime()
    })
  }, [allDocuments, filterBaseId, query, sortMode])

  const totalDocumentCount = allDocuments.length
  const totalChunkCount = allDocuments.reduce((total, document) => total + document.chunk_count, 0)

  const loadDocumentsForBases = useCallback(async (nextBases: KnowledgeBase[]) => {
    const entries = await Promise.all(
      nextBases.map(async (base) => [base.id, await listKnowledgeDocuments(base.id)] as const),
    )
    setDocumentsByBaseId(Object.fromEntries(entries))
  }, [])

  const loadKnowledgeData = useCallback(async () => {
    setIsLoading(true)
    setError(null)

    try {
      const nextBases = await listKnowledgeBases()
      setBases(nextBases)
      const nextVisibleBases = nextBases.filter((base) => base.document_count > 0)
      setUploadBaseId((current) =>
        nextVisibleBases.some((base) => base.id === current)
          ? current
          : nextVisibleBases[0]?.id || '',
      )
      setFilterBaseId((current) =>
        current === 'all' || nextVisibleBases.some((base) => base.id === current)
          ? current
          : 'all',
      )
      await loadDocumentsForBases(nextBases)
    } catch (loadError) {
      setError(loadError instanceof Error ? loadError.message : '加载知识库失败')
    } finally {
      setIsLoading(false)
    }
  }, [loadDocumentsForBases])

  useEffect(() => {
    void loadKnowledgeData()
  }, [loadKnowledgeData])

  async function handleFileChange(event: ChangeEvent<HTMLInputElement>) {
    const file = event.target.files?.[0]
    event.target.value = ''
    if (!file) return

    await uploadFile(file)
  }

  async function uploadFile(file: File) {
    setIsUploading(true)
    setError(null)

    let createdBase: KnowledgeBase | null = null
    let targetBaseId = resolveUploadTargetBaseId()

    try {
      if (!targetBaseId) {
        createdBase = await createKnowledgeBase({
          name: '面试资料',
          description: '默认知识库',
        })
        targetBaseId = createdBase.id
        setUploadBaseId(createdBase.id)
        setFilterBaseId(createdBase.id)
        setDocumentsByBaseId((current) => ({ ...current, [createdBase!.id]: [] }))
      }

      const uploaded = await uploadKnowledgeDocument(targetBaseId, file)
      setDocumentsByBaseId((current) => ({
        ...current,
        [targetBaseId]: [uploaded, ...(current[targetBaseId] ?? [])],
      }))
      setBases((current) => {
        let found = false
        const updated = current.map((item) => {
          if (item.id !== targetBaseId) return item
          found = true
          return {
            ...item,
            document_count: item.document_count + 1,
            chunk_count: item.chunk_count + uploaded.chunk_count,
          }
        })

        if (found) return updated
        if (!createdBase) return updated
        return [
          {
            ...createdBase,
            document_count: 1,
            chunk_count: uploaded.chunk_count,
          },
          ...updated,
        ]
      })
    } catch (uploadError) {
      setError(uploadError instanceof Error ? uploadError.message : '上传知识库失败')
    } finally {
      setIsUploading(false)
    }
  }

  function resolveUploadTargetBaseId() {
    if (filterBaseId !== 'all') return filterBaseId
    if (visibleBases.some((base) => base.id === uploadBaseId)) return uploadBaseId
    return visibleBases[0]?.id || ''
  }

  async function handleDownloadDocument(document: KnowledgeDocumentRow) {
    setError(null)
    try {
      const download = await downloadKnowledgeDocument(document.id)
      const url = URL.createObjectURL(download.blob)
      const link = window.document.createElement('a')
      link.href = url
      link.download = download.filename || document.file_name
      link.click()
      URL.revokeObjectURL(url)
    } catch (downloadError) {
      setError(downloadError instanceof Error ? downloadError.message : '下载知识库文件失败')
    }
  }

  async function handleReindexDocument(document: KnowledgeDocumentRow) {
    setReindexingDocumentId(document.id)
    setError(null)
    try {
      const updated = await reindexKnowledgeDocument(document.id)
      setDocumentsByBaseId((current) => ({
        ...current,
        [document.knowledge_base_id]: (current[document.knowledge_base_id] ?? []).map((item) =>
          item.id === updated.id ? updated : item,
        ),
      }))
      setBases((current) =>
        current.map((base) =>
          base.id === document.knowledge_base_id
            ? {
                ...base,
                chunk_count: Math.max(0, base.chunk_count - document.chunk_count + updated.chunk_count),
              }
            : base,
        ),
      )
    } catch (reindexError) {
      setError(reindexError instanceof Error ? reindexError.message : '重新向量化失败')
    } finally {
      setReindexingDocumentId(null)
    }
  }

  function handleDeleteDocument(document: KnowledgeDocumentRow) {
    setDeleteTarget(document)
  }

  async function confirmDelete() {
    if (!deleteTarget) return
    setIsDeleting(true)
    setError(null)
    try {
      await deleteKnowledgeDocument(deleteTarget.id)
      setDocumentsByBaseId((current) => ({
        ...current,
        [deleteTarget.knowledge_base_id]: (current[deleteTarget.knowledge_base_id] ?? []).filter(
          (item) => item.id !== deleteTarget.id,
        ),
      }))
      setBases((current) =>
        current.map((base) =>
          base.id === deleteTarget.knowledge_base_id
            ? {
                ...base,
                document_count: Math.max(0, base.document_count - 1),
                chunk_count: Math.max(0, base.chunk_count - deleteTarget.chunk_count),
              }
            : base,
        ),
      )
      if (filterBaseId === deleteTarget.knowledge_base_id) {
        setFilterBaseId('all')
      }
      if (uploadBaseId === deleteTarget.knowledge_base_id) {
        setUploadBaseId('')
      }
      setDeleteTarget(null)
    } catch (deleteError) {
      setError(deleteError instanceof Error ? deleteError.message : '删除知识库文件失败')
    } finally {
      setIsDeleting(false)
    }
  }

  return (
    <Box className="knowledge-page knowledge-dashboard-page">
      <Box className="knowledge-topbar">
        <Box className="knowledge-title-block">
          <Inventory2RoundedIcon />
          <Box>
            <Typography component="h1">知识库管理</Typography>
            <Typography component="p">管理您的知识库文件，查看使用统计</Typography>
          </Box>
        </Box>
        <Box className="knowledge-topbar-actions">
          <Button
            component="label"
            variant="contained"
            startIcon={<CloudUploadRoundedIcon />}
            disabled={isUploading}
          >
            {isUploading ? '上传解析中' : '上传知识库'}
            <input hidden type="file" accept={knowledgeDocumentAccept} onChange={handleFileChange} />
          </Button>
          <Button variant="outlined" startIcon={<ChatBubbleOutlineRoundedIcon />} onClick={onOpenAssistant}>
            问答助手
          </Button>
        </Box>
      </Box>

      {error && <Alert severity="error">{error}</Alert>}
      {isLoading && <LinearProgress />}

      <Box className="knowledge-stat-grid">
        <StatCard icon={<Inventory2RoundedIcon />} label="知识库总数" value={visibleBases.length} />
        <StatCard icon={<ArticleRoundedIcon />} label="文档总数" value={totalDocumentCount} />
        <StatCard icon={<ChatBubbleOutlineRoundedIcon />} label="切片总数" value={totalChunkCount} accent="green" />
      </Box>

      <Paper className="knowledge-filter-bar">
        <TextField
          className="knowledge-search"
          value={query}
          onChange={(event) => setQuery(event.target.value)}
          placeholder="搜索知识库名称..."
          size="small"
          slotProps={{
            input: {
              startAdornment: (
                <InputAdornment position="start">
                  <SearchRoundedIcon />
                </InputAdornment>
              ),
            },
          }}
        />
        <TextField
          select
          size="small"
          value={sortMode}
          onChange={(event) => setSortMode(event.target.value as SortMode)}
        >
          <MenuItem value="latest">按时间排序</MenuItem>
          <MenuItem value="name">按名称排序</MenuItem>
          <MenuItem value="chunks">按切片数排序</MenuItem>
        </TextField>
        <TextField
          select
          size="small"
          value={filterBaseId}
          onChange={(event) => setFilterBaseId(event.target.value)}
        >
          <MenuItem value="all">全部知识库</MenuItem>
          {visibleBases.map((base) => (
            <MenuItem key={base.id} value={base.id}>
              {base.name}
            </MenuItem>
          ))}
        </TextField>
      </Paper>

      <Paper className="knowledge-table-card">
        <Box className="knowledge-table-head">
          <span>名称</span>
          <span>所属知识库</span>
          <span>大小</span>
          <span>状态</span>
          <span>提问</span>
          <span>上传时间</span>
          <span>操作</span>
        </Box>
        <Box className="knowledge-table-body">
          {filteredDocuments.length === 0 ? (
            <Box className="knowledge-empty compact">
              <Typography component="strong">暂无知识库文件</Typography>
              <Typography component="span">上传 PDF、DOCX、TXT 或 Markdown 后会显示在这里。</Typography>
            </Box>
          ) : (
            filteredDocuments.map((document) => (
              <Box key={document.id} className="knowledge-table-row">
                <Box className="knowledge-document-name">
                  <ArticleRoundedIcon />
                  <Box>
                    <Typography component="strong">{document.file_name}</Typography>
                    <Typography component="span">{document.file_name}</Typography>
                  </Box>
                </Box>
                <span className="knowledge-category-pill">{document.baseName}</span>
                <span>{formatFileSize(document.file_size)}</span>
                <Box className="knowledge-status-stack">
                  <StatusPill status={document.status} label={getParsingStatusLabel(document.status)} />
                  <Tooltip title={document.embedding_error || ''} disableHoverListener={!document.embedding_error}>
                    <span>
                      <StatusPill status={document.embedding_status} label={getEmbeddingStatusLabel(document)} />
                    </span>
                  </Tooltip>
                </Box>
                <span>0</span>
                <span>{formatDateTime(document.created_at)}</span>
                <Box className="knowledge-row-actions">
                  <Tooltip title="下载">
                    <IconButton size="small" aria-label="下载" onClick={() => void handleDownloadDocument(document)}>
                      <DownloadRoundedIcon />
                    </IconButton>
                  </Tooltip>
                  <Tooltip title="重新向量化">
                    <span>
                      <IconButton
                        size="small"
                        aria-label="重新向量化"
                        disabled={reindexingDocumentId === document.id}
                        onClick={() => void handleReindexDocument(document)}
                      >
                        <SyncRoundedIcon />
                      </IconButton>
                    </span>
                  </Tooltip>
                  <Tooltip title="删除">
                    <IconButton size="small" aria-label="删除" onClick={() => void handleDeleteDocument(document)}>
                      <DeleteOutlineRoundedIcon />
                    </IconButton>
                  </Tooltip>
                </Box>
              </Box>
            ))
          )}
        </Box>
      </Paper>

      <Dialog
        open={deleteTarget !== null}
        onClose={() => !isDeleting && setDeleteTarget(null)}
        maxWidth="xs"
        fullWidth
      >
        <DialogTitle>删除文档</DialogTitle>
        <DialogContent>
          <DialogContentText>
            确定删除 <strong>{deleteTarget?.file_name}</strong> 吗？
            <br />
            删除后已解析的 <strong>{deleteTarget?.chunk_count ?? 0}</strong> 个切片也会一并清除，无法恢复。
          </DialogContentText>
        </DialogContent>
        <DialogActions>
          <Button onClick={() => setDeleteTarget(null)} disabled={isDeleting}>
            取消
          </Button>
          <Button
            onClick={() => void confirmDelete()}
            color="error"
            variant="contained"
            disabled={isDeleting}
          >
            {isDeleting ? '删除中…' : '确认删除'}
          </Button>
        </DialogActions>
      </Dialog>
    </Box>
  )
}

function StatCard({
  icon,
  label,
  value,
  accent = 'purple',
}: {
  icon: ReactNode
  label: string
  value: number
  accent?: 'purple' | 'green'
}) {
  return (
    <Paper className={`knowledge-stat-card ${accent}`}>
      <Box className="knowledge-stat-icon">{icon}</Box>
      <Box>
        <Typography component="span">{label}</Typography>
        <Typography component="strong">{value}</Typography>
      </Box>
    </Paper>
  )
}

function StatusPill({ status, label }: { status: string; label: string }) {
  return (
    <span className={`knowledge-status ${getStatusTone(status)}`}>
      <span className="dot" />
      {label}
    </span>
  )
}

function getParsingStatusLabel(status: string) {
  if (status === 'parsed') return '解析完成'
  if (status === 'parsing') return '解析中'
  if (status === 'failed') return '解析失败'
  if (status === 'uploaded') return '已上传'
  return status || '未知'
}

function getEmbeddingStatusLabel(document: KnowledgeDocument) {
  if (document.embedding_status === 'succeeded') {
    return document.embedding_dimension ? `向量完成 · ${document.embedding_dimension}维` : '向量完成'
  }
  if (document.embedding_status === 'running') return '向量化中'
  if (document.embedding_status === 'failed') return '向量失败'
  if (document.embedding_status === 'pending') return '待向量化'
  return document.embedding_status || '向量未知'
}

function getStatusTone(status: string) {
  if (status === 'parsed' || status === 'succeeded') return 'status-succeeded'
  if (status === 'parsing' || status === 'running') return 'status-running'
  if (status === 'failed') return 'status-failed'
  return 'status-pending'
}

function formatFileSize(size: number) {
  if (size < 1024) return `${size} B`
  if (size < 1024 * 1024) return `${(size / 1024).toFixed(1)} KB`
  return `${(size / 1024 / 1024).toFixed(1)} MB`
}

function formatDateTime(value: string) {
  return new Intl.DateTimeFormat('zh-CN', {
    year: 'numeric',
    month: '2-digit',
    day: '2-digit',
    hour: '2-digit',
    minute: '2-digit',
  }).format(new Date(value))
}
