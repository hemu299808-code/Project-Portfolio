# 前端规格（F2）

> 设计稿已定稿：[`design/`](design/README.md)。这份文档说明怎么把设计稿做成能运行的网页。
> F2 阶段**只做前端，全部使用假数据**，不接后端、不调用大模型、不接飞书。

## 1. 范围

**要做**：4 个网页。

1. 发起模拟 `/new`
2. 模拟总览 `/runs/:runId`
3. 模拟买家 `/runs/:runId/buyers`
4. 建议报告 `/runs/:runId/report`

**不做**：
- 飞书卡片（A2 阶段做）
- 登录和权限
- 真实接口
- 导出 Markdown、发送到飞书：这两个按钮先显示出来但不可点，鼠标悬停时提示「接入后端后可用」

## 2. 技术选型

| 项目 | 选择 | 理由 |
|---|---|---|
| 框架 | React + TypeScript，用 Vite 创建 | 最主流的组合，资料最多，适合放进作品集 |
| 路由 | React Router | 4 个页面之间跳转 |
| 样式 | 普通 CSS + CSS 变量（一个全局样式文件，加每个组件或页面自己的 CSS 文件） | 设计稿本来就是普通 CSS，照着搬最直观。**不引入 UI 组件库和 Tailwind** |
| 图表 | 不用图表库，用 `div` 宽度画条形图 | 设计稿里的漏斗和对比条都是这样画的 |
| 测试 | Vitest | 和 Vite 配套 |
| 代码检查 | Vite 模板自带的 ESLint | — |
| Node 版本 | 当前 LTS 版本，以 nodejs.org 为准，写进 `web/.nvmrc` | — |

依赖版本用当前稳定版，`package-lock.json` 要提交。

## 3. 目录结构

```
market-sim/web/
├── package.json  package-lock.json  vite.config.ts  tsconfig.json  index.html  .nvmrc
└── src/
    ├── main.tsx  App.tsx          # 入口和路由
    ├── types.ts                   # 数据格式（第 5 节），以后后端按这个格式返回
    ├── api.ts                     # 所有取数据的函数。现在读假数据，以后改成请求后端
    ├── lib/format.ts              # 百分比、优先级文字等小工具函数
    ├── mock/                      # 假数据（JSON）
    ├── components/                # 侧边栏、关键数字卡片、漏斗行、标签……
    ├── pages/                     # NewRun / Overview / Buyers / Report / NotFound
    └── styles/global.css          # 颜色、字体等 CSS 变量
```

**关键约定：页面只能通过 `api.ts` 拿数据，不能直接 import `mock/` 里的文件。** 这样到 B3 阶段接后端时，只需要改 `api.ts`。`api.ts` 的函数都返回 Promise，并模拟 300~600 毫秒的延迟，让页面从现在起就处理好「加载中」的状态。

```ts
listRuns(): Promise<RunSummary[]>                      // 侧边栏的「最近运行」
getRun(runId: string): Promise<SimulationRunView>      // 找不到时抛出 NotFoundError
listProducts(): Promise<ProductOption[]>               // 发起模拟页的商品下拉框
draftBrief(question: string): Promise<Brief>           // 「生成简报」：返回固定的示例简报
estimateCost(n: number, withCompare: boolean): Promise<{ cost_cny: number; minutes: number }>
startRun(brief: Brief): Promise<{ run_id: string }>    // 现在固定返回 "pulppal-3"
```

## 4. 路由

| 路径 | 页面 | 说明 |
|---|---|---|
| `/` | — | 跳转到 `/runs/pulppal-3` |
| `/new` | 发起模拟 | |
| `/runs/:runId` | 模拟总览 | |
| `/runs/:runId/buyers` | 模拟买家 | 支持 `?persona=P07`（默认选中某位买家）和 `?ids=P01,P05`（只显示这几位） |
| `/runs/:runId/report` | 建议报告 | 支持 `?tab=ops`，页面内锚点 `#compare` 对应对照实验 |
| 其他 | 404 | 「没找到这次模拟」+ 返回总览的链接 |

