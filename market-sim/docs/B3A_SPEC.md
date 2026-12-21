# B3a 规格：模拟引擎（假模型）

> 配套文档：[B3a 计划](B3A_PLAN.md) · [B3a 测试标准](B3A_TEST_STANDARD.md)
>
> 这份文档是 B3a 的实现合同。实现时如果发现矛盾，不要悄悄改设计，要在 PR 里写明。

## 1. 总体要求

B3a 实现一条完整但完全离线的模拟流水线。除了读取本地知识库和写本地数据库/文件外，不访问网络，不调用真实大模型。

核心原则：

1. **分布由代码控制，细节由模型补全。** 人群比例不能交给模型自由发挥。
2. **统计由代码计算，分析由模型解释。** 模型不能发明数字。
3. **内部存储结构和前端视图结构分开。** 数据库存 `SimulationRun`；前端要 `SimulationRunView`。
4. **单个买家失败不能拖垮整次运行。** 错误写入 `errors`，能统计多少就统计多少。
5. **fake 也要有区分度。** 不同买家应在不同环节离开或购买，否则统计和报告无法验证。

## 2. 错误类型

新增 `EngineError(RuntimeError)`（可放在 `market_sim/core/errors.py` 或 `core/pipeline.py`）：

- 对外消息使用中文概括，例如 `生成人设失败`、`模拟买家 P03 失败`、`生成报告失败`。
- 不把模型返回的原文、商品完整 JSON、人设完整 JSON、密钥或数据库连接串放进错误。错误原因只能使用代码生成的简短类别，例如 `第 3 次仍不是合法 JSON` 或 `concern topic 不在平台分类表中`。
- 每个买家的错误写入 `SimulationRun.errors`：`{"persona_id": "...", "stage": "...", "message": "简短原因"}`。失败环节未知时 `stage` 用 null。
- CLI 捕获 `ConfigError`、`DatabaseError`、`EngineError`，打印中文，退出码 1，不打印 Traceback。

## 3. fake LLM client

文件：`market_sim/llm/fake.py`。

接口和真实 `LLMClient.chat` 保持一致：

```python
ChatResult = llm.client.ChatResult

class FakeLLMClient:
    def chat(
        self,
        messages,
        *,
        max_tokens: int | None = 256,
        temperature: float | None = None,
    ) -> ChatResult: ...
```

要求：

- 不初始化 OpenAI client，不读取 API key，不访问网络。
- 根据**受调用方控制的 system 提示词**判断当前任务类型，不能只看商品正文里可能出现的标签：包含「消费者研究专家」是人设补全；包含「完全代入下面这位买家」是购物模拟；包含「资深的跨境电商分析师」是报告分析。都不匹配时抛 `EngineError`，不能随意猜。这样即使商品数据恶意写入 `<persona_skeletons>` 或 `<stats>`，也不会改变任务类型。
- 输出必须是 JSON 字符串，字段满足对应 pydantic 结构。
- 同一输入必须得到同一输出；可以用 SHA256 哈希做确定性的伪随机选择，不能用系统随机数。
- `usage` 全部返回 0，避免把假 token 数当成真实成本。
- `model` 返回 `fake-llm`。
- 正常 fake client 应尽量无状态；如果支持 scripted responses / failure plan，必须用锁或按调用方隔离，保证并发测试时线程安全。scripted 能力只用于测试，不影响正常 fake 行为。
- fake 买家要根据人设和价格、评分、差评、配送等信息做出不完全相同的决定；不能所有人都在第一步离开，也不能所有人全部购买。
- fake 分析也不能只输出空建议：只要证据里同时存在产品类问题（如质量、性能）和运营类问题（如价格、页面信息、物流），就应至少各生成一条有证据引用的建议。

## 4. 提示词读取和变量替换

B3a 需要一个简单、明确的提示词工具，不引入模板引擎：

1. 从 `prompts/*.md` 用 UTF-8 读取文本。
2. 按 Markdown 一级标题拆分：
   - `# 系统提示词`
   - `# 用户消息`
   - `# 环节消息（每个环节发送一次）`
