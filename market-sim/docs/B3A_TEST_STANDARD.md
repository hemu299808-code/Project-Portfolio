# B3a 测试标准：模拟引擎（假模型）

> 配套文档：[B3A_PLAN.md](B3A_PLAN.md) · [B3A_SPEC.md](B3A_SPEC.md)
>
> 一句话：**不联网、不花钱的 fake 流水线完整跑通；所有数字能用代码重新数出来；单个失败不会拖垮整体；CI 全绿，才算 B3a 完成。**

## 1. 这份标准怎么用

B3a 实现时按这个顺序保护验收质量：

1. 先根据本文件写 `tests/acceptance_b3a/test_engine.py`。
2. 再实现 fake client、prompt/JSON 工具、personas、simulate、stats、analyze、report、pipeline。
3. 实现过程中发现标准或测试有问题，不许悄悄改；必须在 PR 的「文档问题 / 遗留事项」里写明。
4. B3a PR 合并后，`tests/acceptance_b3a/test_engine.py` 和本文件一起视为锁定文件。

因为仓库主人暂时无法使用 Claude，本标准仍由 Devin 起草、仓库主人确认。它不是完美的独立验收，但先约定考试题，比边写代码边改目标安全。

## 2. 四层检查

| 层 | 检查什么 | 怎么跑 | 谁写 | 合并后能不能改 |
|---|---|---|---|---|
| ① B3a 验收测试 | fake client、抽样、模拟、统计、报告、pipeline、CLI | `pytest tests/acceptance_b3a/test_engine.py` | 开发者按本标准写 | 🔒 |
| ①b 自己的补充测试 | 验收没覆盖的实现细节，至少 6 条 | `pytest` | 开发者 | 可以改 |
| ② 原有测试 | M0 / B1 / B2 / 前端测试不能坏 | `pytest`、CI | — | 不许改 |
| ③ 代码检查 | 格式和常见错误 | `ruff check .`、`ruff format --check .` | — | — |
| ④ 前端回归 | B3a 不改前端，但生成 JSON 必须符合前端合同 | CI + Python 一致性检查 | — | — |

## 3. 锁定文件和 CI 的特殊问题

现有锁定规则继续有效：不能修改 `web/src/mock`、`web/src/test/acceptance`、`web/e2e`、B1/B2 验收测试、租户、平台、CI 等文件。

B3a 验收测试使用新目录：

```text
market-sim/tests/acceptance_b3a/test_engine.py
```

这又会出现和 B2 相同的「先有鸡还是先有蛋」问题：locked-files 需要先允许这个文件第一次加入，合并后再锁住。B3a 实现 PR 需要一次性的 `b3a_bootstrap` CI 例外，仿照 B2 做两件事：

1. 把 `tests/acceptance_b3a/` 和 `docs/B3A_TEST_STANDARD.md` 纳入 locked-files；
2. 只有 `test_engine.py` 第一次加入 main 时允许新增；合并后新增、修改、删除都失败。

**仓库主人确认/合并这三份 B3a 规划文档，即视为预先批准这一次性 CI 例外。** 实现 PR 仍必须把 CI diff 单独写出来，供仓库主人人工核对；不能借这个机会改其他检查。若仓库主人不同意这个例外，就不要合并本规划文档，应先改标准。

特别提醒：CI 无法真正锁住它自己，因为 PR 运行时用的就是 PR 里的新 workflow。locked-files 能防止普通实现 PR 悄悄改测试和数据，但 workflow 本身的例外只能依靠仓库主人审查。

## 4. 验收测试总要求

- 不联网、不调用真实模型、不需要真实密钥。
- 所有公司、商品、买家、消息都是虚构数据。
- fake client 的正常输出必须合法；坏 JSON 只能通过显式 scripted/failure plan 注入。
- 测试应尽量小：pipeline 完整测试可用 `n=5` 或更小；只有分布测试用 1000 次纯代码抽样。
- 验收测试至少 **58 个 pytest 用例**。可以增加；不能删除下列安全场景来凑少。
- 下面表格列的是必须覆盖的场景。允许一个 pytest 用例同时检查多个相近场景，但每个场景都要在测试名、参数或断言语义里能看出来。
- 各组最少用例数如下，合计正好 58：

