import { useEffect, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import Shell from '../components/Shell'
import { draftBrief, listProducts, startRun } from '../api'
import type { Brief, ProductOption } from '../types'
import { estimate } from '../lib/estimate'
import { formatCny } from '../lib/format'

const PERSONA_OPTIONS: { count: number; label: string }[] = [
  { count: 10, label: '10 位' },
  { count: 20, label: '20 位（推荐）' },
  { count: 50, label: '50 位' },
]

export default function NewRun() {
  const navigate = useNavigate()
  const [question, setQuestion] = useState('帮我看看榨汁杯在美国亚马逊卖不卖得动')
  const [products, setProducts] = useState<ProductOption[]>([])
  const [brief, setBrief] = useState<Brief | null>(null)
  const [nPersonas, setNPersonas] = useState(20)
  const [withCompare, setWithCompare] = useState(true)
  const [busy, setBusy] = useState<'brief' | 'start' | ''>('')
  const [error, setError] = useState('')

  useEffect(() => {
    listProducts().then(setProducts).catch(() => setProducts([]))
  }, [])

  const makeBrief = async () => {
    setBusy('brief')
    setError('')
    try {
      const productsPromise = products.length > 0 ? Promise.resolve(products) : listProducts()
      const [nextBrief, nextProducts] = await Promise.all([draftBrief(question), productsPromise])
      setProducts(nextProducts)
      setBrief(nextBrief)
      setNPersonas(nextBrief.n_personas)
      setWithCompare(nextBrief.compare !== null)
    } catch {
      setError('简报生成失败，请重试。')
    } finally {
      setBusy('')
    }
  }

  const begin = async () => {
    if (!brief) return
    setBusy('start')
    setError('')
    try {
      const result = await startRun({
        ...brief,
        n_personas: nPersonas,
        compare: withCompare ? brief.compare : null,
      })
      navigate(`/runs/${result.run_id}`)
    } catch {
      setError('启动失败，请重试。')
      setBusy('')
    }
  }

  const product = products.find((item) => item.id === brief?.product_id) || products[0]
  const cost = estimate(nPersonas, withCompare)

  return (
    <Shell>
      <div className="page-head">
        <div className="crumb">market-sim / 发起模拟</div>
        <h1>发起模拟</h1>
        <p>用一句话说明你想验证什么。现在使用假数据，不会调用大模型。</p>
      </div>

      <section className="card form-card">
        <label className="field-label" htmlFor="question">你的问题</label>
        <textarea id="question" value={question} onChange={(event) => setQuestion(event.target.value)} />
        <div className="form-actions">
          <button className="primary" onClick={makeBrief} disabled={busy === 'brief'}>
            {busy === 'brief' ? '生成中…' : '生成简报'}
          </button>
        </div>
        {error && <p className="form-error">{error}</p>}
      </section>

      {brief && (
        <section className="card form-card" data-testid="brief">
          <h2>模拟简报</h2>
          <div className="brief-grid">
            <div>
              <span className="hint">商品</span>
              <b>{product?.name}</b>
              <p className="hint">售价 ${product?.price_usd}</p>
            </div>
            <div>
              <span className="hint">平台</span>
              <b>亚马逊美国</b>
              <p className="hint">搜索结果 → 详情页 → 评价区 → 物流与退货 → 结账</p>
            </div>
          </div>

          <h3>这次要回答的问题</h3>
          <ol className="question-list">
            {brief.questions.map((item) => <li key={item}>{item}</li>)}
          </ol>

          <h3>模拟人数</h3>
          <div className="choice-row">
            {PERSONA_OPTIONS.map((option) => (
              <button
                key={option.count}
                type="button"
                className={`choice ${nPersonas === option.count ? 'on' : ''}`}
                aria-pressed={nPersonas === option.count}
                onClick={() => setNPersonas(option.count)}
              >
                {option.label}
              </button>
            ))}
          </div>

          <div className="check-row">
            <input id="with-compare" type="checkbox" checked={withCompare} onChange={(event) => setWithCompare(event.target.checked)} />
            <label htmlFor="with-compare">同时做一组对照实验</label>
          </div>

          <div className="estimate-box" data-testid="estimate">{formatCny(cost.cost_cny)} · 约 {cost.minutes} 分钟</div>
          <button className="primary" onClick={begin} disabled={busy === 'start'}>
            {busy === 'start' ? '启动中…' : '开始模拟'}
          </button>
        </section>
      )}
    </Shell>
  )
}
