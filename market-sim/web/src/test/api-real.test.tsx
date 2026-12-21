// @vitest-environment jsdom
// 真后端模式 + 假数据模式的 api.ts 行为测试，以及进度卡片组件测试。
// 防什么逐条写在各测试注释里。
import { render, screen } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { ProgressCard } from '../components/RunGate'

// 构造一个假的 fetch：按路径返回指定状态码和 JSON body。
function fakeFetch(handler: (path: string, init?: RequestInit) => { status: number; body: unknown }) {
  return vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
    const result = handler(String(input), init)
    return {
      ok: result.status < 400,
      status: result.status,
      json: async () => result.body,
    } as Response
  })
}

afterEach(() => {
  vi.unstubAllEnvs()
  vi.restoreAllMocks()
})

describe('假数据模式（默认）', () => {
  // 防的：改动 api.ts 时把锁定的假数据行为弄坏——e2e 和单元验收全靠它。
  it('mock 行为不变：示例 run 能取到，别的 id 抛 NotFoundError，完全不发 fetch', async () => {
    const fetchSpy = vi.fn()
    vi.stubGlobal('fetch', fetchSpy)
    const api = await import('../api')
    const run = await api.getRun('pulppal-3')
    expect(run.run_id).toBe('pulppal-3')
    await expect(api.getRun('别的')).rejects.toBeInstanceOf(api.NotFoundError)
    expect(fetchSpy).not.toHaveBeenCalled()
    expect(api.isMockMode).toBe(true)
  })
})

describe('真后端模式（VITE_USE_MOCK=false）', () => {
  async function importRealApi() {
    vi.resetModules()
    vi.stubEnv('VITE_USE_MOCK', 'false')
    return import('../api')
  }

  it('每个函数请求正确的路径', async () => {
    // 防的：路径写错（少 /api、拼错单复数）导致前端 404 却以为是后端没做。
    const seen: string[] = []
    vi.stubGlobal('fetch', fakeFetch((path) => {
      seen.push(path)
      if (path === '/api/tenant') return { status: 200, body: { id: 't', display_name: 'd', team_label: 'x' } }
      if (path === '/api/runs') return { status: 200, body: [] }
      if (path === '/api/products') return { status: 200, body: [] }
      if (path === '/api/briefs') return { status: 200, body: { product_id: 'p', platform_id: 'x', questions: [], n_personas: 20, compare: null } }
      return { status: 200, body: { run_id: 'r' } }
    }))
    const api = await importRealApi()
    expect(api.isMockMode).toBe(false)
    await api.getTenant()
    await api.listRuns()
    await api.listProducts()
    await api.draftBrief('问题')
    await api.startRun({ product_id: 'p', platform_id: 'x', questions: [], n_personas: 20, compare: null })
    expect(seen).toEqual(['/api/tenant', '/api/runs', '/api/products', '/api/briefs', '/api/runs'])
  })

  it('draftBrief 把问题放进请求体', async () => {
    let body = ''
    vi.stubGlobal('fetch', fakeFetch((path, init) => {
      body = String(init?.body ?? '')
      return { status: 200, body: { product_id: 'p', platform_id: 'x', questions: ['问'], n_personas: 20, compare: null } }
    }))
    const api = await importRealApi()
    await api.draftBrief('榨汁杯能卖吗')
    expect(JSON.parse(body)).toEqual({ question: '榨汁杯能卖吗' })
  })

  it('404 抛 NotFoundError', async () => {
    // 防的：前端把 404 当普通错误，404 页面出不来。
    vi.stubGlobal('fetch', fakeFetch(() => ({ status: 404, body: { detail: '找不到这次运行' } })))
    const api = await importRealApi()
    await expect(api.getRun('run-x')).rejects.toBeInstanceOf(api.NotFoundError)
  })

  it('409 抛 RunNotReadyError 并带上状态', async () => {
    // 防的：进行中的运行被当成加载失败，进度页出不来。
    vi.stubGlobal('fetch', fakeFetch((path) => {
      if (path.endsWith('/status')) {
        return { status: 200, body: { run_id: 'run-x', status: 'running', progress: { done: 3, total: 10 }, error: null } }
      }
      return { status: 409, body: { detail: '模拟还在进行中' } }
    }))
    const api = await importRealApi()
    const error = await api.getRun('run-x').catch((e: unknown) => e)
    expect(error).toBeInstanceOf(api.RunNotReadyError)
    expect((error as InstanceType<typeof api.RunNotReadyError>).runStatus).toBe('running')
  })

  it('后端的中文 detail 透传为错误消息', async () => {
    // 防的：中文错误被吞掉，用户只看到英文 status code。
    vi.stubGlobal('fetch', fakeFetch(() => ({ status: 400, body: { detail: '对照实验暂未开放' } })))
    const api = await importRealApi()
    await expect(api.listRuns()).rejects.toThrow('对照实验暂未开放')
  })
})

describe('进度卡片', () => {
  it('渲染 done/total 和百分比', () => {
    // 防的：进度数字显示错（比如分子分母写反）。
    render(<ProgressCard progress={{ done: 7, total: 20 }} />)
    expect(screen.getByText(/7 \/ 20/)).toBeTruthy()
    expect(screen.getByText(/35%/)).toBeTruthy()
    expect(screen.getByRole('progressbar').getAttribute('aria-valuenow')).toBe('35')
  })

  it('total 为 0 时不崩（NaN 防护）', () => {
    render(<ProgressCard progress={{ done: 0, total: 0 }} />)
    expect(screen.getByText(/0%/)).toBeTruthy()
  })
})
