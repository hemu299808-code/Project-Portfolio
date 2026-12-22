import { Link, useParams } from 'react-router-dom'
import Shell, { DisabledFutureButtons, SampleTag } from '../components/Shell'
import Emphasis from '../components/Emphasis'
import RunGate from '../components/RunGate'
import { useRun } from '../lib/useRun'
import { biggestDropStage, formatCny, formatRunTime, formatTokens, percent, severityLabel } from '../lib/format'
import { stageLabel } from '../lib/stage'
import type { SimulationRunView } from '../types'

function PageHead({ run }: { run: SimulationRunView }) {
  return (
    <div className="page-head">
      <div className="crumb">{run.product.name} / {run.run_label}</div>
      <div className="title-row">
        {run.is_sample_data && <SampleTag />}
        <h1>{run.question}</h1>
      </div>
      <div className="meta-row">
        <span className="meta">{run.platform.label}</span>
        <span className="meta">{run.n_personas} 位模拟买家</span>
        <span className="meta">售价 ${run.product.price_usd}</span>
        <span className="meta">{formatRunTime(run.created_at)} · 用时 {run.duration_min} 分钟</span>
      </div>
      <div className="button-row">
        <DisabledFutureButtons />
        <Link className="ghost" to="/new">加一组对照实验</Link>
      </div>
    </div>
  )
}

function KpiCards({ run }: { run: SimulationRunView }) {
  const hot = biggestDropStage(run.funnel)
  const hotRow = run.funnel.find((row) => row.stage === hot) || run.funnel[0]
  return (
    <section className="grid-4">
      <div className="metric" data-testid="kpi-card">
        <div className="label">模拟下单率</div>
        <div className="num">{percent(run.purchased, run.n_personas)}</div>
        <div className="hint">{run.n_personas} 位里有 {run.purchased} 位下单</div>
      </div>
      <div className="metric" data-testid="kpi-card">
        <div className="label">流失最多的环节</div>
        <div className="num small-num">{stageLabel(run, hot)}</div>
        <div className="hint">进来 {hotRow.entered} 位，走了 {hotRow.left} 位（{percent(hotRow.left, hotRow.entered)}）</div>
      </div>
      <div className="metric" data-testid="kpi-card">
        <div className="label">平均购买意愿</div>
        <div className="num">{run.avg_purchase_intent}<span className="num-unit"> / 100</span></div>
        <div className="hint">下单的 {run.purchased} 位平均 {run.avg_intent_of_buyers}</div>
      </div>
      <div className="metric" data-testid="kpi-card">
        <div className="label">本次花费</div>
        <div className="num">{formatCny(run.usage.cost_cny)}</div>
        <div className="hint">{formatTokens(run.usage.total_tokens)} · {run.usage.model_label}</div>
      </div>
    </section>
  )
}

function Funnel({ run }: { run: SimulationRunView }) {
  const hot = biggestDropStage(run.funnel)
  return (
    <section className="card">
      <h2>转化漏斗</h2>
      {run.funnel.map((row, index) => (
        <div className={`funnel-row ${row.stage === hot ? 'hot' : ''}`} data-testid="funnel-row" key={row.stage}>
          <div className="funnel-label">
            <b>{index + 1}. {stageLabel(run, row.stage)}</b>
            <span> · {row.entered} 位{index === 0 ? '看到' : '进入'}</span>
            {row.stage === hot && <span className="loss-tag">流失最多</span>}
          </div>
          <div className="funnel-bar">
            <div className="funnel-fill" style={{ width: percent(row.entered, run.n_personas) }} />
          </div>
          <div className="funnel-reason">走了 {row.left} 位 · 主要原因：{row.top_reason}</div>
        </div>
      ))}
      <div className="funnel-row final" data-testid="funnel-row">
        <div className="funnel-label"><b>{run.stages.length + 1}. 下单</b></div>
        <div className="funnel-bar">
          <div className="funnel-fill buy" style={{ width: percent(run.purchased, run.n_personas) }} />
        </div>
        <div className="funnel-reason">{run.purchased} 位</div>
      </div>
    </section>
  )
}

function Segments({ run }: { run: SimulationRunView }) {
  return (
    <>
      <h2>不同人群的差别</h2>
      <section className="grid-3">
        {run.segments.map((segment) => (
          <div className="card" key={segment.dimension_label}>
            <h3>{segment.dimension_label}</h3>
            {segment.groups.map((group) => (
              <div className="segment-group" key={group.label}>
                <div className="segment-line">
                  <span>{group.label}</span>
                  <b>{percent(group.bought, group.total)} · {group.bought}/{group.total}</b>
                </div>
                <div className="bar"><i style={{ width: percent(group.bought, group.total) }} /></div>
              </div>
            ))}
            <p className="hint">{segment.note}</p>
          </div>
        ))}
      </section>
    </>
  )
}

function Concerns({ run }: { run: SimulationRunView }) {
  return (
    <section className="card">
      <h2>买家最担心什么</h2>
      <div className="table-wrap">
        <table>
          <thead>
            <tr><th>顾虑</th><th>提到的人</th><th>主要出现在</th><th>严重程度</th><th>一句原话</th></tr>
          </thead>
          <tbody>
            {run.concerns.map((concern) => (
              <tr data-testid="concern-row" key={concern.topic}>
                <td><b>{concern.label}</b></td>
                <td>{concern.mentions} / {run.n_personas}</td>
                <td>{stageLabel(run, concern.main_stage)}</td>
                <td>{severityLabel(concern.severity)}</td>
                <td>{concern.quote_zh}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </section>
  )
}

function QuoteCards({ run }: { run: SimulationRunView }) {
  return (
    <section>
      <div className="section-head">
        <h2>买家原声</h2>
        <Link to={`/runs/${run.run_id}/buyers`}>查看全部 {run.n_personas} 位 →</Link>
      </div>
      <div className="quote-grid">
        {run.featured_quote_ids.map((id) => {
          const persona = run.personas.find((item) => item.id === id)
          if (!persona) return null
          const journey = persona.journey.find((item) => item.quote_zh)
          const where = persona.outcome === 'purchased' ? '已下单' : `在${stageLabel(run, persona.left_at || '')}离开`
          return (
            <Link className="quote-card" data-testid="quote-card" key={id} to={`/runs/${run.run_id}/buyers?persona=${persona.id}`}>
              <p>{journey?.quote_zh}</p>
              <small>{journey?.quote_en}</small>
              <b>{persona.name} · {persona.age} 岁</b>
              <span>{persona.city} · {where}</span>
            </Link>
          )
        })}
      </div>
    </section>
  )
}

function OverviewContent({ run }: { run: SimulationRunView }) {
  return (
    <>
      <PageHead run={run} />
      <section className="card conclusion">
        <Emphasis text={run.conclusion} strong={run.conclusion_emphasis} />
        <div><Link to={`/runs/${run.run_id}/report`}>看完整建议 →</Link></div>
      </section>
      <KpiCards run={run} />
      <Funnel run={run} />
      <Segments run={run} />
      <Concerns run={run} />
      <QuoteCards run={run} />
      <div className="notice">
        <b>模拟结果 ≠ 真实用户。</b><br />
        它适合提前发现问题和形成假设，结论仍需用真实数据验证。
      </div>
    </>
  )
}

export default function Overview() {
  const { runId } = useParams()
  const state = useRun(runId)
  return (
    <Shell>
      <RunGate state={state}>
        {state.run && <OverviewContent run={state.run} />}
      </RunGate>
    </Shell>
  )
}
