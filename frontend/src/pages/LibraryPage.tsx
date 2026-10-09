import { useCallback, useEffect, useMemo, useState } from 'react'
import { useStore } from '@nanostores/react'
import { createInterviewSession } from '../api/interview'
import { deleteResume, listResumes, queueResumeAnalysis } from '../api/resume'
import { DeleteResumeDialog } from '../components/DeleteResumeDialog'
import { InterviewSetupDialog } from '../components/InterviewSetupDialog'
import { ResumeTable } from '../components/ResumeTable'
import { ResumeAnalysisDrawer } from '../components/ResumeAnalysisDrawer'
import { PageHeader } from '../components/PageHeader'
import { $resumes, removeResumeFromStore, setResumeList, updateResumeInStore } from '../stores/resumeStore'
import type { Resume } from '../types/resume'

const ANALYSIS_POLL_INTERVAL_MS = 3000

interface LibraryPageProps {
  onInterviewCreated?: (sessionId: string) => void
}

export function LibraryPage({ onInterviewCreated }: LibraryPageProps) {
  const [query, setQuery] = useState('')
  const resumes = useStore($resumes)
  const [isResumeLoading, setIsResumeLoading] = useState(true)
  const [resumeError, setResumeError] = useState<string | null>(null)
  
  const [resumePendingDelete, setResumePendingDelete] = useState<Resume | null>(null)
  const [deletingResumeId, setDeletingResumeId] = useState<string | null>(null)
  
  const [drawerOpen, setDrawerOpen] = useState(false)
  const [activeResumeId, setActiveResumeId] = useState<string | null>(null)
  const [interviewResume, setInterviewResume] = useState<Resume | null>(null)
  const [isCreatingInterview, setIsCreatingInterview] = useState(false)

  // State is only updated once the request settles, so this can run directly from an effect.
  const fetchResumes = useCallback(
    () =>
      listResumes()
        .then(setResumeList)
        .catch((error: unknown) => {
          setResumeError(error instanceof Error ? error.message : '获取简历列表失败')
        })
        .finally(() => setIsResumeLoading(false)),
    [],
  )

  useEffect(() => {
    void fetchResumes()
  }, [fetchResumes])

  function retryLoadResumes() {
    setIsResumeLoading(true)
    setResumeError(null)
    void fetchResumes()
  }

  const hasPendingAnalysis = resumes.some((resume) => resume.status === 'queued' || resume.status === 'analyzing')

  // Analyses run in the background; refresh until none is waiting or running.
  useEffect(() => {
    if (!hasPendingAnalysis) return
    const timerId = window.setInterval(() => {
      listResumes()
        .then(setResumeList)
        .catch(() => {
          // Keep the current rows; the next tick retries.
        })
    }, ANALYSIS_POLL_INTERVAL_MS)
    return () => window.clearInterval(timerId)
  }, [hasPendingAnalysis])

  const filteredResumes = useMemo(() => {
    const keyword = query.trim().toLowerCase()
    if (!keyword) return resumes
    return resumes.filter((resume) => resume.name.toLowerCase().includes(keyword))
  }, [query, resumes])

  function requestRemoveResume(id: string) {
    const resume = resumes.find((item) => item.id === id)
    if (resume) {
      setResumePendingDelete(resume)
    }
  }

  function closeDeleteDialog() {
    if (!deletingResumeId) {
      setResumePendingDelete(null)
    }
  }

  async function confirmRemoveResume() {
    if (!resumePendingDelete) {
      return
    }

    setDeletingResumeId(resumePendingDelete.id)
    setResumeError(null)

    try {
      await deleteResume(resumePendingDelete.id)
      removeResumeFromStore(resumePendingDelete.id)
      setResumePendingDelete(null)
    } catch (error) {
      const message = error instanceof Error ? error.message : '删除简历失败'
      setResumeError(message)
    } finally {
      setDeletingResumeId(null)
    }
  }

  async function handleAnalyzeResume(id: string) {
    setResumeError(null)
    try {
      const queued = await queueResumeAnalysis(id)
      updateResumeInStore(id, { status: queued.status, analysisAttempts: 0, analysisError: null })
    } catch (error) {
      setResumeError(error instanceof Error ? error.message : '提交分析失败')
    }
  }

  function handleViewAnalysis(id: string) {
    setActiveResumeId(id)
    setDrawerOpen(true)
  }

  function handleStartInterview(id: string) {
    const resume = resumes.find((item) => item.id === id)
    if (resume) {
      setInterviewResume(resume)
    }
  }

  async function handleCreateInterview(values: {
    targetRole: string
    difficulty: '简单' | '中等' | '困难'
    questionCount: number
    followUpCount: number
  }) {
    if (!interviewResume) return

    setIsCreatingInterview(true)
    setResumeError(null)

    try {
      const session = await createInterviewSession({
        resume_id: interviewResume.id,
        target_role: values.targetRole,
        difficulty: values.difficulty,
        question_count: values.questionCount,
        follow_up_count: values.followUpCount,
      })
      setInterviewResume(null)
      onInterviewCreated?.(session.id)
    } catch (error) {
      const message = error instanceof Error ? error.message : '创建面试失败'
      setResumeError(message)
    } finally {
      setIsCreatingInterview(false)
    }
  }

  return (
    <>
      <PageHeader
        title="简历库"
        description="管理您已上传和分析过的所有简历及面试记录"
        query={query}
        searchPlaceholder="搜索简历..."
        onQueryChange={setQuery}
      />
      
      <ResumeTable
        resumes={filteredResumes}
        hasResumes={resumes.length > 0}
        isLoading={isResumeLoading}
        deletingResumeId={deletingResumeId}
        error={resumeError}
        onRetry={retryLoadResumes}
        onRemoveResume={requestRemoveResume}
        onAnalyzeResume={handleAnalyzeResume}
        onViewAnalysis={handleViewAnalysis}
        onStartInterview={handleStartInterview}
      />

      <DeleteResumeDialog
        resume={resumePendingDelete}
        isDeleting={Boolean(deletingResumeId)}
        onClose={closeDeleteDialog}
        onConfirm={confirmRemoveResume}
      />

      <ResumeAnalysisDrawer
        open={drawerOpen}
        onClose={() => setDrawerOpen(false)}
        resumeId={activeResumeId}
      />

      <InterviewSetupDialog
        source={interviewResume ? { label: '简历', name: interviewResume.name } : null}
        open={Boolean(interviewResume)}
        isSubmitting={isCreatingInterview}
        onClose={() => {
          if (!isCreatingInterview) {
            setInterviewResume(null)
          }
        }}
        onSubmit={handleCreateInterview}
      />
    </>
  )
}