3. 只支持 `{{变量名}}` 字符串替换；不执行 Python/JS，不嵌套解析变量值里的 `{{...}}`。
4. 替换完成后如果还残留 `{{...}}`，说明调用方漏传变量，必须抛 `EngineError`，不能带着模板发给模型。
5. `skeletons_json`、`persona_json`、`stage_data`、`stats_json`、`evidence_json` 等结构化内容统一用 `json.dumps(..., ensure_ascii=False, sort_keys=True)`，保证 fake client 的输入稳定。
6. `concern_topics` 按平台配置顺序渲染成 `topic：中文说明` 的多行文本。
7. 提示词文件本阶段原则上不修改；唯一预先允许的例外是第 7 节说明的 `shopper_simulator.md` 机器 `stage_id` 最小修正。其他不一致都要写进 PR 的「文档问题」。

## 5. JSON 调用和重试

文件建议：`market_sim/llm/json_client.py`。

提供类似：

```python
@dataclass
class JsonChatResult:
    value: object       # pydantic 校验后的对象
    content: str        # 最后一次合法输出的原文
    attempts: int       # 实际调用了几次模型


def chat_json(client, messages, schema, *, max_retries=2, validate=None) -> JsonChatResult:
    """调用 chat，提取 JSON，用 pydantic schema 校验。"""
```

规则：

1. `chat_json` **不修改调用方传入的 messages**。它内部复制一份临时对话用于纠错；这样格式错误和纠错提示不会污染买家后续环节的角色扮演记忆。
2. 调用方如果需要多轮记忆，只在成功后把 `content` 作为一条 assistant 消息追加到自己的 messages 里。
3. 去掉模型输出首尾空白；允许去掉 `` ```json `` 代码围栏，但不执行任何 Python/JS 代码。
4. 用 `json.JSONDecoder().raw_decode` 提取第一个 JSON 对象；除首尾空白外还有多余文字会导致失败。
5. 用 pydantic 校验。校验失败或 JSON 解析失败都算一次失败。
6. `validate` 是可选回调，用来检查 pydantic 表达不了的上下文规则，例如「stage 必须等于当前环节」「topic 必须在平台分类表」。它抛 `ValueError` 时同样算一次校验失败。
7. 失败时在临时对话里追加模型回复和一条简短 user 纠错消息，例如：`你刚才的输出不是合法 JSON 或不满足字段要求：... 请只输出修正后的 JSON。` 反馈不包含模型上一轮的完整原文。
8. `max_retries=2` 表示第一次失败后最多再试 2 次，总共最多 3 次。
9. 仍失败则抛 `EngineError`。错误不包含模型输出的任何原文摘录，只包含代码生成的失败类别。
10. 本阶段只把 fake client 传入；真实 client 的接入留到 B3b 之后。

## 6. 人设生成（`core/personas.py`）

### 6.1 骨架抽样

提供：

```python
def sample_persona_skeletons(platform: PlatformConfig, n: int, seed: int) -> list[dict]:
    ...
```

规则：

- 使用 `random.Random(seed)`，不能直接用全局随机数。
- 平台配置必须包含 `age_band`、`income_band`、`price_sensitivity`、`purchase_for`、`shopping_intent` 五个维度；缺任何一个都在抽样前用 `EngineError` 中文报错，不能静默补默认值。
- 每个维度按 `platform.persona_dimensions` 的权重独立抽样；配置里没有联合分布，所以代码不能自行编造维度之间的相关性。
- 每个骨架至少包含：`id`、`age_band`、`income_band`、`price_sensitivity`、`purchase_for`、`shopping_intent`。
- `id` 使用 `P01`、`P02`……格式，便于报告引用。
- `price_sensitivity` 转成 int；其他分层值保持字符串。
- `n` 必须在租户配置的 `1 ~ max_personas` 之间；这个检查可以在 pipeline 做。
- 同一个 `platform + n + seed` 必须得到完全相同的骨架；不同 seed 大概率不同。

### 6.2 补全人设

提供：

```python
def generate_personas(platform, product, n, seed, llm_client) -> list[Persona]:
    ...
