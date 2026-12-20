# 前端规格（F2）· v2

> 设计稿已定稿：[`design/`](design/README.md)。这份文档说明怎么把设计稿做成能运行的网页。
> F2 阶段**只做前端，全部使用假数据**，不接后端、不调用大模型、不接飞书。
>
> 配套文档：[F2 计划](F2_PLAN.md) · [F2 测试标准](F2_TEST_STANDARD.md)
>
> **v2 改了什么（相对 v1）**：
> - 示例数据改成仓库主人提供的「标准示例数据」，**不许改**（第 5 节）。
> - 新增**验收测试**，开发者不许改，必须全部通过（见测试标准）。
> - 明确了每个页面上的**固定文案**（第 6 节）和**测试用的标记** `data-testid`（第 7 节）。
> - 明确了手机宽度下**不许出现横向滚动条**，以及怎么写 CSS 才能做到（第 8 节）。
> - `estimateCost` 从 `api.ts` 移到 `lib/estimate.ts`，变成普通函数，不再是异步请求。
> - `types.ts` 补了几个字段：`run_label`、`conclusion_emphasis`、`featured_quote_ids`、`compare.question`、`compare.insight_emphasis`、`RunSummary.href`，以及 `Tenant`。

## 1. 范围

**要做**：4 个页面 + 404 页。

1. 发起模拟 `/new`
2. 模拟总览 `/runs/:runId`
3. 模拟买家 `/runs/:runId/buyers`
4. 建议报告 `/runs/:runId/report`

**不做**：
- 飞书卡片（A2 阶段做）
- 登录和权限
- 真实接口
- 导出 Markdown、发送到飞书：按钮要显示出来，但设成不可点（`disabled`），并加上 `title="接入后端后可用"`

## 2. 技术选型

| 项目 | 选择 | 理由 |
|---|---|---|
| 框架 | React + TypeScript，用 Vite 创建 | 最主流的组合，资料最多，适合放进作品集 |
| 路由 | React Router（`BrowserRouter`） | 4 个页面之间跳转 |
| 样式 | 普通 CSS + CSS 变量 | 设计稿本来就是普通 CSS，照着搬最直观。**不引入 UI 组件库和 Tailwind** |
| 图表 | 不用图表库，用 `div` 的宽度画条形图 | 设计稿里的漏斗和对比条都是这样画的 |
| 单元测试 | Vitest | 和 Vite 配套 |
| 端到端测试 | Playwright（`@playwright/test`） | 用真浏览器打开页面检查，包括手机宽度 |
| 代码检查 | Vite 模板自带的 ESLint | — |
| Node 版本 | 当前 LTS 的主版本号，以 nodejs.org 为准，写进 `web/.nvmrc`（例如只写 `26`，**文件不能带 BOM**） | — |

依赖用当前稳定版，`package-lock.json` 要提交。

`package.json` 里至少要有这几个命令（CI 会按这个名字调用）：`dev`（`vite`）、`build`（`tsc -b && vite build`）、`lint`（`eslint .`）、`test`（`vitest run`）。

**Vitest 要排除 `e2e/` 目录**，否则它会去跑 Playwright 的测试文件然后报错。在 `vite.config.ts` 里写：

```ts
/// <reference types="vitest/config" />
import { configDefaults } from 'vitest/config'
// ...
test: { exclude: [...configDefaults.exclude, 'e2e/**'] },
```

Playwright 生成的 `test-results/`、`playwright-report/` 要写进 `.gitignore`。

## 3. 目录结构

```
market-sim/
├── tools/gen_fixture.py           # 🔒 生成标准示例数据的脚本（仓库主人维护）
└── web/
    ├── package.json  package-lock.json  vite.config.ts  tsconfig.json  index.html  .nvmrc  eslint.config.js
    ├── playwright.config.ts       # 🔒 端到端测试配置
    ├── e2e/acceptance.spec.ts     # 🔒 端到端验收测试
    └── src/
        ├── main.tsx  App.tsx      # 入口和路由
        ├── types.ts               # 数据格式（第 5 节），以后后端按这个格式返回
        ├── api.ts                 # 所有取数据的函数。现在读假数据，以后改成请求后端
        ├── lib/format.ts          # 百分比、钱数、时间等小工具函数
        ├── lib/estimate.ts        # 预计花费 / 用时的计算
        ├── mock/                  # 🔒 标准示例数据（JSON）
        ├── test/acceptance/       # 🔒 单元验收测试
        ├── test/                  # 你自己加的测试放这里（可以随便加）
        ├── components/            # 侧边栏、关键数字卡片、漏斗行、标签……
        ├── pages/                 # NewRun / Overview / Buyers / Report / NotFound
        └── styles/global.css      # 颜色、字体等 CSS 变量
```

