# B2 测试标准（数据库）

> 配套文档：[B2 计划](B2_PLAN.md) · [B2 规格](B2_SPEC.md)
>
> 一句话：**SQLite 和 PostgreSQL 上都通过同一套数据库验收测试，CI 全绿，才算 B2 完成。**

## 1. 这份标准和 B1 有什么不同

B1 的验收测试在开发前已经由仓库主人写好并锁定。B2 当前只有测试标准，还没有测试文件；因为仓库主人暂时无法使用 Claude，本次标准由 Devin 起草、仓库主人确认。

B2 实现时按这个顺序保护验收质量：

1. 先根据本文件写 `tests/acceptance_b2/test_database.py`。
2. 再实现数据库代码。
3. 实现过程中发现标准或测试有问题，不许悄悄改；必须在 PR 的「文档问题 / 遗留事项」里写明。
4. B2 PR 合并后，`tests/acceptance_b2/test_database.py` 和本文件一起视为锁定文件。

这不是完美的独立验收，但比没有标准直接写代码安全。

## 2. 四层检查

| 层 | 检查什么 | 怎么跑 | 谁写 | 能不能改 |
|---|---|---|---|---|
| ① B2 验收测试 | 数据结构、连接、保存读取、隔离、清理、CLI | `pytest tests/acceptance_b2/test_database.py` | 开发者按本标准写 | 合并后 🔒 |
| ①b 自己的补充测试 | 验收测试没覆盖到的细节，至少 5 条 | `pytest` | 开发者 | 可以改 |
| ② 原有测试 | M0 / B1 测试不能坏 | `pytest` | — | 不许改 |
| ③ 代码检查 | 格式和常见错误 | `ruff check .`、`ruff format --check .` | — | — |
| ④ 前端回归 | B2 不改前端，但 CI 前端检查必须保持绿色 | CI | — | — |

## 3. 锁定的文件

继续锁定的文件包括：

```text
.github/workflows/ci.yml
market-sim/docs/ci-workflow.yml
market-sim/tools/gen_fixture.py
market-sim/web/src/mock/
market-sim/web/src/test/acceptance/
market-sim/web/e2e/
market-sim/web/playwright.config.ts
market-sim/tests/acceptance/
market-sim/tenants/
market-sim/platforms/
```

### 为什么 B2 验收测试放在 `tests/acceptance_b2/`

`market-sim/tests/acceptance/` 已经整个被锁定，B2 如果直接往里面新增文件，当前的 locked-files 检查会把「新增验收测试」也当成违规改动，形成先有鸡还是先有蛋的问题。

所以 B2 使用新的 `market-sim/tests/acceptance_b2/` 目录。B2 更新 locked-files 检查时，要区分「新增」和「修改」：允许这个目录里的验收文件第一次被加入（git 状态 `A`），但合并后修改、删除、重命名（`M` / `D` / `R`）都要失败。这样既能首次加入验收文件，又不会让它以后一直处在未锁定状态。

### CI 文件的例外

现有 CI 没有 PostgreSQL 服务，而 B2 必须测试 PostgreSQL。因此 B2 实现阶段需要仓库主人明确批准一次例外：同时修改 `docs/ci-workflow.yml` 和 `.github/workflows/ci.yml`，两份仍保持一字不差。

要特别说明：**CI 无法真正锁住它自己**，因为 PR 运行时用的就是 PR 里的新 workflow。 locked-files 能防止普通实现 PR 悄悄改测试和数据，但 workflow 本身的例外只能依靠仓库主人审查。B2 PR 必须把 CI diff 单独写清楚，不能混在其他改动里。

CI 里的 PostgreSQL 用户名和密码只是临时容器测试凭据，不是生产密钥。不能把真实数据库地址、真实账号或真实密码写进 workflow。

## 4. 验收测试（建议 `tests/acceptance_b2/test_database.py`，至少 49 条）

测试不联网、不调用大模型、不需要真实密钥。所有公司、商品、买家、消息都必须使用虚构数据。

| 组 | 最少条数 | 检查什么 |
|---|---:|---|
| 1. 数据结构校验 | 10 | 合法完整运行能验证；非法 sensitivity / decision / purchase_intent / severity / status 被拒绝；`leave` 必须给原因；重复 persona id 被拒绝；journey key 不属于人设时被拒绝；naive datetime 被拒绝；额外字段保留 |
| 2. 数据库连接和建表 | 6 | 默认 SQLite 在 `outputs/`；显式 SQLite 可用；`DATABASE_URL_FILE` 优先于环境变量；不支持的数据库类型中文报错；五张表都创建；重复 `init_db` 不报错 |
| 3. 保存和读取运行 | 8 | 完整 run 读回一致；人设顺序和环节顺序保持；中文、引号、嵌套 JSON 正确往返；替换同一 run 不产生重复；保存失败会回滚；状态更新正确；list 按时间倒序且不超过 limit；报告 JSON 和 Markdown 正确读取 |
| 4. 租户隔离和 SQL 安全 | 8 | 租户 B 读不到租户 A 的 run/report/chat；list 不混租户；同一个 `run_id` 可以分别属于两个租户且互不覆盖；跨租户报错与不存在相同；`x' OR '1'='1` 被当作普通字符串；purge 只删目标租户；错误不泄露其他租户是否存在数据 |
| 5. 对话消息和保留期 | 7 | 相同 message id 只保存一次；非法 role 拒绝；读取按时间正序；limit 限制生效；过期删除、未过期保留；正好等于边界的消息保留；清理不影响其他租户 |
| 6. 密钥和报错安全 | 4 | PostgreSQL 密码打码；不支持的 `DATABASE_URL` 报错不包含密码；JSON 字段里嵌套的 `api_key` / `secret` / `token` / `password` 被拒绝；数据库报错不泄露 SQL 参数里的聊天内容 |
| 7. purge 和命令行 | 6 | 无 `--yes` 只预览不删除；有 `--yes` 才删除；返回/输出每张表删除条数；不存在租户安全返回 0；非法租户 id 退出码 1、中文报错、无 Traceback；`cleanup-chat` 按租户配置删除过期消息 |

