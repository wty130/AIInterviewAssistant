import { useState } from 'react'
import { Box, Paper, Typography } from '@mui/material'
import { PageHeader } from './components/PageHeader'
import { Sidebar } from './components/Sidebar'
import { UploadResumePage } from './components/UploadResumePage'
import { AssistantPage } from './pages/AssistantPage'
import { InterviewPage } from './pages/InterviewPage'
import { KnowledgePage } from './pages/KnowledgePage'
import { LibraryPage } from './pages/LibraryPage'
import { type ViewKey, pageMeta } from './data/navigation'
import './App.scss'

function App() {
  const [activeView, setActiveView] = useState<ViewKey>('library')
  const [activeInterviewId, setActiveInterviewId] = useState<string | null>(null)
  const currentPage = pageMeta[activeView]

  function openInterview(sessionId: string) {
    setActiveInterviewId(sessionId)
    setActiveView('interviews')
  }

  function renderContent() {
    if (activeView === 'upload') {
      return <UploadResumePage onUploaded={() => setActiveView('library')} />
    }

    if (activeView === 'library') {
      return (
        <LibraryPage
          onInterviewCreated={openInterview}
        />
      )
    }

    if (activeView === 'interviews') {
      return (
        <InterviewPage
          sessionId={activeInterviewId}
          onBackToLibrary={() => setActiveView('library')}
          onBackToKnowledge={() => setActiveView('knowledge')}
          onBackToRecords={() => setActiveInterviewId(null)}
          onSessionSelected={setActiveInterviewId}
        />
      )
    }

    if (activeView === 'knowledge') {
      return <KnowledgePage onOpenAssistant={() => setActiveView('assistant')} onInterviewCreated={openInterview} />
    }

    if (activeView === 'assistant') {
      return <AssistantPage onOpenKnowledge={() => setActiveView('knowledge')} onInterviewCreated={openInterview} />
    }

    return (
      <>
        <PageHeader
          title={currentPage.title}
          description={currentPage.description}
        />
        <Paper className="feature-placeholder">
          <Box>
            <Typography component="strong">{currentPage.title}功能还在规划中</Typography>
            <Typography component="span">我们先把上传简历和简历库跑通，再逐步接后端。</Typography>
          </Box>
        </Paper>
      </>
    )
  }

  return (
    <main className="app-shell">
      <Sidebar activeView={activeView} onViewChange={setActiveView} />
      <section className="content">
        {renderContent()}
      </section>
    </main>
  )
}

export default App
