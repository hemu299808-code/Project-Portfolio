import type { Brief, ProductOption, RunSummary, SimulationRunView, Tenant } from './types'
import runData from './mock/run_pulppal_3.json'
import runsData from './mock/runs.json'
import productsData from './mock/products.json'
import tenantData from './mock/tenant.json'
import briefData from './mock/brief.json'

// 两种模式：
// - 假数据模式（默认）：读 mock/ 里的标准示例数据，锁定验收测试跑的就是它。
// - 真后端模式：VITE_USE_MOCK=false 时，请求 FastAPI 的 /api 接口。
// 默认必须是假数据模式——锁定的 e2e 测试断言「导出 Markdown」按钮是灰的，
// 这在假数据模式下是正确行为（没有后端可接）。
const USE_MOCK = import.meta.env.VITE_USE_MOCK !== 'false'

export const isMockMode = USE_MOCK

export class NotFoundError extends Error {
  constructor(id: string) {
    super(`找不到运行 ${id}`)
    this.name = 'NotFoundError'
  }
}

export class RunNotReadyError extends Error {
  runStatus: string
  constructor(id: string, runStatus: string, message: string) {
    super(message || `运行 ${id} 还没有完成`)
    this.name = 'RunNotReadyError'
    this.runStatus = runStatus
  }
}

export interface RunStatus {
  run_id: string
  status: 'queued' | 'running' | 'completed' | 'failed'
  progress: { done: number; total: number }
  error: string | null
}

// ---------- 假数据模式 ----------

// 统一加一点点延迟，让页面从现在开始就练习处理“加载中”。
async function delay<T>(value: T): Promise<T> {
  const ms = 300 + Math.floor(Math.random() * 301)
  await new Promise((resolve) => window.setTimeout(resolve, ms))
  return structuredClone(value)
}

// ---------- 真后端模式 ----------

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetch(path, {
    headers: { 'Content-Type': 'application/json' },
    ...init,
  })
  if (!response.ok) {
    let detail = `请求失败（${response.status}）`
    try {
      const body = await response.json()
      if (typeof body.detail === 'string') detail = body.detail
    } catch {
      // 响应不是 JSON 时就用默认文案
    }
    const error = new Error(detail)
    ;(error as Error & { status?: number }).status = response.status
    throw error
  }
  return response.json() as Promise<T>
}

// ---------- 对外函数：两个模式共用同一组签名 ----------

export function getTenant(): Promise<Tenant> {
  if (USE_MOCK) return delay(tenantData as Tenant)
  return request<Tenant>('/api/tenant')
}

export function listRuns(): Promise<RunSummary[]> {
  if (USE_MOCK) return delay(runsData as RunSummary[])
  return request<RunSummary[]>('/api/runs')
}

export function listProducts(): Promise<ProductOption[]> {
  if (USE_MOCK) return delay(productsData as ProductOption[])
  return request<ProductOption[]>('/api/products')
}

export function draftBrief(question: string): Promise<Brief> {
  if (USE_MOCK) { void question; return delay(briefData as Brief) }
  return request<Brief>('/api/briefs', { method: 'POST', body: JSON.stringify({ question }) })
}

export function startRun(brief: Brief): Promise<{ run_id: string }> {
  if (USE_MOCK) { void brief; return delay({ run_id: 'pulppal-3' }) }
  return request<{ run_id: string }>('/api/runs', { method: 'POST', body: JSON.stringify(brief) })
}

export function getRun(runId: string): Promise<SimulationRunView> {
  if (USE_MOCK) {
    if (runId !== 'pulppal-3') return Promise.reject(new NotFoundError(runId))
    return delay(runData as SimulationRunView)
  }
  return request<SimulationRunView>(`/api/runs/${runId}`).catch(async (error) => {
    const status = (error as Error & { status?: number }).status
    if (status === 404) throw new NotFoundError(runId)
    if (status === 409) {
      // 409 表示还没跑完（queued/running/failed），把状态带给页面去显示进度。
      const runStatus = await getRunStatus(runId).catch(() => null)
      throw new RunNotReadyError(runId, runStatus?.status ?? 'running', error.message)
    }
    throw error
  })
}

export function getRunStatus(runId: string): Promise<RunStatus> {
  // 只有真后端模式用得到；假数据模式没有「进行中」的概念。
  return request<RunStatus>(`/api/runs/${runId}/status`)
}
