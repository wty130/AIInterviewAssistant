import { useState } from 'react'
import { InterviewRecords } from '../components/interview/InterviewRecords'
import { InterviewReportView } from '../components/interview/InterviewReportView'
import { MockInterviewSession } from '../components/interview/MockInterviewSession'
import '../styles/interview.scss'

interface InterviewPageProps {
  sessionId: string | null
  onBackToLibrary: () => void
  onBackToKnowledge: () => void
  onBackToRecords: () => void
  onSessionSelected: (sessionId: string) => void
}

/** Interview area: the records list, one session's answering view, or a session's review report. */
export function InterviewPage({
  sessionId,
  onBackToLibrary,
  onBackToKnowledge,
  onBackToRecords,
  onSessionSelected,
}: InterviewPageProps) {
  const [reportSessionId, setReportSessionId] = useState<string | null>(null)

  if (reportSessionId) {
    return (
      <InterviewReportView
        key={reportSessionId}
        sessionId={reportSessionId}
        onBack={() => {
          setReportSessionId(null)
          onBackToRecords()
        }}
      />
    )
  }

  if (!sessionId) {
    return (
      <InterviewRecords
        onSessionSelected={onSessionSelected}
        onOpenReport={setReportSessionId}
        onBackToLibrary={onBackToLibrary}
        onBackToKnowledge={onBackToKnowledge}
      />
    )
  }

  return (
    <MockInterviewSession
      key={sessionId}
      sessionId={sessionId}
      onOpenReport={setReportSessionId}
      onBackToRecords={onBackToRecords}
      onBackToLibrary={onBackToLibrary}
      onBackToKnowledge={onBackToKnowledge}
    />
  )
}