## 5. 数据格式（`types.ts`）

这份格式是**前端和后端之间的合同**：B3 阶段后端要按这个格式返回数据。字段名和 `ARCHITECTURE.md` 保持一致，环节 id 和 `platforms/amazon_us.yaml` 保持一致。

```ts
export type StageId = 'search_card' | 'detail_page' | 'reviews' | 'shipping_returns' | 'checkout';

export interface SimulationRunView {
  run_id: string;                 // "pulppal-3"
  is_sample_data: boolean;        // true 时每页显示「示例数据」标签
  question: string;               // "这款榨汁杯在美国亚马逊能卖吗？"
  product: { id: string; name: string; price_usd: number };
  platform: { id: string; label: string };          // { id: "amazon_us", label: "亚马逊美国" }
  created_at: string;             // ISO 时间
  duration_min: number;
  usage: { total_tokens: number; cost_cny: number | null; model_label: string };  // 费用未知时为 null，显示「—」
  conclusion: string;             // 一句话结论（由模型写）
  stages: { id: StageId; label: string }[];         // 按浏览顺序
  n_personas: number;
  purchased: number;
  avg_purchase_intent: number;    // 0~100
  avg_intent_of_buyers: number;
  funnel: { stage: StageId; entered: number; left: number; top_reason: string }[];
  segments: { dimension_label: string; groups: { label: string; bought: number; total: number }[]; note: string }[];
  concerns: { topic: string; label: string; mentions: number; main_stage: StageId; severity: 1 | 2 | 3; quote_zh: string }[];
  personas: PersonaView[];
  recommendations: { product: Recommendation[]; ops: Recommendation[] };
  compare: CompareResult | null;  // 没做对照实验时为 null，报告页不显示这一节
}

export interface PersonaView {
  id: string;                     // "P07"
  name: string;  age: number;  city: string;
  income_band_label: string;      // "$6–9 万"
  price_sensitivity: 1 | 2 | 3 | 4 | 5;
  purchase_for_label: string;     // "自用" / "送礼"
  shopping_intent_label: string;  // "目标明确" / "随便逛逛" / "货比三家"
  final_purchase_intent: number;  // 0~100
  outcome: 'purchased' | 'left';
  left_at: StageId | null;        // 下单的买家为 null
  journey: {
    stage: StageId;
    decision: 'continue' | 'leave';   // checkout 环节的 continue 表示下单
    reasoning_zh: string;
    quote_en?: string;  quote_zh?: string;   // 通常只有最后一步有原话
    concerns: string[];               // 顾虑的中文标签
  }[];                                // 只包含走到过的环节
}

export interface Recommendation {
  priority: 1 | 2 | 3;            // 1 先做，2 其次，3 可考虑
  title: string;  why: string;  todo: string[];
  mentions: number;  total: number;   // 「9 / 20 位提到」
  stages: StageId[];
  quote_zh: string;
  persona_ids: string[];          // 「看这些买家」跳到 buyers?ids=...
}

export interface CompareResult {
  variant_label: string;          // "降价 $29.99"
  change: { field: string; from: number | string; to: number | string };
  metrics: { label: string; base: string; variant: string; delta: string; better: boolean | null }[];
  insight: string;
}

export interface RunSummary { run_id: string; title: string; subtitle: string; is_compare: boolean }
export interface ProductOption { id: string; name: string; price_usd: number }
export interface Brief { product_id: string; platform_id: string; questions: string[]; n_personas: number; compare: { field: string; to: number | string } | null }
```

**百分比由前端从人数算出来**，比如 `3/20 → 15%`，写在 `lib/format.ts` 里并写单元测试。不要在 JSON 里同时存人数和百分比，否则两者可能对不上。

### 假数据要求

