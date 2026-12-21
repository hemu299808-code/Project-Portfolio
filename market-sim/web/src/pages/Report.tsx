import { useEffect } from 'react'
import { Link, useParams, useSearchParams } from 'react-router-dom'
import Shell, { DisabledFutureButtons, SampleTag } from '../components/Shell'
import Emphasis from '../components/Emphasis'
import RunGate from '../components/RunGate'
import { useRun } from '../lib/useRun'
import { priorityLabel } from '../lib/format'
import { stageLabel } from '../lib/stage'
import type { CompareResult, Recommendation, SimulationRunView } from '../types'

function stageLabels(run: SimulationRunView, ids: string[]) {
  return ids.map((id) => stageLabel(run, id)).join('、')
}

function RecCard({ rec, run }: { rec: Recommendation; run: SimulationRunView }) {
  return (
    <article className="rec-card" data-testid="rec-card">
      <div className="rec-top">
        <div>
          <span className="prio">{priorityLabel(rec.priority)}</span>
          <h3>{rec.title}</h3>
        </div>
        <span className="chip">{rec.mentions} / {rec.total} 位提到</span>
      </div>
      <p className="hint">出现在：{stageLabels(run, rec.stages)}</p>
      <p>{rec.why}</p>
      <h4>建议怎么做</h4>
      <ol className="todo">
        {rec.todo.map((item) => <li key={item}>{item}</li>)}
      </ol>
      <blockquote className="evidence">{rec.quote_zh}</blockquote>
      <Link to={`/runs/${run.run_id}/buyers?ids=${rec.persona_ids.join(',')}`}>看这些买家 →</Link>
    </article>
  )
}

function CompareSection({ compare }: { compare: CompareResult }) {
  return (
    <section className="card compare-section" id="compare">
      <h2>{compare.question}</h2>
      <div className="table-wrap">
        <table data-testid="compare-table">
          <thead>
            <tr>
              <th>指标</th>
              <th>原方案 ${compare.change.from}</th>
              <th>{compare.variant_label}</th>
              <th>变化</th>
            </tr>
          </thead>
          <tbody>
            {compare.metrics.map((metric) => (
              <tr key={metric.label}>
                <td>{metric.label}</td>
                <td>{metric.base}</td>
                <td>{metric.variant}</td>
                <td>{metric.delta}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <p><Emphasis text={compare.insight} strong={compare.insight_emphasis} /></p>
    </section>
  )
}

function ReportContent({ run }: { run: SimulationRunView }) {
  const [params, setParams] = useSearchParams()
  const tab = params.get('tab') === 'ops' ? 'ops' : 'product'
  const setTab = (nextTab: string) => {
    const next = new URLSearchParams(params)
    next.set('tab', nextTab)
    setParams(next)
  }

  useEffect(() => {
    if (window.location.hash === '#compare') document.getElementById('compare')?.scrollIntoView()
  }, [run])

  const recommendations = [...run.recommendations[tab]].sort((a, b) => a.priority - b.priority)

  return (
    <>
      <div className="page-head">
        <div className="crumb">{run.product.name} / {run.run_label} / 建议报告</div>
        <div className="title-row">{run.is_sample_data && <SampleTag />}<h1>建议报告</h1></div>
        <div className="button-row"><DisabledFutureButtons /></div>
      </div>
      <div className="tabs" role="tablist">
        <button role="tab" aria-selected={tab === 'product'} className="tab" onClick={() => setTab('product')}>产品篇 · 给产品</button>
        <button role="tab" aria-selected={tab === 'ops'} className="tab" onClick={() => setTab('ops')}>运营篇 · 给运营</button>
      </div>
      {recommendations.map((rec) => <RecCard key={rec.title} rec={rec} run={run} />)}
      {run.compare && <CompareSection compare={run.compare} />}
      <section className="card">
        <h2>方法与局限</h2>
        <p><b>模拟结果 ≠ 真实用户。</b> 本报告由 AI 模拟买家生成，用于提前发现问题和形成假设，不代表真实市场结果。样本量、模型设定和商品资料都会影响结论，上线前仍需要真实点击、转化和用户反馈验证。</p>
      </section>
    </>
  )
}

export default function Report() {
  const { runId } = useParams()
  const state = useRun(runId)
  return (
    <Shell>
      <RunGate state={state}>
        {state.run && <ReportContent run={state.run} />}
      </RunGate>
    </Shell>
  )
}
