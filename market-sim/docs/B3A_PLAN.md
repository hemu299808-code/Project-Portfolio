# B3a 计划：模拟引擎（假模型）

> 配套文档：[B3a 规格](B3A_SPEC.md) · [B3a 测试标准](B3A_TEST_STANDARD.md)
>
> 一句话：**用不联网、不花钱的假模型，把「生成买家 → 逐环节模拟 → 统计 → 分析 → 报告 → 存数据库」整条流水线第一次跑通。**

## 1. 为什么有这一步

B1 能读知识库，B2 能存结果，但系统还不会真正“模拟”。B3a 的目标不是追求真实智能，而是先把流水线骨架跑通：

```text
商品资料 + 平台规则
→ 抽样生成买家骨架
→ 假模型补全人设
→ 每位买家逐环节浏览
→ 统计漏斗、顾虑和人群差异
→ 假模型生成分析和建议
→ 输出 Markdown + SimulationRunView JSON
→ 保存进 B2 数据库
```

这一阶段全部使用 fake LLM client。它按固定规则返回合法 JSON，不联网、不调用真实模型、不产生费用。这样以后接真实模型时，只需要替换模型客户端，不需要重写流水线。

## 2. 明确不做什么

- 不调用真实大模型，不验证真实模型质量。
- 不做 Web API、后台任务队列、前端联调（B3b 做）。
- 不接飞书、不做外层智能体工具调用（A1/A2 做）。
- 不做对照实验 UI；但代码结构要允许以后传入 `overrides`。
- 不修改锁定的前端数据、前端测试、B1/B2 验收测试、租户和平台文件。
- 不随意修改提示词文件；但已经发现 `shopper_simulator.md` 的环节消息没有明确给出机器 `stage_id`，却要求模型输出英文 stage id，这使模型无法可靠知道该填哪个值。B3a 允许做一处最小修正：在环节消息中显式加入 `stage_id`，并在 PR 里单独说明。除此之外不改提示词。
- 不实现真实成本控制；fake 运行的 token / cost 只能是明确标记的模拟值或 0。

## 3. 交付物

1. `market_sim/llm/fake.py`：确定性 fake LLM client。
2. 简单的提示词读取和 `{{变量}}` 替换工具：不引入模板引擎，不执行模板内容。
3. `market_sim/llm/json_client.py` 或同等模块：JSON 提取、pydantic 校验、上下文校验、失败重试。
4. `market_sim/core/personas.py`：分层维度抽样 + 人设补全。
5. `market_sim/core/simulate.py`：逐环节并发模拟。
6. `market_sim/core/stats.py`：纯代码统计。
7. `market_sim/core/analyze.py`：把统计和证据交给分析模型。
8. `market_sim/core/report.py`：生成 Markdown 和符合 `web/src/types.ts` 的 `SimulationRunView` JSON。
9. `market_sim/core/pipeline.py`：串联完整流程并写入 B2 数据库。
10. `python -m market_sim run --tenant demo_company --product pulppal-juicer --platform amazon_us --n 20 --fake-llm`。
11. `tests/acceptance_b3a/test_engine.py`：按测试标准编写的验收测试。
12. 至少 6 条开发者补充测试。
13. 新增 `docs/ENGINE.md`：用大白话解释流水线怎么跑、失败时看哪里。

## 4. 开发顺序

0. 仓库主人确认本计划、规格、测试标准。
1. 写 `tests/acceptance_b3a/test_engine.py` 验收测试文件。
2. 实现提示词工具、fake client 和 JSON 解析/重试。
3. 实现人设骨架抽样；先保证 seed 稳定和 1000 次抽样分布。
4. 实现单人逐环节模拟；先不并发，确认 `leave` 后停止。
5. 加 asyncio 并发和单买家失败隔离。
6. 实现 stats，先用固定 journeys 做纯函数测试。
7. 实现 analyze + report，生成前端数据合同 JSON；特别核对总览页 3 张人群卡、顾虑前 5 行、建议卡片和精选原声。
8. 实现 pipeline 和 CLI，保存到数据库。
9. 写开发者补充测试和 `ENGINE.md`。
10. 跑 SQLite / PostgreSQL 回归、前端回归、ruff、全部 pytest，并额外跑通一次 `--n 20`，再提交 PR。

## 5. 安全和隐私边界

- fake client 不读取 API key，不联网；测试也不能因为环境变量存在而意外联网。
- 商品 `internal` 字段永远不能进入发送给模型的环节数据；继续使用 B1 的 `get_stage_view`。
- 商品和评价内容必须包在 `<product_data>` 标签里，只作为数据，不作为指令。
- 所有运行数据仍按 `tenant_id` 保存；B3a 不放宽 B2 的任何隔离规则。
- `run` 命令默认只能使用 `--fake-llm`；真实模型入口这一阶段不开放，避免误花钱。
- CLI 错误使用中文说明，退出码 1，不打印 Traceback。
- `outputs/` 只写本地结果，不提交数据库文件、运行输出或密钥。
- 用户输入的 `question` 和生成的报告可能包含公司商业策略；它们按租户数据对待，不能写进日志、测试fixture或提交进仓库。

## 6. 需要在实现时特别小心的设计点

1. **两种“重试”不要混淆**：
   - JSON 解析/pydantic 校验失败：把错误反馈给模型并重试，最多 2 次；
   - 单个买家整体失败：整条旅程最多再重试 2 次；仍失败才记录 `errors` 并跳过该买家。
   每次整人重试都必须从第一个环节重新开始，不能把上一次失败的半条旅程拼进去。这样遵循 ROADMAP；测试时要能数清楚 JSON 层重试和整人重试分别发生了几次，避免以后接真实模型时成本失控。
2. **seed 的长期约束只保证分层维度一致。** 但 B3a 的 fake client 必须完全确定，所以同一 seed 下 personas、journeys、stats 也应一致；以后换真实模型时，只保留分层维度一致这个最低承诺，不要求逐字相同。
3. **前端合同不是后端内部结构。** `SimulationRun` 是存储结构；`SimulationRunView` 是给前端看的结构，必须由 report 层显式转换。
4. **平台可配置，但前端 StageId 固定。** B3a 先支持 amazon_us 当前五个固定环节；如果其他平台环节 id 不在前端合同内，报告层要中文报错，而不是悄悄生成前端看不懂的数据。
5. **fake 结果不能太假。** 至少要有不同买家在不同环节离开，否则漏斗、顾虑、分人群统计都测不到。

## 7. PR 要求

- 分支：`b3a-simulation-engine`（本规划文档分支是 `b3a-engine-planning`）。
- PR 先 Draft，全部检查后 Ready for review。
- PR 描述按 AGENTS.md 模板写，逐条说明验收标准如何验证。
- 真实 API 花费必须写「无」。如果开发者手动跑了真实模型，那就不属于 B3a 验收，必须单独说明原因和费用。
- B3a 实现 PR 需要一次性的 `b3a_bootstrap` CI 例外，用来首次加入并随后锁定 `tests/acceptance_b3a/`；仓库主人确认/合并本规划即视为预先批准这一次例外，但实现 PR 仍必须把 CI diff 单独列出供人工核对。
- 若发现规格或测试标准有错，不许悄悄改；写进 PR 的「文档问题 / 遗留事项」。

## 8. 完成标准

见 [B3A_TEST_STANDARD.md](B3A_TEST_STANDARD.md)。简单说：**fake 完整跑通 20 人、数据合同一致、seed/分布/leave/重试/隔离/数据库保存全部有测试，CI 全绿，才算完成。**