- `mock/run_pulppal_3.json`：照设计稿的数字做，**买家要有 20 位**，设计稿里的 8 位都要包含，再补 12 位。
- **数字必须前后一致**，并写一个单元测试自动检查：
  - 漏斗每一步的「进入 / 离开」人数，必须等于按 20 位买家的 `journey` 数出来的人数。设计稿的数字是：
    - 搜索结果：进入 20、离开 4
    - 详情页：进入 16、离开 5
    - 评价区：进入 11、离开 5
    - 物流与退货：进入 6、离开 2
    - 结账：进入 4、离开 1
    - 最终下单 3 位
  - `purchased` 等于 `outcome === 'purchased'` 的人数。
  - 每个分人群维度里，各组的 `total` 加起来等于 `n_personas`，`bought` 加起来等于 `purchased`；人群划分要和买家自己的字段对得上（比如价格敏感度 4~5 分的 8 位都没有下单）。
  - 每个顾虑的 `mentions` 都不超过 `n_personas`。
- `mock/runs.json`：「最近运行」列表，3 条，和设计稿一致。

## 6. 页面说明

所有页面共用左侧边栏，内容依次为：Logo 和公司名、「发起模拟」按钮、本次模拟的三个入口（总览、模拟买家、建议报告）、最近运行。

宽度小于 768px 时，侧边栏移到页面顶部，内容区占满宽度。设计稿用的是 `flex-wrap` 写法，可以直接照搬。

### ① 发起模拟（`design/NewRun.dc.html`）
- 一个多行输入框，加「生成简报」按钮。点击后调用 `draftBrief`，按钮显示「生成中…」；返回后在下方显示简报。
- 简报包含：
  - 商品：下拉框，选项来自 `listProducts`
  - 平台
  - 这次要回答的 3 个问题
  - 人数：10 / 20 / 50 三个选项，默认 20
  - 「同时做一组对照实验」勾选框
  - 预计花费和用时：人数或勾选框一变就重新调用 `estimateCost`
- 「开始模拟」调用 `startRun`，然后跳转到返回的运行。

### ② 模拟总览（`design/Main.dc.html`）
从上到下依次为：
1. 标题区：面包屑、「示例数据」标签、问题作为大标题、信息标签（平台、人数、售价、时间）、三个按钮
2. 一句话结论卡片
3. 4 个关键数字卡片
4. 转化漏斗。离开比例最高的环节自动高亮，并加上「流失最多」标签，**由代码计算，不要写死**
5. 分人群对比（3 张卡片）
6. 顾虑表格
7. 3 条买家原声，点击跳到该买家
8. 底部提示「模拟结果 ≠ 真实用户」

「加一组对照实验」按钮跳到 `/new`。

### ③ 模拟买家（`design/Buyers.dc.html`）
- 筛选按钮：全部 / 下单 / 中途离开，人数由代码统计。
- 左边是买家列表，右边是选中买家的详情：基本信息、最后的购买意愿、浏览路径。
- 浏览路径固定显示 5 个环节，每一步标为「继续」「在这里离开」「下单」或「没有走到这一步」。
- 选中的买家写进网址（`?persona=`），刷新后仍然选中。
- 带 `?ids=` 打开时只显示这几位，并在顶部显示「只显示与该建议相关的 N 位 · 显示全部」。

### ④ 建议报告（`design/Report.dc.html`）
- 两个标签页：「产品篇 · 给产品」和「运营篇 · 给运营」，当前标签写进网址（`?tab=`）。
- 建议卡片按优先级排序。「看这些买家」链接到 `buyers?ids=...`。
- 对照实验一节：`compare` 为 null 时整节不显示。
- 底部是「方法与局限」。

### 每个页面都要处理的状态
- **加载中**：显示占位块或「加载中…」，不能白屏。
- **找不到这次运行**：显示 404 页面的内容。
- **取数据出错**：显示「加载失败」和「重试」按钮。

## 7. 视觉规范

