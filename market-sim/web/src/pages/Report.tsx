import { Link, useParams, useSearchParams } from 'react-router-dom'
import Shell, { SampleTag } from '../components/Shell'
import RunGate from '../components/RunGate'
import { useRun } from '../lib/useRun'
import { percent, priorityLabel } from '../lib/format'
import type { Recommendation, SimulationRunView } from '../types'

function RecCard({ rec, run }: { rec: Recommendation; run: SimulationRunView }) {
  return <article className="rec-card"><div className="rec-top"><div><h3>{rec.title}</h3><p>{rec.why}</p></div><span className="prio">{priorityLabel(rec.priority)}</span></div><ol className="todo">{rec.todo.map(x=><li key={x}>{x}</li>)}</ol><div className="evidence">依据：{rec.mentions} / {rec.total} 位提到 · 相关环节：{rec.stages.map(s=>run.stages.find(x=>x.id===s)?.label).join('、')}<br />{rec.quote_zh}</div><Link to={`/runs/${run.run_id}/buyers?ids=${rec.persona_ids.join(',')}`}>看这些买家</Link></article>
}

export default function Report() {
  const { runId } = useParams(); const state = useRun(runId); const [params,setParams]=useSearchParams(); const tab=params.get('tab')==='ops'?'ops':'product'
  const setTab=(v:string)=>{const n=new URLSearchParams(params);n.set('tab',v);setParams(n)}
  return <Shell><RunGate state={state}>{state.run && <>
    <div className="page-head"><div className="crumb">市场模拟 / {runId} / 建议报告</div><div className="meta-row"><SampleTag /><h1>建议报告</h1></div><p>每条建议都对应具体买家和原话，先看优先级，再看证据。</p></div>
    <div className="tabs" role="tablist"><button role="tab" aria-selected={tab==='product'} className="tab" onClick={()=>setTab('product')}>产品篇 · 给产品</button><button role="tab" aria-selected={tab==='ops'} className="tab" onClick={()=>setTab('ops')}>运营篇 · 给运营</button></div>
    {[...state.run.recommendations[tab]].sort((a,b)=>a.priority-b.priority).map((rec)=><RecCard key={rec.title} rec={rec} run={state.run} />)}
    {state.run.compare && <section className="card" id="compare"><h2>对照实验：{state.run.compare.variant_label}</h2><p className="hint">变量：{state.run.compare.change.field} 从 {state.run.compare.change.from} 改为 {state.run.compare.change.to}</p><div className="compare-grid">{state.run.compare.metrics.map(m=><div className="compare-item" key={m.label}><span>{m.label}</span><b>{m.variant}</b><small>原方案 {m.base} · {m.delta}</small></div>)}</div><p>{state.run.compare.insight}</p></section>}
    <section className="card"><h2>方法与局限</h2><p>这是一份 AI 模拟报告，不是真实用户调研。样本量为 {state.run.n_personas} 位，下单率 {percent(state.run.purchased,state.run.n_personas)}。它适合提前发现问题、形成假设；真正上线前仍应结合真实点击、转化和客服数据验证。</p><p className="hint">模拟结果 ≠ 真实用户。模型：{state.run.usage.model_label}；费用：{state.run.usage.cost_cny ?? '—'}。</p></section>
  </>}</RunGate></Shell>
}
