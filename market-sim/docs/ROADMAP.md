# 路线图与验收标准

每个里程碑对应**一个分支、一个 PR**。按顺序做，每一步都要能跑出看得见的结果。

| 里程碑 | 内容 | 做完能看到什么 |
|---|---|---|
| M0 | 项目骨架 + 模型连通 | 模型回一句话 |
| M1 | 数据结构 + 配置读取 | 能加载样例公司、商品、平台配置 |
| M2 | 人设生成 | 生成 10 个多样化人设 |
| M3 | 购物决策模拟 | 看到每个人设一步步做决定的记录 |
| M4 | 统计 + 解读 + 报告 | **命令行跑出完整报告** |
| M5 | 质量评估 | 证明结果靠谱（对照实验、重复性） |
| M6 | 飞书复读机器人 | 飞书里发什么回什么 |
| M7 | 智能体 + 飞书打通 | **完整演示：一句话 → 报告** |
| M8 | 加分项 | 对照实验对话、企业微信、部署…… |

---

## M0：项目骨架 + 模型连通

**任务**
- 建好 `market-sim/` 下的 `pyproject.toml`、包目录结构（按 ARCHITECTURE 第 2 节，空模块即可）、`.env.example`。
- 实现 `llm/client.py` 的最小版本：从配置读取 `base_url`、`api_key`、`model`，提供 `chat()`。
- `scripts/hello_llm.py`：发一句话，打印回复和 token 用量。
- 核对百炼、DeepSeek、MiniMax 的 OpenAI 兼容地址和当前模型名，写进 `.env.example` 的注释和默认配置。

**验收**
- [ ] `pip install -e .` 成功
- [ ] `python scripts/hello_llm.py` 能拿到回复（贴出输出）
- [ ] 把 `.env` 里的厂商从百炼换成 DeepSeek（或反过来）后，**不改代码**也能跑通（如果没有 DeepSeek 的密钥，就用单元测试证明切换逻辑正确）
- [ ] `ruff check`、`pytest` 通过

## M1：数据结构 + 配置读取

**任务**
- `schemas.py`：Product、Persona、StageResult、SimulationRun、TenantConfig、PlatformConfig。
- `config.py`：加载租户配置、商品、平台配置；校验失败时给出清楚的中文报错。
- 加载已有的 `tenants/demo_company/`、`platforms/amazon_us.yaml`（如果字段不够用可以补充，但要在 PR 里说明）。

**验收**
- [ ] 单元测试：样例数据全部能加载并通过校验
- [ ] 单元测试：故意写错一个字段，报错信息能看懂
- [ ] 单元测试：租户 A 读不到租户 B 的商品（新增一个测试用的 `tenants/test_company_b/`）

## M2：人设生成

**任务**
- `core/personas.py`：先按 `amazon_us.yaml` 的 `persona_dimensions` 分布，用代码抽样出分层维度；再调用模型（`prompts/persona_generator.md`）补全细节。
- 支持 `seed`：同一个 seed 必须生成同样的分层维度组合（模型补全的细节可以不同，但要缓存到 outputs，以便对照实验复用同一批人设）。
- 命令：`python -m market_sim personas --tenant demo_company --platform amazon_us --n 10`

**验收**
- [ ] 生成 10 个人设，全部通过 schema 校验
- [ ] 单元测试：抽样 1000 次，各维度的比例和配置的分布误差在 ±5% 以内（不调用模型）
- [ ] 同一个 seed 跑两次，分层维度完全一致
- [ ] PR 里贴出 10 个人设的摘要表

## M3：购物决策模拟

**任务**
- `core/simulate.py`：单个人设按 `stages` 逐环节进行多轮对话（`prompts/shopper_simulator.md`），每个环节只提供该环节对应的商品字段。
- 用 asyncio 并发跑 N 个人设，并发上限从配置读取；单个人设失败时重试 2 次，仍失败就记进 `errors`，不中断整体。
- 每次调用记录用量。

**验收**
- [ ] `--n 5` 真实跑通，PR 里贴出 1 个完整的人设决策记录
- [ ] 单元测试（mock 模型）：遇到 `leave` 后就不再进入下一环节
- [ ] 单元测试（mock 模型）：模型返回坏 JSON 时会重试，重试仍失败则记进 errors
- [ ] 单元测试：模拟"评价区"时，发给模型的内容里**不包含**后面环节（配送退货、结账）的信息

