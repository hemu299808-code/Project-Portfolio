# 路线图与验收标准

**顺序：先定前端，再做知识库、数据库、后端，最后接 API。** 每个阶段对应**一个分支、一个 PR**，仓库主人审核合并后才开始下一个。

技术栈见 [`TECH_STACK.md`](TECH_STACK.md)；从 B1 起，所有阶段都要遵守 [`SECURITY.md`](SECURITY.md)。

| 阶段 | 内容 | 做完能看到什么 | 状态 |
|---|---|---|---|
| M0 | 项目骨架 + 模型连通 | 模型回一句话 | ✅ 已合并 |
| F0 | 同类产品前端调研 | `docs/UI_RESEARCH.md` | ✅ 已合并 |
| F1 | 设计定稿 | `docs/design/` + `docs/FRONTEND_SPEC.md` | ✅ 已定稿 |
| F2 | 前端（假数据） | 浏览器里能点的 4 个页面 | ✅ 已合并 |
| **B1** | **知识库** | **能加载商品资料、平台规则、人群分布、顾虑分类** | ✅ 已合并 |
| B2 | 数据库 | 模拟任务、买家、每一步的决定、报告都能存取 | 已规划，待开发 |
| B3a | 后端：模拟引擎（假模型） | 命令行跑出完整的结构化结果 | |
| B3b | 后端：接口 + 前端联调 | **前端显示后端算出来的数据** | |
| A1 | 接大模型 API + 质量评估 | 真实模型跑出报告，并证明结果靠谱 | |
| A2 | 接飞书 | **完整演示：飞书里一句话 → 卡片 + 报告** | 实现完成，待审核合并 |
| A3 | 加分项 | 企业微信、部署…… | 已规划（对照实验+部署指南），待开发 |

为什么 B3a 先用"假模型"：先把引擎的流程、统计和存储做对，并且不花钱；到 A1 再把假模型换成真模型。M0 已经验证过真模型能连通。

---

## M0：项目骨架 + 模型连通（已合并）

`pyproject.toml`、包结构、`llm/client.py` 最小版、`scripts/hello_llm.py`，换厂商不用改代码。

## F0：同类产品前端调研（已合并）

见 `docs/UI_RESEARCH.md`。仓库主人选定以 Aaru 的「提问 → 人群 → 结果 → 报告」思路作为参考。

## F1：设计定稿（已完成）

见 `docs/design/`。包含 5 个页面：发起模拟、模拟总览、模拟买家、建议报告、飞书卡片。

## F2：前端（假数据）（已合并）

**三份文档：[计划](F2_PLAN.md)（做什么、按什么顺序）· [前端规格 v2](FRONTEND_SPEC.md)（做成什么样）· [测试标准](F2_TEST_STANDARD.md)（怎么算做完）。** 要点：
- React + TypeScript + Vite，放在 `market-sim/web/`。
- 4 个页面全部用**标准示例数据**跑通，页面只通过 `api.ts` 取数据；`types.ts` 是前后端之间的数据合同。
- 验收测试（单元 + Playwright 端到端，电脑和手机两种宽度）由仓库主人编写并锁定，**全部通过才算完成**。
- CI（`.github/workflows/ci.yml`）已由仓库主人建好，会检查锁定文件有没有被改。
- 第一次尝试（PR #6）和设计稿出入较大，2026-12-20 按 v2 规格重做。

## B1：知识库

**三份文档：[计划](B1_PLAN.md) · [规格](B1_SPEC.md) · [测试标准](B1_TEST_STANDARD.md)。** 要点：
- "知识库"指模拟要用到的背景资料：租户配置、商品资料、平台规则（浏览环节、每个环节能看到的字段、人群分布、顾虑分类）。都放在文件里，便于修改和用 git 追踪；这一步负责把它们**读进来、校验、按租户隔离**。
- `schemas.py` 定义数据结构，`config.py` 提供加载函数和 `get_stage_view`（只给出某个环节能看到的商品字段），密钥支持 `*_FILE`，打印时打码。
- 新增命令 `python -m market_sim check --tenant <租户>`：接入新公司时先跑它，写错了给出中文报错。
- 数据文件（`tenants/`、`platforms/`）和 54 条验收测试由仓库主人编写并锁定，**全部通过才算完成**。
- 开发者另外写至少 5 条自己的测试，并在 PR 里把 `docs/ci-workflow.yml` 原样复制成 `.github/workflows/ci.yml`。

## B2：数据库

