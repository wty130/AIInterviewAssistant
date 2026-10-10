import type { InterviewSession, RubricKey } from '../../types/interview'

// Only the dimensions present in a score are rendered, so one list serves both rubrics.
export const rubricLabels: ReadonlyArray<readonly [RubricKey, string]> = [
  ['relevance', '相关性'],
  ['accuracy', '准确性'],
  ['principleDepth', '原理深度'],
  ['technicalDepth', '技术深度'],
  ['structure', '结构表达'],
  ['projectSpecificity', '项目真实性'],
  ['measurableOutcome', '量化结果'],
]

export const statusLabels: Record<string, string> = {
  created: '已创建',
  questioning: '生成题目中',
  answering: '进行中',
  finished: '已完成',
  failed: '失败',
}

export function isKnowledgeSession(session: InterviewSession) {
  return session.knowledge_base_ids.length > 0
}

export function getSessionKindLabel(session: InterviewSession) {
  const kind = session.skill_id ? '专项面试' : isKnowledgeSession(session) ? '知识库面试' : '简历面试'
  return session.mode === 'voice' ? `${kind} · 语音` : kind
}

export function getSourceName(session: InterviewSession, resumeNameById: Map<string, string>) {
  // Skill and knowledge base interviews keep a snapshot of their source names.
  if (session.skill_id || isKnowledgeSession(session)) return session.source_title || '模拟面试'
  return (session.resume_id && resumeNameById.get(session.resume_id)) || '未知简历'
}

export function getQuestionCountLabel(session: InterviewSession) {
  const questions = session.follow_up_count
    ? `${session.question_count} 题 · 最多追问 ${session.follow_up_count}`
    : `${session.question_count} 题`
  return session.duration_minutes ? `${session.duration_minutes} 分钟 · ${questions}` : questions
}
