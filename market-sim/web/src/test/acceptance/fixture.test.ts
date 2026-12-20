// 验收测试（仓库主人编写，开发者不得修改）：检查标准示例数据前后一致、并和定稿设计稿完全相同。
import { describe, expect, it } from 'vitest'
import run from '../../mock/run_pulppal_3.json'
import runs from '../../mock/runs.json'
import products from '../../mock/products.json'
import tenant from '../../mock/tenant.json'
import brief from '../../mock/brief.json'

const STAGES = ['search_card', 'detail_page', 'reviews', 'shipping_returns', 'checkout']
const personas = run.personas
const mentionedBy = (label: string) =>
  personas.filter((p) => p.journey.some((s) => s.concerns.includes(label))).map((p) => p.id)

describe('数据一致性（任何数据都必须满足）', () => {
  it('买家人数和下单人数对得上', () => {
    expect(personas).toHaveLength(run.n_personas)
    expect(personas.filter((p) => p.outcome === 'purchased')).toHaveLength(run.purchased)
  })

  it('每位买家的浏览路径按顺序走，离开的那一步就是最后一步', () => {
    for (const p of personas) {
      p.journey.forEach((s, i) => expect(s.stage).toBe(STAGES[i]))
      const last = p.journey[p.journey.length - 1]
      if (p.outcome === 'purchased') {
        expect(p.left_at).toBeNull()
        expect(p.journey).toHaveLength(5)
        expect(p.journey.every((s) => s.decision === 'continue')).toBe(true)
      } else {
        expect(last.stage).toBe(p.left_at)
        expect(last.decision).toBe('leave')
        expect(p.journey.slice(0, -1).every((s) => s.decision === 'continue')).toBe(true)
      }
    }
  })

  it('漏斗每一步的人数能从买家路径里重新数出来', () => {
    run.funnel.forEach((row, i) => {
      expect(row.stage).toBe(STAGES[i])
      expect(row.entered).toBe(personas.filter((p) => p.journey.length > i).length)
      expect(row.left).toBe(personas.filter((p) => p.left_at === row.stage).length)
    })
  })

  it('每个人群维度：各组人数之和 = 总人数，下单之和 = 总下单', () => {
    for (const seg of run.segments) {
      expect(seg.groups.reduce((a, g) => a + g.total, 0)).toBe(run.n_personas)
      expect(seg.groups.reduce((a, g) => a + g.bought, 0)).toBe(run.purchased)
    }
  })

  it('顾虑的提到人数 = 浏览路径里出现该顾虑的人数', () => {
    for (const c of run.concerns) expect(c.mentions).toBe(mentionedBy(c.label).length)
  })

  it('平均购买意愿由买家数据算得出', () => {
    const avg = personas.reduce((a, p) => a + p.final_purchase_intent, 0) / personas.length
    const buyers = personas.filter((p) => p.outcome === 'purchased')
    const avgB = buyers.reduce((a, p) => a + p.final_purchase_intent, 0) / buyers.length
    expect(run.avg_purchase_intent).toBe(Math.round(avg))
    expect(run.avg_intent_of_buyers).toBe(Math.round(avgB))
  })

  it('建议引用的买家都存在，人数和 persona_ids 一致', () => {
    const ids = new Set(personas.map((p) => p.id))
    for (const r of [...run.recommendations.product, ...run.recommendations.ops]) {
      expect(r.persona_ids.length).toBe(r.mentions)
      expect(r.total).toBe(run.n_personas)
      r.persona_ids.forEach((id) => expect(ids.has(id)).toBe(true))
    }
  })

  it('精选原声的买家都存在，并且有中文原话', () => {
    for (const id of run.featured_quote_ids) {
      const p = personas.find((x) => x.id === id)
      expect(p).toBeDefined()
      expect(p!.journey.some((s) => 'quote_zh' in s)).toBe(true)
    }
  })
})

describe('和定稿设计稿完全一致（数字不允许改）', () => {
  it('基本信息', () => {
    expect(run.question).toBe('这款榨汁杯在美国亚马逊能卖吗？')
    expect(run.product).toEqual({ id: 'pulppal-juicer', name: 'PulpPal 便携榨汁杯', price_usd: 39.99 })
    expect(run.platform.label).toBe('亚马逊美国')
    expect(run.usage.cost_cny).toBe(0.6)
    expect(run.duration_min).toBe(6)
    expect(run.is_sample_data).toBe(true)
  })

  it('关键数字：20 位、3 位下单、平均意愿 42、下单者 72', () => {
    expect([run.n_personas, run.purchased, run.avg_purchase_intent, run.avg_intent_of_buyers]).toEqual([20, 3, 42, 72])
  })

  it('漏斗：20→16→11→6→4，离开 4/5/5/2/1', () => {
    expect(run.funnel.map((f) => [f.entered, f.left])).toEqual([[20, 4], [16, 5], [11, 5], [6, 2], [4, 1]])
  })

  it('人群对比：价格敏感度 / 购买目的 / 年龄', () => {
    expect(run.segments.map((s) => s.dimension_label)).toEqual(['按价格敏感度', '按购买目的', '按年龄'])
    expect(run.segments.map((s) => s.groups.map((g) => [g.label, g.bought, g.total]))).toEqual([
      [['不敏感（1–3 分）', 3, 12], ['敏感（4–5 分）', 0, 8]],
      [['自用', 2, 13], ['送礼', 1, 7]],
      [['18–34 岁', 2, 9], ['35 岁以上', 1, 11]],
    ])
  })

  it('顾虑：漏液 9、续航 7、比同类贵 6、保修 5、店铺太新 4', () => {
    expect(run.concerns.map((c) => [c.label, c.mentions])).toEqual([
      ['漏液', 9], ['续航没写清', 7], ['比同类贵', 6], ['保修只有 90 天', 5], ['店铺太新', 4],
    ])
  })

  it('对照实验有「提到漏液 9 位 → 9 位 没变」这一行', () => {
    const row = run.compare.metrics.find((m) => m.label === '提到漏液')
    expect(row).toMatchObject({ base: '9 位', variant: '9 位', delta: '没变' })
  })

  it('其他示例数据', () => {
    expect(runs.map((r) => r.title)).toEqual(['PulpPal 榨汁杯 · 运行 #3', '对照：改价 $29.99', '硅胶折叠水杯 · 运行 #2'])
    expect(products[0].name).toBe('PulpPal 便携榨汁杯')
    expect(tenant).toMatchObject({ display_name: '演示公司', team_label: '产品与运营' })
    expect(brief.n_personas).toBe(20)
  })
})
