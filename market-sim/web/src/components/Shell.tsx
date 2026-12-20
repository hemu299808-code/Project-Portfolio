import { useEffect, useState, type ReactNode } from 'react'
import { Link, NavLink, useParams } from 'react-router-dom'
import { getTenant, listRuns } from '../api'
import type { RunSummary, Tenant } from '../types'

export function SampleTag() {
  return <span className="sample-tag">示例数据</span>
}

export function DisabledFutureButtons() {
  return <>
    <button className="secondary" disabled title="接入后端后可用">导出 Markdown</button>
    <button className="secondary" disabled title="接入后端后可用">发送到飞书</button>
  </>
}

export default function Shell({ children }: { children: ReactNode }) {
  const { runId = 'pulppal-3' } = useParams()
  const [runs, setRuns] = useState<RunSummary[]>([])
  const [tenant, setTenant] = useState<Tenant | null>(null)
  const [runsFailed, setRunsFailed] = useState(false)
  const [tenantFailed, setTenantFailed] = useState(false)
  useEffect(() => {
    listRuns().then(setRuns).catch(() => setRunsFailed(true))
    getTenant().then(setTenant).catch(() => setTenantFailed(true))
  }, [])
  const navClass = ({ isActive }: { isActive: boolean }) => `side-link ${isActive ? 'active' : ''}`
  return (
    <div className="app-shell">
      <aside className="sidebar">
        <Link to="/runs/pulppal-3" className="brand">
          <span className="brand-mark" aria-hidden="true">M</span>
          <span><b>market-sim</b><small>{tenant ? `${tenant.display_name} · ${tenant.team_label}` : tenantFailed ? '租户信息加载失败' : '加载中…'}</small></span>
        </Link>
        <Link to="/new" className="primary side-action">发起模拟</Link>
        <div className="side-section">本次模拟</div>
        <nav className="side-nav" aria-label="本次模拟">
          <NavLink to={`/runs/${runId}`} end className={navClass}>总览</NavLink>
          <NavLink to={`/runs/${runId}/buyers`} className={navClass}>模拟买家 20</NavLink>
          <NavLink to={`/runs/${runId}/report`} className={navClass}>建议报告</NavLink>
        </nav>
        <div className="side-section">最近运行</div>
        <div className="recent-list">
          {runs.map((run) => <Link key={run.run_id} to={run.href} className="recent-item"><b>{run.title}</b><span>{run.subtitle}</span></Link>)}
          {runsFailed && <div className="hint recent-error">最近运行加载失败</div>}
        </div>
      </aside>
      <main className="content">{children}</main>
    </div>
  )
}
