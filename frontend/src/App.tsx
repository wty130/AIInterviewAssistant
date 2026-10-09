import { lazy, Suspense, useState } from 'react'
import { Box, CircularProgress } from '@mui/material'
import { ErrorBoundary } from './components/ErrorBoundary'
import { Sidebar } from './components/Sidebar'
import type { ViewKey } from './data/navigation'
import './App.scss'

// Each page is its own chunk, downloaded the first time it is opened.
const UploadResumePage = lazy(() =>
  import('./components/UploadResumePage').then((module) => ({ default: module.UploadResumePage })),
)
const LibraryPage = lazy(() => import('./pages/LibraryPage').then((module) => ({ default: module.LibraryPage })))
const InterviewPage = lazy(() => import('./pages/InterviewPage').then((module) => ({ default: module.InterviewPage })))
const KnowledgePage = lazy(() => import('./pages/KnowledgePage').then((module) => ({ default: module.KnowledgePage })))
const AssistantPage = lazy(() => import('./pages/AssistantPage').then((module) => ({ default: module.AssistantPage })))

function App() {
  const [activeView, setActiveView] = useState<ViewKey>('library')
  const [activeInterviewId, setActiveInterviewId] = useState<string | null>(null)

  function openInterview(sessionId: string) {
    setActiveInterviewId(sessionId)
    setActiveView('interviews')
  }

  function renderContent() {
    switch (activeView) {
      case 'upload':
        return <UploadResumePage onUploaded={() => setActiveView('library')} />
      case 'library':
        return <LibraryPage onInterviewCreated={openInterview} />
      case 'interviews':
        return (
          <InterviewPage
            sessionId={activeInterviewId}
            onBackToLibrary={() => setActiveView('library')}
            onBackToKnowledge={() => setActiveView('knowledge')}
            onBackToRecords={() => setActiveInterviewId(null)}
            onSessionSelected={setActiveInterviewId}
          />
        )
      case 'knowledge':
        return <KnowledgePage onOpenAssistant={() => setActiveView('assistant')} onInterviewCreated={openInterview} />
      case 'assistant':
        return <AssistantPage onOpenKnowledge={() => setActiveView('knowledge')} onInterviewCreated={openInterview} />
    }
  }

  return (
    <main className="app-shell">
      <Sidebar activeView={activeView} onViewChange={setActiveView} />
      <section className="content">
        <ErrorBoundary resetKey={activeView}>
          <Suspense
            fallback={
              <Box className="page-loading">
                <CircularProgress size={28} />
              </Box>
            }
          >
            {renderContent()}
          </Suspense>
        </ErrorBoundary>
      </section>
    </main>
  )
}

export default App
