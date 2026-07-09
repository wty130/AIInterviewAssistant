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
      { key: 'interviews', label: '面试记录', desc: '查看面试历史', icon: 'users' },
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

export const pageMeta: Record<ViewKey, { title: string; description: string }> = {
  upload: {
    title: '上传简历',
    description: '上传 PDF、DOC、DOCX 或 TXT 简历，后续会接入解析和 AI 分析。',
  },
  library: {
    title: '简历库',
    description: '管理您已上传和分析过的所有简历及面试记录',
  },
  interviews: {
    title: '面试记录',
    description: '查看模拟面试历史、追问和复盘结果',
  },
  knowledge: {
    title: '知识库管理',
    description: '管理技术文档，后续用于知识库问答',
  },
  assistant: {
    title: '问答助手',
    description: '基于知识库进行问答，后续接入 RAG 能力',
  },
}
