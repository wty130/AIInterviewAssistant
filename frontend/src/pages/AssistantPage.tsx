import { type MouseEvent, useCallback, useEffect, useMemo, useRef, useState } from 'react'
import AddRoundedIcon from '@mui/icons-material/AddRounded'
import ArrowBackRoundedIcon from '@mui/icons-material/ArrowBackRounded'
import CheckBoxOutlineBlankRoundedIcon from '@mui/icons-material/CheckBoxOutlineBlankRounded'
import CheckBoxRoundedIcon from '@mui/icons-material/CheckBoxRounded'
import ChatBubbleOutlineRoundedIcon from '@mui/icons-material/ChatBubbleOutlineRounded'
import ContentCopyRoundedIcon from '@mui/icons-material/ContentCopyRounded'
import DeleteOutlineRoundedIcon from '@mui/icons-material/DeleteOutlineRounded'
import DescriptionRoundedIcon from '@mui/icons-material/DescriptionRounded'
import MoreHorizRoundedIcon from '@mui/icons-material/MoreHorizRounded'
import PushPinRoundedIcon from '@mui/icons-material/PushPinRounded'
import SmartToyRoundedIcon from '@mui/icons-material/SmartToyRounded'
import SearchRoundedIcon from '@mui/icons-material/SearchRounded'
import SendRoundedIcon from '@mui/icons-material/SendRounded'
import ThumbDownOffAltRoundedIcon from '@mui/icons-material/ThumbDownOffAltRounded'
import ThumbUpOffAltRoundedIcon from '@mui/icons-material/ThumbUpOffAltRounded'
import {
  Alert,
  Box,
  Button,
  IconButton,
  InputAdornment,
  LinearProgress,
  Menu,
  MenuItem,
  Paper,
  TextField,
  Tooltip,
  Typography,
} from '@mui/material'
import ReactMarkdown from 'react-markdown'
import remarkGfm from 'remark-gfm'
import { chatWithKnowledgeBaseStream, listKnowledgeBases, listKnowledgeDocuments } from '../api/knowledge'
import type { KnowledgeBase, KnowledgeDocument, RagChatResult, RagSource } from '../types/knowledge'

interface AssistantPageProps {
  onOpenKnowledge?: () => void
}

interface LocalConversation {
  id: string
  title: string
  subtitle: string
  result: RagChatResult
  isPinned?: boolean
}

interface AssistantMessage {
  id: string
  role: 'user' | 'assistant'
  content: string
  result?: RagChatResult
  isStreaming?: boolean
}

type MessageFeedback = 'up' | 'down'

