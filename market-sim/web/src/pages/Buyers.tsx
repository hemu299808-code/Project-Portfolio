import { useMemo, useState } from 'react'
import { useParams, useSearchParams } from 'react-router-dom'
import Shell, { SampleTag } from '../components/Shell'
import RunGate from '../components/RunGate'
import { useRun } from '../lib/useRun'
import { stageLabel } from '../lib/stage'
import type { PersonaView, SimulationRunView } from '../types'

type Filter = 'all' | 'buy' | 'left'
type JourneyStepView = PersonaView['journey'][number]

function initials(name: string) {
  return name.split(' ').map((part) => part[0]).join('')
}

function outcomeText(persona: PersonaView) {
  return persona.outcome === 'purchased' ? '已下单' : '离开'
}

function FilterButtons({ filter, setFilter, countWhere }: {
  filter: Filter
  setFilter: (filter: Filter) => void
  countWhere: (filter: Filter) => number
}) {
  return (
    <div className="filter-row">
      <button aria-pressed={filter === 'all'} onClick={() => setFilter('all')}>全部 {countWhere('all')} 位</button>
      <button aria-pressed={filter === 'buy'} onClick={() => setFilter('buy')}>下单 {countWhere('buy')} 位</button>
      <button aria-pressed={filter === 'left'} onClick={() => setFilter('left')}>中途离开 {countWhere('left')} 位</button>
    </div>
  )
}

function PersonaListItem({ persona, selected, onClick }: { persona: PersonaView; selected: boolean; onClick: () => void }) {
  return (
    <button className={`persona-item ${selected ? 'on' : ''}`} data-testid="persona-item" onClick={onClick}>
      <span className={`avatar ${persona.outcome === 'left' ? 'left' : ''}`}>{initials(persona.name)}</span>
      <span className="persona-main">
        <b>{persona.name}</b>
        <small>{persona.age} 岁 · {persona.city} · 敏感度 {persona.price_sensitivity}</small>
      </span>
      <span className={`chip ${persona.outcome === 'purchased' ? 'buy' : 'loss'}`}>{outcomeText(persona)}</span>
    </button>
  )
}

function journeyStatus(persona: PersonaView, journey: JourneyStepView | undefined, isLast: boolean) {
  if (!journey) return '没有走到这一步'
  if (persona.outcome === 'purchased' && isLast) return '下单'
  if (journey.decision === 'leave' && isLast) return '在这里离开'
  return '继续'
}

function JourneyStep({ persona, stage, index }: {
  persona: PersonaView
  stage: SimulationRunView['stages'][number]
  index: number
}) {
  const journeyIndex = persona.journey.findIndex((item) => item.stage === stage.id)
  const journey = journeyIndex >= 0 ? persona.journey[journeyIndex] : undefined
  const isLast = journeyIndex >= 0 && journeyIndex === persona.journey.length - 1
  const status = journeyStatus(persona, journey, isLast)
  const dotClass = !journey ? 'none' : status === '在这里离开' ? 'loss' : status === '下单' ? 'buy' : ''
  const statusClass = !journey ? 'none' : status === '在这里离开' ? 'loss' : ''

  return (
    <div className="journey-step" data-testid="journey-step">
      <span className={`dot ${dotClass}`}>{index + 1}</span>
      <div className="journey-body">
        <div>
          <b>{stage.label}</b> <span className={`step-status ${statusClass}`}>{status}</span>
        </div>
        {journey && (
          <>
            <p>{journey.reasoning_zh}</p>
            {journey.quote_zh && <blockquote>{journey.quote_zh}<small>{journey.quote_en}</small></blockquote>}
            {journey.concerns.length > 0 && <div className="concern">顾虑：{journey.concerns.join('、')}</div>}
          </>
        )}
      </div>
    </div>
  )
}

