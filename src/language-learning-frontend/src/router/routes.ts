export const routes = {
  login: '/login',
  register: '/register',
  lessons: '/lessons',
  playground: '/playground',
  lesson: '/lessons/:lessonId',
  statistics: '/statistics',
  settings: '/settings',
  admin: '/admin',
} as const

export function getLessonPath(lessonId: string) {
  return `/lessons/${lessonId}`
}
