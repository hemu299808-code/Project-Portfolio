import { Navigate, Route, Routes } from 'react-router-dom'
import NewRun from './pages/NewRun'
import Overview from './pages/Overview'
import Buyers from './pages/Buyers'
import Report from './pages/Report'
import NotFound from './pages/NotFound'

export default function App() {
  return (
    <Routes>
      <Route path="/" element={<Navigate to="/runs/pulppal-3" replace />} />
      <Route path="/new" element={<NewRun />} />
      <Route path="/runs/:runId" element={<Overview />} />
      <Route path="/runs/:runId/buyers" element={<Buyers />} />
      <Route path="/runs/:runId/report" element={<Report />} />
      <Route path="*" element={<NotFound />} />
    </Routes>
  )
}