```

规则：

1. 先抽样骨架，再读取 `prompts/persona_generator.md` 填变量。
2. `platform_name` 使用 `platform.name`，`market_description` 使用平台同名字段；`search_query` 来自商品资料；`skeletons_json` 用 JSON 字符串。
3. 调 `chat_json` 得到 `{"personas": [...]}`。
4. 返回人数必须等于 `n`，id 必须与骨架一一对应且不能重复。
5. **不信任模型对分层维度的输出**：解析模型结果时使用允许这些字段缺失或类型不严的中间结构，先由代码用骨架值覆盖/补回 `age_band`、`income_band`、`price_sensitivity`、`purchase_for`、`shopping_intent`，再用 B2 的严格 `Persona` 校验。这样模型偷改或漏填分层字段只会被纠正，不会浪费重试；`age_band` 作为 `Persona` 的额外字段保留。
6. `review_reading_habit` 必须是 `skim`、`normal`、`deep` 之一。
7. 年龄要和 `age_band` 大致一致：`18-24` 这类区间要落在区间内，`65+` 要不小于 65；无法识别的自定义年龄段可以跳过这项检查，但必须原样保留。
8. pydantic 使用 B2 的 `Persona` 模型；额外字段允许保留。
9. fake client 可以一次返回全部人设；真实模型以后也按这个接口，不改变流水线。

## 7. 购物模拟（`core/simulate.py`）

### 7.1 单个买家

提供：

```python
def simulate_persona(persona, product, platform, llm_client) -> list[StageResult]:
    ...
```

规则：

- 按 `platform.stages` 顺序逐环节发送消息。
- 每个环节的商品数据只能通过 B1 的 `get_stage_view(product, platform, stage.id)` 获取。
- `stage_data` 是当前环节 view 的 JSON 字符串；不能包含后面环节，也不能包含 `internal`。
- 单个人设使用同一段 messages：system 是填好变量的 `prompts/shopper_simulator.md`（`platform_name` 用 `platform.name`），每轮追加环节用户消息和模型回复。
- `stage_index` 从 1 开始，`stage_total` 是平台环节总数。
- 环节用户消息里必须显式包含机器 `stage_id`（例如 `stage_id: reviews`）。现有 `shopper_simulator.md` 没有这个变量，却要求模型输出英文 stage id；B3a 实现时允许对提示词做这一处最小修正，并在 PR 里单独说明。
- 最后一个环节必须填 `last_stage_note`：`这是最后一步：continue 表示你下单购买，leave 表示放弃购买。`；其他环节为空字符串。
- 每轮输出用 `StageResult` 校验，并用 `validate` 要求 `result.stage == 当前环节 id`。
- `concerns[*].topic` 必须在平台 `concern_topics` 中；不在时视为校验失败并重试。
- `leave` 时的 `leave_reason_topic` 也必须属于 `concern_topics`。
- `decision == "leave"` 后立即停止，不再请求后面的环节。

### 7.2 并发和失败隔离

提供：

```python
async def simulate_all(personas, product, platform, llm_client, max_concurrency) -> tuple[dict[str, list[StageResult]], list[dict]]:
    ...
