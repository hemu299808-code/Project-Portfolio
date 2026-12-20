import { useCallback, useEffect, useState } from 'react'
import { getRun, NotFoundError } from '../api'
import type { SimulationRunView } from '../types'

type RunState =
  | { status: 'loading'; run: null; error: null; notFound: boolean }
  | { status: 'error'; run: null; error: Error; notFound: boolean }
  | { status: 'ready'; run: SimulationRunView; error: null; notFound: boolean }

export function useRun(runId: string | undefined) {
  const [state, setState] = useState<RunState>({ status: 'loading', run: null, error: null, notFound: false })
  const load = useCallback(() => {
    setState({ status: 'loading', run: null, error: null, notFound: false })
    getRun(runId || '')
      .then((run) => setState({ status: 'ready', run, error: null, notFound: false }))
      .catch((error: Error) => setState({ status: 'error', run: null, error, notFound: error instanceof NotFoundError }))
  }, [runId])
  // 这里需要在 runId 变化时重新进入加载状态；真正的数据更新仍发生在 Promise 回调里。
  // eslint-disable-next-line react-hooks/set-state-in-effect
  useEffect(() => { load() }, [load])
  return { ...state, retry: load }
}
