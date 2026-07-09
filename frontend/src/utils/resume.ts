import type { ScoreTone } from '../types/resume'

interface EmptyResumeCopy {
  title: string
  description: string
}

export function getScoreTone(score: number): ScoreTone {
  if (score >= 80) return 'good'
  if (score >= 70) return 'warn'
  return 'danger'
}

export function formatUploadDate(value: string): string {
  const date = new Date(value)

  if (Number.isNaN(date.getTime())) {
    return '-'
  }

  const year = date.getFullYear()
  const month = String(date.getMonth() + 1).padStart(2, '0')
  const day = String(date.getDate()).padStart(2, '0')
  return `${year}/${month}/${day}`
}

export function getEmptyResumeCopy(hasResumes: boolean): EmptyResumeCopy {
  if (hasResumes) {
    return {
      title: '没有找到匹配的简历',
      description: '换个关键词试试。',
    }
  }

  return {
    title: '暂无简历',
    description: '上传成功后的简历会显示在这里。',
  }
}
