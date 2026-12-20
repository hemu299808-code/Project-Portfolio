import { describe, expect, it } from 'vitest'
import run from '../mock/run_pulppal_3.json'
import type { SimulationRunView, StageId } from '../types'

const data = run as SimulationRunView

function reachedCount(stageIndex: number) {
  return data.personas.filter((p) => p.journey.length > stageIndex).length
}

function leftCount(stage: StageId) {
  return data.personas.filter((p) => p.left_at === stage).length
}

describe('假数据一致性', () => {
  it('有 20 位买家，下单人数一致', () => {
    expect(data.personas).toHaveLength(20)
    expect(data.n_personas).toBe(20)
    expect(data.personas.filter((p) => p.outcome === 'purchased')).toHaveLength(data.purchased)
    expect(data.purchased).toBe(3)
  })

  it('漏斗人数能按买家旅程重新数出来', () => {
    const expected = [20, 16, 11, 6, 4]
    data.funnel.forEach((row, index) => {
      expect(row.entered).toBe(expected[index])
      expect(row.entered).toBe(reachedCount(index))
      expect(row.left).toBe(leftCount(row.stage))
    })
    expect(data.funnel.map((row) => row.left)).toEqual([4, 5, 5, 2, 1])
  })

  it('买家离开后不会进入下一环节', () => {
    for (const persona of data.personas) {
      if (persona.left_at) {
        const last = persona.journey.at(-1)
        expect(last?.stage).toBe(persona.left_at)
        expect(last?.decision).toBe('leave')
      }
    }
  })

  it('每组人群人数加起来等于总数，下单加起来等于总下单', () => {
    for (const dimension of data.segments) {
      expect(dimension.groups.reduce((sum, group) => sum + group.total, 0)).toBe(data.n_personas)
      expect(dimension.groups.reduce((sum, group) => sum + group.bought, 0)).toBe(data.purchased)
    }
  })

  it('价格敏感度分组能和买家字段对上', () => {
    const dimension = data.segments.find((item) => item.dimension_label === '价格敏感度')
    expect(dimension).toBeDefined()
    for (const group of dimension!.groups) {
      const people = data.personas.filter((p) => {
        if (group.label === '1–2 分') return p.price_sensitivity <= 2
        if (group.label === '3 分') return p.price_sensitivity === 3
        return p.price_sensitivity >= 4
      })
      expect(group.total).toBe(people.length)
      expect(group.bought).toBe(people.filter((p) => p.outcome === 'purchased').length)
    }
  })

  it('顾虑人数不超过总人数', () => {
    for (const concern of data.concerns) expect(concern.mentions).toBeLessThanOrEqual(data.n_personas)
  })
})