🔒 = **开发者不许修改**。觉得它们有错，在 PR 描述的「文档问题」一节写明，由仓库主人改。

**关键约定：页面只能通过 `api.ts` 拿数据，不能直接 import `mock/` 里的文件。** 这样到 B3 阶段接后端时，只需要改 `api.ts`。`api.ts` 的函数都返回 Promise，并模拟 300~600 毫秒的延迟，让页面从现在起就处理好「加载中」的状态。

```ts
getTenant(): Promise<Tenant>                           // 侧边栏的公司名和团队名
listRuns(): Promise<RunSummary[]>                      // 侧边栏的「最近运行」
getRun(runId: string): Promise<SimulationRunView>      // 找不到时抛出 NotFoundError
listProducts(): Promise<ProductOption[]>               // 发起模拟页的商品
draftBrief(question: string): Promise<Brief>           // 「生成简报」：返回 mock/brief.json
startRun(brief: Brief): Promise<{ run_id: string }>    // 现在固定返回 "pulppal-3"
```

`lib/` 下的函数是**普通的同步函数**，名字、参数、输出必须和 `src/test/acceptance/format.test.ts` 一致：

| 函数 | 作用 | 例子 |
|---|---|---|
| `percent(part, total)` | 整数百分比，四舍五入；分母为 0 返回 `0%` | `percent(5, 11)` → `45%` |
| `formatCny(v)` | 人民币，去掉末尾多余的 0；`null` 显示 `—` | `0.6` → `¥0.6`，`3` → `¥3` |
| `formatTokens(n)` | 1 万以上按「约 N 万 token」 | `41200` → `约 4 万 token` |
| `formatRunTime(iso)` | **固定按北京时间**显示 | → `12月20日 14:32` |
| `priorityLabel(p)` | 1/2/3 → 先做/其次/可考虑 | |
| `severityLabel(s)` | 3/2/1 → 高/中/低 | |
| `biggestDropStage(funnel)` | 离开比例最高的环节，并列取靠前的 | → `'reviews'` |
| `estimate(n, withCompare)` | 每位买家 ¥0.03、0.3 分钟；对照实验再跑一遍；至少 3 分钟 | `estimate(20, true)` → `{ cost_cny: 1.2, minutes: 12 }` |

## 4. 路由

| 路径 | 页面 | 说明 |
|---|---|---|
| `/` | — | 跳转到 `/runs/pulppal-3` |
| `/new` | 发起模拟 | |
| `/runs/:runId` | 模拟总览 | |
| `/runs/:runId/buyers` | 模拟买家 | 支持 `?persona=P07`（选中某位买家）和 `?ids=P01,P05`（只显示这几位） |
| `/runs/:runId/report` | 建议报告 | 支持 `?tab=ops`；网址带 `#compare` 时，数据加载完后自动滚到对照实验 |
| 其他（包括不存在的 runId） | 404 | 「没找到这次模拟」+「返回总览」链接 |

## 5. 数据格式（`types.ts`）和标准示例数据

这份格式是**前端和后端之间的合同**：B3 阶段后端要按这个格式返回数据。环节 id 和 `platforms/amazon_us.yaml` 一致。

