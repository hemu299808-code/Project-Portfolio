import type { SimulationRunView } from '../types'

// 数据里同时保存环节 id 和中文名；页面统一通过这个小函数取中文名。
export function stageLabel(run: SimulationRunView, id: string): string {
  return run.stages.find((stage) => stage.id === id)?.label || id
}