export function AssistantPage({ onOpenKnowledge }: AssistantPageProps) {
  const [bases, setBases] = useState<KnowledgeBase[]>([])
  const [documents, setDocuments] = useState<KnowledgeDocument[]>([])
  const [selectedBaseId, setSelectedBaseId] = useState('')
  const [selectedDocumentIds, setSelectedDocumentIds] = useState<string[]>([])
  const [documentQuery, setDocumentQuery] = useState('')
  const [question, setQuestion] = useState('')
  const [result, setResult] = useState<RagChatResult | null>(null)
  const [messages, setMessages] = useState<AssistantMessage[]>([])
  const [conversations, setConversations] = useState<LocalConversation[]>([])
  const [activeConversationId, setActiveConversationId] = useState('')
  const [conversationMenu, setConversationMenu] = useState<{
    anchorEl: HTMLElement
    conversationId: string
  } | null>(null)
  const [messageFeedback, setMessageFeedback] = useState<Record<string, MessageFeedback>>({})
  const [copiedMessageId, setCopiedMessageId] = useState('')
  const [isLoading, setIsLoading] = useState(false)
  const [isDocumentsLoading, setIsDocumentsLoading] = useState(false)
  const [isAsking, setIsAsking] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const documentsRequestIdRef = useRef(0)
  const chatScrollRef = useRef<HTMLDivElement | null>(null)

  const selectedBase = useMemo(
    () => bases.find((item) => item.id === selectedBaseId) ?? null,
    [bases, selectedBaseId],
  )

  const filteredDocuments = useMemo(() => {
    const keyword = documentQuery.trim().toLowerCase()
    if (!keyword) return documents
    return documents.filter((document) => document.file_name.toLowerCase().includes(keyword))
  }, [documentQuery, documents])

  const sortedConversations = useMemo(
    () => [...conversations].sort((left, right) => Number(Boolean(right.isPinned)) - Number(Boolean(left.isPinned))),
    [conversations],
  )

  const loadBases = useCallback(async () => {
    setIsLoading(true)
    setError(null)

    try {
      const nextBases = await listKnowledgeBases()
      const searchableBases = nextBases.filter((base) => base.document_count > 0)
      setBases(searchableBases)
      setSelectedBaseId((current) =>
        searchableBases.some((base) => base.id === current)
          ? current
          : searchableBases[0]?.id || '',
      )
    } catch (loadError) {
      setError(loadError instanceof Error ? loadError.message : '加载知识库失败')
    } finally {
      setIsLoading(false)
    }
  }, [])

  const loadDocuments = useCallback(async (knowledgeBaseId: string, signal?: AbortSignal) => {
    const requestId = documentsRequestIdRef.current + 1
    documentsRequestIdRef.current = requestId
    setDocuments([])
    setSelectedDocumentIds([])

    if (!knowledgeBaseId) {
      setIsDocumentsLoading(false)
      return
    }

    setIsDocumentsLoading(true)
    try {
      const nextDocuments = await listKnowledgeDocuments(knowledgeBaseId, signal)
      if (signal?.aborted || requestId !== documentsRequestIdRef.current) return
      setDocuments(nextDocuments)
      setSelectedDocumentIds(nextDocuments.filter((item) => item.status === 'parsed').map((item) => item.id))
    } catch (loadError) {
      if (signal?.aborted || requestId !== documentsRequestIdRef.current) return
      setError(loadError instanceof Error ? loadError.message : '加载文档失败')
    } finally {
      if (!signal?.aborted && requestId === documentsRequestIdRef.current) {
        setIsDocumentsLoading(false)
      }
    }
  }, [])

  useEffect(() => {
    const timeoutId = window.setTimeout(() => {
      void loadBases()
    }, 0)

    return () => window.clearTimeout(timeoutId)
  }, [loadBases])

  useEffect(() => {
    const controller = new AbortController()
    void loadDocuments(selectedBaseId, controller.signal)

    return () => controller.abort()
  }, [loadDocuments, selectedBaseId])

  useEffect(() => {
    const scrollContainer = chatScrollRef.current
    if (!scrollContainer) return

    const frameId = window.requestAnimationFrame(() => {
      scrollContainer.scrollTop = scrollContainer.scrollHeight
    })

    return () => window.cancelAnimationFrame(frameId)
  }, [messages])

  async function handleAsk() {
    if (!selectedBaseId || !question.trim() || selectedDocumentIds.length === 0) return

    const askedQuestion = question.trim()
    const requestId = `${Date.now()}`
    const assistantMessageId = `${requestId}-assistant`
    const pendingResult: RagChatResult = {
      conversation_id: activeConversationId,
      knowledge_base_id: selectedBaseId,
      question: askedQuestion,
      answer: '',
      has_evidence: false,
      degraded: false,
      answer_source: 'local_fallback',
      error_type: null,
      sources: [],
    }

    setIsAsking(true)
    setError(null)
    setQuestion('')
    setResult(pendingResult)
    setMessages((current) => [
      ...current,
      {
        id: `${requestId}-user`,
        role: 'user',
        content: askedQuestion,
      },
      {
        id: assistantMessageId,
        role: 'assistant',
        content: '',
        result: pendingResult,
        isStreaming: true,
      },
    ])

    try {
      const nextResult = await chatWithKnowledgeBaseStream(
        {
          knowledge_base_id: selectedBaseId,
          conversation_id: activeConversationId || undefined,
          document_ids: selectedDocumentIds,
          question: askedQuestion,
        },
        {
          onMeta: (meta) => {
            setResult((current) =>
              current
                ? {
                    ...current,
                    conversation_id: meta.conversation_id || current.conversation_id,
                    has_evidence: meta.has_evidence,
                    degraded: Boolean(meta.degraded),
                    answer_source: meta.answer_source || current.answer_source,
                    error_type: meta.error_type ?? current.error_type,
                  }
                : current,
            )
            setMessages((current) =>
              current.map((message) =>
                message.id === assistantMessageId && message.result
                  ? {
                      ...message,
                      result: {
                        ...message.result,
                        conversation_id: meta.conversation_id || message.result.conversation_id,
                        has_evidence: meta.has_evidence,
                        degraded: Boolean(meta.degraded),
                        answer_source: meta.answer_source || message.result.answer_source,
                        error_type: meta.error_type ?? message.result.error_type,
                      },
                    }
                  : message,
              ),
            )
          },
          onToken: (chunk) => {
            setResult((current) =>
              current
                ? {
                    ...current,
                    answer: `${current.answer}${chunk}`,
                  }
                : current,
            )
            setMessages((current) =>
              current.map((message) =>
                message.id === assistantMessageId && message.result
                  ? {
                      ...message,
                      content: `${message.content}${chunk}`,
                      result: {
                        ...message.result,
                        answer: `${message.result.answer}${chunk}`,
                      },
                    }
                  : message,
              ),
            )
          },
        },
      )
      const cleanResult = {
        ...nextResult,
        answer: nextResult.answer.trim(),
      }
      const conversation: LocalConversation = {
        id: cleanResult.conversation_id,
        title: askedQuestion.slice(0, 18) || '新对话',
        subtitle: cleanResult.degraded ? 'AI 服务降级' : cleanResult.has_evidence ? '已命中资料' : '未命中资料',
        result: cleanResult,
      }
      setResult(cleanResult)
      setMessages((current) =>
        current.map((message) =>
          message.id === assistantMessageId
            ? {
                ...message,
                content: cleanResult.answer,
                result: cleanResult,
                isStreaming: false,
              }
            : message,
        ),
      )
      setConversations((current) => {
        const existing = current.find((item) => item.id === conversation.id)
        return [
          {
            ...conversation,
            isPinned: existing?.isPinned ?? false,
          },
          ...current.filter((item) => item.id !== conversation.id),
        ]
      })
      setActiveConversationId(conversation.id)
    } catch (askError) {
      const errorMessage = askError instanceof Error ? askError.message : '知识库问答失败'
      setError(errorMessage)
      setMessages((current) =>
        current.map((message) =>
          message.id === assistantMessageId
            ? {
                ...message,
                content: errorMessage,
                isStreaming: false,
              }
            : message,
        ),
      )
    } finally {
      setIsAsking(false)
    }
  }

  function handleConversationSelect(conversation: LocalConversation) {
    setActiveConversationId(conversation.id)
    setResult(conversation.result)
    setQuestion(conversation.result.question)
    setMessages(buildMessagesFromResult(conversation.result))
  }

  function toggleDocument(documentId: string) {
    setSelectedDocumentIds((current) =>
      current.includes(documentId)
        ? current.filter((item) => item !== documentId)
        : [...current, documentId],
    )
  }

  function startNewConversation() {
    setActiveConversationId('')
    setQuestion('')
    setResult(null)
    setMessages([])
  }

  function toggleConversationPin(event: MouseEvent<HTMLButtonElement>, conversationId: string) {
    event.stopPropagation()
    setConversations((current) =>
      current.map((conversation) =>
        conversation.id === conversationId
          ? {
              ...conversation,
              isPinned: !conversation.isPinned,
            }
          : conversation,
      ),
    )
  }

  function openConversationMenu(event: MouseEvent<HTMLButtonElement>, conversationId: string) {
    event.stopPropagation()
    setConversationMenu({
      anchorEl: event.currentTarget,
      conversationId,
    })
  }

  function closeConversationMenu() {
    setConversationMenu(null)
  }

  function deleteConversation(conversationId: string) {
    setConversations((current) => current.filter((conversation) => conversation.id !== conversationId))
    if (activeConversationId === conversationId) {
      startNewConversation()
    }
    closeConversationMenu()
  }

  async function copyAssistantMessage(message: AssistantMessage) {
    if (!message.content) return

    await navigator.clipboard.writeText(message.content)
    setCopiedMessageId(message.id)
    window.setTimeout(() => {
      setCopiedMessageId((current) => (current === message.id ? '' : current))
    }, 1400)
  }

  function toggleMessageFeedback(messageId: string, feedback: MessageFeedback) {
    setMessageFeedback((current) => {
      const next = { ...current }
      if (next[messageId] === feedback) {
        delete next[messageId]
      } else {
        next[messageId] = feedback
      }
      return next
    })
  }

  return (
    <Box className="assistant-workbench-page">
      <Box className="assistant-workbench-header">
        <Box>
          <Typography component="h1">问答助手</Typography>
          <Typography component="p">选择知识库，向 AI 提问</Typography>
        </Box>
        <Box className="assistant-workbench-actions">
          <Button variant="outlined" startIcon={<ArrowBackRoundedIcon />} onClick={onOpenKnowledge}>
            上传知识库
          </Button>
          <Button variant="outlined" onClick={startNewConversation}>
            新对话
          </Button>
        </Box>
      </Box>

      {error && <Alert severity="error">{error}</Alert>}
      {isLoading && <LinearProgress />}

      <Box className="assistant-workbench-grid">
        <Paper className="assistant-history-panel">
          <Box className="assistant-side-title">
            <Typography component="h2">对话历史</Typography>
            <IconButton size="small" onClick={startNewConversation} aria-label="新建对话">
              <AddRoundedIcon />
            </IconButton>
          </Box>

          <Box className="assistant-history-list">
            {sortedConversations.length === 0 ? (
              <Box className="assistant-muted-empty">暂无对话</Box>
            ) : (
              sortedConversations.map((conversation) => (
                <Tooltip
                  key={conversation.id}
                  arrow
                  placement="right"
                  title={conversation.result.question || conversation.title}
                >
                  <Box className={`assistant-history-item ${conversation.id === activeConversationId ? 'active' : ''}`}>
                    <button
                      type="button"
                      className="assistant-history-main"
                      onClick={() => handleConversationSelect(conversation)}
                    >
                      <Box>
                        <strong>{conversation.title}</strong>
                        <span>{conversation.subtitle}</span>
                      </Box>
                    </button>
                    <Box className="assistant-history-actions">
                      <Tooltip title={conversation.isPinned ? '取消置顶' : '置顶'} arrow>
                        <IconButton
                          size="small"
                          aria-label={conversation.isPinned ? '取消置顶' : '置顶'}
                          className={conversation.isPinned ? 'is-pinned' : ''}
                          onClick={(event) => toggleConversationPin(event, conversation.id)}
                        >
                          <PushPinRoundedIcon />
                        </IconButton>
                      </Tooltip>
                      <Tooltip title="更多" arrow>
                        <IconButton
                          size="small"
                          aria-label="更多操作"
                          onClick={(event) => openConversationMenu(event, conversation.id)}
                        >
                          <MoreHorizRoundedIcon />
                        </IconButton>
                      </Tooltip>
                    </Box>
                  </Box>
                </Tooltip>
              ))
            )}
          </Box>
          <Menu
            anchorEl={conversationMenu?.anchorEl ?? null}
            open={Boolean(conversationMenu)}
            onClose={closeConversationMenu}
            anchorOrigin={{ vertical: 'bottom', horizontal: 'right' }}
            transformOrigin={{ vertical: 'top', horizontal: 'right' }}
          >
            <MenuItem
              onClick={() => {
                if (conversationMenu) {
                  deleteConversation(conversationMenu.conversationId)
                }
              }}
            >
              <DeleteOutlineRoundedIcon fontSize="small" />
              删除
            </MenuItem>
          </Menu>
        </Paper>

        <Paper className="assistant-chat-panel">
          <Box className="assistant-chat-head">
            <Box>
              <Typography component="h2">{selectedBase?.name || '请选择知识库'}</Typography>
              <Typography component="span">
                {selectedDocumentIds.length} 个文档参与检索
              </Typography>
            </Box>
          </Box>

          <Box className="assistant-chat-scroll" ref={chatScrollRef}>
            {messages.length === 0 ? (
              <Box className="assistant-answer-empty">
                <ChatBubbleOutlineRoundedIcon />
                <Typography component="strong">选择右侧资料后开始提问</Typography>
                <Typography component="span">回答会引用命中的知识库片段，方便复盘和继续追问。</Typography>
              </Box>
            ) : (
              <Box className="assistant-message-list">
                {messages.map((message) => (
                  <Box key={message.id} className={`assistant-message-row ${message.role}`}>
                    {message.role === 'assistant' && (
                      <Box className="assistant-message-avatar">
                        <SmartToyRoundedIcon />
                      </Box>
                    )}
                    <Box className={`assistant-message-bubble ${message.role}`}>
                      {message.role === 'assistant' && (
                        <Typography component="strong" className="assistant-message-author">
                          回答
                        </Typography>
                      )}
                      {message.role === 'assistant' ? (
                        message.isStreaming && !message.content ? (
                          <AssistantTypingIndicator />
                        ) : (
                          renderAssistantContent(
                            message.content || '暂无回答',
                            Boolean(message.result?.degraded),
                            message.result?.sources ?? [],
                          )
                        )
                      ) : (
                        <Typography component="p">
                          {message.content || (message.isStreaming ? '正在检索知识库并生成回答...' : '暂无回答')}
                        </Typography>
                      )}
                      {message.role === 'assistant' && message.isStreaming && (
                        <Typography component="span" className="assistant-message-status">
                          正在生成
                          <span aria-hidden="true" className="assistant-loading-inline-dots">
                            <i />
                            <i />
                            <i />
                          </span>
                        </Typography>
                      )}
                      {message.role === 'assistant' && message.content && !message.isStreaming && (
                        <Box className="assistant-message-tools">
                          <Tooltip title={copiedMessageId === message.id ? '已复制' : '复制'} arrow>
                            <IconButton
                              size="small"
                              aria-label="复制回答"
                              onClick={() => void copyAssistantMessage(message)}
                            >
                              <ContentCopyRoundedIcon />
                            </IconButton>
                          </Tooltip>
                          <Tooltip title="有帮助" arrow>
                            <IconButton
                              size="small"
                              aria-label="有帮助"
                              className={messageFeedback[message.id] === 'up' ? 'active' : ''}
                              onClick={() => toggleMessageFeedback(message.id, 'up')}
                            >
                              <ThumbUpOffAltRoundedIcon />
                            </IconButton>
                          </Tooltip>
                          <Tooltip title="没帮助" arrow>
                            <IconButton
                              size="small"
                              aria-label="没帮助"
                              className={messageFeedback[message.id] === 'down' ? 'active' : ''}
                              onClick={() => toggleMessageFeedback(message.id, 'down')}
                            >
                              <ThumbDownOffAltRoundedIcon />
                            </IconButton>
                          </Tooltip>
                        </Box>
                      )}
                    </Box>
                  </Box>
                ))}
              </Box>
            )}
          </Box>

          <Box className="assistant-input-row">
            <TextField
              value={question}
              onChange={(event) => setQuestion(event.target.value)}
              onKeyDown={(event) => {
                if (event.key === 'Enter' && !event.shiftKey && !isAsking) {
                  event.preventDefault()
                  void handleAsk()
                }
              }}
              placeholder="输入您的问题..."
              size="small"
              fullWidth
            />
            <Button
              variant="contained"
              endIcon={<SendRoundedIcon />}
              disabled={!selectedBaseId || !question.trim() || selectedDocumentIds.length === 0 || isAsking}
              onClick={handleAsk}
            >
              {isAsking ? '检索中' : '发送'}
            </Button>
          </Box>
        </Paper>

        <Paper className="assistant-scope-panel">
          <Box className="assistant-side-title">
            <Typography component="h2">选择知识库</Typography>
          </Box>

          <TextField
            select
            value={selectedBaseId}
            onChange={(event) => setSelectedBaseId(event.target.value)}
            size="small"
            fullWidth
            disabled={bases.length === 0}
          >
            {bases.map((base) => (
              <MenuItem key={base.id} value={base.id}>
                {base.name}
              </MenuItem>
            ))}
          </TextField>

          <TextField
            className="assistant-document-search"
            value={documentQuery}
            onChange={(event) => setDocumentQuery(event.target.value)}
            placeholder="搜索资料..."
            size="small"
            fullWidth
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

          {isDocumentsLoading && <LinearProgress />}

          <Box className="assistant-document-picker">
            {filteredDocuments.length === 0 ? (
              <Box className="assistant-muted-empty">暂无可检索文档</Box>
            ) : (
              filteredDocuments.map((document) => {
                const checked = selectedDocumentIds.includes(document.id)
                return (
                  <Tooltip
                    key={document.id}
                    arrow
                    placement="left"
                    title={document.file_name}
                  >
                    <span className="assistant-document-tooltip">
                      <button
                        type="button"
                        className={checked ? 'active' : ''}
                        disabled={document.status !== 'parsed'}
                        onClick={() => toggleDocument(document.id)}
                      >
                        {checked ? <CheckBoxRoundedIcon /> : <CheckBoxOutlineBlankRoundedIcon />}
                        <Box>
                          <strong>{document.file_name}</strong>
                          <span>{formatFileSize(document.file_size)} · {document.chunk_count} 个片段</span>
                        </Box>
                      </button>
                    </span>
                  </Tooltip>
                )
              })
            )}
          </Box>

          <Button
            variant="outlined"
            startIcon={<DescriptionRoundedIcon />}
            onClick={() => setSelectedDocumentIds(documents.filter((item) => item.status === 'parsed').map((item) => item.id))}
          >
            选择全部资料
          </Button>
        </Paper>
      </Box>
    </Box>
  )
}

