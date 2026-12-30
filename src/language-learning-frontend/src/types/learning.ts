export type ExerciseType = 'single' | 'sentence'
export type Difficulty = 'beginner' | 'intermediate' | 'advanced'
export type ContentStatus = 'draft' | 'published' | 'archived'

export type MediaAsset = {
  id?: string
  exerciseId?: string
  type: 'video' | 'image'
  url: string
}

export type ExerciseEntity = {
  id: string
  lessonId: string
  type: ExerciseType
  difficulty: Difficulty
  points: number
  content: string
  answer: string
  // Opis wykonania znaku; pusty, gdy admin go nie podał.
  instructions?: string
  media?: MediaAsset[]
}

export type ExerciseCreateInput = {
  type: ExerciseType
  difficulty: Difficulty
  points: number
  content: string
  answer: string
  instructions?: string
  media?: Array<{ type: 'video' | 'image'; url: string }>
}

export type ExerciseUpdateInput = {
  type: ExerciseType
  difficulty: Difficulty
  points: number
  content: string
  answer: string
  instructions?: string
  media?: Array<{ type: 'video' | 'image'; url: string }>
}

export type ValidationResultResponse = {
  isCorrect: boolean
  earnedPoints: number
  feedback: string
}

export type LessonEntity = {
  id: string
  unitId: string
  title: string
  description: string
  order: number
  status: ContentStatus
  exercises?: ExerciseEntity[]
}

export type LessonCreateInput = {
  title: string
  description?: string
  order?: number
}

export type LessonUpdateInput = {
  title: string
  description?: string
  order?: number
}

export type SignLanguage = 'pjm' | 'asl'

export type UnitEntity = {
  id: string
  title: string
  order: number
  language: SignLanguage
  lessons?: LessonEntity[]
}

export type UnitCreateInput = {
  title: string
  order?: number
  language?: SignLanguage
}

export type UnitUpdateInput = {
  title: string
  order?: number
  language?: SignLanguage
}

// Stan modelu jednego języka w model-service (GET /api/v1/models)
export type LanguageModel = {
  language: SignLanguage
  loaded: boolean
  num_classes: number
  faiss_size: number
  manifest: {
    encoder?: string
    index?: { source?: string; kind?: string }
    classes?: string[]
    published_at?: string
  } | null
}

export type PosesSource = 'model-service' | 'lessons.ts'

export type AvailablePosesResponse = {
  poses: string[]
  source: PosesSource
}
