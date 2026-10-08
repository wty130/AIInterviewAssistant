import { useEffect, useMemo, useState, type ChangeEvent, type ReactNode } from 'react'
import ArticleRoundedIcon from '@mui/icons-material/ArticleRounded'
import CategoryRoundedIcon from '@mui/icons-material/CategoryRounded'
import ChatBubbleOutlineRoundedIcon from '@mui/icons-material/ChatBubbleOutlineRounded'
import CloudUploadRoundedIcon from '@mui/icons-material/CloudUploadRounded'
import DeleteOutlineRoundedIcon from '@mui/icons-material/DeleteOutlineRounded'
import DownloadRoundedIcon from '@mui/icons-material/DownloadRounded'
import EditOutlinedIcon from '@mui/icons-material/EditOutlined'
import Inventory2RoundedIcon from '@mui/icons-material/Inventory2Rounded'
import RecordVoiceOverRoundedIcon from '@mui/icons-material/RecordVoiceOverRounded'
import SearchRoundedIcon from '@mui/icons-material/SearchRounded'
import SyncRoundedIcon from '@mui/icons-material/SyncRounded'
import {
  Alert,
  Autocomplete,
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
  deleteKnowledgeBase,
  downloadKnowledgeBase,
  listKnowledgeBases,
  reindexKnowledgeBase,
  updateKnowledgeBase,
  uploadKnowledgeBase,
} from '../api/knowledge'
import { KnowledgeInterviewDialog } from '../components/KnowledgeInterviewDialog'
import type { KnowledgeBase } from '../types/knowledge'

interface KnowledgePageProps {
  onOpenAssistant?: () => void
  onInterviewCreated?: (sessionId: string) => void
}

type SortMode = 'latest' | 'name' | 'chunks' | 'questions'

const PROCESSING_POLL_INTERVAL_MS = 2000
const ALL_CATEGORIES = '__all__'
const UNCATEGORIZED = '__uncategorized__'

const knowledgeDocumentAccept =
  '.pdf,.docx,.txt,.md,.markdown,application/pdf,application/vnd.openxmlformats-officedocument.wordprocessingml.document,text/plain,text/markdown,text/x-markdown'

