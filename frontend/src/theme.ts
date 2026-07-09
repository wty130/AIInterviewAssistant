import { createTheme } from '@mui/material/styles'

export const appTheme = createTheme({
  palette: {
    mode: 'light',
    primary: {
      main: '#635bff',
      light: '#edf1ff',
      dark: '#4f46e5',
    },
    success: {
      main: '#10bd7b',
      light: '#e9fff4',
    },
    warning: {
      main: '#ff970b',
    },
    error: {
      main: '#ff3042',
    },
    text: {
      primary: '#1e293b',
      secondary: '#7d8fa8',
    },
    background: {
      default: '#f3f6fc',
      paper: '#ffffff',
    },
  },
  typography: {
    fontFamily:
      'Inter, "PingFang SC", "Microsoft YaHei", "Segoe UI", system-ui, sans-serif',
    h1: {
      fontSize: 51,
      fontWeight: 900,
      lineHeight: 1.12,
      letterSpacing: 0,
    },
    button: {
      textTransform: 'none',
    },
  },
  shape: {
    borderRadius: 12,
  },
  components: {
    MuiCssBaseline: {
      styleOverrides: {
        body: {
          minWidth: 320,
          backgroundColor: '#f3f6fc',
        },
      },
    },
  },
})
