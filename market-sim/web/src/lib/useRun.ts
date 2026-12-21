import { useCallback, useEffect, useRef, useState } from 'react'
import { getRun, getRunStatus, NotFoundError, RunNotReadyError } from '../api'
import type { SimulationRunView } from '../types'

export type RunState =
  | { status: 'loading'; run: null; error: null; notFound: boolean; progress: null }
  | { status: 'pending'; run: null; error: null; notFound: boolean; progress: { done: number; total: number } }
  | { status: 'error'; run: null; error: Error; notFound: boolean; progress: null }
  | { status: 'ready'; run: SimulationRunView; error: null; notFound: boolean; progress: null }

// 真后端模式下，模拟要跑几十秒甚至几分钟。这个 hook 负责：
// getRun 说「还没好」（RunNotReadyError）时，每 2 秒轮询一次 status 接口，
// 完成了自动加载完整数据，失败了显示中文错误。假数据模式永远一次成功，走不到轮询。
export function useRun(runId: string | undefined) {
  const [state, setState] = useState<RunState>({ status: 'loading', run: null, error: null, notFound: false, progress: null })
  const timerRef = useRef<number | null>(null)

  const clearTimer = useCallback(() => {
    if (timerRef.current !== null) {
      window.clearTimeout(timerRef.current)
      timerRef.current = null
    }
  }, [])

  const load = useCallback(() => {
    clearTimer()
    setState({ status: 'loading', run: null, error: null, notFound: false, progress: null })

    // 两个函数互相调用（完成后重新加载、没好继续轮询），
    // 用函数声明而不是箭头函数：声明会提升，不存在「先用后声明」的问题。
    function fetchRun() {
      getRun(runId || '')
        .then((run) => setState({ status: 'ready', run, error: null, notFound: false, progress: null }))
        .catch((error: Error) => {
          if (error instanceof RunNotReadyError) {
            setState({ status: 'pending', run: null, error: null, notFound: false, progress: { done: 0, total: 0 } })
            pollStatus()
            return
          }
          setState({ status: 'error', run: null, error, notFound: error instanceof NotFoundError, progress: null })
        })
    }

    function pollStatus() {
      getRunStatus(runId || '')
        .then((status) => {
          if (status.status === 'completed') {
            fetchRun()
          } else if (status.status === 'failed') {
            clearTimer()
            setState({
              status: 'error',
              run: null,
              error: new Error(status.error || '这次模拟失败了'),
              notFound: false,
              progress: null,
            })
          } else {
            setState({ status: 'pending', run: null, error: null, notFound: false, progress: status.progress })
            timerRef.current = window.setTimeout(pollStatus, 2000)
          }
        })
        .catch(() => {
          // 轮询失败多半是网络抖动，2 秒后再试，不要把页面卡在错误上。
          timerRef.current = window.setTimeout(pollStatus, 2000)
        })
    }

    fetchRun()
  }, [runId, clearTimer])

  // 这里需要在 runId 变化时重新进入加载状态；真正的数据更新仍发生在 Promise 回调里。
  useEffect(() => {
    // eslint-disable-next-line react-hooks/set-state-in-effect
    load()
    return clearTimer
  }, [load, clearTimer])
  return { ...state, retry: load }
}
