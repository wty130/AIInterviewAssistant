import type { SvgIconComponent } from '@mui/icons-material'
import AutoAwesomeRoundedIcon from '@mui/icons-material/AutoAwesomeRounded'
import ChatBubbleOutlineRoundedIcon from '@mui/icons-material/ChatBubbleOutlineRounded'
import ContentCopyRoundedIcon from '@mui/icons-material/ContentCopyRounded'
import GroupsRoundedIcon from '@mui/icons-material/GroupsRounded'
import KeyboardArrowRightRoundedIcon from '@mui/icons-material/KeyboardArrowRightRounded'
import StorageRoundedIcon from '@mui/icons-material/StorageRounded'
import UploadRoundedIcon from '@mui/icons-material/UploadRounded'
import { Box, ButtonBase, Stack, Typography } from '@mui/material'
import { menuGroups, type NavIconName, type ViewKey } from '../data/navigation'

const navIcons: Record<NavIconName, SvgIconComponent> = {
  upload: UploadRoundedIcon,
  files: ContentCopyRoundedIcon,
  users: GroupsRoundedIcon,
  database: StorageRoundedIcon,
  chat: ChatBubbleOutlineRoundedIcon,
}

interface SidebarProps {
  activeView: ViewKey
  onViewChange: (view: ViewKey) => void
}

export function Sidebar({ activeView, onViewChange }: SidebarProps) {
  return (
    <Box component="aside" className="sidebar" aria-label="主导航">
      <Box component="a" className="brand" href="/" aria-label="AI Interview 首页">
        <Box className="brand-mark">
          <AutoAwesomeRoundedIcon fontSize="medium" />
        </Box>
        <Box>
          <Typography component="strong">AI Interview</Typography>
          <Typography component="small">智能面试助手</Typography>
        </Box>
      </Box>

      <Box component="nav" className="nav-groups">
        {menuGroups.map((group) => (
          <Box component="section" className="nav-group" key={group.title}>
            <Typography className="nav-title">{group.title}</Typography>
            <Stack className="nav-items">
              {group.items.map((item) => {
                const NavIcon = navIcons[item.icon]
                const isActive = activeView === item.key

                return (
                  <ButtonBase
                    className={`nav-item ${isActive ? 'active' : ''}`}
                    key={item.key}
                    aria-current={isActive ? 'page' : undefined}
                    onClick={() => onViewChange(item.key)}
                  >
                    <Box className="nav-icon">
                      <NavIcon fontSize="small" />
                    </Box>
                    <Box className="nav-copy">
                      <Typography component="strong">{item.label}</Typography>
                      <Typography component="small">{item.desc}</Typography>
                    </Box>
                    {isActive && (
                      <Box className="nav-arrow">
                        <KeyboardArrowRightRoundedIcon fontSize="small" />
                      </Box>
                    )}
                  </ButtonBase>
                )
              })}
            </Stack>
          </Box>
        ))}
      </Box>
    </Box>
  )
}
