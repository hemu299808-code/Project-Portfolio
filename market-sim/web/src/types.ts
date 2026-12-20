export type StageId = 'search_card' | 'detail_page' | 'reviews' | 'shipping_returns' | 'checkout'

export interface Tenant { id: string; display_name: string; team_label: string }

export interface SimulationRunView {
  run_id: string
  run_label: string
  is_sample_data: boolean
  question: string
  product: { id: string; name: string; price_usd: number }
  platform: { id: string; label: string }
  created_at: string
  duration_min: number
  usage: { total_tokens: number; cost_cny: number | null; model_label: string }
  conclusion: string
  conclusion_emphasis: string
  stages: { id: StageId; label: string }[]
  n_personas: number
  purchased: number
  avg_purchase_intent: number
  avg_intent_of_buyers: number
  funnel: { stage: StageId; entered: number; left: number; top_reason: string }[]
  segments: { dimension_label: string; groups: { label: string; bought: number; total: number }[]; note: string }[]
  concerns: { topic: string; label: string; mentions: number; main_stage: StageId; severity: 1 | 2 | 3; quote_zh: string }[]
  featured_quote_ids: string[]
  personas: PersonaView[]
  recommendations: { product: Recommendation[]; ops: Recommendation[] }
  compare: CompareResult | null
}

export interface PersonaView {
  id: string
  name: string
  age: number
  city: string
  income_band_label: string
  price_sensitivity: 1 | 2 | 3 | 4 | 5
  purchase_for_label: string
  shopping_intent_label: string
  final_purchase_intent: number
  outcome: 'purchased' | 'left'
  left_at: StageId | null
  journey: {
    stage: StageId
    decision: 'continue' | 'leave'
    reasoning_zh: string
    quote_en?: string
    quote_zh?: string
    concerns: string[]
  }[]
}

export interface Recommendation {
  priority: 1 | 2 | 3
  title: string
  why: string
  todo: string[]
  mentions: number
  total: number
  stages: StageId[]
  quote_zh: string
  persona_ids: string[]
}

export interface CompareResult {
  variant_label: string
  question: string
  change: { field: string; from: number | string; to: number | string }
  metrics: { label: string; base: string; variant: string; delta: string; better: boolean | null }[]
  insight: string
  insight_emphasis: string
}

export interface RunSummary { run_id: string; title: string; subtitle: string; is_compare: boolean; href: string }
export interface ProductOption { id: string; name: string; price_usd: number }
export interface Brief { product_id: string; platform_id: string; questions: string[]; n_personas: number; compare: { field: string; to: number | string } | null }