```

规则：

- 用 `asyncio.Semaphore(max_concurrency)` 控制并发。
- 返回的 journeys 顺序必须按输入 personas 顺序排列，不能按谁先跑完的并发完成顺序排列；否则同一 seed 的结果不稳定。
- `max_concurrency` 必须在 1 ~ 20；租户默认配置是 5。
- fake client 本身是同步函数时，可以用 `asyncio.to_thread` 避免阻塞事件循环；实现要保持简单。
- 所有异步异常都要被收集，不能出现 unhandled task warning。
- 单个买家失败不影响其他买家。
- 单个买家整体失败时，最多再完整重试 2 次（总共最多 3 次尝试）；每次重试都从第一个环节重新开始，不能复用上一次失败的半条旅程。
- 仍失败才写入 errors：`persona_id`、失败环节（未知则为 null）、简短 message。
- 不能为了拿更高购买率而反复重跑；只有异常、JSON/校验失败、模型调用失败才允许重试，合法的 `leave` 决定绝不能重试。
- JSON 坏输出先在 `chat_json` 层做纠错重试；整人重试是外层兜底。实现和测试都要能区分这两种调用次数。

## 8. 统计（`core/stats.py`）

`compute_stats(personas, journeys, platform) -> dict` 必须是纯函数：不读文件、不调用模型、不依赖当前时间。

### 8.1 有效旅程

每个 persona id 的旅程只有满足下面全部条件才算有效：

- 至少有一条 StageResult；
- stage 序列是平台环节顺序的一个前缀；
- 除最后一条外，前面的 decision 都必须是 `continue`；
- 最后一条如果是 `leave`，是有效离开；如果最后一条所在环节就是平台最后一个环节，且 decision 是 `continue`，是有效购买；
- 所有 `concerns[*].topic` 和 `leave_reason_topic` 都必须属于平台 `concern_topics`；
- 其他情况（例如中途 continue 后没有后续、leave 后又出现环节、环节顺序错乱、topic 非法）都无效。

无效、缺失或失败的旅程不参与任何分母，并列入 `excluded_persona_ids`。有效 persona id 按输入 personas 顺序列入 `valid_persona_ids`。

### 8.2 统计规则

1. `funnel`：每个环节 `entered` = 有效旅程长度到达该环节的人数；`left` = 在该环节离开的人数；`reasons` 是该环节所有 `leave_reason_topic` 的计数列表（count 从大到小，并列按平台顺序）；`top_reason` 是 `reasons` 第一项的 topic，无人离开为空字符串。
2. `leave_reasons`：汇总所有有效离开者的 `leave_reason_topic`，形状是 `{"topic": ..., "count": ...}`。按 count 从大到小排序；并列按平台 `concern_topics` 顺序。
3. `purchased`：完整通过 checkout 且最后 decision 是 continue 的人数。
4. `final_purchase_intent`：每位有效买家取其旅程最后一条的 `purchase_intent`。
5. `avg_purchase_intent`、`avg_intent_of_buyers`：用「四舍五入且 .5 向上」的整数；没有有效买家时 `avg_purchase_intent` 为 0，没有购买者时 `avg_intent_of_buyers` 为 0。
6. `purchase_intent_distribution`：按最终购买意愿分 5 个固定桶：`0-19`、`20-39`、`40-59`、`60-79`、`80-100`。每桶都有 `range` 和 `count`，没有人的桶也保留，方便前端或报告以后直接画分布。
7. `segments`：按 `age_band`、`income_band`、`price_sensitivity`、`purchase_for`、`shopping_intent` 五个维度分组。维度顺序按平台配置；组顺序按平台配置里的选项顺序；缺失、空值或不在配置选项里的值归入最后的 `unknown` 组，`unknown` 组只有在人数大于 0 时才出现。`price_sensitivity` 分组键使用字符串。每组统计 `bought/total`，配置里存在但本次为 0 人的组也保留。
8. `concerns`：同一个买家在同一个 topic 上提多次也只算 1 人。`severity` 取该主题最高严重度；`main_stage` 取最高严重度第一次出现的环节；`quote_zh` 取同一条 StageResult 的 quote。若并列，按环节顺序、买家输入顺序取前者。`persona_ids` 按买家输入顺序排列。整体按 mentions 从多到少、severity 从高到低、平台 topic 顺序排序。
9. 统计结果只允许 JSON 基本类型，方便存进 B2。

`compute_stats` 返回形状固定为：

```json
{
  "funnel": [{"stage": "search_card", "entered": 20, "left": 3, "top_reason": "price", "reasons": [{"topic": "price", "count": 2}]}],
  "leave_reasons": [{"topic": "price", "count": 5}],
  "purchased": 4,
  "avg_purchase_intent": 48,
  "avg_intent_of_buyers": 82,
  "purchase_intent_distribution": [{"range": "0-19", "count": 3}],
  "segments": [{"dimension": "income_band", "groups": [{"value": "low", "total": 6, "bought": 1}]}],
  "concerns": [{"topic": "quality_leak", "mentions": 5, "main_stage": "reviews", "severity": 3, "quote_zh": "...", "persona_ids": ["P01"]}],
  "valid_persona_ids": ["P01"],
  "excluded_persona_ids": []
}
```

report 层再把 `dimension/value/topic` 转成前端显示 label；stats 层保留机器 id，方便测试和跨语言处理。

## 9. 分析（`core/analyze.py`）

规则：

1. 读取 `prompts/report_analyst.md`，填入商品摘要、平台名（`platform.name`）、stats JSON、证据 JSON。
2. `product_summary` 固定只包含这些公开字段：`name`、`category`、`search_query`、`price_usd`（来自 `search_card.price_usd`）、`rating`、`review_count`。不能直接把整个商品 JSON 填进去，尤其不能包含 `internal`。
3. 证据只能来自 stats 判定为有效的真实人设和 StageResult，不能引用 `excluded_persona_ids`。每条证据至少包含 persona id、stage、decision、purchase_intent、quote_zh、concerns、离开原因。
4. 证据选择必须确定：问题证据候选是「有 concerns 或 decision=leave」的 StageResult；排序时 leave 记录在前，其次按该记录最高 severity 从高到低，完全并列再按买家输入顺序、环节顺序。最多取 30 条。另可附最多 10 条成功购买者在 checkout 的记录（按买家输入顺序，且不与问题证据重复）。不能随机抽样。
5. 调 `chat_json` 得到分析结果。建议使用 pydantic 模型 `AnalysisResult` 校验：
   - `one_page_summary`: list[str]，至少 1 条；
   - `top_actions`: list，元素至少包含 `owner`（`产品` 或 `运营`）、`action`、`why`、`target_stage`、`evidence_persona_ids`；
   - `product_section`: dict；
   - `ops_section`: dict；
   - `featured_quote_persona_ids`: list[str]；
   - `caveats`: list[str]；
   - 使用 `extra="allow"` 保留其他字段。
6. 代码要过滤 `featured_quote_persona_ids` 和建议里的 persona id，不存在的 id 删除。
7. 分析模型不能改统计数字；报告层所有数字仍以 stats 为准。
8. 分析失败属于整场运行的致命失败：pipeline 记录 failed，不生成半份报告。

## 10. 报告（`core/report.py`）

### 10.1 SimulationRunView

生成严格符合 `web/src/types.ts` 的 dict。关键映射：

- `run_id`：数据库运行 id。
- `run_label`：全部有效时为 `商品名 · N 人模拟`；有失败买家时为 `商品名 · N 人模拟（X 人有效）`，其中 N 是计划人数，X 是有效人数。
- `is_sample_data`：B3a 使用 fake 模型时固定为 `true`，避免把假模型结果误当真实模型结果。
- `question`：用户本次输入的问题；CLI 可用默认问题或 `--question`。
- `product`：id、商品显示名、`search_card.price_usd`。
- `platform`：id、显示 label。
- `created_at`：UTC ISO 8601 字符串。
- `duration_min`：实际耗时分钟数，保留 1 位小数。
- `usage`：fake 阶段为 `{"total_tokens": 0, "cost_cny": 0, "model_label": "fake-llm（未调用真实模型）"}`。
- `conclusion`：取分析结果前 1~2 条 `one_page_summary` 连成一段；`conclusion_emphasis` 必须是 `conclusion` 的精确子串。确定规则是：第一条摘要不超过 60 字时用它本身，超过时取前 60 个字符。没有有效摘要时使用保守文案 `本次模拟没有生成有效结论`，emphasis 也用同一句话。
- `stages`：来自平台配置的 id 和 label。
- `n_personas`：**有效买家数**，不是计划人数。只有有效买家才进入 `personas`，否则漏斗和前端合同会对不上。
- `personas`：每个有效内部 `Persona + journey` 映射为 `PersonaView`。
- `outcome`：完整通过 checkout 为 `purchased`，否则 `left`。
- `left_at`：离开环节；购买者为 null。
- `final_purchase_intent`：该买家旅程最后一条的 `purchase_intent`。
- 买家分层 label 映射：`low/middle/high` → `低收入/中等收入/高收入`；`self/gift/family` → `自用/送礼/家庭使用`；`ready_to_buy/comparing/browsing` → `准备购买/比较中/随便看看`；配置里存在但映射表没有的值原样显示；空值或 stats 的 `unknown` 显示为 `未知`。
- journey 内部映射：`reasoning` → `reasoning_zh`；`quote_en/quote_zh` 非空时保留；`concerns` 是中文 label 列表，同一环节重复 label 只保留一次。
- 顶层 `concerns`：保留 stats 的机器 `topic`，同时提供平台配置里的中文 `label`；最多取前 5 个主题，和设计稿表格一致。
- funnel 的 `top_reason` 也要从机器 topic 转成中文 label；无人离开用 `—`。
- `compare`：B3a 固定 null。

前端 `StageId` 当前只支持：`search_card`、`detail_page`、`reviews`、`shipping_returns`、`checkout`。如果平台配置了其他 id，report 层必须用 `EngineError` 中文报错，不能生成前端读不懂的数据。

### 10.2 人群对比卡片

stats 仍计算五个维度，但前端设计稿总览页只放 3 张卡片。report 层固定输出这三组：

1. `按价格敏感度`：
   - 1、2、3 合并为 `不敏感（1–3 分）`；
   - 4、5 合并为 `敏感（4–5 分）`。
2. `按购买目的`：
   - `self/gift/family` → `自用/送礼/家庭使用`；
   - 只显示本次人数大于 0 的组；配置里存在但映射表没有的值原样显示，stats 的 `unknown` 显示为 `未知`。
3. `按年龄`：
   - `18-24` 和 `25-34` 合并为 `18–34 岁`；
   - 其他已知年龄段合并为 `35 岁以上`；
   - 缺失年龄段如有则显示 `年龄未知`。

每组保留 `bought/total`。三张卡片都只显示 `total > 0` 的分组；0 人分组仍保留在 stats 里，但不放进前端卡片，避免出现 `0/0`。`note` 必须是根据数据生成的保守事实，不允许编造原因：

- 如果最小非零分组少于 3 人：`部分分组人数少于 3 位，只作方向参考。`
- 否则：`分组基于本次有效模拟买家，只作方向参考。`

收入和购物意图仍保留在 stats 里，供 Markdown 或以后分析使用；本阶段总览页不显示成额外卡片。

### 10.3 建议卡片

把分析结果里的 `top_actions` 转换成前端 `recommendations`：

- `owner == "产品"` 放入 `product`，`owner == "运营"` 放入 `ops`；其他 owner 跳过。
- 每条建议有 `priority/title/why/todo/mentions/total/stages/quote_zh/persona_ids`。
- `title` 用 `action`，`why` 用 `why`。
- `persona_ids` 只保留真实存在且有效的 id，按分析输入顺序去重；如果一个有效 id 都没有，这条建议跳过，不能编造证据。
- `mentions` 是这些 id 的数量；`total` 是有效买家总数。
- `target_stage` 是合法 StageId 时直接放入 `stages`；如果它等于平台某个环节的 `name` 或 `label`（例如 `评价区`），先映射回机器 id；都不匹配时 `stages` 为空列表。
- `quote_zh` 从这些买家的真实 journey 中选择：优先目标环节的第一句非空 quote，其次任意环节的第一句非空 quote；都没有则为空字符串。
- `todo` 用固定、保守的三步：
  1. `action` 本身；
  2. `核对 {mentions} 位相关模拟买家的原话，确认改动覆盖他们的具体顾虑`（把 `{mentions}` 替换成实际人数）；
  3. `在下一次模拟中观察目标环节流失是否下降`（没有目标环节时写「观察相关指标是否改善」）。
- 每类最多 5 条，优先级按分析顺序从 1 开始，超过 3 条时 priority 用 3。
- 如果没有符合条件的建议，对应分组就是空列表；Markdown 里用 caveats 说明，不能硬编建议。

`featured_quote_ids` 按分析结果顺序过滤：id 必须存在、属于有效买家、并且该买家至少有一条非空 `quote_zh`；去重，最多 5 个。

### 10.4 Markdown 和文件

- `render_markdown(run_view, analysis, stats) -> str`；第三个参数是必须的，因为购买意愿分布和完整离开原因分布在内部 stats 里，前端 run_view 只保留页面需要的摘要。
- 至少包含：结论、漏斗、离开原因、购买意愿分布、人群对比、主要顾虑、产品建议、运营建议、代表性原话、方法说明、警告（说明这是 fake 模型）。
- pipeline 默认把结果写入 `outputs/<tenant_id>/<run_id>/report.md` 和 `outputs/<tenant_id>/<run_id>/run_view.json`；传入自定义 `output_root` 时也保持同样的 `<tenant_id>/<run_id>/` 结构。文件使用 UTF-8；JSON 用 `ensure_ascii=False` 和 2 空格缩进，方便人直接查看。
- outputs 不提交进仓库；数据库里的报告才是正式记录，本地文件是方便查看的副本。

## 11. pipeline 和 CLI

### 11.1 pipeline

提供：

```python
def run_simulation(
    tenant_id: str,
    product_id: str,
    platform_id: str,
    n: int | None = None,
    *,
    question: str = "",
    seed: int | None = None,
    overrides: dict | None = None,
    fake_llm: bool,
    engine: Engine | None = None,
    output_root: Path | None = None,
) -> SimulationRun:
    ...