```ts
export type StageId = 'search_card' | 'detail_page' | 'reviews' | 'shipping_returns' | 'checkout';

export interface Tenant { id: string; display_name: string; team_label: string }   // 演示公司 / 产品与运营

export interface SimulationRunView {
  run_id: string;                 // "pulppal-3"
  run_label: string;              // "运行 #3"，面包屑里用
  is_sample_data: boolean;        // true 时每页显示「示例数据」标签
  question: string;               // "这款榨汁杯在美国亚马逊能卖吗？"
  product: { id: string; name: string; price_usd: number };
  platform: { id: string; label: string };          // { id: "amazon_us", label: "亚马逊美国" }
  created_at: string;             // ISO 时间，带时区
  duration_min: number;
  usage: { total_tokens: number; cost_cny: number | null; model_label: string };  // 费用未知时为 null，显示「—」
  conclusion: string;             // 一句话结论（由模型写）
  conclusion_emphasis: string;    // 结论里要加粗的那一段，一定是 conclusion 的子串
  stages: { id: StageId; label: string }[];         // 按浏览顺序
  n_personas: number;
  purchased: number;
  avg_purchase_intent: number;    // 0~100
  avg_intent_of_buyers: number;
  funnel: { stage: StageId; entered: number; left: number; top_reason: string }[];
  segments: { dimension_label: string; groups: { label: string; bought: number; total: number }[]; note: string }[];
  concerns: { topic: string; label: string; mentions: number; main_stage: StageId; severity: 1 | 2 | 3; quote_zh: string }[];
  featured_quote_ids: string[];   // 总览页「买家原声」展示哪几位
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
  mentions: number;  total: number;   // 显示为「9 / 20 位提到」
  stages: StageId[];
  quote_zh: string;
  persona_ids: string[];          // 「看这些买家 →」跳到 buyers?ids=...
}

export interface CompareResult {
  variant_label: string;          // "降价 $29.99"
  question: string;               // "如果把价格降到 $29.99 会怎样？"
  change: { field: string; from: number | string; to: number | string };
  metrics: { label: string; base: string; variant: string; delta: string; better: boolean | null }[];
  insight: string;
  insight_emphasis: string;       // insight 里要加粗的那一段
}

export interface RunSummary { run_id: string; title: string; subtitle: string; is_compare: boolean; href: string }
export interface ProductOption { id: string; name: string; price_usd: number }
export interface Brief { product_id: string; platform_id: string; questions: string[]; n_personas: number; compare: { field: string; to: number | string } | null }
```

### 标准示例数据（🔒 不许改）

`web/src/mock/` 下的 5 个文件由 `tools/gen_fixture.py` 生成，数字严格按定稿设计稿：

| 文件 | 内容 |
|---|---|
| `run_pulppal_3.json` | 一次完整的模拟：20 位买家（含设计稿里的 8 位）、漏斗、人群对比、顾虑、建议、对照实验 |
| `runs.json` | 侧边栏「最近运行」3 条，每条带跳转地址 `href` |
| `products.json` | 商品 2 个 |
| `tenant.json` | 演示公司 · 产品与运营 |
| `brief.json` | 「生成简报」返回的示例简报 |

关键数字：20 位买家，3 位下单；漏斗 20→16→11→6→4，各环节离开 4/5/5/2/1；平均购买意愿 42，下单的 3 位平均 72；本次花费 ¥0.6。

**页面上的数字只能从这些数据里读或算出来，不能写死在代码里。** 百分比由前端算（`percent`），JSON 里只存人数。

> 和设计稿的小差别：设计稿里有两处数字是手写示意，与真实买家数据对不上，示例数据以**算出来的为准**：运营篇第一条是「13 / 20 位提到」（设计稿写 12），产品篇第一条的说明是「5 位都提到了漏液」。

## 6. 页面说明和固定文案

所有页面共用一个外壳：左侧边栏 + 右侧内容。**页面主体必须放在 `<main>` 标签里**，侧边栏用 `<aside>` 或 `<nav>`。

**侧边栏**，从上到下：
- Logo「M」+「market-sim」+「演示公司 · 产品与运营」（后两段来自 `getTenant`）
- 「发起模拟」按钮（链接到 `/new`）
- 本次模拟：「总览」「模拟买家 20」「建议报告」三个链接
- 最近运行：3 条，点击跳到各自的 `href`。「对照：改价 $29.99」跳到 `/runs/pulppal-3/report#compare`

宽度小于 768px 时，侧边栏移到页面顶部（或收成菜单），内容区占满宽度。

下面带引号的是**固定文案**，测试会按原样查找，标点和空格都要一致（`·` 是中间点，`→` 是箭头，`…` 是一个省略号字符）。

