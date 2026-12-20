import type { Brief, ProductOption, RunSummary, SimulationRunView } from './types'
import runData from './mock/run_pulppal_3.json'
import runsData from './mock/runs.json'

export class NotFoundError extends Error {
  constructor(id: string) {
    super(`找不到运行 ${id}`)
    this.name = 'NotFoundError'
  }
}

// 现在所有函数都读本地假数据；以后接后端时，只改这个文件，页面不用改。
function delay<T>(value: T): Promise<T> {
  const ms = 300 + Math.floor(Math.random() * 301)
  return new Promise((resolve) => window.setTimeout(() => resolve(value), ms))
}

export function listRuns(): Promise<RunSummary[]> {
  return delay(runsData as RunSummary[])
}

export function getRun(runId: string): Promise<SimulationRunView> {
  if (runId !== 'pulppal-3') return Promise.reject(new NotFoundError(runId))
  return delay(runData as SimulationRunView)
}

export function listProducts(): Promise<ProductOption[]> {
  return delay([
    { id: 'pulppal-juicer', name: 'PulpPal 便携榨汁杯', price_usd: 39.99 },
    { id: 'travel-blender', name: '旅行迷你搅拌杯', price_usd: 29.99 },
    { id: 'pet-water-bottle', name: '宠物外出水杯', price_usd: 19.99 },
  ])
}

export function draftBrief(question: string): Promise<Brief> {
  void question
  return delay({
    product_id: 'pulppal-juicer',
    platform_id: 'amazon_us',
    questions: ['买家会在哪个环节离开？', '最大的顾虑是什么？', '先改产品还是先改 listing？'],
    n_personas: 20,
    compare: null,
  })
}

export function estimateCost(n: number, withCompare: boolean): Promise<{ cost_cny: number; minutes: number }> {
  const groups = withCompare ? 2 : 1
  return delay({ cost_cny: Number((n * 0.021 * groups).toFixed(2)), minutes: Math.ceil((n / 10) * 2 * groups) })
}

export function startRun(brief: Brief): Promise<{ run_id: string }> {
  void brief
  return delay({ run_id: 'pulppal-3' })
}
