import { useState } from 'react'
import { createInterviewSession } from '../api/interview'
import type { InterviewDifficulty } from '../types/interview'
import type { KnowledgeBase } from '../types/knowledge'
import { InterviewSetupDialog } from './InterviewSetupDialog'

interface KnowledgeInterviewDialogProps {
  /** Knowledge bases to draw questions from; the dialog is open while this is non-null. */
  knowledgeBases: KnowledgeBase[] | null
  onClose: () => void
  onCreated: (sessionId: string) => void
}

export function KnowledgeInterviewDialog({ knowledgeBases, onClose, onCreated }: KnowledgeInterviewDialogProps) {
  const [isSubmitting, setIsSubmitting] = useState(false)
  const [error, setError] = useState<string | null>(null)

  function handleClose() {
    if (isSubmitting) return
    setError(null)
    onClose()
  }

  async function handleSubmit(values: {
    targetRole: string
    difficulty: InterviewDifficulty
    questionCount: number
    followUpCount: number
  }) {
    if (!knowledgeBases?.length) return
    setIsSubmitting(true)
    setError(null)
    try {
      const session = await createInterviewSession({
        knowledge_base_ids: knowledgeBases.map((base) => base.id),
        target_role: values.targetRole,
        difficulty: values.difficulty,
        question_count: values.questionCount,
        follow_up_count: values.followUpCount,
      })
      onCreated(session.id)
    } catch (createError) {
      setError(createError instanceof Error ? createError.message : '创建面试失败')
    } finally {
      setIsSubmitting(false)
    }
  }

  return (
    <InterviewSetupDialog
      source={knowledgeBases?.length ? { label: '知识库', name: formatSourceName(knowledgeBases) } : null}
      open={knowledgeBases !== null}
      isSubmitting={isSubmitting}
      error={error}
      onClose={handleClose}
      onSubmit={handleSubmit}
    />
  )
}

function formatSourceName(knowledgeBases: KnowledgeBase[]) {
  const names = knowledgeBases.map((base) => base.name)
  return names.length <= 3 ? names.join('、') : `${names.slice(0, 3).join('、')} 等 ${names.length} 个知识库`
}
