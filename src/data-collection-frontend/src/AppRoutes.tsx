import { Navigate, Route, Routes } from 'react-router'
import DatasetVideosPage from './pages/DatasetVideosPage'
import DatasetsPage from './pages/DatasetsPage'
import ExportsPage from './pages/ExportsPage'
import UnassignedVideosPage from './pages/UnassignedVideosPage'
import GestureClassesPage from './pages/GestureClassesPage'
import GestureTypesPage from './pages/GestureTypesPage'
import RecordVideoPage from './pages/RecordVideoPage'
import { routes } from './routes'
import EditorPage from './pages/EditorPage'
import UsersPage from './pages/UsersPage'
import { useAuth } from './auth'

export default function AppRoutes() {
  const { isAdmin } = useAuth()

  return (
    <Routes>
      <Route index element={<EditorPage />} />
      <Route path={routes.datasets.slice(1)} element={<DatasetsPage />} />
      <Route
        path={routes.gestureClasses.slice(1)}
        element={<GestureClassesPage />}
      />
      <Route
        path={routes.gestureTypes.slice(1)}
        element={<GestureTypesPage />}
      />
      <Route path={routes.exports.slice(1)} element={<ExportsPage />} />
      <Route
        path={routes.unassignedVideos.slice(1)}
        element={<UnassignedVideosPage />}
      />
      <Route
        path={routes.datasetVideos.slice(1)}
        element={<DatasetVideosPage />}
      />
      <Route
        path={routes.datasetRecord.slice(1)}
        element={<RecordVideoPage />}
      />
      {isAdmin ? <Route path={routes.users.slice(1)} element={<UsersPage />} /> : null}
      <Route path="*" element={<Navigate replace to={routes.editor} />} />
    </Routes>
  )
}
