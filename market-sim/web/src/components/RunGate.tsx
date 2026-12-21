import type { ReactNode } from 'react'
import { Link } from 'react-router-dom'
import { NotFoundContent } from '../pages/NotFound'

type GateState = {
  status: string
  error: Error | null
  notFound: boolean
  progress: { done: number; total: number } | null
  retry: () => void
}

// 模拟进行中的进度卡片。设计稿里没有这一屏（假数据时代不需要），
// 样式从简：卡片 + 进度条 + 百分比，颜色用现有 CSS 变量。
export function ProgressCard({ progress }: { progress: { done: number; total: number } }) {
  const percentValue = progress.total > 0 ? Math.round((progress.done / progress.total) * 100) : 0
  return (
    <div className="card" data-testid="run-progress" style={{ marginTop: '24px' }}>
      <h2>正在模拟买家</h2>
      <p>
        已完成 {progress.done} / {progress.total} 位（{percentValue}%）。模拟完成后页面会自动显示结果，不用刷新。
      </p>
      <div className="bar" role="progressbar" aria-valuenow={percentValue} aria-valuemin={0} aria-valuemax={100}>
        <i style={{ width: `${percentValue}%` }} />
      </div>
    </div>
  )
}

export default function RunGate({ state, children }: { state: GateState; children: ReactNode }) {
  if (state.status === 'loading') return <div className="loading">加载中…</div>
  if (state.status === 'pending' && state.progress) return <ProgressCard progress={state.progress} />
  if (state.status === 'error') {
    if (state.notFound) return <NotFoundContent />
    return (
      <div className="error-box">
        加载失败{state.error?.message ? `：${state.error.message}` : ''}
        <br />
        <button className="secondary" onClick={state.retry}>重试</button>{' '}
        <Link className="ghost" to="/new">重新发起</Link>
      </div>
    )
  }
  return children
}