### ① 发起模拟（`design/NewRun.dc.html`）
- 多行输入框，`<label>` 文字是「你的问题」，加「生成简报」按钮。
- 点击后调用 `draftBrief`：等待期间按钮文字变成「生成中…」并且不可点；返回后在下方显示简报（`data-testid="brief"`）。简报出来之前，页面上不能有 `brief`。
- 简报里有：
  - 商品「PulpPal 便携榨汁杯」、「售价 $39.99」
  - 平台「亚马逊美国」和 5 个环节
  - 这次要回答的 3 个问题（来自 `brief.json`）
  - 人数：「10 位」「20 位（推荐）」「50 位」三个按钮，默认 20，选中的按钮 `aria-pressed="true"`
  - 「同时做一组对照实验」：用 `<input type="checkbox">` 加 `<label>`，默认勾选
  - 预计花费 / 用时（`data-testid="estimate"`），格式「¥1.2 · 约 12 分钟」，用 `estimate()` 和 `formatCny()` 算，人数或勾选一变就立刻更新
- 「开始模拟」调用 `startRun`，然后跳到 `/runs/pulppal-3`。

### ② 模拟总览（`design/Main.dc.html`）
从上到下：
1. 标题区：面包屑「PulpPal 便携榨汁杯 / 运行 #3」、「示例数据」标签、问题作为 `<h1>`；信息标签「亚马逊美国」「20 位模拟买家」「售价 $39.99」「12月20日 14:32 · 用时 6 分钟」；按钮「导出 Markdown」「发送到飞书」（不可点）、「加一组对照实验」（跳到 `/new`）。
2. 一句话结论卡片：`conclusion`，其中 `conclusion_emphasis` 那段加粗；「看完整建议 →」链接到报告页。
3. 4 张关键数字卡片（`kpi-card`），顺序和内容：
   - 「模拟下单率」「15%」「20 位里有 3 位下单」
   - 「流失最多的环节」「评价区」「进来 11 位，走了 5 位（45%）」——用 `biggestDropStage` 算
   - 「平均购买意愿」「42」「/ 100」「下单的 3 位平均 72」
   - 「本次花费」「¥0.6」「约 4 万 token · 千问」
4. 转化漏斗：5 个环节各一行，再加最后一行「下单 · 3 位」，共 6 行（`funnel-row`）。每行：序号 + 环节名 +「· 20 位看到」（第一行）或「· 16 位进入」（其他行）+「走了 4 位 · 主要原因：价格比同类贵」。离开比例最高的那一行高亮，并加「流失最多」标签。
5. 不同人群的差别：3 张卡片，每组显示「25% · 3/12」这样的格式，加 `note`。
6. 买家最担心什么：表格，5 行（`concern-row`），列为 顾虑 / 提到的人「9 / 20」/ 主要出现在 / 严重程度「高」/ 一句原话。
7. 买家原声：3 张卡片（`quote-card`），按 `featured_quote_ids`。格式「Emily R. · 34 岁」「奥斯汀 · 在评价区离开」（下单的写「已下单」），中文原话 + 英文原话。点击跳到该买家（`buyers?persona=P01`）。「查看全部 20 位 →」链接到买家页。
8. 底部提示：「模拟结果 ≠ 真实用户。」+ 说明文字。

### ③ 模拟买家（`design/Buyers.dc.html`）
- 筛选按钮「全部 20 位」「下单 3 位」「中途离开 17 位」，人数由代码统计，选中的 `aria-pressed="true"`。
- 左边买家列表（每位一个 `persona-item`，可以点击），右边选中买家的详情（`persona-detail`）：名字、年龄城市、结果（「已下单」或「离开于评价区」）、年收入、价格敏感度、买来做什么、购物习惯、「最后的购买意愿」「38 / 100」、浏览路径。
- 浏览路径**固定 5 步**（每步一个 `journey-step`），每步标「继续」「在这里离开」「下单」或「没有走到这一步」，显示当时的想法、原话和「顾虑：漏液」。
- 网址没有 `?persona=` 时默认选中列表第一位；点某位买家时把 `?persona=P06` 写进网址，刷新后仍然选中。
- 带 `?ids=P01,P03` 打开时，列表只显示这几位，顶部显示「只显示与该建议相关的 2 位」和「显示全部」按钮，点了以后显示全部 20 位。

