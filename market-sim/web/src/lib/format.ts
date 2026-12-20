import type { SimulationRunView, StageId } from '../types'

export function percent(part: number, total: number): string {
  if (total <= 0) return '0%'
  return `${Math.round((part / total) * 100)}%`
}

export function formatCny(value: number | null): string {
  return value === null ? '—' : `¥${Number(value.toFixed(2))}`
}

export function formatTokens(n: number): string {
  return n >= 10000 ? `约 ${Math.round(n / 10000)} 万 token` : `约 ${n} token`
}

export function formatRunTime(iso: string): string {
  const date = new Date(iso)
  const parts = new Intl.DateTimeFormat('zh-CN', {
    timeZone: 'Asia/Shanghai', month: 'numeric', day: 'numeric', hour: '2-digit', minute: '2-digit', hour12: false,
  }).formatToParts(date)
  const get = (type: string) => parts.find((p) => p.type === type)?.value || ''
  return `${get('month')}月${get('day')}日 ${get('hour')}:${get('minute')}`
}

export function priorityLabel(priority: 1 | 2 | 3): string {
  return priority === 1 ? '先做' : priority === 2 ? '其次' : '可考虑'
}

export function severityLabel(severity: 1 | 2 | 3): string {
  return severity === 3 ? '高' : severity === 2 ? '中' : '低'
}

export function biggestDropStage(funnel: SimulationRunView['funnel']): StageId {
  let best = funnel[0]
  for (const row of funnel) {
    if (row.left / row.entered > best.left / best.entered) best = row
  }
  return best.stage
}
