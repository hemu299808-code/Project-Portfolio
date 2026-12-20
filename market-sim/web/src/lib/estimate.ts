export function estimate(n: number, withCompare: boolean): { cost_cny: number; minutes: number } {
  const times = withCompare ? 2 : 1
  return {
    cost_cny: Number((n * 0.03 * times).toFixed(2)),
    minutes: Math.max(3, Math.round(n * 0.3 * times)),
  }
}