## M4：统计 + 解读 + 报告（第一个完整版本）

**任务**
- `core/stats.py`：纯代码统计漏斗、离开原因分布、顾虑主题计数（按人数，不按次数）、分人群对比（按 `segment_tags` 和 `price_sensitivity` 分组）、意向分布。
- `core/analyze.py`：把 stats + 证据样本交给 `prompts/report_analyst.md`，产出一页结论、产品篇、运营篇。
- `core/report.py`：按 PROTOTYPE 第 2 节的模板渲染 Markdown；同时输出卡片摘要的结构化数据（M6/M7 用）。
- `core/pipeline.py` + 命令 `python -m market_sim run ...`。

**验收**
- [ ] `--n 20` 真实跑通，报告提交到 `docs/examples/pulppal_amazon_us_n20.md`
- [ ] 报告里的所有数字都能在 `stats` 里找到（写一个检查函数：从解读文字中提取数字，和 stats 比对，对不上的给出警告）
- [ ] 报告包含「方法与局限」和本次花费
- [ ] 单元测试：给定固定的 journeys，stats 计算结果正确

## M5：质量评估（FDE 的关键一步）

**任务**：`scripts/eval_*.py`，结果写进 `docs/EVAL.md`。
1. **对照实验区分度**：原版 vs "明显变差版"（`price_usd=99`、`return_window_days=0`、配送 3~4 周），用同一个 seed、各 20 人设。变差版的购买率必须明显更低。
2. **重复性**：原版跑 2 次（seed 不同），比较 Top 3 离开原因的重合度。
3. **多样性**：统计人设各维度的覆盖情况，以及 quote 之间的相似度（简单方法即可，比如去重后的比例）。
4. **"太好说话"检查**：如果原版购买率高于 50%，说明模型过于乐观，需要调整提示词并记录调整过程。

**验收**
- [ ] `docs/EVAL.md` 包含三项结果、结论，以及发现的问题和改进记录
- [ ] 变差版购买率 < 原版购买率；如果不满足，先改提示词，直到满足，并记录过程

## M6：飞书复读机器人

**任务**
- `channels/feishu.py`：使用 `lark-oapi` 长连接，收到消息后原样回复。
- 按 `message_id` 去重；收到后立即返回，在后台处理。
- 在 `docs/FEISHU_SETUP.md` 里写清楚飞书开放平台的配置步骤（创建应用、开启机器人、需要的权限、事件订阅选长连接），**写给零基础的人看**，每一步都标明在哪个页面点哪里。

**验收**
- [ ] 本机运行后，在飞书里给机器人发消息能收到原样回复（PR 里附截图或录屏说明）
- [ ] 同一条消息被重复推送时只回复一次（单元测试）

## M7：外层智能体 + 飞书打通（完整演示）

**任务**
- `agent/tools.py` + `agent/loop.py`（按 ARCHITECTURE 第 6 节），系统提示词为 `prompts/orchestrator_agent.md`。
- 后台任务：模拟完成后推送卡片 + 报告文件。
- 对话历史存在 SQLite 里。

**验收**
- [ ] 飞书里说"帮我看看榨汁杯在美国亚马逊卖不卖得动" → 收到确认 → 收到卡片和报告文件
- [ ] 说"分析一下新品"（信息不全）→ 机器人会反问
- [ ] 要求模拟 500 人（超过上限）→ 被拒绝，并说明原因
- [ ] 单元测试：工具执行时拿不到其他租户的数据
- [ ] 在 `docs/` 下写一份演示脚本 `DEMO.md`（录视频时照着说）

## M8：加分项（挑着做）

- 飞书里发起对照实验（同一批人设，改一个变量，输出对比报告）
- 报告导出为飞书云文档
- 企业微信入口（`channels/wecom.py`）
- 新增 `platforms/tiktok_us.yaml`（刷视频 → 商品卡 → 详情 → 评价 → 结账）
- 不同厂商的模型扮演不同人设，比较多样性
- 根据一段文字描述直接创建商品（`create_product_from_text` 工具）
- 部署到云服务器
