import { useEffect, useRef, useState } from 'react'
import { Alert, Box, Button, Chip, CircularProgress, Typography } from '@mui/material'
import CallEndRoundedIcon from '@mui/icons-material/CallEndRounded'
import MicOffRoundedIcon from '@mui/icons-material/MicOffRounded'
import MicRoundedIcon from '@mui/icons-material/MicRounded'
import PhoneInTalkRoundedIcon from '@mui/icons-material/PhoneInTalkRounded'
import type { IRTCEngine } from '@volcengine/rtc'
import { getInterviewSession, startVoiceInterview, stopVoiceInterview } from '../../api/interview'
import type { InterviewDetail } from '../../types/interview'

type CallState = 'idle' | 'connecting' | 'live' | 'ending'
type RtcModule = typeof import('@volcengine/rtc')

// Answers are recorded on the server; polling keeps the question card and progress in step with the call.
const SESSION_POLL_MS = 3000
// After the last answer the interviewer still speaks a closing line before the call is hung up.
const CLOSING_LINE_MS = 8000
// Calls are hung up this long after the planned interview duration, so a forgotten call stops costing.
const CALL_OVERTIME_MINUTES = 10
const DEFAULT_PLANNED_MINUTES = 30
const OVERTIME_WARNING_MINUTES = 2
// Messages from the agent are "magic number (4 bytes) | big-endian payload length | JSON payload":
// "subv" carries subtitles, "conv" the agent's state.
const SUBTITLE_MAGIC = 'subv'
const STATE_MAGIC = 'conv'
const AGENT_STAGE_LABELS: Record<number, string> = {
  1: '聆听中',
  2: '思考中',
  3: '说话中',
  4: '被打断',
  5: '聆听中',
}

interface SubtitleItem {
  text: string
  userId: string
  roundId: number
  definite: boolean
  paragraph: boolean
}

interface AgentState {
  Stage?: { Code?: number; Description?: string }
  ErrorInfo?: { Code?: number; Reason?: string } | null
}

interface TranscriptLine {
  key: string
  isInterviewer: boolean
  text: string
}

interface VoiceInterviewPanelProps {
  sessionId: string
  /** Planned interview length; the call is hung up automatically some time after it. */
  plannedMinutes: number | null
  onSessionChange: (detail: InterviewDetail) => void
  onFinished: () => void
}