**三份文档：[计划](B2_PLAN.md) · [规格](B2_SPEC.md) · [测试标准](B2_TEST_STANDARD.md)。** 要点：
- `schemas.py` 中和运行相关的结构：Persona、StageResult、SimulationRun（见 ARCHITECTURE 第 3 节）。
- 用 **SQLAlchemy Core** 访问数据库（不用 ORM 的模型类，表结构和查询写在一个文件里，方便新手阅读），数据库地址从 `DATABASE_URL_FILE` 或 `DATABASE_URL` 读取：本地默认是 SQLite，部署时用 PostgreSQL。只使用两种数据库都支持的写法。表：
  - `runs`：运行记录、状态、参数、对照实验改了什么、用量
  - `personas`
  - `stage_results`
  - `reports`：结构化结果，加 Markdown
  - `chat_messages`：A2 用，按 `(tenant_id, chat_id)` 存
- 所有表都带 `tenant_id`，所有查询都必须按 `tenant_id` 过滤。
- 模拟任务的状态（排队中 / 运行中 / 完成 / 失败）存进 `runs` 表，不只放在内存里。
- 对话记录按租户配置的保留天数（默认 90 天）清理；提供 `python -m market_sim purge --tenant <id> --yes`，删除某个租户的全部数据。没有 `--yes` 时只能预览，防止误删。
- 在 `docs/` 下写 `DATABASE.md`：画出表之间的关系，并用大白话解释每张表。

**验收**
- [x] 单元测试：存一次完整运行再读出来，内容一致
- [x] 单元测试：用租户 B 的身份查不到租户 A 的运行
- [x] 本地 SQLite 文件在 `outputs/` 下，不提交到仓库
- [x] CI 同时在 SQLite 和 PostgreSQL（GitHub Actions 的服务容器）上跑数据库测试
- [x] 单元测试：超过保留期限的对话记录会被清理；`purge` 后查不到该租户的任何数据

## B3a：后端：模拟引擎（假模型）

**三份文档：[计划](B3A_PLAN.md) · [规格](B3A_SPEC.md) · [测试标准](B3A_TEST_STANDARD.md)。** 当前状态：已实现，使用说明见 [ENGINE.md](ENGINE.md)。

把原来的人设生成、购物模拟、统计和报告串起来。**这一阶段全部用假模型（fake LLM client）**，假模型按规则返回合法的 JSON。

**任务**
- `core/personas.py`：先按 `persona_dimensions` 的分布，用代码抽样出分层维度，再调用模型（`prompts/persona_generator.md`）补全细节。支持 `seed`：同一个 seed 生成的分层维度必须一样。
- `core/simulate.py`：每位买家按 `stages` 逐个环节进行多轮对话（`prompts/shopper_simulator.md`），每个环节只提供该环节的商品字段。用 asyncio 并发运行，并发上限从配置读取；单个买家失败时重试 2 次，仍失败就记进 `errors`，不中断整体。
- `core/stats.py`：纯代码统计漏斗、离开原因、顾虑（按人数算）、分人群对比、购买意愿分布。
- `core/analyze.py` + `core/report.py`：生成一页结论、产品篇、运营篇；输出 Markdown 和**符合 `web/src/types.ts` 的 `SimulationRunView` JSON**。
- `core/pipeline.py` + 命令 `python -m market_sim run --tenant demo_company --product pulppal-juicer --platform amazon_us --n 20 --fake-llm`。
- 结果存进 B2 的数据库。

**验收**
- [ ] `--fake-llm --n 20` 跑通，生成 Markdown 报告和 `SimulationRunView` JSON
- [ ] 单元测试：抽样 1000 次，各维度的比例和配置的分布误差在 ±5% 以内
- [ ] 单元测试：同一个 seed 跑两次，分层维度完全一致
- [ ] 单元测试：遇到 `leave` 后不再进入下一个环节
- [ ] 单元测试：模型返回坏 JSON 时会重试，重试仍失败就记进 errors
- [ ] 单元测试：模拟"评价区"时，发给模型的内容里**不包含**后面环节的信息
- [ ] 单元测试：给定固定的浏览记录，stats 计算结果正确
- [ ] 单元测试：生成的 JSON 能通过 F2 的数据一致性检查（漏斗人数和买家记录一致等）

## B3b：后端：接口 + 前端联调

**三份文档：[计划](B3B_PLAN.md) · [规格](B3B_SPEC.md) · [测试标准](B3B_TEST_STANDARD.md)。** 当前状态：已实现，接口说明见 [API.md](API.md)。

**任务**
- 用 FastAPI 提供接口，返回格式和 `web/src/types.ts` 一致：
  - `GET /api/runs`、`GET /api/runs/{run_id}`、`GET /api/products`
  - `POST /api/briefs`、`POST /api/runs`（后台启动模拟，立即返回 run_id）
  - `GET /api/runs/{run_id}/status`、`GET /api/runs/{run_id}/report.md`
- 前端 `api.ts` 改成请求这些接口（保留一个开关，可以切回假数据）。
- 「导出 Markdown」按钮可用了；发起模拟后显示进度，完成后自动跳到结果页。
- 租户先用配置里的默认租户，不做登录。
- **容器化**（按 SECURITY.md 第 1 节）：后端 `Dockerfile`（普通用户、只读、`/healthz`）、前端 `Dockerfile`（`nginx-unprivileged`，8080 端口）、`.dockerignore`、`docker-compose.yml`（web + api + PostgreSQL，带安全配置和数据卷）。
- CI 增加：构建两个镜像，用 Trivy 扫描漏洞，高危漏洞让构建失败。