function renderAssistantContent(content: string, degraded: boolean, sources: RagSource[]) {
  return (
    <Box className="assistant-message-content">
      {degraded && (
        <Alert severity="warning" className="assistant-degraded-alert">
          AI 服务当前不可用，以下是简化版摘要，准确度有限
        </Alert>
      )}
      <ReactMarkdown remarkPlugins={[remarkGfm]}>{content}</ReactMarkdown>
      {sources.length > 0 && <AssistantSources sources={sources} />}
    </Box>
  )
}

function AssistantTypingIndicator() {
  return (
    <Box className="assistant-typing-indicator" role="status" aria-live="polite">
      <Box className="assistant-typing-dots" aria-hidden="true">
        <span />
        <span />
        <span />
      </Box>
      <Box className="assistant-typing-copy">
        <Typography component="strong">正在检索知识库</Typography>
        <Typography component="span">匹配相关片段并组织回答</Typography>
      </Box>
      <Box className="assistant-typing-scan" aria-hidden="true" />
    </Box>
  )
}

function AssistantSources({ sources }: { sources: RagSource[] }) {
  return (
    <Box className="assistant-source-list">
      <Typography component="strong">参考片段</Typography>
      {sources.map((source, index) => (
        <Box key={source.chunk_id} className="assistant-source-item">
          <Box className="assistant-source-meta">
            <span>{index + 1}</span>
            <strong>{source.knowledge_base_name || '当前知识库'}</strong>
            <em>{source.document_name}</em>
            {typeof source.score === 'number' && <small>{source.score.toFixed(3)}</small>}
            {source.chunk_type && <small>{source.chunk_type}</small>}
          </Box>
          {source.question && <Typography component="p">{source.question}</Typography>}
          <Typography component="span">{source.snippet}</Typography>
        </Box>
      ))}
    </Box>
  )
}

function formatFileSize(size: number) {
  if (size < 1024) return `${size} B`
  if (size < 1024 * 1024) return `${(size / 1024).toFixed(1)} KB`
  return `${(size / 1024 / 1024).toFixed(1)} MB`
}

function buildMessagesFromResult(result: RagChatResult): AssistantMessage[] {
  return [
    {
      id: `${result.question}-user`,
      role: 'user',
      content: result.question,
    },
    {
      id: `${result.question}-assistant`,
      role: 'assistant',
      content: result.answer,
      result,
    },
  ]
}
