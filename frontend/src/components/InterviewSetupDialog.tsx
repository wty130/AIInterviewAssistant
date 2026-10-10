import { useEffect, useState } from 'react'
import {
  Alert,
  Box,
  Button,
  Dialog,
  DialogActions,
  DialogContent,
  DialogTitle,
  FormControl,
  FormHelperText,
  InputLabel,
  MenuItem,
  Select,
  Slider,
  Stack,
  TextField,
  ToggleButton,
  ToggleButtonGroup,
  Typography,
} from '@mui/material'
import { getStagePlan, getVoiceInterviewConfig, listInterviewSkills } from '../api/interview'
import type { InterviewDifficulty, InterviewMode, InterviewSkill, StagePlanItem } from '../types/interview'
import type { InterviewSetupValues } from '../utils/interviewSetup'

const DEFAULT_TARGET_ROLE = 'Python 后端开发'
const DEFAULT_DIFFICULTY: InterviewDifficulty = '中等'
const DEFAULT_DURATION_MINUTES = 30
const DEFAULT_FOLLOW_UP_COUNT = 1
const FOLLOW_UP_COUNT_OPTIONS = [0, 1, 2]
const DURATION_MARKS = [15, 30, 45, 60, 90].map((value) => ({ value, label: `${value}` }))
// Wait for the slider to settle before asking the backend for a new plan.
const STAGE_PLAN_DEBOUNCE_MS = 250
const NO_SKILL = ''

const stageColors: Record<string, string> = {
  intro: '#94a3b8',
  technical: '#6366f1',
  project: '#0ea5e9',
  reverse: '#22c55e',
}

/** What the interview questions are generated from besides a skill: a resume or a set of knowledge bases. */
export interface InterviewSource {
  kind: 'resume' | 'knowledge'
  label: string
  name: string
}

interface InterviewSetupDialogProps {
  /** Resume or knowledge bases to add to the interview; null starts a skill-only interview. */
  source: InterviewSource | null
  open: boolean
  isSubmitting: boolean
  error?: string | null
  onClose: () => void
  onSubmit: (values: InterviewSetupValues) => void | Promise<void>
}

export function InterviewSetupDialog(props: InterviewSetupDialogProps) {
  const { open, isSubmitting, onClose } = props
  return (
    <Dialog open={open} onClose={isSubmitting ? undefined : onClose} fullWidth maxWidth="sm">
      {/* Dialog children unmount when closed, so each opening starts a fresh form. */}
      <InterviewSetupForm {...props} />
    </Dialog>
  )
}

