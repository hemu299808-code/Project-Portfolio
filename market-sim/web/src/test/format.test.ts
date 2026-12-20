import { describe, expect, it } from 'vitest'
import { moneyCny, moneyUsd, outcomeLabel, percent, priorityLabel } from '../lib/format'

describe('format 工具函数', () => {
  it('按人数计算百分比', () => {
    expect(percent(3, 20)).toBe('15%')
    expect(percent(1, 3)).toBe('33%')
    expect(percent(0, 0)).toBe('0%')
  })

  it('格式化金额和标签', () => {
    expect(moneyUsd(39.99)).toBe('$39.99')
    expect(moneyCny(null)).toBe('—')
    expect(moneyCny(0.42)).toBe('¥0.42')
    expect(priorityLabel(1)).toBe('先做')
    expect(outcomeLabel('left')).toBe('中途离开')
  })
})
