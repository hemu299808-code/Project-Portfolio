// 验收测试（仓库主人编写，开发者不得修改）：工具函数的名字、参数和输出必须和这里一致。
import { describe, expect, it } from 'vitest'
import {
  biggestDropStage,
  formatCny,
  formatRunTime,
  formatTokens,
  percent,
  priorityLabel,
  severityLabel,
} from '../../lib/format'
import { estimate } from '../../lib/estimate'
import run from '../../mock/run_pulppal_3.json'

describe('lib/format.ts', () => {
  it('percent：四舍五入成整数百分比，分母为 0 时返回 0%', () => {
    expect(percent(3, 20)).toBe('15%')
    expect(percent(5, 11)).toBe('45%')
    expect(percent(2, 6)).toBe('33%')
    expect(percent(1, 7)).toBe('14%')
    expect(percent(0, 8)).toBe('0%')
    expect(percent(1, 0)).toBe('0%')
  })

  it('formatCny：去掉末尾多余的 0，null 显示为 —', () => {
    expect(formatCny(0.6)).toBe('¥0.6')
    expect(formatCny(1.2)).toBe('¥1.2')
    expect(formatCny(3)).toBe('¥3')
    expect(formatCny(0.42)).toBe('¥0.42')
    expect(formatCny(null)).toBe('—')
  })

  it('formatTokens：1 万以上按「约 N 万 token」显示', () => {
    expect(formatTokens(41200)).toBe('约 4 万 token')
    expect(formatTokens(156000)).toBe('约 16 万 token')
    expect(formatTokens(8600)).toBe('约 8600 token')
  })

  it('formatRunTime：固定按北京时间显示「M月D日 HH:mm」', () => {
    expect(formatRunTime('2026-12-20T14:32:00+08:00')).toBe('12月20日 14:32')
    expect(formatRunTime('2026-12-20T06:32:00Z')).toBe('12月20日 14:32')
    expect(formatRunTime('2026-01-05T01:05:00+08:00')).toBe('1月5日 01:05')
  })

  it('priorityLabel / severityLabel', () => {
    expect([1, 2, 3].map((p) => priorityLabel(p as 1 | 2 | 3))).toEqual(['先做', '其次', '可考虑'])
    expect([3, 2, 1].map((s) => severityLabel(s as 1 | 2 | 3))).toEqual(['高', '中', '低'])
  })

  it('biggestDropStage：离开比例最高的环节（并列时取靠前的）', () => {
    expect(biggestDropStage(run.funnel as Parameters<typeof biggestDropStage>[0])).toBe('reviews')
    expect(
      biggestDropStage([
        { stage: 'search_card', entered: 10, left: 5, top_reason: '' },
        { stage: 'detail_page', entered: 5, left: 0, top_reason: '' },
        { stage: 'reviews', entered: 5, left: 0, top_reason: '' },
        { stage: 'shipping_returns', entered: 5, left: 0, top_reason: '' },
        { stage: 'checkout', entered: 4, left: 2, top_reason: '' },
      ]),
    ).toBe('search_card')
  })
})

describe('lib/estimate.ts', () => {
  it('estimate：每位买家 ¥0.03、0.3 分钟，对照实验再跑一遍，至少 3 分钟', () => {
    expect(estimate(20, true)).toEqual({ cost_cny: 1.2, minutes: 12 })
    expect(estimate(20, false)).toEqual({ cost_cny: 0.6, minutes: 6 })
    expect(estimate(10, true)).toEqual({ cost_cny: 0.6, minutes: 6 })
    expect(estimate(10, false)).toEqual({ cost_cny: 0.3, minutes: 3 })
    expect(estimate(50, false)).toEqual({ cost_cny: 1.5, minutes: 15 })
    expect(estimate(50, true)).toEqual({ cost_cny: 3, minutes: 30 })
    expect(estimate(5, false)).toEqual({ cost_cny: 0.15, minutes: 3 })
  })
})