### ④ 建议报告（`design/Report.dc.html`）
- 标题区：「导出 Markdown」「发送到飞书」（不可点）。
- 两个标签页「产品篇 · 给产品」「运营篇 · 给运营」：外层 `role="tablist"`，每个 `role="tab"`，当前的 `aria-selected="true"`；切到运营篇时网址加 `?tab=ops`，刷新后保持。
- 建议卡片（`rec-card`），每条：「先做 / 其次 / 可考虑」+ 标题 +「9 / 20 位提到」+「出现在：评价区」+ 原因 +「建议怎么做」+ 要做的事 + 原话 +「看这些买家 →」链接（地址是 `/runs/pulppal-3/buyers?ids=P01,P02,...`，`ids` 是第一个参数）。
- 对照实验：外层元素 `id="compare"`，标题用 `compare.question`；指标用真正的 `<table>`（`data-testid="compare-table"`），表头「指标 / 原方案 $39.99 / 降价 $29.99 / 变化」，5 行全部显示，包括「提到漏液 9 位 9 位 没变」；下面是 `insight`，`insight_emphasis` 加粗。`compare` 为 null 时整节不显示。
- 底部「方法与局限」。

### 每个页面都要处理的状态
- **加载中**：显示占位块或「加载中…」，不能白屏。
- **找不到这次运行**：显示 404 页面的内容。
- **取数据出错**：显示「加载失败」和「重试」按钮。
- 页面运行时**浏览器控制台不能有任何报错**（包括 React 的 key 警告）。

## 7. 测试用的标记（`data-testid`）

自动化测试靠这些标记找元素，**名字必须一模一样**：

| 标记 | 在哪 | 数量 |
|---|---|---|
| `kpi-card` | 总览：关键数字卡片 | 4 |
| `funnel-row` | 总览：漏斗每一行（含最后的「下单」） | 6 |
| `concern-row` | 总览：顾虑表的每一行（`<tr>`） | 5 |
| `quote-card` | 总览：买家原声卡片 | 3 |
| `persona-item` | 买家页：列表里每位买家（可点击） | 随筛选变化 |
| `persona-detail` | 买家页：右侧详情 | 1 |
| `journey-step` | 买家页：浏览路径每一步 | 5 |
| `rec-card` | 报告页：建议卡片 | 每个标签页 3 |
| `compare-table` | 报告页：对照实验的 `<table>` | 1 |
| `brief` | 发起模拟页：简报区域 | 生成后 1 |
| `estimate` | 发起模拟页：预计花费 / 用时 | 1 |

## 8. 视觉规范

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
- **字号**：页面标题 30px（手机 24px），区块标题 18px，正文 14~15px，说明文字 12~13px。
- **圆角**：卡片 14px，按钮 8px，标签 999px。
- **按钮**：可点击的区域不小于 44px。
- **颜色区分**：继续 / 流失用蓝 / 橙区分，不用红 / 绿。
- **无障碍**：按钮、链接、输入框都用真实的 HTML 标签；筛选和人数按钮加 `aria-pressed`；标签页用 `role="tab"` + `aria-selected`；图标加 `aria-hidden`。

### 手机宽度（390px）不许横向溢出

上一版在手机上出现了横向滚动条。原因通常是网格或弹性布局的子元素被长内容撑宽。写 CSS 时遵守这几条：

- 网格列写 `minmax(0, 1fr)`，**不要只写 `1fr`**（`1fr` 的最小宽度是内容宽度，会被撑开）。
- 弹性布局里会被压缩的子元素加 `min-width: 0`。
- 固定宽度的标签列（比如漏斗左边的环节名）在手机上改成上下排列，不要写死 110px 这种窄列。
- 表格外面包一层 `overflow-x: auto` 的容器，让表格自己在框里滑动，而不是撑宽整个页面。
- 长文字允许换行（`overflow-wrap: anywhere`）。

测试会检查每个页面的 `document.documentElement.scrollWidth <= clientWidth`。

## 9. 给 Devin 的提示

- 先做共用部分：侧边栏、CSS 变量、`types.ts`、`api.ts`、`lib/`，跑通单元验收测试；再一页一页做，每做完一页跑一次端到端测试。
- 设计稿里的 HTML 结构和行内样式可以直接参考，但要拆成合理的 React 组件，把行内样式移到 CSS 文件里。
- 仓库主人是零基础，会读你的代码学习。组件不要拆得太碎，一个页面一个文件加几个共用组件就够了。关键的地方写中文注释。
- 「给新手的说明」里请讲清楚：
  - React 组件是什么、`useState` 和 `useEffect` 在这里分别做什么
  - 为什么要有 `api.ts` 这一层
  - 为什么示例数据和验收测试要锁住、由仓库主人来定