export function KnowledgePage({ onOpenAssistant, onInterviewCreated }: KnowledgePageProps) {
  const [bases, setBases] = useState<KnowledgeBase[]>([])
  const [categoryFilter, setCategoryFilter] = useState(ALL_CATEGORIES)
  const [sortMode, setSortMode] = useState<SortMode>('latest')
  const [query, setQuery] = useState('')
  const [isLoading, setIsLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)
  const [notice, setNotice] = useState<string | null>(null)
  const [isUploadOpen, setIsUploadOpen] = useState(false)
  const [uploadDialogKey, setUploadDialogKey] = useState(0)
  const [editTarget, setEditTarget] = useState<KnowledgeBase | null>(null)
  const [interviewTarget, setInterviewTarget] = useState<KnowledgeBase | null>(null)
  const [deleteTarget, setDeleteTarget] = useState<KnowledgeBase | null>(null)
  const [isDeleting, setIsDeleting] = useState(false)
  const [reindexingId, setReindexingId] = useState<string | null>(null)

  const categories = useMemo(() => collectCategories(bases), [bases])

  const filteredBases = useMemo(() => {
    const keyword = query.trim().toLowerCase()
    const rows = bases.filter((base) => {
      const matchesCategory =
        categoryFilter === ALL_CATEGORIES ||
        (categoryFilter === UNCATEGORIZED ? !base.category : base.category === categoryFilter)
      const matchesKeyword =
        !keyword ||
        base.name.toLowerCase().includes(keyword) ||
        base.file_name.toLowerCase().includes(keyword) ||
        (base.category ?? '').toLowerCase().includes(keyword)
      return matchesCategory && matchesKeyword
    })

    return [...rows].sort((left, right) => {
      if (sortMode === 'name') return left.name.localeCompare(right.name)
      if (sortMode === 'chunks') return right.chunk_count - left.chunk_count
      if (sortMode === 'questions') return right.question_count - left.question_count
      return new Date(right.created_at).getTime() - new Date(left.created_at).getTime()
    })
  }, [bases, categoryFilter, query, sortMode])

  const totalChunkCount = bases.reduce((total, base) => total + base.chunk_count, 0)
  const hasUncategorized = bases.some((base) => !base.category)
  const hasProcessing = bases.some(isProcessing)

  // Parsing and embedding run in the background; refresh until every knowledge base settles.
  useEffect(() => {
    if (!hasProcessing) return
    const timerId = window.setInterval(() => {
      listKnowledgeBases()
        .then(setBases)
        .catch(() => {
          // Keep the current rows; the next tick retries.
        })
    }, PROCESSING_POLL_INTERVAL_MS)
    return () => window.clearInterval(timerId)
  }, [hasProcessing])

  useEffect(() => {
    const controller = new AbortController()
    listKnowledgeBases(controller.signal)
      .then(setBases)
      .catch((loadError: unknown) => {
        if (controller.signal.aborted) return
        setError(loadError instanceof Error ? loadError.message : '加载知识库失败')
      })
      .finally(() => {
        if (!controller.signal.aborted) setIsLoading(false)
      })
    return () => controller.abort()
  }, [])

  function openUploadDialog() {
    setUploadDialogKey((current) => current + 1)
    setIsUploadOpen(true)
  }

  function upsertBase(knowledgeBase: KnowledgeBase) {
    setBases((current) => [knowledgeBase, ...current.filter((item) => item.id !== knowledgeBase.id)])
  }

  function handleUploaded(knowledgeBase: KnowledgeBase, duplicate: boolean) {
    setIsUploadOpen(false)
    setError(null)
    if (duplicate) {
      setNotice(`该文件已上传过，对应知识库「${knowledgeBase.name}」，未重复入库。`)
      return
    }
    setNotice(null)
    upsertBase(knowledgeBase)
  }

  function handleEdited(knowledgeBase: KnowledgeBase) {
    setEditTarget(null)
    setBases((current) => current.map((item) => (item.id === knowledgeBase.id ? knowledgeBase : item)))
  }

  async function handleDownload(knowledgeBase: KnowledgeBase) {
    setError(null)
    try {
      const download = await downloadKnowledgeBase(knowledgeBase.id)
      const url = URL.createObjectURL(download.blob)
      const link = window.document.createElement('a')
      link.href = url
      link.download = download.filename || knowledgeBase.file_name
      link.click()
      URL.revokeObjectURL(url)
    } catch (downloadError) {
      setError(downloadError instanceof Error ? downloadError.message : '下载知识库文件失败')
    }
  }

  async function handleReindex(knowledgeBase: KnowledgeBase) {
    setReindexingId(knowledgeBase.id)
    setError(null)
    try {
      const updated = await reindexKnowledgeBase(knowledgeBase.id)
      setBases((current) => current.map((item) => (item.id === updated.id ? updated : item)))
    } catch (reindexError) {
      setError(reindexError instanceof Error ? reindexError.message : '重新向量化失败')
    } finally {
      setReindexingId(null)
    }
  }

  async function confirmDelete() {
    if (!deleteTarget) return
    setIsDeleting(true)
    setError(null)
    try {
      await deleteKnowledgeBase(deleteTarget.id)
      const remaining = bases.filter((item) => item.id !== deleteTarget.id)
      setBases(remaining)
      if (
        categoryFilter !== ALL_CATEGORIES &&
        !remaining.some((base) =>
          categoryFilter === UNCATEGORIZED ? !base.category : base.category === categoryFilter,
        )
      ) {
        setCategoryFilter(ALL_CATEGORIES)
      }
      setDeleteTarget(null)
    } catch (deleteError) {
      setError(deleteError instanceof Error ? deleteError.message : '删除知识库失败')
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
            <Typography component="p">每个文件就是一个知识库，用分类来组织，问答时可任意组合</Typography>
          </Box>
        </Box>
        <Box className="knowledge-topbar-actions">
          <Button variant="contained" startIcon={<CloudUploadRoundedIcon />} onClick={openUploadDialog}>
            上传知识库
          </Button>
          <Button variant="outlined" startIcon={<ChatBubbleOutlineRoundedIcon />} onClick={onOpenAssistant}>
            问答助手
          </Button>
        </Box>
      </Box>

      {error && <Alert severity="error">{error}</Alert>}
      {notice && (
        <Alert severity="info" onClose={() => setNotice(null)}>
          {notice}
        </Alert>
      )}
      {isLoading && <LinearProgress />}

      <Box className="knowledge-stat-grid">
        <StatCard icon={<Inventory2RoundedIcon />} label="知识库总数" value={bases.length} />
        <StatCard icon={<CategoryRoundedIcon />} label="分类数" value={categories.length} />
        <StatCard icon={<ArticleRoundedIcon />} label="切片总数" value={totalChunkCount} accent="green" />
      </Box>

      <Paper className="knowledge-filter-bar">
        <TextField
          className="knowledge-search"
          value={query}
          onChange={(event) => setQuery(event.target.value)}
          placeholder="搜索知识库名称、文件名或分类..."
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
          <MenuItem value="questions">按提问数排序</MenuItem>
        </TextField>
        <TextField
          select
          size="small"
          value={categoryFilter}
          onChange={(event) => setCategoryFilter(event.target.value)}
        >
          <MenuItem value={ALL_CATEGORIES}>全部分类</MenuItem>
          {categories.map((category) => (
            <MenuItem key={category} value={category}>
              {category}
            </MenuItem>
          ))}
          {hasUncategorized && <MenuItem value={UNCATEGORIZED}>未分类</MenuItem>}
        </TextField>
      </Paper>

      <Paper className="knowledge-table-card">
        <Box className="knowledge-table-head">
          <span>名称</span>
          <span>分类</span>
          <span>大小</span>
          <span>状态</span>
          <span>提问</span>
          <span>上传时间</span>
          <span>操作</span>
        </Box>
        <Box className="knowledge-table-body">
          {filteredBases.length === 0 ? (
            <Box className="knowledge-empty compact">
              <Typography component="strong">{bases.length === 0 ? '暂无知识库' : '没有符合条件的知识库'}</Typography>
              <Typography component="span">
                {bases.length === 0
                  ? '上传 PDF、DOCX、TXT 或 Markdown 文件，每个文件会成为一个知识库。'
                  : '换个关键词或分类试试。'}
              </Typography>
            </Box>
          ) : (
            filteredBases.map((knowledgeBase) => (
              <Box key={knowledgeBase.id} className="knowledge-table-row">
                <Box className="knowledge-document-name">
                  <ArticleRoundedIcon />
                  <Box>
                    <Typography component="strong">{knowledgeBase.name}</Typography>
                    <Typography component="span">{knowledgeBase.file_name}</Typography>
                  </Box>
                </Box>
                <Tooltip title="修改分类">
                  <button
                    type="button"
                    className={`knowledge-category-pill ${knowledgeBase.category ? '' : 'is-empty'}`}
                    onClick={() => setEditTarget(knowledgeBase)}
                  >
                    {knowledgeBase.category || '未分类'}
                  </button>
                </Tooltip>
                <span>{formatFileSize(knowledgeBase.file_size)}</span>
                <Box className="knowledge-status-stack">
                  <Tooltip
                    title={knowledgeBase.status === 'failed' ? knowledgeBase.embedding_error || '' : ''}
                    disableHoverListener={knowledgeBase.status !== 'failed' || !knowledgeBase.embedding_error}
                  >
                    <span>
                      <StatusPill status={knowledgeBase.status} label={getParsingStatusLabel(knowledgeBase.status)} />
                    </span>
                  </Tooltip>
                  <Tooltip title={knowledgeBase.embedding_error || ''} disableHoverListener={!knowledgeBase.embedding_error}>
                    <span>
                      <StatusPill
                        status={knowledgeBase.embedding_status}
                        label={getEmbeddingStatusLabel(knowledgeBase)}
                      />
                    </span>
                  </Tooltip>
                </Box>
                <span>{knowledgeBase.question_count}</span>
                <span>{formatDateTime(knowledgeBase.created_at)}</span>
                <Box className="knowledge-row-actions">
                  <Tooltip title={isReadyForInterview(knowledgeBase) ? '基于此知识库模拟面试' : '处理完成后才能面试'}>
                    <span>
                      <IconButton
                        size="small"
                        aria-label="模拟面试"
                        disabled={!isReadyForInterview(knowledgeBase)}
                        onClick={() => setInterviewTarget(knowledgeBase)}
                      >
                        <RecordVoiceOverRoundedIcon />
                      </IconButton>
                    </span>
                  </Tooltip>
                  <Tooltip title="编辑名称和分类">
                    <IconButton size="small" aria-label="编辑" onClick={() => setEditTarget(knowledgeBase)}>
                      <EditOutlinedIcon />
                    </IconButton>
                  </Tooltip>
                  <Tooltip title="下载">
                    <IconButton size="small" aria-label="下载" onClick={() => void handleDownload(knowledgeBase)}>
                      <DownloadRoundedIcon />
                    </IconButton>
                  </Tooltip>
                  <Tooltip title="重新向量化">
                    <span>
                      <IconButton
                        size="small"
                        aria-label="重新向量化"
                        disabled={reindexingId === knowledgeBase.id || isProcessing(knowledgeBase)}
                        onClick={() => void handleReindex(knowledgeBase)}
                      >
                        <SyncRoundedIcon />
                      </IconButton>
                    </span>
                  </Tooltip>
                  <Tooltip title="删除">
                    <IconButton size="small" aria-label="删除" onClick={() => setDeleteTarget(knowledgeBase)}>
                      <DeleteOutlineRoundedIcon />
                    </IconButton>
                  </Tooltip>
                </Box>
              </Box>
            ))
          )}
        </Box>
      </Paper>

      <UploadKnowledgeBaseDialog
        key={uploadDialogKey}
        open={isUploadOpen}
        categories={categories}
        defaultCategory={categoryFilter === ALL_CATEGORIES || categoryFilter === UNCATEGORIZED ? '' : categoryFilter}
        onClose={() => setIsUploadOpen(false)}
        onUploaded={handleUploaded}
      />

      <KnowledgeInterviewDialog
        knowledgeBases={interviewTarget ? [interviewTarget] : null}
        onClose={() => setInterviewTarget(null)}
        onCreated={(sessionId) => {
          setInterviewTarget(null)
          onInterviewCreated?.(sessionId)
        }}
      />

      <EditKnowledgeBaseDialog
        key={editTarget?.id ?? 'none'}
        knowledgeBase={editTarget}
        categories={categories}
        onClose={() => setEditTarget(null)}
        onSaved={handleEdited}
      />

      <Dialog
        open={deleteTarget !== null}
        onClose={() => !isDeleting && setDeleteTarget(null)}
        maxWidth="xs"
        fullWidth
      >
        <DialogTitle>删除知识库</DialogTitle>
        <DialogContent>
          <DialogContentText>
            确定删除 <strong>{deleteTarget?.name}</strong> 吗？
            <br />
            删除后文件和已解析的 <strong>{deleteTarget?.chunk_count ?? 0}</strong> 个切片会一并清除，无法恢复。
          </DialogContentText>
        </DialogContent>
        <DialogActions>
          <Button onClick={() => setDeleteTarget(null)} disabled={isDeleting}>
            取消
          </Button>
          <Button onClick={() => void confirmDelete()} color="error" variant="contained" disabled={isDeleting}>
            {isDeleting ? '删除中…' : '确认删除'}
          </Button>
        </DialogActions>
      </Dialog>
    </Box>
  )
}

function UploadKnowledgeBaseDialog({
  open,
  categories,
  defaultCategory,
  onClose,
  onUploaded,
}: {
  open: boolean
  categories: string[]
  defaultCategory: string
  onClose: () => void
  onUploaded: (knowledgeBase: KnowledgeBase, duplicate: boolean) => void
}) {
  // The parent remounts this dialog (via `key`) each time it opens, so the form starts clean.
  const [file, setFile] = useState<File | null>(null)
  const [name, setName] = useState('')
  const [category, setCategory] = useState(defaultCategory)
  const [isUploading, setIsUploading] = useState(false)
  const [error, setError] = useState<string | null>(null)

  function handleFileChange(event: ChangeEvent<HTMLInputElement>) {
    setFile(event.target.files?.[0] ?? null)
    event.target.value = ''
  }

  async function handleSubmit() {
    if (!file) return
    setIsUploading(true)
    setError(null)
    try {
      const result = await uploadKnowledgeBase(file, { name, category })
      onUploaded(result.knowledge_base, result.duplicate)
    } catch (uploadError) {
      setError(uploadError instanceof Error ? uploadError.message : '上传知识库失败')
    } finally {
      setIsUploading(false)
    }
  }

  return (
    <Dialog open={open} onClose={() => !isUploading && onClose()} maxWidth="sm" fullWidth>
      <DialogTitle>上传知识库</DialogTitle>
      <DialogContent>
        <Box className="knowledge-form">
          {error && <Alert severity="error">{error}</Alert>}
          <Button component="label" variant="outlined" startIcon={<CloudUploadRoundedIcon />} disabled={isUploading}>
            {file ? '重新选择文件' : '选择文件'}
            <input hidden type="file" accept={knowledgeDocumentAccept} onChange={handleFileChange} />
          </Button>
          <Typography component="span" className="knowledge-form-hint">
            {file ? `${file.name} · ${formatFileSize(file.size)}` : '支持 PDF、DOCX、TXT、Markdown'}
          </Typography>
          <TextField
            label="知识库名称"
            placeholder={file ? stripExtension(file.name) : '可选，默认使用文件名'}
            value={name}
            onChange={(event) => setName(event.target.value)}
            size="small"
            fullWidth
            slotProps={{ htmlInput: { maxLength: 255 } }}
          />
          <CategoryInput value={category} categories={categories} onChange={setCategory} />
        </Box>
        {isUploading && <LinearProgress />}
      </DialogContent>
      <DialogActions>
        <Button onClick={onClose} disabled={isUploading}>
          取消
        </Button>
        <Button variant="contained" onClick={() => void handleSubmit()} disabled={!file || isUploading}>
          {isUploading ? '上传中…' : '上传'}
        </Button>
      </DialogActions>
    </Dialog>
  )
}

function EditKnowledgeBaseDialog({
  knowledgeBase,
  categories,
  onClose,
  onSaved,
}: {
  knowledgeBase: KnowledgeBase | null
  categories: string[]
  onClose: () => void
  onSaved: (knowledgeBase: KnowledgeBase) => void
}) {
  // The parent remounts this dialog (via `key`) per knowledge base, so the form starts from its values.
  const [name, setName] = useState(knowledgeBase?.name ?? '')
  const [category, setCategory] = useState(knowledgeBase?.category ?? '')
  const [isSaving, setIsSaving] = useState(false)
  const [error, setError] = useState<string | null>(null)

  async function handleSave() {
    if (!knowledgeBase || !name.trim()) return
    setIsSaving(true)
    setError(null)
    try {
      onSaved(await updateKnowledgeBase(knowledgeBase.id, { name: name.trim(), category: category.trim() }))
    } catch (saveError) {
      setError(saveError instanceof Error ? saveError.message : '保存失败')
    } finally {
      setIsSaving(false)
    }
  }

  return (
    <Dialog open={knowledgeBase !== null} onClose={() => !isSaving && onClose()} maxWidth="sm" fullWidth>
      <DialogTitle>编辑知识库</DialogTitle>
      <DialogContent>
        <Box className="knowledge-form">
          {error && <Alert severity="error">{error}</Alert>}
          <Typography component="span" className="knowledge-form-hint">
            文件：{knowledgeBase?.file_name}
          </Typography>
          <TextField
            label="知识库名称"
            value={name}
            onChange={(event) => setName(event.target.value)}
            size="small"
            fullWidth
            required
            error={!name.trim()}
            helperText={name.trim() ? undefined : '名称不能为空'}
            slotProps={{ htmlInput: { maxLength: 255 } }}
          />
          <CategoryInput value={category} categories={categories} onChange={setCategory} />
        </Box>
      </DialogContent>
      <DialogActions>
        <Button onClick={onClose} disabled={isSaving}>
          取消
        </Button>
        <Button variant="contained" onClick={() => void handleSave()} disabled={!name.trim() || isSaving}>
          {isSaving ? '保存中…' : '保存'}
        </Button>
      </DialogActions>
    </Dialog>
  )
}

/** Pick an existing category or type a new one; empty means uncategorized. */
function CategoryInput({
  value,
  categories,
  onChange,
}: {
  value: string
  categories: string[]
  onChange: (value: string) => void
}) {
  return (
    <Autocomplete
      freeSolo
      options={categories}
      inputValue={value}
      onInputChange={(_event, nextValue) => onChange(nextValue)}
      renderInput={(params) => (
        <TextField
          {...params}
          label="分类"
          placeholder="可选，选择已有分类或输入新分类"
          size="small"
          helperText="留空表示未分类"
          slotProps={{ ...params.slotProps, htmlInput: { ...params.slotProps.htmlInput, maxLength: 100 } }}
        />
      )}
    />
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

function isProcessing(knowledgeBase: KnowledgeBase) {
  return knowledgeBase.status === 'parsing' || knowledgeBase.embedding_status === 'running'
}

function isReadyForInterview(knowledgeBase: KnowledgeBase) {
  return knowledgeBase.status === 'parsed' && knowledgeBase.embedding_status !== 'running'
}

function collectCategories(bases: KnowledgeBase[]) {
  return [...new Set(bases.map((base) => base.category).filter((category): category is string => Boolean(category)))].sort(
    (left, right) => left.localeCompare(right, 'zh-CN'),
  )
}

function getParsingStatusLabel(status: string) {
  if (status === 'parsed') return '解析完成'
  if (status === 'parsing') return '解析中'
  if (status === 'failed') return '解析失败'
  if (status === 'uploaded') return '已上传'
  return status || '未知'
}

function getEmbeddingStatusLabel(knowledgeBase: KnowledgeBase) {
  if (knowledgeBase.embedding_status === 'succeeded') {
    return knowledgeBase.embedding_dimension ? `向量完成 · ${knowledgeBase.embedding_dimension}维` : '向量完成'
  }
  if (knowledgeBase.embedding_status === 'running') return '向量化中'
  if (knowledgeBase.embedding_status === 'failed') return '向量失败'
  if (knowledgeBase.embedding_status === 'pending') return '待向量化'
  return knowledgeBase.embedding_status || '向量未知'
}

function getStatusTone(status: string) {
  if (status === 'parsed' || status === 'succeeded') return 'status-succeeded'
  if (status === 'parsing' || status === 'running') return 'status-running'
  if (status === 'failed') return 'status-failed'
  return 'status-pending'
}

function stripExtension(fileName: string) {
  return fileName.replace(/\.[^.]*$/, '') || fileName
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
