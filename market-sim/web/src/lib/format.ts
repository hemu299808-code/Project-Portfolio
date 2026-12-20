export function percent(part: number, total: number): string {
  if (total <= 0) return '0%'
  return `${Math.round((part / total) * 100)}%`
}

export function moneyUsd(value: number): string {
  return `$${value.toFixed(2)}`
}

export function moneyCny(value: number | null): string {
  return value === null ? '—' : `¥${value.toFixed(2)}`
}

export function priorityLabel(priority: 1 | 2 | 3): string {
  return priority === 1 ? '先做' : priority === 2 ? '其次' : '可考虑'
}

export function outcomeLabel(outcome: 'purchased' | 'left'): string {
  return outcome === 'purchased' ? '已下单' : '中途离开'
}
