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

// Data collector runs next to this app (docker-compose.yml, HTTPS port 3444).
export const dataCollectorUrl = `https://${window.location.hostname}:3444/`

export function getLessonPath(lessonId: string) {
  return `/lessons/${lessonId}`
}
