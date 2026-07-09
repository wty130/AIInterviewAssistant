import { Box, Typography } from '@mui/material'
import { getEmptyResumeCopy } from '../utils/resume'

interface EmptyResumeStateProps {
  hasResumes: boolean
}

export function EmptyResumeState({ hasResumes }: EmptyResumeStateProps) {
  const copy = getEmptyResumeCopy(hasResumes)

  return (
    <Box className="empty-state">
      <Typography component="strong">{copy.title}</Typography>
      <Typography component="span">{copy.description}</Typography>
    </Box>
  )
}