**验收**
- [ ] 后端用 `--fake-llm` 启动后，在前端发起一次模拟，跑完能看到结果页，所有数字来自后端
- [ ] 接口的单元测试（FastAPI TestClient）
- [ ] 前端切回假数据开关后仍能运行
- [ ] 在一台干净的机器上，`docker compose up` 就能跑起完整的系统（前端 + 后端 + PostgreSQL），PR 里贴出 `docker compose ps` 的结果
- [ ] `docker compose exec api id` 显示不是 root；容器的文件系统是只读的
- [ ] Trivy 扫描结果贴在 PR 里

## A1：接大模型 API + 质量评估

**三份文档：[计划](A1_PLAN.md) · [规格](A1_SPEC.md) · [测试标准](A1_TEST_STANDARD.md)。** 当前状态：已规划，待开发。

**任务**
1. 把假模型换成真模型（`llm/client.py` 增加 `chat_json()`：JSON 模式、pydantic 校验、重试、用量记录）。每个用途单独配置是否开启思考模式：人设生成和购物模拟默认关闭。对比开和关的 token 用量，写进 PR。
2. `--n 20` 真实运行一次，报告提交到 `docs/examples/pulppal_amazon_us_n20.md`。写一个检查函数：从解读文字里提取数字，和 stats 比对，对不上的给出警告。
3. 质量评估：`scripts/eval_*.py`，结果写进 `docs/EVAL.md`：
   - **对照实验区分度**：原版对比"明显变差版"（`price_usd=99`、`return_window_days=0`、配送 3~4 周），同一个 seed、各 20 位买家。变差版的下单率必须明显更低。
   - **重复性**：原版跑 2 次（seed 不同），比较 Top 3 离开原因的重合度。
   - **多样性**：统计人设各维度的覆盖情况，以及原话之间的相似度。
   - **"太好说话"检查**：如果原版下单率高于 50%，说明模型过于乐观，需要调整提示词并记录过程。

**验收**
- [ ] 示例报告提交到仓库，包含「方法与局限」和本次花费
- [ ] `docs/EVAL.md` 包含各项结果、结论、发现的问题和改进记录
- [ ] 变差版下单率低于原版；不满足就先改提示词，直到满足，并记录过程
- [ ] 开始评估前先预估费用，告诉仓库主人，得到同意后再跑

## A2：接飞书

**第一步：复读机器人**
- `channels/feishu.py`：用 `lark-oapi` 长连接，收到消息后原样回复；按 `message_id` 去重；收到后立即返回，放到后台处理。
- `docs/FEISHU_SETUP.md`：写清飞书开放平台的配置步骤，**写给零基础的人看**，每一步都标明在哪个页面点哪里。

**第二步：智能体 + 卡片**
- `agent/tools.py` + `agent/loop.py`（见 ARCHITECTURE 第 6 节），系统提示词用 `prompts/orchestrator_agent.md`。
- 按 `docs/design/Feishu.dc.html` 做结果卡片，用飞书卡片搭建工具做好后导出 JSON。卡片上的「打开完整报告」链接到 B3b 的网页。
- 对话历史存进 B2 的 `chat_messages` 表。
- 飞书机器人作为单独的容器加进 `docker-compose.yml`；飞书应用只申请 SECURITY.md 第 4 节列出的权限。

**验收**
- [ ] 在飞书里给机器人发消息，能收到原样回复；同一条消息被重复推送时只回复一次（单元测试）
- [ ] 飞书里说"帮我看看榨汁杯在美国亚马逊卖不卖得动" → 收到确认 → 收到卡片，点开能看到网页报告
- [ ] 说"分析一下新品"（信息不全）→ 机器人会反问
- [ ] 要求模拟 500 位（超过上限）→ 被拒绝，并说明原因
- [ ] 单元测试：工具执行时拿不到其他租户的数据
- [ ] `docs/DEMO.md`：录演示视频时照着说的脚本

## A3：加分项（挑着做）

- 飞书里直接发起对照实验
- 报告导出为飞书云文档
- 企业微信入口（`channels/wecom.py`）
- 新增 `platforms/tiktok_us.yaml`（刷视频 → 商品卡 → 详情 → 评价 → 结账）
- 不同厂商的模型扮演不同的买家，比较多样性
- 根据一段文字描述直接创建商品
- 商品库管理页面、历史运行对比页面
- 部署到云服务器：演示用香港服务器；面向真实客户用内地服务器加 ICP 备案，或部署在客户自己的云账号里（见 TECH_STACK.md 第 3 节）
- 镜像推送到阿里云容器镜像服务（ACR），方便内地服务器拉取