/** The voice call of a voice interview: joins the RTC room where the interviewer agent asks the questions. */
export function VoiceInterviewPanel({ sessionId, plannedMinutes, onSessionChange, onFinished }: VoiceInterviewPanelProps) {
  const [callState, setCallState] = useState<CallState>('idle')
  const [isMuted, setIsMuted] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [notice, setNotice] = useState<string | null>(null)
  const [transcript, setTranscript] = useState<TranscriptLine[]>([])
  const [agentStage, setAgentStage] = useState<string | null>(null)
  const [agentError, setAgentError] = useState<string | null>(null)
  const [callStartedAt, setCallStartedAt] = useState<number | null>(null)
  const [now, setNow] = useState(() => Date.now())
  const engineRef = useRef<IRTCEngine | null>(null)
  const rtcRef = useRef<RtcModule | null>(null)
  const agentIdRef = useRef('')
  const roundsRef = useRef(new Map<string, string>())
  const transcriptEndRef = useRef<HTMLDivElement | null>(null)

  function leaveRoom() {
    const engine = engineRef.current
    const rtc = rtcRef.current
    engineRef.current = null
    if (!engine || !rtc) return
    engine.stopAudioCapture().catch(() => undefined)
    engine.leaveRoom().catch(() => undefined)
    rtc.default.destroyEngine(engine)
  }

  function handleAgentMessage(buffer: ArrayBuffer) {
    const message = parseAgentMessage(buffer)
    if (message?.type === SUBTITLE_MAGIC) {
      handleSubtitles((message.payload as { data?: SubtitleItem[] }).data ?? [])
    } else if (message?.type === STATE_MAGIC) {
      handleAgentState(message.payload as AgentState)
    }
  }

  function handleAgentState(state: AgentState) {
    const code = state.Stage?.Code
    if (code === 0) {
      // Usually an exhausted quota, an unpaid account or a service that is not enabled.
      const reason = state.ErrorInfo?.Reason || state.Stage?.Description || '未知原因'
      const errorCode = state.ErrorInfo?.Code ? `（错误码 ${state.ErrorInfo.Code}）` : ''
      setAgentError(`面试官服务出错${errorCode}：${reason}。如果持续出现，请检查火山引擎的资源包余量和账户余额。`)
      setAgentStage('出错')
      return
    }
    if (code !== undefined && AGENT_STAGE_LABELS[code]) {
      setAgentStage(AGENT_STAGE_LABELS[code])
      setAgentError(null)
    }
  }

  function handleSubtitles(items: SubtitleItem[]) {
    for (const item of items) {
      const key = `${item.userId}-${item.roundId}`
      const committed = roundsRef.current.get(key) ?? ''
      // A finished sentence is kept and the next one is appended; the paragraph end repeats the whole round.
      const text = item.paragraph ? item.text : committed + item.text
      if (item.definite) roundsRef.current.set(key, item.paragraph ? item.text : text)
      const line = { key, isInterviewer: item.userId === agentIdRef.current, text }
      setTranscript((lines) => {
        const index = lines.findIndex((existing) => existing.key === key)
        if (index === -1) return [...lines, line]
        const next = [...lines]
        next[index] = line
        return next
      })
    }
  }

  async function startCall() {
    setCallState('connecting')
    setError(null)
    setNotice(null)
    try {
      const call = await startVoiceInterview(sessionId)
      const rtc = await import('@volcengine/rtc')
      rtcRef.current = rtc
      agentIdRef.current = call.agent_user_id
      const engine = rtc.default.createEngine(call.app_id)
      engineRef.current = engine
      engine.on(rtc.default.events.onRoomBinaryMessageReceived, (event: { message: ArrayBuffer }) =>
        handleAgentMessage(event.message),
      )
      engine.on(rtc.default.events.onAutoplayFailed, () =>
        setNotice('浏览器拦截了声音自动播放，请点击一下页面任意位置以听到面试官的声音。'),
      )
      await engine.joinRoom(
        call.token,
        call.room_id,
        { userId: call.user_id },
        { isAutoPublish: true, isAutoSubscribeAudio: true, roomProfileType: rtc.RoomProfileType.chat },
      )
      await engine.startAudioCapture()
      setIsMuted(false)
      setAgentError(null)
      setCallStartedAt(Date.now())
      setNow(Date.now())
      setCallState('live')
    } catch (err) {
      leaveRoom()
      stopVoiceInterview(sessionId, false).catch(() => undefined)
      setError(describeCallError(err))
      setCallState('idle')
    }
  }

  async function endCall(finish: boolean) {
    setCallState('ending')
    setAgentStage(null)
    setCallStartedAt(null)
    leaveRoom()
    try {
      await stopVoiceInterview(sessionId, finish)
      if (finish) {
        onFinished()
        return
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : '结束通话失败')
    }
    setCallState('idle')
  }

  async function toggleMute() {
    const engine = engineRef.current
    if (!engine) return
    if (isMuted) {
      await engine.startAudioCapture()
    } else {
      await engine.stopAudioCapture()
    }
    setIsMuted(!isMuted)
  }

  // Follow the interview's progress during the call, and hang up once the interviewer has wrapped up.
  useEffect(() => {
    if (callState !== 'live') return
    let cancelled = false
    let closingTimer: number | undefined
    const timer = window.setInterval(() => {
      getInterviewSession(sessionId)
        .then((detail) => {
          if (cancelled) return
          onSessionChange(detail)
          if (detail.status === 'finished' && closingTimer === undefined) {
            window.clearInterval(timer)
            closingTimer = window.setTimeout(() => void endCall(true), CLOSING_LINE_MS)
          }
        })
        .catch(() => undefined)
    }, SESSION_POLL_MS)
    return () => {
      cancelled = true
      window.clearInterval(timer)
      window.clearTimeout(closingTimer)
    }
    // endCall and onSessionChange are recreated every render; the poll only needs to restart with the call.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [callState, sessionId])

  // Hang up a call that runs well past the planned length, e.g. a tab left open after the interview.
  const limitMs = ((plannedMinutes ?? DEFAULT_PLANNED_MINUTES) + CALL_OVERTIME_MINUTES) * 60_000
  useEffect(() => {
    if (callState !== 'live' || callStartedAt === null) return
    const timer = window.setInterval(() => {
      const current = Date.now()
      setNow(current)
      if (current - callStartedAt >= limitMs) {
        window.clearInterval(timer)
        setNotice(
          `通话已持续 ${Math.round(limitMs / 60_000)} 分钟，超出本场计划时长，已自动挂断以免持续计费。可以重新接通继续，或结束面试生成报告。`,
        )
        void endCall(false)
      }
    }, 1000)
    return () => window.clearInterval(timer)
    // endCall is recreated every render; the timer only needs to restart with the call.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [callState, callStartedAt, limitMs])

  // Leaving the page hangs up, so the interviewer agent does not keep running in an empty room.
  useEffect(() => {
    return () => {
      if (engineRef.current) {
        leaveRoom()
        stopVoiceInterview(sessionId, false).catch(() => undefined)
      }
    }
  }, [sessionId])

  useEffect(() => {
    transcriptEndRef.current?.scrollIntoView({ block: 'nearest' })
  }, [transcript])

  const isLive = callState === 'live'
  const elapsedMs = callStartedAt === null ? 0 : now - callStartedAt
  const isNearLimit = isLive && limitMs - elapsedMs <= OVERTIME_WARNING_MINUTES * 60_000
  return (
    <Box className="voice-call">
      {error && <Alert severity="error">{error}</Alert>}
      {notice && <Alert severity="warning" onClose={() => setNotice(null)}>{notice}</Alert>}
      {agentError && <Alert severity="error">{agentError}</Alert>}
      {isNearLimit && (
        <Alert severity="info">通话即将超出本场计划时长，{formatDuration(limitMs - elapsedMs)} 后会自动挂断。</Alert>
      )}

      <Box className="voice-call__status">
        {isLive ? (
          <Box className="voice-call__badges">
            <Chip
              color="success"
              icon={<PhoneInTalkRoundedIcon />}
              label={`通话中 ${formatDuration(elapsedMs)}${isMuted ? ' · 已静音' : ''}`}
            />
            {agentStage && (
              <Chip variant="outlined" color={agentStage === '出错' ? 'error' : 'default'} label={`面试官${agentStage}`} />
            )}
          </Box>
        ) : (
          <Typography color="text.secondary">
            面试官会用语音提问，你直接说出回答。说完后停顿约 2 秒，面试官会继续下一个问题或追问。建议佩戴耳机。
          </Typography>
        )}
        <Box className="voice-call__actions">
          {callState === 'idle' && (
            <Button variant="contained" startIcon={<PhoneInTalkRoundedIcon />} onClick={() => void startCall()}>
              {transcript.length ? '重新接通' : '开始语音面试'}
            </Button>
          )}
          {(callState === 'connecting' || callState === 'ending') && (
            <Button variant="contained" disabled startIcon={<CircularProgress color="inherit" size={16} />}>
              {callState === 'connecting' ? '正在接通' : '正在挂断'}
            </Button>
          )}
          {isLive && (
            <>
              <Button
                variant="outlined"
                startIcon={isMuted ? <MicOffRoundedIcon /> : <MicRoundedIcon />}
                onClick={() => void toggleMute()}
              >
                {isMuted ? '取消静音' : '静音'}
              </Button>
              <Button variant="outlined" onClick={() => void endCall(false)}>暂停</Button>
              <Button variant="contained" color="error" startIcon={<CallEndRoundedIcon />} onClick={() => void endCall(true)}>
                结束面试
              </Button>
            </>
          )}
        </Box>
      </Box>

      {transcript.length > 0 && (
        <Box className="voice-call__transcript">
          {transcript.map((line) => (
            <Box key={line.key} className={`voice-call__line ${line.isInterviewer ? 'interviewer' : 'candidate'}`}>
              <Typography component="strong">{line.isInterviewer ? '面试官' : '我'}</Typography>
              <Typography>{line.text}</Typography>
            </Box>
          ))}
          <div ref={transcriptEndRef} />
        </Box>
      )}
    </Box>
  )
}

function parseAgentMessage(buffer: ArrayBuffer): { type: string; payload: unknown } | null {
  if (buffer.byteLength < 8) return null
  const bytes = new Uint8Array(buffer)
  const type = String.fromCharCode(...bytes.subarray(0, 4))
  const length = new DataView(buffer).getUint32(4)
  try {
    return { type, payload: JSON.parse(new TextDecoder().decode(bytes.subarray(8, 8 + length))) }
  } catch {
    return null
  }
}

function formatDuration(ms: number) {
  const totalSeconds = Math.max(0, Math.floor(ms / 1000))
  const minutes = Math.floor(totalSeconds / 60)
  const seconds = totalSeconds % 60
  return `${String(minutes).padStart(2, '0')}:${String(seconds).padStart(2, '0')}`
}

function describeCallError(err: unknown) {
  const message = err instanceof Error ? err.message : String(err)
  if (/permission|NotAllowed|denied/i.test(message)) {
    return '无法使用麦克风，请在浏览器地址栏允许麦克风权限后重试。'
  }
  return `语音通话接通失败：${message}`
}