| 组 | 最少 pytest 用例数 |
|---|---:|
| fake client、提示词和 JSON 重试 | 8 |
| 人设抽样和生成 | 8 |
| 单买家和并发模拟 | 9 |
| 信息隔离和提示词安全 | 5 |
| stats 纯函数 | 10 |
| analyze 和 report | 8 |
| 前端数据合同一致性 | 4 |
| pipeline、数据库和 CLI | 6 |
| **合计** | **58** |

## 5. 验收测试分组

### 5.1 fake client、提示词和 JSON 重试（至少 8 个用例）

| 检查 | 通过标准 |
|---|---|
| fake 不联网 | 删除所有 `*_API_KEY` 环境变量，并把 socket 连接 patch 成直接失败后，fake 仍能调用；不会初始化真实 OpenAI client |
| fake 确定性 | 同一 messages 调两次，文本完全一致 |
| fake 人设输出合法 | 能解析成包含 `personas` 的 JSON |
| fake 购物输出合法 | 能解析成 `StageResult` |
| fake 分析输出合法 | 能解析成规定字段 |
| 提示词变量 | 所有 `{{...}}` 都被替换；漏传变量时中文/EngineError 报错，不发给模型 |
| 结构化输入稳定 | skeleton/persona/stage/stats/evidence JSON 使用 UTF-8 可读中文且 key 排序，同一输入序列化结果一致 |
| 代码围栏兼容 | `` ```json ... ``` `` 能解析 |
| 非 JSON 重试 | 第一次返回坏文本，第二次返回好 JSON，最终成功且调用次数正确 |
| 连续坏 JSON | 最多总共 3 次调用后抛 `EngineError`，错误不含模型原文的任何摘录 |
| schema 校验失败重试 | JSON 合法但字段不符合 pydantic，也会重试 |
| validate 上下文校验 | `validate` 抛 `ValueError` 时也按一次校验失败重试 |
| 调用方 messages 不被污染 | `chat_json` 内部纠错后，调用方原始 messages 不新增纠错 meta；返回的 attempts/content 正确 |
| usage | fake 返回 token 全部为 0，model 为 `fake-llm` |
| fake 有区分度 | 用 demo 商品和固定 seed 跑一小批买家，至少 1 人购买、至少 1 人离开，且离开环节至少覆盖 2 个不同 stage |

### 5.2 人设抽样和生成（至少 8 个用例）

| 检查 | 通过标准 |
|---|---|
| 合法骨架 | 每个骨架包含五个分层维度和 `P01` 格式 id |
| seed 稳定 | 同一 platform+n+seed 抽两次完全一致 |
| 不同 seed | 至少一个维度结果不同（不能用固定人群） |
| 1000 次抽样分布 | 每个维度、每个选项比例与配置误差在 ±5 个百分点以内 |
| price_sensitivity | 转成 int 且仍在 1~5 |
| 模型补全 | 返回 n 个 `Persona`，id 一一对应 |
| 分层不可篡改 | fake/脚本模型故意改、漏填或填错分层维度类型时，代码都用原骨架覆盖/补回，而不是浪费重试 |
| 人数错误 | 模型返回人数不等于 n 时抛 `EngineError` |
| id 错误/重复 | id 不对应或重复时抛 `EngineError` |
| 年龄段一致 | `18-24` 骨架不能补出 60 岁；`65+` 不能补出 30 岁 |
| 阅读习惯合法 | 不是 `skim/normal/deep` 时校验失败并重试/报错 |
| 额外字段保留 | `age_band` 等骨架字段在 Persona extra 中保留 |

### 5.3 单买家和并发模拟（至少 9 个用例）

