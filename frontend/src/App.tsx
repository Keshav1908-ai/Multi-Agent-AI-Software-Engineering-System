import { Link, Route, Routes } from 'react-router-dom'
import { AppShell } from './components/AppShell'
import { DashboardPage } from './pages/DashboardPage'
import { NewProjectPage } from './pages/NewProjectPage'
import { WorkflowPage } from './pages/WorkflowPage'

export default function App() {
  return (
    <Routes>
      <Route element={<AppShell />}>
        <Route index element={<DashboardPage />} />
        <Route path="new" element={<NewProjectPage />} />
        <Route path="workflows/:id" element={<WorkflowPage />} />
        <Route
          path="*"
          element={
            <div className="mx-auto max-w-xl py-16">
              <h1 className="text-2xl font-bold">Page not found</h1>
              <Link to="/" className="btn btn-quiet mt-6">
                Back to workflows
              </Link>
            </div>
          }
        />
      </Route>
    </Routes>
  )
}
