export type ViewKey = 'upload' | 'library' | 'interviews' | 'knowledge' | 'assistant'

export type NavIconName = 'upload' | 'files' | 'users' | 'database' | 'chat'

export interface NavItem {
  key: ViewKey
  label: string
  desc: string
  icon: NavIconName
}

export interface MenuGroup {
  title: string
  items: NavItem[]
}

export const menuGroups: MenuGroup[] = [
  {
    title: '简历与面试',
    items: [
      { key: 'upload', label: '上传简历', desc: 'AI 分析简历', icon: 'upload' },
      { key: 'library', label: '简历库', desc: '管理所有简历', icon: 'files' },
      { key: 'interviews', label: '模拟面试', desc: '专项面试与记录', icon: 'users' },
    ],
  },
  {
    title: '知识库',
    items: [
      { key: 'knowledge', label: '知识库管理', desc: '管理知识文档', icon: 'database' },
      { key: 'assistant', label: '问答助手', desc: '基于知识库问答', icon: 'chat' },
    ],
  },
]
