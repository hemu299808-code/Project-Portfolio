import type { ReactNode } from 'react'
import { NotFoundContent } from '../pages/NotFound'

export default function RunGate({ state, children }: { state: { status: string; error: Error | null; notFound: boolean; retry: () => void }, children: ReactNode }) {
  if (state.status === 'loading') return <div className="loading">加载中…</div>
  if (state.status === 'error') {
    if (state.notFound) return <NotFoundContent />
    return <div className="error-box">加载失败<br /><button className="secondary" onClick={state.retry}>重试</button></div>
  }
  return children
}