function InterviewSetupForm({ source, isSubmitting, error, onClose, onSubmit }: InterviewSetupDialogProps) {
  const [skills, setSkills] = useState<InterviewSkill[]>([])
  const [skillsError, setSkillsError] = useState<string | null>(null)
  const [isSkillsLoading, setIsSkillsLoading] = useState(true)
  const [skillId, setSkillId] = useState(NO_SKILL)
  const [mode, setMode] = useState<InterviewMode>('text')
  const [isVoiceEnabled, setIsVoiceEnabled] = useState(false)
  const [targetRole, setTargetRole] = useState(DEFAULT_TARGET_ROLE)
  const [isRoleEdited, setIsRoleEdited] = useState(false)
  const [difficulty, setDifficulty] = useState<InterviewDifficulty>(DEFAULT_DIFFICULTY)
  const [durationMinutes, setDurationMinutes] = useState(DEFAULT_DURATION_MINUTES)
  const [followUpCount, setFollowUpCount] = useState(DEFAULT_FOLLOW_UP_COUNT)
  const [stagePlan, setStagePlan] = useState<StagePlanItem[]>([])
  const [stagePlanError, setStagePlanError] = useState<string | null>(null)

  const requiresSkill = source === null
  const hasSource = Boolean(skillId) || !requiresSkill

  useEffect(() => {
    let cancelled = false
    listInterviewSkills()
      .then((items) => {
        if (cancelled) return
        setSkills(items)
        // A skill-only interview needs a direction, so preselect the first one.
        if (requiresSkill && items[0]) selectSkill(items[0].id, items)
      })
      .catch((err: unknown) => {
        if (!cancelled) setSkillsError(err instanceof Error ? err.message : '加载面试方向失败')
      })
      .finally(() => {
        if (!cancelled) setIsSkillsLoading(false)
      })
    getVoiceInterviewConfig()
      .then((config) => {
        if (!cancelled) setIsVoiceEnabled(config.enabled)
      })
      .catch(() => {
        // Without the config the dialog offers text interviews only.
      })
    return () => {
      cancelled = true
    }
    // Loaded once per opening; selectSkill only reads state setters.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [])

  useEffect(() => {
    if (!hasSource) return
    let cancelled = false
    const timer = window.setTimeout(() => {
      getStagePlan({
        durationMinutes,
        followUpCount,
        skillId: skillId || null,
        hasResume: source?.kind === 'resume',
        hasKnowledge: source?.kind === 'knowledge',
      })
        .then((plan) => {
          if (cancelled) return
          setStagePlan(plan)
          setStagePlanError(null)
        })
        .catch((err: unknown) => {
          if (!cancelled) setStagePlanError(err instanceof Error ? err.message : '计算面试阶段失败')
        })
    }, STAGE_PLAN_DEBOUNCE_MS)
    return () => {
      cancelled = true
      window.clearTimeout(timer)
    }
  }, [durationMinutes, followUpCount, hasSource, skillId, source?.kind])

  function selectSkill(nextSkillId: string, skillList = skills) {
    setSkillId(nextSkillId)
    const skill = skillList.find((item) => item.id === nextSkillId)
    if (skill && !isRoleEdited) setTargetRole(skill.target_role)
  }

  async function handleSubmit() {
    await onSubmit({
      mode,
      skillId: skillId || null,
      targetRole: targetRole.trim() || DEFAULT_TARGET_ROLE,
      difficulty,
      durationMinutes,
      followUpCount,
    })
  }

  const selectedSkill = skills.find((item) => item.id === skillId)
  const totalMainQuestions = stagePlan
    .filter((item) => item.stage === 'technical' || item.stage === 'project')
    .reduce((sum, item) => sum + item.question_count, 0)

  return (
    <>
      <DialogTitle>开始模拟面试</DialogTitle>
      <DialogContent>
        <Stack spacing={3} sx={{ pt: 1 }}>
          {error && <Alert severity="error">{error}</Alert>}
          {skillsError && <Alert severity="warning">{skillsError}</Alert>}
          <Box>
            <ToggleButtonGroup
              exclusive
              fullWidth
              size="small"
              color="primary"
              value={mode}
              onChange={(_, value: InterviewMode | null) => value && setMode(value)}
            >
              <ToggleButton value="text">文字面试</ToggleButton>
              <ToggleButton value="voice" disabled={!isVoiceEnabled}>语音面试</ToggleButton>
            </ToggleButtonGroup>
            <Typography variant="caption" color="text.secondary" sx={{ display: 'block', mt: 0.75 }}>
              {isVoiceEnabled
                ? mode === 'voice'
                  ? '面试官会用语音提问，你直接口头回答。建议佩戴耳机，在安静的环境中进行。'
                  : '逐题输入文字回答。'
                : '语音面试需要先在后端配置火山引擎 RTC。'}
            </Typography>
          </Box>
          {source && <TextField label={source.label} value={source.name} disabled fullWidth />}
          <FormControl fullWidth disabled={isSkillsLoading}>
            <InputLabel id="interview-skill-label">面试方向</InputLabel>
            <Select
              labelId="interview-skill-label"
              label="面试方向"
              value={skillId}
              onChange={(event) => selectSkill(event.target.value)}
            >
              {!requiresSkill && (
                <MenuItem value={NO_SKILL}>
                  不指定方向（仅基于{source?.kind === 'resume' ? '简历' : '知识库'}出题）
                </MenuItem>
              )}
              {skills.map((skill) => (
                <MenuItem key={skill.id} value={skill.id}>{skill.name}</MenuItem>
              ))}
            </Select>
            {selectedSkill && <FormHelperText>{selectedSkill.description}</FormHelperText>}
          </FormControl>
          <TextField
            label="目标岗位"
            value={targetRole}
            onChange={(event) => {
              setTargetRole(event.target.value)
              setIsRoleEdited(true)
            }}
            fullWidth
          />
          <Stack direction={{ xs: 'column', sm: 'row' }} spacing={2}>
            <FormControl fullWidth>
              <InputLabel id="interview-difficulty-label">难度</InputLabel>
              <Select
                labelId="interview-difficulty-label"
                label="难度"
                value={difficulty}
                onChange={(event) => setDifficulty(event.target.value as InterviewDifficulty)}
              >
                <MenuItem value="简单">简单</MenuItem>
                <MenuItem value="中等">中等</MenuItem>
                <MenuItem value="困难">困难</MenuItem>
              </Select>
            </FormControl>
            <FormControl fullWidth>
              <InputLabel id="interview-follow-up-count-label">最多追问</InputLabel>
              <Select
                labelId="interview-follow-up-count-label"
                label="最多追问"
                value={followUpCount}
                onChange={(event) => setFollowUpCount(Number(event.target.value))}
              >
                {FOLLOW_UP_COUNT_OPTIONS.map((count) => (
                  <MenuItem key={count} value={count}>{count === 0 ? '不追问' : `每题最多 ${count} 次`}</MenuItem>
                ))}
              </Select>
            </FormControl>
          </Stack>
          <Box>
            <Typography gutterBottom>面试时长：{durationMinutes} 分钟</Typography>
            <Slider
              value={durationMinutes}
              min={15}
              max={90}
              step={5}
              marks={DURATION_MARKS}
              valueLabelDisplay="auto"
              onChange={(_, value) => setDurationMinutes(value as number)}
              aria-label="面试时长"
            />
          </Box>
          {hasSource && <StagePlanPreview plan={stagePlan} error={stagePlanError} />}
          {totalMainQuestions > 0 && (
            <Typography variant="body2" color="text.secondary">
              共 {totalMainQuestions} 道主问题
              {followUpCount > 0 && `，面试官会根据你的回答决定是否追问，每题最多 ${followUpCount} 次`}。出题时会自动避开你最近练过的题目。
            </Typography>
          )}
        </Stack>
      </DialogContent>
      <DialogActions>
        <Button onClick={onClose} disabled={isSubmitting}>取消</Button>
        <Button onClick={handleSubmit} disabled={isSubmitting || isSkillsLoading || !hasSource} variant="contained">
          创建面试
        </Button>
      </DialogActions>
    </>
  )
}

function StagePlanPreview({ plan, error }: { plan: StagePlanItem[]; error: string | null }) {
  if (error) return <Alert severity="warning">{error}</Alert>
  if (!plan.length) return null
  return (
    <Box>
      <Box sx={{ display: 'flex', height: 10, borderRadius: 5, overflow: 'hidden', mb: 1.5 }}>
        {plan.map((item) => (
          <Box key={item.stage} sx={{ flexGrow: item.minutes, bgcolor: stageColors[item.stage] }} />
        ))}
      </Box>
      <Box sx={{ display: 'grid', gridTemplateColumns: { xs: '1fr 1fr', sm: 'repeat(4, 1fr)' }, gap: 1 }}>
        {plan.map((item) => (
          <Box key={item.stage} sx={{ display: 'flex', gap: 1, alignItems: 'flex-start' }}>
            <Box sx={{ width: 8, height: 8, mt: '7px', borderRadius: '50%', flexShrink: 0, bgcolor: stageColors[item.stage] }} />
            <Box>
              <Typography variant="body2" sx={{ fontWeight: 600 }}>{item.label}</Typography>
              <Typography variant="caption" color="text.secondary">
                {item.minutes} 分钟 · {item.question_count} 题
              </Typography>
            </Box>
          </Box>
        ))}
      </Box>
    </Box>
  )
}