```

规则：

1. `fake_llm` 必须为 true；否则抛 `EngineError("B3a 只允许使用 --fake-llm")`。`overrides` 只能是 None 或空 dict；非空时抛 `EngineError("B3a 还不支持对照实验 overrides")`。参数先保留在签名里，是为了以后做对照实验时不再改流水线入口。
2. 用 B1 `load_knowledge(tenant_id)` 读取配置；平台必须在租户开通列表中，商品必须属于这个租户。
3. `n` 缺省用租户 `simulation.default_personas`，必须在 `1 ~ max_personas`。
4. 并发上限使用租户 `simulation.max_concurrency`。
5. 创建 `run_id`：`run-YYYYMMDD-HHMMSS-<12位小写十六进制>`（时间用 UTC，后缀来自 `uuid.uuid4().hex[:12]`），符合 B2 规则。
6. `seed` 缺省时用 run_id 后缀按十六进制转成整数；用户显式传入时必须可复现。B3a 的 fake client 完全确定，所以同一 seed 两次运行的 personas、journeys、stats、analysis 应一致；run_id、时间和耗时除外。
7. 创建数据库 engine（或使用调用方传入的 engine）并调用 `init_db`。
8. 初始状态为 `running`，先保存一条最小 run，再执行流水线。
9. 完整执行后构建 `SimulationRun`：内部字段包括计划 `n_personas`、全部生成 personas、journeys、stats、analysis、usage、errors。失败买家的人设可以留在内部记录里，但不进入报告 view。
10. 只要有可统计的有效买家，即使个别买家失败，也可以 `completed`，错误保留在 `errors`。
11. 一个有效买家都没有、或人设生成/分析/报告发生致命失败时，要尽可能保留现场：构建 `status="failed"` 且有 `finished_at` 的 `SimulationRun`，把已经得到的人设、旅程、stats、错误写进去，`errors` 至少包含一条简短致命原因，然后用 `save_run` 保存（不带报告）；如果失败发生得太早或保存失败现场本身也失败，再退化为 `update_run_status(..., "failed", error)`。随后抛 `EngineError`；不生成半份报告。
12. 用 B2 `save_run(engine, run, run_view, markdown)` 在同一个事务中保存最终 run 和报告。
13. 数据库保存成功后，把同一份 `markdown` 和 `run_view` 写入 `output_root/<tenant_id>/<run_id>/`；`output_root` 缺省是项目 `outputs/`。测试应传入临时目录，避免污染工作区。
14. 返回最终 `SimulationRun`。
15. 数据库是正式记录；如果本地文件写入失败，pipeline 抛出带 run_id 的 `EngineError`，CLI 退出码 1，并明确说明「数据库已保存但本地文件写出失败」，不能假装完全成功。

### 11.2 CLI

新增：

```powershell
python -m market_sim run --tenant demo_company --product pulppal-juicer --platform amazon_us --n 20 --fake-llm --question "..." --seed 42
```

参数规则：

- `--tenant`、`--product`、`--platform` 必填。
- `--n` 可选，默认租户配置；必须在 1 ~ max_personas。
- `--fake-llm` 在 B3a 必填；不传时中文报错。
- `--question` 可选，默认：`帮我评估这个商品上线前的用户接受度`。
- `--seed` 可选，必须是整数。
- 成功后打印：run_id、购买人数/有效总人数、平均购买意愿、报告 Markdown 路径、run_view JSON 路径、数据库保存状态。
- 失败打印中文错误，退出码 1，无 Traceback。
- 缺少必填参数、非法 `--n`、非法 `--seed` 这类命令行输入错误也要统一为中文说明 + 退出码 1；不能直接暴露 argparse 默认的英文 usage + 退出码 2。

## 12. 验收输出物

成功运行后必须同时存在：

1. SQLite/PostgreSQL 中的一条 `runs` 记录；
2. 关联的 personas、stage_results、reports；
3. 本地 `report.md`；
4. 本地 `run_view.json`；
5. CLI 终端摘要。

## 13. 不做的事

- 不真实调用模型，不统计真实 token 成本。
- 不做对照实验和 compare。
- 不做 API、后台 worker、飞书。
- 不引入新的大型依赖；优先使用标准库 asyncio + 现有 pydantic / SQLAlchemy。
