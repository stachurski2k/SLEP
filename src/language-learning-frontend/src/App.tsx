import { Toaster } from 'sonner'
import { AuthProvider } from './auth/AuthProvider'
import AppRoutes from './router/AppRoutes'
import { useAuth } from './auth/useAuth'

function Notifications() {
  const { account } = useAuth()
  return <Toaster richColors theme={account?.theme ?? 'dark'} position="top-right" />
}

function App() {
  return (
    <AuthProvider>
      <AppRoutes />
      <Notifications />
    </AuthProvider>
  )
}

export default App
