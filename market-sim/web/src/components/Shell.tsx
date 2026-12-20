import { useEffect, useState, type ReactNode } from 'react'
import { Link, NavLink, useParams } from 'react-router-dom'
import { listRuns } from '../api'
import type { RunSummary } from '../types'

export function SampleTag() {
  return <span className="sample-tag">示例数据</span>
}

export default function Shell({ children }: { children: ReactNode }) {
  const { runId = 'pulppal-3' } = useParams()
  const [runs, setRuns] = useState<RunSummary[]>([])
  useEffect(() => { listRuns().then(setRuns).catch(() => setRuns([])) }, [])
  const navClass = ({ isActive }: { isActive: boolean }) => `side-link ${isActive ? 'active' : ''}`
  return (
    <div className="app-shell">
      <aside className="sidebar">
        <Link to="/runs/pulppal-3" className="brand"><span className="brand-mark">模</span><span>市场模拟助手<br /><small>demo_company</small></span></Link>
        <Link to="/new" className="primary side-action">发起模拟</Link>
        <div className="side-section">本次模拟</div>
        <nav className="side-nav">
          <NavLink to={`/runs/${runId}`} end className={navClass}>模拟总览</NavLink>
          <NavLink to={`/runs/${runId}/buyers`} className={navClass}>模拟买家</NavLink>
          <NavLink to={`/runs/${runId}/report`} className={navClass}>建议报告</NavLink>
        </nav>
        <div className="side-section">最近运行</div>
        <div className="recent-list">
          {runs.map((run) => <Link key={run.run_id} to={`/runs/${run.run_id}`} className="recent-item"><b>{run.title}</b><span>{run.subtitle}</span></Link>)}
        </div>
      </aside>
      <main className="content">{children}</main>
    </div>
  )
}
