# 模拟引擎说明（B3a）

> 这份文档用大白话解释：一次模拟是怎么跑起来的、每个文件负责什么、出问题该看哪里。
> 配套：[B3A_PLAN.md](B3A_PLAN.md) · [B3A_SPEC.md](B3A_SPEC.md) · [B3A_TEST_STANDARD.md](B3A_TEST_STANDARD.md)

## 1. 一句话理解

输入一个商品，系统自动"造"一批虚构买家，让他们像真人一样逐个环节逛商品，
有人中途离开、有人最后下单，最后汇总成一份能给老板看的报告。
**B3a 阶段全程用假模型（fake LLM），不联网、不花钱、结果完全可重复。**

## 2. 流水线六个步骤

```text
骨架抽样 → 人设补全 → 逐环节模拟 → 纯代码统计 → 模型分析 → 报告+存档
（代码）   （模型）    （模型）      （代码）     （模型）    （代码）
```

注意这个交错 pattern：**比例和数字永远由代码控制，文字细节才交给模型**。
这是整个引擎最重要的设计——模型擅长编"具体的人"和"像人说的话"，
但不可靠于"20% 的人是低收入"这种比例控制，更不能让它自己算统计数字。

### 第 1 步：骨架抽样（`core/personas.py`）

代码按平台配置（`platforms/amazon_us.yaml`）里的权重，用 `random.Random(seed)`
抽出一批"人设骨架"：每个骨架只有五个分层维度（年龄段、收入档、价格敏感度、
为谁买、购买意愿）和一个 id（P01、P02……）。

为什么用 seed？因为传入同一个 seed 就能复现同一批人，测试和排查问题才有意义。

### 第 2 步：人设补全（`core/personas.py`）

把骨架 JSON 填进 `prompts/persona_generator.md`，让（fake）模型补全姓名、职业、
动机、预算等细节。**就算模型偷改分层维度，代码也会用骨架原值覆盖回来**——
抽样比例是底线，不能商量。

### 第 3 步：逐环节模拟（`core/simulate.py`）

每个买家一段独立的多轮对话：system 里是他的人设，然后按平台顺序逐环节发
商品信息（搜索结果卡片 → 详情页 → 评价区 → 物流退货 → 结账）。每轮模型输出
一个 JSON：继续还是离开、顾虑、购买意愿、一句心里话。

两个关键规则：

- **信息隔离**：每个环节只能看到 `get_stage_view` 允许的商品分块。
  评价区看不到物流政策，搜索结果页看不到详情——因为真人也是这样逐步了解商品的。
  `internal`（成本、供应商）任何环节都看不到。
- **leave 即停止**：买家离开后不再发后面的环节。合法的离开是"决定"，
  不是失败，绝不能因为想让购买率好看而重跑。

多个买家用 `asyncio.Semaphore` 并发（默认 5 个同时）。单个买家失败不影响别人，
最多完整重试 2 次（从头开始，不拼半截旅程），仍失败就记入 `errors`。

### 第 4 步：纯代码统计（`core/stats.py`）

`compute_stats` 是纯函数：不读文件、不调模型、不看时间。它先做一件重要的事——
**甄别有效旅程**：顺序错乱、中途 continue 后没有下文、topic 不在平台分类表的
旅程一律排除（列入 `excluded_persona_ids`），不参与任何分母。宁可少算几个人，
也不能让坏数据混进漏斗。

然后计算：漏斗、离开原因分布、购买意愿分布、五个人群维度的分组转化、顾虑聚合
（同一买家重复提同一 topic 只算 1 人）。

### 第 5 步：模型分析（`core/analyze.py`）

把统计结果和**确定性地挑选的**买家证据（最多 30 条问题证据 + 10 条购买者证据）
交给分析模型。规则是：模型只能解读，不能发明数字；建议必须引用真实存在的买家 id，
不存在的 id 会被代码过滤掉。

### 第 6 步：报告和存档（`core/report.py`、`core/pipeline.py`）

`build_run_view` 把内部数据转成前端合同 `SimulationRunView`（对照 `web/src/types.ts`）；
`render_markdown` 生成给人看的 Markdown。然后：

1. `save_run` 在一个事务里把 run + personas + stage_results + report 写进数据库（正式记录）；
2. 同一份内容写到 `outputs/<租户>/<run_id>/report.md` 和 `run_view.json`（方便查看的副本）。

## 3. 每个文件负责什么

| 文件 | 职责 | 出问题先看这里 |
|---|---|---|
| `llm/fake.py` | 离线假模型：确定性输出，三种任务（人设/购物/分析） | fake 输出不合法、没有区分度 |
| `llm/prompts.py` | 读提示词 Markdown、`{{变量}}` 替换 | 提示词变量漏传报错 |
| `llm/json_client.py` | JSON 提取 + pydantic 校验 + 纠错重试 | 模型输出格式问题的重试逻辑 |
| `core/personas.py` | 骨架抽样 + 人设补全 | 人群比例不对、seed 不可复现 |
| `core/simulate.py` | 单买家多轮模拟 + 并发 + 失败隔离 | 买家提前离开异常、并发问题 |
| `core/stats.py` | 纯代码统计 | 漏斗/分组数字对不上 |
| `core/analyze.py` | 证据选择 + 分析调用 | 建议没有证据、引用了不存在的买家 |
| `core/report.py` | run_view 和 Markdown 生成 | 前端字段缺失、label 不对 |
| `core/pipeline.py` | 串联全流程、数据库和文件输出 | 状态流转、失败现场保存 |

## 4. 两种"重试"千万别混淆

1. **JSON 层重试**（`chat_json` 内部）：模型输出格式坏了，把错误反馈给它，
   最多再试 2 次。纠错过程发生在**复制的临时对话**里，不污染买家的扮演记忆。
2. **整人重试**（`simulate_all` 外层）：整个买家失败（例如连续坏 JSON），
   从第一个环节完整重来，最多 3 次尝试。

以后接真实模型时，每次重试都是真金白银，所以测试里会数清楚这两种调用次数。

## 5. 怎么手动验证

```powershell
# 完整跑一次 20 人模拟（离线、不花钱）
python -m market_sim run --tenant demo_company --product pulppal-juicer --platform amazon_us --n 20 --fake-llm --seed 42
```

成功后会打印 run_id、购买人数、报告路径。打开
`outputs/demo_company/<run_id>/report.md` 看人读的报告，
`run_view.json` 看前端要渲染的数据。

## 6. 常见失败怎么排查

| 现象 | 可能原因 | 看哪里 |
|---|---|---|
| `生成人设失败` | 提示词变量没填全 / fake 输出不合法 | `llm/prompts.py` 的变量检查、`core/personas.py` 的 validate |
| 某些买家进 `errors` | 单个买家连续 3 次失败 | run 的 `errors` 字段有 persona_id 和简短原因 |
| `没有有效买家` | 所有人失败或旅程全部无效 | `stats.excluded_persona_ids`；检查 simulate 层 |
| 前端数字对不上 | 报告层用了计划人数而不是有效人数 | `core/report.py` 的 `n_personas` 口径 |
| 数据库有报告但 outputs 没有 | 文件写出失败 | 报错会明确说「数据库已保存但本地文件写出失败」 |

## 7. B3a 故意不做的事

- 不调用真实模型——所以 `usage` 永远是 0，`is_sample_data` 永远是 true；
- 不做对照实验（`compare` 固定 null，`overrides` 传入非空会报错）；
- 不做 API 和前端联调——那是 B3b 的事。
