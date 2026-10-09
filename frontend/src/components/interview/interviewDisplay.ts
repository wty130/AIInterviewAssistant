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

export function getSourceName(session: InterviewSession, resumeNameById: Map<string, string>) {
  if (isKnowledgeSession(session)) return session.source_title || '知识库'
  return (session.resume_id && resumeNameById.get(session.resume_id)) || '未知简历'
}
