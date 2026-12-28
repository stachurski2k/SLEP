import type { SignLanguage } from '../types/learning'

// Języki z modelem w model-service; ta sama lista co MODEL_SERVICE_LANGUAGES i SignLanguage w backendzie.
export const signLanguages: ReadonlyArray<{ value: SignLanguage; label: string }> = [
  { value: 'pjm', label: 'PJM (Polish Sign Language)' },
  { value: 'asl', label: 'ASL (American Sign Language)' },
]

export const signLanguageLabel = (language: SignLanguage) =>
  signLanguages.find((item) => item.value === language)?.label ?? language.toUpperCase()

// Lekcje wbudowane (data/lessons.ts) używają znaków ASL.
export const staticLessonLanguage: SignLanguage = 'asl'