function PersonaDetail({ run, persona }: { run: SimulationRunView; persona: PersonaView }) {
  return (
    <article className="card persona-detail" data-testid="persona-detail">
      <div className="detail-head">
        <span className={`avatar big ${persona.outcome === 'left' ? 'left' : ''}`}>{initials(persona.name)}</span>
        <div>
          <h2>{persona.name}</h2>
          <p className="hint">
            {persona.age} 岁 · {persona.city} · {persona.outcome === 'purchased' ? '已下单' : `离开于${stageLabel(run, persona.left_at || '')}`}
          </p>
        </div>
      </div>
      <div className="fact-grid">
        <div><span>年收入</span><b>{persona.income_band_label}</b></div>
        <div><span>价格敏感度</span><b>{persona.price_sensitivity} / 5</b></div>
        <div><span>买来做什么</span><b>{persona.purchase_for_label}</b></div>
        <div><span>购物习惯</span><b>{persona.shopping_intent_label}</b></div>
      </div>
      <h3>最后的购买意愿</h3>
      <div className="intent-number">{persona.final_purchase_intent} / 100</div>
      <div className="intent-bar"><i style={{ width: `${persona.final_purchase_intent}%` }} /></div>
      <h3>浏览路径</h3>
      {run.stages.map((stage, index) => (
        <JourneyStep key={stage.id} persona={persona} stage={stage} index={index} />
      ))}
    </article>
  )
}

function BuyersContent({ run }: { run: SimulationRunView }) {
  const [params, setParams] = useSearchParams()
  const [filter, setFilter] = useState<Filter>('all')
  const idsParam = params.get('ids') || ''

  const people = useMemo(() => {
    const ids = idsParam ? idsParam.split(',').filter(Boolean) : null
    let result = run.personas
    if (ids) result = result.filter((persona) => ids.includes(persona.id))
    if (filter === 'buy') result = result.filter((persona) => persona.outcome === 'purchased')
    if (filter === 'left') result = result.filter((persona) => persona.outcome === 'left')
    return result
  }, [run, filter, idsParam])

  const countWhere = (kind: Filter) => {
    const ids = idsParam ? idsParam.split(',').filter(Boolean) : null
    return run.personas.filter((persona) => {
      if (ids && !ids.includes(persona.id)) return false
      if (kind === 'buy') return persona.outcome === 'purchased'
      if (kind === 'left') return persona.outcome === 'left'
      return true
    }).length
  }

  const selected = people.find((persona) => persona.id === params.get('persona')) || people[0]
  const pick = (persona: PersonaView) => {
    const next = new URLSearchParams(params)
    next.set('persona', persona.id)
    setParams(next)
  }
  const clearIds = () => {
    const next = new URLSearchParams(params)
    next.delete('ids')
    setParams(next)
  }
  const filteredCount = idsParam ? idsParam.split(',').filter(Boolean).length : 0

  return (
    <>
      <div className="page-head">
        <div className="crumb">{run.product.name} / {run.run_label} / 模拟买家</div>
        <div className="title-row">{run.is_sample_data && <SampleTag />}<h1>模拟买家</h1></div>
        {idsParam && (
          <div className="inline-note">
            只显示与该建议相关的 {filteredCount} 位
            <button className="link-button" onClick={clearIds}>显示全部</button>
          </div>
        )}
      </div>
      <FilterButtons filter={filter} setFilter={setFilter} countWhere={countWhere} />
      <div className="buyer-layout">
        <div className="persona-list">
          {people.map((persona) => (
            <PersonaListItem
              key={persona.id}
              persona={persona}
              selected={selected?.id === persona.id}
              onClick={() => pick(persona)}
            />
          ))}
        </div>
        {selected && <PersonaDetail run={run} persona={selected} />}
      </div>
    </>
  )
}

export default function Buyers() {
  const { runId } = useParams()
  const state = useRun(runId)
  return (
    <Shell>
      <RunGate state={state}>
        {state.run && <BuyersContent run={state.run} />}
      </RunGate>
    </Shell>
  )
}
