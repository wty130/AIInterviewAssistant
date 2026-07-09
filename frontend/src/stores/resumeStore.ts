import { atom } from 'nanostores'

import type { Resume } from '../types/resume'

export const $resumes = atom<Resume[]>([])

export function setResumeList(resumes: Resume[]) {
  $resumes.set(resumes)
}

export function removeResumeFromStore(resumeId: string) {
  $resumes.set($resumes.get().filter((resume) => resume.id !== resumeId))
}

export function updateResumeInStore(resumeId: string, patch: Partial<Resume>) {
  $resumes.set(
    $resumes.get().map((resume) => (
      resume.id === resumeId ? { ...resume, ...patch } : resume
    )),
  )
}