| 检查 | 通过标准 |
|---|---|
| 环节顺序 | journey 严格按平台 stages 顺序 |
| 机器 stage_id 可见 | 发给模型的当前环节消息显式包含 `stage_id: <当前环节>`，不要求模型从中文名称猜英文 id |
| leave 停止 | 某环节 leave 后不再发送后面环节请求 |
| checkout continue | 最后一轮 continue 被保留，后续可判定为购买 |
| stage 不匹配 | 模型返回错误 stage，会触发重试/最终记入错误 |
| concern topic 非法 | 不在平台分类表中会触发重试/最终记入错误 |
| leave reason 非法 | leave 缺原因或原因非法会重试 |
| 多轮同一对话 | fake 收到的 messages 中包含 system、之前环节的合法回复和当前环节消息，但不包含 JSON 纠错 meta |
| 并发上限 | 用可观测 fake client 验证同时运行数不超过配置 |
| 并发结果顺序 | journeys 按输入 personas 顺序排列，不按并发完成顺序排列 |
| 单买家失败隔离 | 一个买家失败，其他买家仍完成，errors 有一条记录 |
| 整人重试成功 | 第一次尝试抛异常、第二次成功时，最终只保留第二次完整旅程 |
| 整人重试耗尽 | 连续失败时总共最多 3 次尝试，最后记入 errors；半条失败旅程不能拼进结果 |
| leave 不重试 | 合法 `leave` 是买家的决定，不是失败，绝不能因为购买率低而重跑 |
| max_concurrency 非法 | 0、负数或超过 20 中文报错 |
| 异步异常收集 | 不产生 unhandled task warning |

### 5.4 信息隔离和提示词安全（至少 5 个用例）

这些是安全底线，不能漏：

1. 模拟 `reviews` 环节时，当前 `<product_data>` 不包含 `shipping_returns`、`checkout` 或 `internal`。
2. 模拟 `search_card` 时，当前 `<product_data>` 不包含 `detail_page`、`reviews` 或 `internal`。
3. 商品数据被包在 `<product_data>` 标签里，只作为数据。
4. fake client 不需要任何 API key；环境变量缺失不会报错。
5. 错误摘要不包含模型原文、完整商品 JSON、完整人设 JSON 或密钥样式字符串。
6. `get_stage_view` 返回深拷贝：模拟中修改 view 不改原商品对象。
7. 分析用的 `product_summary` 不包含 `internal`。
8. 商品正文即使包含 `<persona_skeletons>`、`<stats>` 等字样，也不会改变 fake client 对当前任务类型的判断。

### 5.5 stats 纯函数（至少 10 个用例）

用固定 personas/journeys，不调用 fake 模型：

| 检查 | 通过标准 |
|---|---|
| funnel entered | 每层人数能按有效旅程长度重新数出来 |
| funnel left | 每层离开人数正确 |
| top_reason/reasons | 每个环节的离开原因分布完整；top_reason 多数原因正确，并列按平台分类表顺序 |
| leave_reasons | 能汇总所有离开原因，按 count 和平台顺序稳定排序 |
| leave 后不进入下一层 | 违反前缀规则的旅程被排除并列入 `excluded_persona_ids` |
| purchased | 只有 checkout continue 才算购买；checkout leave 仍是离开 |
| final intent | 取每人最后一条 StageResult |
| 平均值 | 四舍五入 .5 向上；无购买者时 buyers 平均为 0 |
| 购买意愿分布 | 5 个固定桶都在，count 之和等于有效人数 |
| segments | 五个维度各组 total/bought 之和等于有效总数/购买数；0 人配置组保留 |
| unknown 分组 | 缺失分层值进入 `unknown`，不会让人数凭空消失 |
| concern mentions | 同一买家重复提同一 topic 只算 1 人 |
| concern severity/main_stage | 取最高严重度及其第一次出现的环节；tie 规则稳定 |
| concern 排序和 persona_ids | mentions/severity/平台顺序稳定，persona_ids 按输入顺序 |
| excluded personas | 无效/失败旅程（包括 topic 不属于平台分类表）不进入分母且列入 `excluded_persona_ids`；有效 id 列入 `valid_persona_ids` |
| JSON 基本类型 | stats 可以 `json.dumps(..., allow_nan=False)` |