| 名称 | 值 | 用在哪里 |
|---|---|---|
| `--bg` | `#F6F6F3` | 页面底色 |
| `--surface` | `#FFFFFF` | 卡片、侧边栏 |
| `--ink` | `#16181D` | 正文、主按钮 |
| `--ink-2` | `#2A2E37` | 次级正文 |
| `--muted` | `#5B6070` | 说明文字 |
| `--line` / `--line-soft` | `#E4E4DF` / `#ECECE7` | 边框、表格线 |
| `--fill` | `#F1F1EC` | 条形图底色、悬停 |
| `--accent` / `--accent-ink` / `--accent-soft` | `#2B59C3` / `#1F4AA8` / `#EAF0FC` | 继续浏览、链接、选中状态 |
| `--loss` / `--loss-ink` / `--loss-soft` / `--loss-tint` | `#C2410C` / `#9A3412` / `#FFF1E6` / `#FFF7F0` | 流失、顾虑、「示例数据」标签 |

- **字体**：`Inter, 'Noto Sans SC', system-ui, sans-serif`，用 Google Fonts 加载。国内网络加载失败时会自动用系统字体，可以接受。
- **字号**：页面标题 30px，区块标题 18px，正文 14~15px，说明文字 12~13px。
- **圆角**：卡片 14px，按钮 8px，标签 999px。
- **按钮**：可点击的区域不小于 44px。
- **颜色区分**：继续 / 流失用蓝 / 橙区分，不用红 / 绿。
- **无障碍**：
  - 按钮、链接、输入框都用真实的 HTML 标签
  - 筛选按钮加 `aria-pressed`，标签页用 `role="tab"`
  - 图标加 `aria-hidden`

## 8. 验收标准

- [ ] `cd market-sim/web && npm ci && npm run dev` 能打开，4 个页面和 404 页都能访问，页面之间的跳转都正常。
- [ ] 页面和设计稿基本一致：布局、颜色、字号、文案。PR 里附每个页面在**桌面宽度（1440px）和手机宽度（390px）** 的截图。
- [ ] 交互全部可用：
  - 买家筛选和选中
  - `?persona=`、`?ids=`、`?tab=` 网址参数
  - 报告标签页
  - 发起模拟页的生成简报、人数切换、对照实验勾选、预计花费联动、开始模拟跳转
- [ ] 漏斗里「流失最多」的环节、筛选按钮上的人数、各种百分比，全部由代码计算，没有写死。
- [ ] 页面只通过 `api.ts` 取数据，加载中、出错、找不到这三种状态都有处理。
- [ ] `npm run lint`、`npm run build`、`npm test` 全部通过。测试至少包含：`lib/format.ts` 的工具函数、第 5 节要求的假数据一致性检查。
- [ ] 新增 GitHub Actions（`.github/workflows/ci.yml`），每次提 PR 自动运行：
  - Python 部分（在 `market-sim/` 下）：`ruff check`、`ruff format --check`、`pytest`
  - 前端部分（在 `market-sim/web/` 下）：`npm ci`、`npm run lint`、`npm test`、`npm run build`
  - CI 里不使用任何密钥。
- [ ] 每个页面都有「示例数据」标签；总览页和报告页都有「模拟结果 ≠ 真实用户」的提示。
- [ ] `market-sim/README.md` 补充前端的启动方法。

## 9. 给 Devin 的提示

- 先做共用部分：侧边栏、CSS 变量、`types.ts`、`api.ts`、假数据，再一页一页做。
- 设计稿里的 HTML 结构和行内样式可以直接参考，但要拆成合理的 React 组件，把行内样式移到 CSS 文件里。
- 仓库主人是零基础，会读你的代码学习。组件不要拆得太碎，一个页面一个文件加几个共用组件就够了。关键的地方写中文注释。
- 「给新手的说明」里请讲清楚：
  - React 组件是什么、`useState` 和 `useEffect` 在这里分别做什么
  - 为什么要有 `api.ts` 这一层
  - 为什么要有数据一致性测试
