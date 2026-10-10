import type { CreateInterviewPayload, InterviewDifficulty, InterviewMode } from '../types/interview'

export interface InterviewSetupValues {
  mode: InterviewMode
  skillId: string | null
  targetRole: string
  difficulty: InterviewDifficulty
  durationMinutes: number
  followUpCount: number
}

/** Request body for the chosen settings, plus the resume or knowledge bases the dialog was opened for. */
export function toCreatePayload(
  values: InterviewSetupValues,
  source: Pick<CreateInterviewPayload, 'resume_id' | 'knowledge_base_ids'> = {},
): CreateInterviewPayload {
  return {
    ...source,
    skill_id: values.skillId ?? undefined,
    mode: values.mode,
    target_role: values.targetRole,
    difficulty: values.difficulty,
    duration_minutes: values.durationMinutes,
    follow_up_count: values.followUpCount,
  }
}