### 5.6 analyze 和 report（至少 8 个用例）

| 检查 | 通过标准 |
|---|---|
| 分析输入 | prompt 中包含 stats 和 evidence，但不包含 internal 商品信息 |
| 证据选择 | 证据只来自有效 persona/StageResult，不引用 excluded id；选择顺序确定且有数量上限 |
| quote id 过滤 | 分析返回不存在的 persona id 时被删除 |
| run_view 必填字段 | `types.ts` 顶层字段都存在 |
| is_sample_data | fake 运行固定 true |
| usage | token=0、cost=0、label 明确写未调用真实模型 |
| conclusion | `conclusion_emphasis` 是 `conclusion` 的精确子串；空摘要有保守 fallback |
| StageId 合法 | 五个环节 id 都符合前端合同；未知平台环节中文报错 |
| outcome/left_at | 购买者和离开者映射正确 |
| 有效买家过滤 | 失败/无效旅程不进入 view.personas；view 的 `n_personas` 是有效人数 |
| persona 字段映射 | location→city、收入和购买意图转成前端 label |
| 人群对比 3 张卡 | 价格敏感度、购买目的、年龄按规格合并分组；total/bought 之和仍一致 |
| concerns label | journey 里的 topic 转成平台中文 label；顶层最多 5 条 |
| funnel top_reason | 机器 topic 转成中文 label；无人离开用 `—` |
| recommendations | persona_ids 都存在，mentions 与人数一致，product/ops 分组正确；target_stage 的机器 id 和中文环节名都能正确映射；无证据的建议被跳过而不是硬编；demo 商品正常 fake 运行时 product/ops 至少各有 1 条建议 |
| featured quotes | id 都存在且有非空中文原话，数量在 0~5 |
| compare | B3a 固定 null |
| Markdown | 包含结论、漏斗、离开原因、购买意愿分布、顾虑、产品/运营建议、fake 警告 |
| JSON 序列化 | run_view 可以无损 `json.dumps(..., allow_nan=False)` |

### 5.7 前端数据合同一致性检查（至少 4 个用例）

验收文件里写一个 Python 辅助函数 `assert_run_view_consistent(view)`，对每次 pipeline 生成的 view 都执行。它是 F2 TypeScript 检查的 Python 镜像，至少检查：

1. `len(personas) == n_personas`。
2. `outcome == purchased` 的人数等于 `purchased`。
3. 每位买家 journey 是 stages 的前缀。
4. 购买者 journey 到达 checkout 且全部 continue。
5. 离开者最后一步 decision 是 leave，`left_at` 等于最后 stage。
6. funnel 每行 entered/left 能从 personas 重新数出来。
7. 每个 segment 的 total 之和等于 n_personas，bought 之和等于 purchased。
8. concern mentions 等于提到该中文 label 的去重人数。
9. avg_purchase_intent / avg_intent_of_buyers 能按 persona final intent 重新算出；没有购买者时 buyers 平均为 0。
10. recommendations/featured quotes 引用的 persona id 全部存在。
11. `conclusion_emphasis` 是 `conclusion` 的子串。

这个辅助函数必须在**正常全量运行、部分买家失败、无购买者、有人中途离开**至少四类数据上执行过，避免只在最理想数据上通过。

### 5.8 pipeline、数据库和 CLI（至少 6 个用例）

