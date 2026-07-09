import type { ChangeEvent } from 'react'
import SearchRoundedIcon from '@mui/icons-material/SearchRounded'
import { Box, InputAdornment, TextField, Typography } from '@mui/material'

interface PageHeaderProps {
  title: string
  description: string
  query?: string
  searchPlaceholder?: string
  onQueryChange?: (value: string) => void
}

export function PageHeader({
  title,
  description,
  query,
  searchPlaceholder = '搜索...',
  onQueryChange,
}: PageHeaderProps) {
  const showSearch = query !== undefined && onQueryChange !== undefined

  function handleQueryChange(event: ChangeEvent<HTMLInputElement>) {
    onQueryChange?.(event.target.value)
  }

  return (
    <Box component="header" className="page-header">
      <Box>
        <Typography component="h1" variant="h1">
          {title}
        </Typography>
        <Typography component="p">{description}</Typography>
      </Box>

      {showSearch && (
        <TextField
          className="search-box"
          type="search"
          value={query}
          onChange={handleQueryChange}
          placeholder={searchPlaceholder}
          aria-label={searchPlaceholder}
          variant="outlined"
          slotProps={{
            input: {
              startAdornment: (
                <InputAdornment position="start">
                  <SearchRoundedIcon />
                </InputAdornment>
              ),
            },
          }}
        />
      )}
    </Box>
  )
}
