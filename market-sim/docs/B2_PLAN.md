# B2 计划：数据库

> 配套文档：[B2 规格](B2_SPEC.md)（做成什么样）· [B2 测试标准](B2_TEST_STANDARD.md)（怎么算做完）
>
> B1 知识库已完成并合并到当前主仓库。这一阶段只做**数据库**，不接大模型、不做模拟引擎、不做 Web API、不接飞书。

## 1. 目标

把一次模拟产生的数据可靠地保存下来，并且能按租户安全地读取、更新、清理和删除。

做完以后：

- 一次模拟的进度和结果不会因为程序重启而丢失。
- 模拟买家、每个环节的决定、最终报告、对话消息都有明确存放位置。
- A 公司查不到 B 公司的任何数据；即使用同一个 `run_id` 试探，也只会得到「找不到」。
- 对话记录能按租户配置的保留天数清理，默认 90 天。
- 运维人员可以用命令删除某个租户在数据库里的全部数据。
- 本地开发用 SQLite，部署时可以换 PostgreSQL，业务代码不用跟着改。

## 2. 分工和边界

原来的分工是仓库主人/Claude 写规格和锁定验收测试，Devin 只负责实现。当前仓库主人暂时无法使用 Claude，所以本次三份 B2 文档由 Devin 起草，**必须先经过仓库主人确认，再开始实现**。

| 谁 | 做什么 |
|---|---|
| 仓库主人 | 审核并确认 B2 计划、规格、测试标准；重点看安全边界和验收标准是否合理 |
| Devin | 按确认后的文档实现；写验收测试和自己的补充测试；让所有检查通过后提交 PR |

为了避免「既出题又答题」，开始实现后如果要改规格或验收标准，必须在 PR 描述的「文档问题 / 遗留事项」里明确说明原因。

## 3. 交付物

1. `market_sim/schemas.py`：新增 `Persona`、`Concern`、`StageResult`、`SimulationRun` 等运行数据结构。
2. `market_sim/db.py`：SQLAlchemy Core 数据库层。表结构、连接、事务、查询集中在这里，保持简单直白。
3. `market_sim/__main__.py`：新增两个子命令：
   - `python -m market_sim purge --tenant <租户id> --yes`
   - `python -m market_sim cleanup-chat --tenant <租户id>`
4. `docs/DATABASE.md`：写给新手和部署人员看的数据库说明，解释每张表、数据关系、保留期、备份和安全注意事项。
5. B2 验收测试：放在 `tests/acceptance_b2/test_database.py`，覆盖 [B2 测试标准](B2_TEST_STANDARD.md) 里的验收项。
6. 开发者自己的补充测试：至少 5 条，补验收测试没有覆盖到的边界情况。
7. CI 更新：让同一套数据库测试分别在 SQLite 和 PostgreSQL 上运行，并把 `tests/acceptance_b2/` 加入锁定文件检查；前端和原有 Python 检查继续运行。
8. `README.md`：补一节「数据库」，链接到 `DATABASE.md`，写清默认 SQLite、`DATABASE_URL_FILE` 和 `DATABASE_URL`。
9. PR 描述：按 `AGENTS.md` 模板逐条说明验证结果和真实 API 花费（本阶段应为「无」）。

## 4. 开发顺序（建议）

每一步做完先跑相关测试，红了先修好，不要攒到最后。