按每组最少条数合计是 **49 条**。实现时可以增加，但不能为了少写测试而删除上面列出的安全场景。

## 5. 必须覆盖的具体安全场景

下面这些不是普通功能测试，而是安全底线，不能漏：

1. **跨租户读取**：租户 A 保存 run 后，租户 B 用同一个 `run_id` 查询，结果必须和「这个 run 根本不存在」一样。
2. **SQL 注入字符串**：把 `tenant_id`、`chat_id` 或 `content` 写成 `x' OR '1'='1`，只能作为普通文本处理。
3. **数据库错误不泄密**：构造一次插入失败，错误消息不能包含消息正文、SQL 参数或数据库密码。
4. **JSON 密钥防护**：`overrides` 里嵌套 `{"nested": {"api_key": "sk-test"}}` 必须拒绝保存。
5. **保留期边界**：刚好等于 `now - retention_days` 的消息保留，早 1 秒的删除。
6. **purge 需要确认**：没有 `--yes` 时一行都不能删。
7. **重复飞书事件**：同一个 `message_id` 重试保存，数据库里仍然只有一条。

## 6. SQLite 和 PostgreSQL 怎么跑

### 6.1 SQLite

默认测试使用 SQLite 临时文件或内存数据库，不需要安装额外服务。

```bash
pytest tests/acceptance_b2/test_database.py
```

### 6.2 PostgreSQL

同一套验收测试必须能指向 PostgreSQL。建议使用环境变量：

```bash
MARKET_SIM_TEST_DATABASE_URL=postgresql+psycopg://market_sim_test:market_sim_test_password@localhost:5432/market_sim_test
pytest tests/acceptance_b2/test_database.py
```

**危险提醒：** 这个测试数据库会被清空和重建，只能指向专门的临时测试库，绝不能指向开发库、演示库或生产库。测试代码还应该检查 PostgreSQL 数据库名以 `_test` 结尾，不符合就直接拒绝运行，防止把环境变量配错后清空真实数据。环境变量里也只是本地/CI 临时密码，不能复用真实密码。

CI 中使用 GitHub Actions 的 PostgreSQL service container，例如 `postgres:16`，并配置健康检查。CI 不需要也不能使用真实数据库密码。

## 7. 开发者自己的补充测试（至少 5 条）

验收测试关注「必须满足的合同」。开发者还要在 `tests/` 下补至少 5 条自己的测试，覆盖实现中遇到的细节。建议方向：

- naive SQLite 时间读出来后是否正确补 UTC
- `limit=0`、负数、超过 100 的报错
- `postgresql://` / `postgres://` 是否正确改写成 `postgresql+psycopg://`
- `DATABASE_URL_FILE` 文件为空时的中文报错
- 空租户 purge 的返回字典
- 一条买家旅程不完整时能否正确保存和读取

PR 描述里要逐条说明每个补充测试在防什么问题。

## 8. 本地提交前必须运行

在 `market-sim/` 目录下：

```bash
pip install -e ".[dev]"
ruff check .
ruff format --check .
pytest
python -m market_sim check --tenant demo_company
python -m market_sim purge --tenant demo_company
python -m market_sim cleanup-chat --tenant demo_company
```

说明：

- `purge` 不带 `--yes` 是预览模式，不应该真的删除数据。
- 如果本地没有 PostgreSQL，可以在 PR 里说明本地只跑了 SQLite，但 CI 必须实际跑 PostgreSQL。
- B2 不改前端；如果 PR 没碰 `web/`，以前端 CI 结果为准即可。

## 9. 通过标准（全部满足才算完成）

- [ ] CI 全绿：python、locked-files、frontend
- [ ] SQLite 上 B2 验收测试通过
- [ ] PostgreSQL service container 上同一套 B2 验收测试通过
- [ ] `ruff check .` 和 `ruff format --check .` 通过
- [ ] 原有 M0 / B1 测试通过，锁定验收测试没有被修改
- [ ] 开发者补充测试至少 5 条，并在 PR 描述里逐条说明
- [ ] `docs/DATABASE.md` 写好，包含表结构、保留期、备份和网络安全说明
- [ ] PR 描述里贴出 `purge` 不带 `--yes` 的预览输出
- [ ] PR 描述里贴出 `purge --yes` 和 `cleanup-chat` 的实际输出（只能用临时测试库）
- [ ] PR 描述里明确写真实 API 花费为「无」
- [ ] `.github/workflows/ci.yml` 和 `docs/ci-workflow.yml` 仍一字不差；如果本次按例外更新过，要在 PR 里单独说明
- [ ] 没有提交 `.env`、SQLite 数据库、PostgreSQL 数据目录、真实数据库地址、真实密钥或真实公司数据