| 检查 | 通过标准 |
|---|---|
| 完整 fake 跑通 | `n=5` 能生成 run、report、run_view |
| 数据库保存 | runs/personas/stage_results/reports 都能读出且 tenant 正确 |
| roundtrip | `load_run` 后 personas/journeys/stats/errors 一致 |
| 无 `--fake-llm` | pipeline/CLI 中文报错，不运行 |
| overrides 暂不支持 | 非空 overrides 中文报错且不会写数据库；签名保留该参数但不实现对照实验 |
| n 超限 | 超过租户 max_personas 中文报错 |
| seed 可复现 | 同一 seed 两次 run 的骨架分层维度、personas、journeys、stats 一致（run_id、时间和耗时可不同） |
| 个别买家失败 | status 仍可 completed，errors 保留；内部 run 保留全部生成人设，view/stats 只用有效旅程 |
| 全部失败 | status 为 failed，finished_at 有值，不产生半份报告；数据库 errors 里仍保留每个买家的简短失败原因 |
| 租户隔离 | 租户 B 读不到租户 A 的 run/report |
| CLI 成功输出 | 打印 run_id、购买人数、报告路径、JSON 路径、数据库保存状态 |
| CLI 失败输出 | 退出码 1、中文、无 Traceback |
| CLI 参数错误 | 缺必填参数、非法 `--n`、非法 `--seed` 都是中文说明 + 退出码 1，不是 argparse 英文 usage + 退出码 2 |
| 输出文件 | `report.md` 和 `run_view.json` 真正存在且 JSON 可解析；测试使用临时 output_root，不污染工作区 |

## 6. 开发者自己的补充测试（至少 6 条）

验收测试关注合同。开发者还要补至少 6 条自己的测试，并在 PR 里逐条说明防什么问题。建议方向：

- JSON 输入带多余文字时为什么拒绝；
- fake client 的 scripted failure 是否会耗尽；
- 并发访问 scripted responses 是否线程安全；
- 空 journeys / 无购买者时 report 是否仍能渲染；
- `round_half_up` 的 .5 边界；
- run_id 非法字符/冲突处理；
- outputs 目录不存在时是否会自动创建；
- 分析建议缺少 persona_ids 时是否降级为空列表而不是崩溃；
- 提示词模板里出现未知 `{{variable}}` 时是否拒绝；
- output_root 不可写时的中文报错。

## 7. 本地提交前必须运行

在 `market-sim/` 目录下：

```bash
pip install -e ".[dev]"
ruff check .
ruff format --check .
pytest
python -m market_sim check --tenant demo_company
python -m market_sim run --tenant demo_company --product pulppal-juicer --platform amazon_us --n 20 --fake-llm --seed 42
python -m market_sim purge --tenant demo_company
```

说明：

- `purge` 不带 `--yes` 只是预览，不能真的删除。
- `run` 必须加 `--fake-llm`；B3a 不允许真实调用。
- 可以用临时 `DATABASE_URL` 指向 SQLite 测试文件，避免污染本地默认库。
- 单元测试可以用 `n=5` 或更小保持速度，但提交前必须至少手动/脚本跑通一次 ROADMAP 要求的 `n=20`，并把真实终端输出贴进 PR。

## 8. CI 通过标准

- [ ] CI 全绿：python、locked-files、frontend
- [ ] B3a 验收测试至少 58 个 pytest 用例，全部通过
- [ ] 原有 M0 / B1 / B2 测试通过
- [ ] B2 PostgreSQL 验收继续通过
- [ ] fake `run --n 20` 完整跑通并保存数据库
- [ ] 生成 JSON 通过 `assert_run_view_consistent`
- [ ] `ruff check .` 和 `ruff format --check .` 通过
- [ ] 开发者补充测试至少 6 条，并在 PR 描述逐条解释
- [ ] PR 贴出 fake CLI 的实际输出、报告路径和数据库记录摘要
- [ ] 真实 API 花费明确写「无」
- [ ] 没有提交 `.env`、outputs、数据库文件、真实密钥或真实公司数据
- [ ] CI 锁定逻辑的 diff 单独列出，并由仓库主人人工审核

## 9. 明确不是验收标准的事

- 不要求 fake 买家的文字“像真人”到可以产品化；B3a 只验证流水线结构。
- 不要求真实模型的质量、重复性、多样性。
- 不要求前端页面联调真实后端；B3a 只要求 JSON 符合合同。
- 不要求对照实验 compare。