0. **确认文档**：仓库主人确认本计划、规格、测试标准后再开工。
1. **依赖和连接**：添加 SQLAlchemy / psycopg 依赖；实现 `DATABASE_URL_FILE` / `DATABASE_URL` 读取、默认 SQLite、数据库类型检查和连接串打码。
2. **数据结构**：在 `schemas.py` 新增运行相关 pydantic 模型，先能用 Python 对象构造一条完整模拟。
3. **建表**：实现 `init_db`，创建 `runs`、`personas`、`stage_results`、`reports`、`chat_messages` 五张表和索引。
4. **保存和读取运行**：实现 `save_run` / `load_run` / `list_runs`，用事务保证一次完整写入不会留下半条数据。
5. **状态和报告**：实现 `update_run_status`、`save_report`、`load_report`。
6. **租户隔离**：所有查询都强制带 `tenant_id`；补恶意字符串和跨租户读取测试。
7. **对话消息**：实现追加、读取、去重、按保留期清理。
8. **删除租户数据**：实现 `purge_tenant` 和 CLI；没有 `--yes` 时只预览，不真正删除。
9. **文档**：写 `DATABASE.md`，更新 README。
10. **验收收尾**：SQLite 和 PostgreSQL 都跑测试；`ruff`、`pytest`、前端检查全绿；写 PR 描述。

## 5. 规则

- 使用 **SQLAlchemy Core**，不用 ORM；表和查询写法要简单直白。
- 不手写拼接 SQL，不用 f-string 把值拼进 SQL；所有值都走 SQLAlchemy 表达式或绑定参数。
- 只支持 SQLite 和 PostgreSQL。其他数据库不是「可能能用」，而是明确报错，因为没有测试就不能保证。
- 数据库地址只从 `DATABASE_URL_FILE` 或 `DATABASE_URL` 读取；本地未配置时默认 `outputs/market_sim.db`。
- 不把完整数据库连接串写进日志或报错；更不能泄露密码。
- 不把原始数据库异常文本直接抛给上层，因为里面可能带 SQL 参数和聊天内容。
- 日志里不出现完整对话内容、商品问题、密钥或个人资料。
- 测试只使用虚构数据；不联网、不调用大模型、不产生 API 花费。
- 不提交 SQLite 数据库文件、PostgreSQL 数据目录、`.env` 或任何密钥。
- 不为了过测试作弊：不写死租户、不写死 SQL 结果、不针对测试租户做特殊分支。

## 6. CI 的特殊问题

当前仓库把 `.github/workflows/ci.yml` 和 `docs/ci-workflow.yml` 视为锁定文件，但现有 CI 还没有 PostgreSQL 服务。B2 验收又要求 SQLite 和 PostgreSQL 都测试。

因此 B2 实现阶段需要在仓库主人确认后，**同步更新这两份 CI 文件**，并继续保持它们一字不差。这个改动必须在 PR 中单独说明，不能悄悄混在实现里。CI 中的 PostgreSQL 只使用临时测试账号和一次性服务容器，不使用真实生产账号。

## 7. 分支和 PR

- 从最新的 `main` 开新分支 `b2-database`，新开一个 PR，目标 `main`。
- 先提 Draft PR，让 CI 跑起来；全部测试通过后改成 Ready for review。
- 不自己合并，等仓库主人审核后合并。
- 如果 B2 依赖本次文档 PR，PR 描述里写明依赖关系。

## 8. 完成标准

见 [B2 测试标准 · 通过标准](B2_TEST_STANDARD.md#通过标准全部满足才算完成)。简单说：**SQLite 和 PostgreSQL 测试都通过 + 原有测试不坏 + 自己补至少 5 条测试 + `DATABASE.md` 写好 + PR 里贴出 purge/cleanup 输出 + 真实 API 花费为无。**

## 9. 留到后面的事（这次不做）

- 不实现模拟引擎、不生成买家、不调用大模型（B3a 做）。
- 不做 Web API、任务队列、前端联调（B3b 做）。
- 不接飞书消息和发送报告（A2 做）。
- 不做数据库备份系统、迁移系统和多副本高可用；B2 只记录部署注意事项。
- 不在 B2 里启动后台定时清理线程；B3b/部署阶段必须把 `cleanup-chat` 接入定时任务或应用启动任务，否则「自动删除」没有真正落实。
- 不给模拟运行和报告设置自动保留期。B2 先允许长期保存，但必须在 `DATABASE.md` 里写明这需要客户/产品后续确认。
- 不实现登录和权限系统。B2 只是数据访问层，`tenant_id` 必须由可信服务端传入，不能由用户自由填写。
