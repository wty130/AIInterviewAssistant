import type { CreateInterviewPayload, InterviewDifficulty } from '../types/interview'

export interface InterviewSetupValues {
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
    target_role: values.targetRole,
    difficulty: values.difficulty,
    duration_minutes: values.durationMinutes,
    follow_up_count: values.followUpCount,
  }
}
