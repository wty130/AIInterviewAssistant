import DeleteOutlineRoundedIcon from '@mui/icons-material/DeleteOutlineRounded'
import {
  Box,
  Button,
  CircularProgress,
  Dialog,
  DialogActions,
  DialogContent,
  DialogTitle,
  Typography,
} from '@mui/material'
import type { Resume } from '../types/resume'

interface DeleteResumeDialogProps {
  resume: Resume | null
  isDeleting: boolean
  onClose: () => void
  onConfirm: () => void | Promise<void>
}

export function DeleteResumeDialog({
  resume,
  isDeleting,
  onClose,
  onConfirm,
}: DeleteResumeDialogProps) {
  const isOpen = Boolean(resume)

  return (
    <Dialog
      className="delete-resume-dialog"
      open={isOpen}
      onClose={isDeleting ? undefined : onClose}
      maxWidth="xs"
      fullWidth
    >
      <DialogTitle>
        <Box className="delete-dialog-title">
          <Box className="delete-dialog-icon">
            <DeleteOutlineRoundedIcon />
          </Box>
          <Typography component="span">删除简历</Typography>
        </Box>
      </DialogTitle>
      <DialogContent>
        <Typography component="p" className="delete-dialog-copy">
          确定删除「{resume?.name || '这份简历'}」吗？删除后会同时移除后端记录和本地文件。
        </Typography>
      </DialogContent>
      <DialogActions>
        <Button disabled={isDeleting} onClick={onClose}>
          取消
        </Button>
        <Button
          color="error"
          disabled={isDeleting}
          onClick={onConfirm}
          startIcon={isDeleting ? <CircularProgress color="inherit" size={16} /> : undefined}
          variant="contained"
        >
          {isDeleting ? '删除中' : '确认删除'}
        </Button>
      </DialogActions>
    </Dialog>
  )
}
