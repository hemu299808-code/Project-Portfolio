import { useEffect, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import Shell from '../components/Shell'
import { draftBrief, estimateCost, listProducts, startRun } from '../api'
import type { Brief, ProductOption } from '../types'
import { moneyCny, moneyUsd } from '../lib/format'

export default function NewRun() {
  const nav = useNavigate()
  const [question, setQuestion] = useState('帮我看看榨汁杯在美国亚马逊卖不卖得动')
  const [products, setProducts] = useState<ProductOption[]>([])
  const [brief, setBrief] = useState<Brief | null>(null)
  const [cost, setCost] = useState<{ cost_cny: number; minutes: number } | null>(null)
  const [busy, setBusy] = useState('')
  useEffect(() => { listProducts().then(setProducts) }, [])
  useEffect(() => {
    if (!brief) return
    estimateCost(brief.n_personas, brief.compare !== null).then(setCost)
  }, [brief])
  const makeBrief = () => { setBusy('brief'); draftBrief(question).then((b) => { setBrief(b); setBusy('') }) }
  const begin = () => { if (!brief) return; setBusy('start'); startRun(brief).then((r) => nav(`/runs/${r.run_id}`)) }
  return <Shell><div className="page-head"><div className="crumb">市场模拟 / 发起模拟</div><h1>发起模拟</h1><p>用一句话说明你想验证什么。现在使用假数据，不会调用大模型。</p></div>
    <section className="card form-card"><h2>你想知道什么？</h2><textarea value={question} onChange={(e) => setQuestion(e.target.value)} /><br /><br /><button className="primary" onClick={makeBrief} disabled={busy === 'brief'}>{busy === 'brief' ? '生成中…' : '生成简报'}</button></section>
    {brief && <section className="card form-card"><h2>模拟简报</h2><div className="form-grid"><label>商品<br /><select value={brief.product_id} onChange={(e) => setBrief({ ...brief, product_id: e.target.value })}>{products.map((p) => <option key={p.id} value={p.id}>{p.name}（{moneyUsd(p.price_usd)}）</option>)}</select></label><label>平台<br /><select value={brief.platform_id}><option value="amazon_us">亚马逊美国</option></select></label></div>
      <h3>这次要回答的问题</h3><ol className="question-list">{brief.questions.map((q) => <li key={q}>{q}</li>)}</ol>
      <h3>模拟人数</h3><div className="choice-row">{[10,20,50].map((n) => <button key={n} className={`choice ${brief.n_personas===n?'on':''}`} onClick={() => setBrief({ ...brief, n_personas:n })}>{n} 位</button>)}</div>
      <label><input type="checkbox" checked={brief.compare !== null} onChange={(e) => setBrief({ ...brief, compare:e.target.checked ? { field:'price_usd', to:29.99 } : null })} />同时做一组对照实验（降价到 $29.99）</label>
      <div className="card"><b>预计花费：</b>{cost ? moneyCny(cost.cost_cny) : '计算中…'} · <b>预计用时：</b>{cost ? `${cost.minutes} 分钟` : '计算中…'}</div>
      <button className="primary" onClick={begin} disabled={busy === 'start'}>{busy === 'start' ? '启动中…' : '开始模拟'}</button> <span className="chip">当前固定进入示例运行 pulppal-3</span></section>}
  </Shell>
}

