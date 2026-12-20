import type { Brief, ProductOption, RunSummary, SimulationRunView, Tenant } from './types'
import runData from './mock/run_pulppal_3.json'
import runsData from './mock/runs.json'
import productsData from './mock/products.json'
import tenantData from './mock/tenant.json'
import briefData from './mock/brief.json'

export class NotFoundError extends Error {
  constructor(id: string) {
    super(`找不到运行 ${id}`)
    this.name = 'NotFoundError'
  }
}

// 统一加一点点延迟，让页面从现在开始就练习处理“加载中”。
async function delay<T>(value: T): Promise<T> {
  const ms = 300 + Math.floor(Math.random() * 301)
  await new Promise((resolve) => window.setTimeout(resolve, ms))
  return structuredClone(value)
}

export function getTenant(): Promise<Tenant> { return delay(tenantData as Tenant) }
export function listRuns(): Promise<RunSummary[]> { return delay(runsData as RunSummary[]) }
export function listProducts(): Promise<ProductOption[]> { return delay(productsData as ProductOption[]) }
export function draftBrief(question: string): Promise<Brief> { void question; return delay(briefData as Brief) }
export function startRun(brief: Brief): Promise<{ run_id: string }> { void brief; return delay({ run_id: 'pulppal-3' }) }

export function getRun(runId: string): Promise<SimulationRunView> {
  if (runId !== 'pulppal-3') return Promise.reject(new NotFoundError(runId))
  return delay(runData as SimulationRunView)
}
