import { useMemo, useState } from 'react'
import { Link, useParams, useSearchParams } from 'react-router-dom'
import Shell, { SampleTag } from '../components/Shell'
import RunGate from '../components/RunGate'
import { useRun } from '../lib/useRun'
import type { PersonaView } from '../types'

export default function Buyers() {
  const { runId } = useParams(); const state = useRun(runId); const [params,setParams]=useSearchParams(); const [filter,setFilter]=useState<'all'|'buy'|'left'>('all')
  const ids = params.get('ids')?.split(',').filter(Boolean) || null
  const people = useMemo(() => {
    if (!state.run) return []
    let xs = state.run.personas
    if (ids) xs = xs.filter((p) => ids.includes(p.id))
    if (filter === 'buy') xs = xs.filter((p) => p.outcome==='purchased')
    if (filter === 'left') xs = xs.filter((p) => p.outcome==='left')
    return xs
  }, [state.run, filter, ids])
  const selected = people.find((p) => p.id===params.get('persona')) || people[0]
  const pick = (p:PersonaView) => { const n=new URLSearchParams(params); n.set('persona',p.id); setParams(n) }
  const counts = state.run ? { all:ids?state.run.personas.filter(p=>ids.includes(p.id)).length:state.run.n_personas, buy:state.run.personas.filter(p=>p.outcome==='purchased'&&(!ids||ids.includes(p.id))).length, left:state.run.personas.filter(p=>p.outcome==='left'&&(!ids||ids.includes(p.id))).length } : {all:0,buy:0,left:0}
  return <Shell><RunGate state={state}>{state.run && <>
    <div className="page-head"><div className="crumb">市场模拟 / {runId} / 模拟买家</div><div className="meta-row"><SampleTag /><h1>模拟买家</h1></div>{ids && <p>只显示与该建议相关的 {ids.length} 位 · <Link to={`/runs/${runId}/buyers`}>显示全部</Link></p>}</div>
    <div className="filter-row"><button aria-pressed={filter==='all'} onClick={()=>setFilter('all')}>全部 {counts.all} 位</button><button aria-pressed={filter==='buy'} onClick={()=>setFilter('buy')}>下单 {counts.buy} 位</button><button aria-pressed={filter==='left'} onClick={()=>setFilter('left')}>中途离开 {counts.left} 位</button></div>
    <div className="buyer-layout"><div className="persona-list">{people.map((p) => <button className={`persona-item ${selected?.id===p.id?'on':''}`} key={p.id} onClick={()=>pick(p)}><span className={`avatar ${p.outcome==='left'?'left':''}`}>{p.name.split(' ').map(x=>x[0]).join('')}</span><span><b>{p.name}</b><br /><small>{p.age} 岁 · {p.city} · 敏感度 {p.price_sensitivity}</small></span><span className={`chip ${p.outcome==='purchased'?'buy':'loss'}`}>{p.outcome==='purchased'?'已下单':'离开'}</span></button>)}</div>
    {selected && <article className="card"><div className="detail-head"><span className={`avatar ${selected.outcome==='left'?'left':''}`}>{selected.name.split(' ').map(x=>x[0]).join('')}</span><div><h2>{selected.name}</h2><p className="hint">{selected.age} 岁 · {selected.city} · 收入 {selected.income_band_label} · {selected.purchase_for_label} · {selected.shopping_intent_label}</p></div></div><h3>最后的购买意愿：{selected.final_purchase_intent}/100</h3><div className="intent-bar"><i style={{width:`${selected.final_purchase_intent}%`}} /></div><h3>浏览路径</h3>{state.run.stages.map((stage,idx) => { const j=selected.journey.find(x=>x.stage===stage.id); const last=j&&selected.journey.at(-1)===j; const status=!j?'没有走到这一步':selected.outcome==='purchased'&&last?'下单':j.decision==='leave'&&last?'在这里离开':'继续'; return <div className="journey-step" key={stage.id}><span className={`dot ${!j?'none':status==='在这里离开'?'loss':status==='下单'?'buy':''}`}>{idx+1}</span><div><b>{stage.label}</b> <span className={`step-status ${!j?'none':status==='在这里离开'?'loss':''}`}>{status}</span>{j && <><p>{j.reasoning_zh}</p>{j.quote_zh && <p className="evidence">{j.quote_zh}<br /><small>{j.quote_en}</small></p>}{j.concerns.map(c=><span className="concern" key={c}>{c}</span>)}</>}</div></div>})}</article>}
    </div>
  </>}</RunGate></Shell>
}
