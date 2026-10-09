import { Component, type ErrorInfo, type ReactNode } from 'react'
import { Alert, Box, Button } from '@mui/material'

interface ErrorBoundaryProps {
  children: ReactNode
  /** When this value changes (e.g. the user switches page), the boundary clears its error. */
  resetKey?: unknown
}

interface ErrorBoundaryState {
  error: Error | null
  resetKey: unknown
}

/**
 * Keeps a crash in one page (or a page chunk that failed to load) from blanking the whole app;
 * the sidebar stays usable and switching page recovers.
 */
export class ErrorBoundary extends Component<ErrorBoundaryProps, ErrorBoundaryState> {
  state: ErrorBoundaryState = { error: null, resetKey: this.props.resetKey }

  static getDerivedStateFromError(error: Error): Partial<ErrorBoundaryState> {
    return { error }
  }

  static getDerivedStateFromProps(props: ErrorBoundaryProps, state: ErrorBoundaryState): Partial<ErrorBoundaryState> | null {
    if (props.resetKey !== state.resetKey) {
      return { error: null, resetKey: props.resetKey }
    }
    return null
  }

  componentDidCatch(error: Error, info: ErrorInfo) {
    console.error('Page crashed', error, info.componentStack)
  }

  render() {
    if (!this.state.error) {
      return this.props.children
    }
    return (
      <Box className="page-error">
        <Alert
          severity="error"
          action={
            <Button color="inherit" size="small" onClick={() => window.location.reload()}>
              重新加载
            </Button>
          }
        >
          页面出错了：{this.state.error.message || '未知错误'}
        </Alert>
      </Box>
    )
  }
}
