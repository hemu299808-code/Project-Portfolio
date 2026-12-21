# B2 规格：数据库

> 配套文档：[B2 计划](B2_PLAN.md)（做什么、按什么顺序）· [B2 测试标准](B2_TEST_STANDARD.md)（怎么算做完）
>
> 这份文档是 B2 的实现合同。实现时如果发现有矛盾或做不到，不要悄悄改设计，要在 PR 里写明。

## 1. 这一步要解决什么

B1 解决「背景资料怎么读进来」。B2 解决「模拟产生的结果怎么存起来」。

B2 只提供**内部数据访问层**：它不知道怎么判断当前登录的人是谁，也不能把前端传来的 `tenant_id` 当作可信身份。以后 B3b / A2 必须从服务端配置或登录身份里确定租户，再调用这里的数据库函数。

## 2. 数据结构（`market_sim/schemas.py`）

下面字段名必须一致。没有特别说明时，模型使用 `extra="allow"`，多出来的字段原样保留。

### 2.1 Persona（模拟买家）

| 字段 | 类型 | 规则 |
|---|---|---|
| `id` | str | 1 ~ 64 个字符，同一次运行内不能重复 |
| `name` | str | 非空；这是虚构人物名，不对应真人 |
| `age` | int | 0 ~ 120 |
| `gender`、`location`、`occupation`、`household` | str | |
| `income_band` | str | 收入分层，例如 `60k_90k` |
| `price_sensitivity` | int | 1 ~ 5；1 最不敏感，5 最敏感 |
| `unknown_brand_attitude` | str | 对陌生品牌的态度 |
| `purchase_for` | str | 自用、送礼等 |
| `shopping_intent` | str | 明确要买、随便看看等 |
| `motivation`、`use_scenario` | str | |
| `must_haves` | list[str] | 默认空列表 |
| `deal_breakers` | list[str] | 默认空列表 |
| `budget_usd` | float \| None | 有值时必须大于 0 |
| `review_reading_habit` | str | |
| `segment_tags` | list[str] | 默认空列表 |

### 2.2 Concern（一条顾虑）

| 字段 | 类型 | 规则 |
|---|---|---|
| `topic` | str | 非空；分类 id 由平台配置决定 |
| `detail` | str | 具体顾虑 |
| `severity` | int | 1 ~ 3；3 最严重 |

### 2.3 StageResult（一个买家在一个环节的决定）

| 字段 | 类型 | 规则 |
|---|---|---|
| `stage` | str | 1 ~ 64 个字符，对应平台环节 id |
| `decision` | str | 只允许 `continue` 或 `leave` |
| `leave_reason_topic` | str \| None | `decision="leave"` 时必须非空；`continue` 时必须为空 |
| `reasoning` | str | 模型给出的简短理由 |
| `concerns` | list[Concern] | 默认空列表 |
| `unmet_needs` | list[str] | 默认空列表 |
| `positive_triggers` | list[str] | 默认空列表 |
| `purchase_intent` | int | 0 ~ 100 |
| `quote_en`、`quote_zh` | str | 可以是空字符串 |

### 2.4 SimulationRun（一次模拟运行）

| 字段 | 类型 | 规则 |
|---|---|---|
| `run_id` | str | 1 ~ 64 个字符，只允许字母、数字、`-`、`_`；建议由程序生成，不让用户手写 |
| `tenant_id` | str | 必须符合 B1 的租户 id 规则：`^[a-z0-9_]+$`，最长 64 个字符 |
| `product_id` | str | 必须符合 B1 的商品 id 规则，最长 128 个字符 |
| `platform_id` | str | 必须符合 B1 的平台 id 规则，最长 64 个字符 |
| `question` | str | 用户输入的一句话；可以是空字符串 |
| `status` | str | 只允许 `queued`、`running`、`completed`、`failed` |
| `n_personas` | int | ≥ 1；表示计划模拟多少人，不强制等于实际生成人数 |
| `overrides` | dict | 默认空字典 |
| `personas` | list[Persona] | 默认空列表 |
| `journeys` | dict[str, list[StageResult]] | key 是 `persona.id`；不允许出现不存在的人设 id |
| `stats` | dict | 漏斗、分层等统计结果 |
| `analysis` | dict | 报告分析结果 |
| `usage` | dict | token 和费用统计 |
| `errors` | list[dict] | 运行错误摘要，不能放密钥或完整聊天内容 |
| `created_at`、`updated_at` | datetime | 必须带时区；统一用 UTC |
| `finished_at` | datetime \| None | `completed` / `failed` 时必须有值 |

其他规则：

- `updated_at` 不能早于 `created_at`。
- `finished_at` 不能早于 `created_at`。
- `personas` 里的 `id` 不能重复。
- `journeys` 可以不完整：某个买家中途失败后，可能没有全部环节；但 key 必须属于本次 `personas`。
- `overrides`、`stats`、`analysis`、`usage`、`errors` 必须能被普通 `json.dumps` 序列化，只能放 JSON 基本类型；不能直接放 `datetime`、`set`、bytes 或 Python 对象。
- `platform_id` 用 id（例如 `amazon_us`）。前端需要的平台显示名，在 B3b 组装接口数据时再补。

## 3. 数据库表（`market_sim/db.py`）

使用 SQLAlchemy Core。只用 SQLite 和 PostgreSQL 都支持的类型：`String`、`Integer`、`Text`、`DateTime(timezone=True)`、portable `JSON`。不用数据库专有数组、JSONB、枚举类型。

### 3.1 `runs`：模拟任务

复合主键：`(tenant_id, run_id)`。

| 列 | 类型 | 说明 |
|---|---|---|
| `tenant_id` | String(64) | 租户 id |
| `run_id` | String(64) | 运行 id |
| `product_id` | String(128) | 商品 id |
| `platform_id` | String(64) | 平台 id |
| `question` | Text | 用户输入的问题 |
| `status` | String(16) | 运行状态 |
| `n_personas` | Integer | 计划模拟人数 |
| `overrides` | JSON | 运行参数覆盖 |
| `stats` | JSON | 统计结果 |
| `analysis` | JSON | 分析结果 |
| `usage` | JSON | token / 费用 |
| `errors` | JSON | 错误摘要列表 |
| `created_at`、`updated_at` | DateTime(timezone=True) | UTC |
| `finished_at` | DateTime(timezone=True), nullable | 完成或失败时间 |

索引：`(tenant_id, created_at)`，用于按租户列出最近的运行。

### 3.2 `personas`：模拟买家

复合主键：`(tenant_id, run_id, persona_id)`。

| 列 | 类型 | 说明 |
|---|---|---|
| `tenant_id`、`run_id` | String | 指向 `runs` 的复合外键 |
| `persona_id` | String(64) | 人设 id |
| `sort_order` | Integer | 在报告中显示的顺序，从 0 开始 |
| `payload` | JSON | 完整 Persona |

### 3.3 `stage_results`：环节决定

复合主键：`(tenant_id, run_id, persona_id, stage_id)`。

| 列 | 类型 | 说明 |
|---|---|---|
| `tenant_id`、`run_id`、`persona_id` | String | 指向 `personas` 的复合外键 |
| `stage_id` | String(64) | 环节 id |
| `stage_order` | Integer | 环节顺序，从 0 开始 |
| `payload` | JSON | 完整 StageResult |

### 3.4 `reports`：报告

复合主键：`(tenant_id, run_id)`。

| 列 | 类型 | 说明 |
|---|---|---|
| `tenant_id`、`run_id` | String | 指向 `runs` 的复合外键 |
| `structured` | JSON | 结构化报告内容 |
| `markdown` | Text | 完整 Markdown 报告 |
| `created_at` | DateTime(timezone=True) | 当前这份报告的保存时间（UTC）；替换报告时也更新 |

### 3.5 `chat_messages`：对话消息

复合主键：`(tenant_id, chat_id, message_id)`。

| 列 | 类型 | 说明 |
|---|---|---|
| `tenant_id` | String(64) | 租户 id |
| `chat_id` | String(128) | 飞书会话 id |
| `message_id` | String(128) | 飞书消息 id，用来去重 |
| `role` | String(16) | 只允许 `user` 或 `assistant` |
| `user_id` | String(128) | 消息发送者 id；用户消息存飞书用户 id，助手消息可存 `bot`。不存姓名、手机号、邮箱、头像、部门 |
| `content` | Text | 消息内容 |
| `created_at` | DateTime(timezone=True) | UTC |

索引：`(tenant_id, chat_id, created_at)`。

### 3.6 外键

使用外键表达表之间的关系，并声明 `ondelete="CASCADE"`；但是删除函数仍然按「子表 → 父表」的顺序显式删除，不能只依赖级联。原因是 SQLite 默认不打开外键约束，除非连接时显式开启。

SQLite engine 创建后要执行 `PRAGMA foreign_keys=ON`。这不影响 PostgreSQL。

## 4. 数据库连接

### 4.1 地址来源

读取顺序：

1. `DATABASE_URL_FILE` 指向的文件内容
2. `DATABASE_URL` 环境变量
3. 都没有时，本地默认：`sqlite:///<项目根目录>/outputs/market_sim.db`

读取文件复用 B1 的 `read_secret("DATABASE_URL")` 规则：文件优先、去掉首尾空白、文件不存在或为空要报中文 `DatabaseError`，不能悄悄退回环境变量。

### 4.2 支持的数据库

- SQLite：`sqlite:///...`，测试也允许 `sqlite:///:memory:`
- PostgreSQL：`postgresql+psycopg://...`
- 如果用户写 `postgresql://...` 或 `postgres://...`，可以自动改写成 `postgresql+psycopg://...`
- 其他类型直接中文报错：「B2 目前只支持 SQLite 和 PostgreSQL」

### 4.3 连接串保密

提供 `mask_database_url(url) -> str`：

- SQLite 可以显示路径
- PostgreSQL 可以把密码替换成 `***`
- 报错里默认不显示连接串；只有明确写运维日志时才能使用打码后的结果
- 任何报错都不能出现明文密码

### 4.4 依赖版本

按 2026-12-21 的核查结果，优先考虑：

- `SQLAlchemy==2.1.10`
- `psycopg[binary]==3.3.10`

两个版本发布时都已超过 7 天，并支持本项目要求的 Python 3.11。真正实现 B2 时还要再查一次官方页面；如果发现安全公告或版本问题，在 PR 里说明后选择相近的稳定版本。版本必须固定，不写 `latest` 或无上限范围。

## 5. 函数（`market_sim/db.py`）

所有查询都必须把 `tenant_id` 作为过滤条件。禁止用 f-string 拼 SQL；禁止把用户输入拼进 `text()`。

### 5.1 连接和建表

| 函数 | 做什么 |
|---|---|
| `get_database_url() -> str` | 按第 4.1 节读取地址 |
| `create_db_engine(database_url=None) -> Engine` | 校验类型并创建 engine；SQLite 自动创建父目录并打开外键 |
| `init_db(engine) -> None` | 创建五张表和索引；重复执行不能报错 |

### 5.2 模拟运行

| 函数 | 做什么 |
|---|---|
| `save_run(engine, run, report_structured=None, report_markdown=None) -> None` | 在同一个事务里保存 run、personas、stage_results；如果两个报告参数都提供，也一起保存 report。已存在同一 `(tenant_id, run_id)` 时替换这次运行的结果。任何一步失败都回滚，不能留下半条运行 |
| `load_run(engine, tenant_id, run_id) -> SimulationRun` | 读取完整运行；找不到或租户不匹配都报「找不到模拟运行」，不能提示它属于哪个租户 |
| `list_runs(engine, tenant_id, limit=20) -> list[dict]` | 只列当前租户，按 `created_at` 倒序；返回轻量元数据，不返回全部 personas/journeys |
| `update_run_status(engine, tenant_id, run_id, status, error=None) -> None` | 更新状态和 `updated_at`；完成/失败时写 `finished_at`；`error` 只能存简短摘要 |
| `save_report(engine, tenant_id, run_id, structured, markdown) -> None` | 保存或替换报告；目标 run 必须属于这个租户 |
| `load_report(engine, tenant_id, run_id) -> dict` | 返回 `structured`、`markdown`、`created_at`；跨租户同样只报找不到 |

`report_structured` 和 `report_markdown` 必须同时提供或同时不提供，避免只有半份报告。替换同一次运行时，如果没有提供新报告，旧报告也要在同一个事务里删除；否则新结果配旧报告，会误导看报告的人。

`limit` 必须在 1 ~ 100 之间，超出直接报 `DatabaseError`。

### 5.3 对话消息

| 函数 | 做什么 |
|---|---|
| `append_chat_message(engine, tenant_id, chat_id, message_id, role, user_id, content, created_at=None, retention_days=None) -> bool` | 保存一条消息；同一 `(tenant_id, chat_id, message_id)` 已存在时返回 `False`，用于飞书事件重试去重；成功保存返回 `True` |
| `list_chat_messages(engine, tenant_id, chat_id, limit=20) -> list[dict]` | 先取当前租户当前会话最新的 `limit` 条，再按 `created_at` 正序返回，方便直接展示最近对话 |
| `cleanup_expired_chat_messages(engine, tenant_id, retention_days, now=None) -> int` | 删除 `created_at < now - retention_days` 的消息，返回删除条数；正好等于边界的消息保留 |
| `purge_tenant(engine, tenant_id) -> dict[str, int]` | 删除该租户在 5 张表里的全部数据，返回每张表删除条数；租户不存在时各项为 0，不报错 |

`role` 只允许 `user` / `assistant`。`chat_id`、`message_id`、`user_id` 都必须是非空字符串，最长 128 个字符；超长直接报错，不能截断，因为截断后可能把两条不同消息误当成同一条。`created_at` 省略时使用当前 UTC 时间。`retention_days` 必须在 1 ~ 3650。传入了 `retention_days` 时，`append_chat_message` 可以先顺手清理过期消息，但这只是补充机制，不能代替定时清理命令。

### 5.4 报错

数据库相关错误统一抛 `DatabaseError`（`RuntimeError` 的子类）：

- 中文说明，指出正在做什么，例如 `保存模拟运行失败`。
- 不泄露完整 `DATABASE_URL`、密码、SQL 语句、SQL 参数、完整聊天内容。
- 不直接把 SQLAlchemy 原始异常文本拼进消息；原始异常里可能包含敏感参数。
- 跨租户读取和真正找不到使用同一种「找不到」消息。
- 程序内部调试可以记录异常类型名，但不能记录异常参数内容。

## 6. 密钥样式字段防护

保存 `SimulationRun` 或报告前，递归检查要写入 JSON 字段的键名。以下键名（不区分大小写）不允许出现：

- `api_key`、`apikey`
- `secret`
- `token`
- `password`
- `authorization`
- `cookie`

发现后拒绝保存并报中文 `DatabaseError`。这样做是为了防止程序出 bug 时把密钥写进数据库。正常业务字段不应该使用这些名字。

## 7. 命令行

### 7.1 删除租户数据

```powershell
python -m market_sim purge --tenant demo_company --yes
```

规则：

- 先检查租户 id 格式，复用 B1 的规则。
- 没有 `--yes` 时只显示将删除多少行，不真正删除，退出码 0。
- 有 `--yes` 时才删除，输出每张表和总数，例如：`runs：2、personas：40、总数：...`。
- 出错时打印中文错误，退出码 1，不打印 Traceback。
- 这个命令只能作为运维命令使用，不对外提供 API。

### 7.2 清理过期对话

```powershell
python -m market_sim cleanup-chat --tenant demo_company
```

规则：

- 读取该租户配置里的 `chat_retention_days`。
- 删除过期对话，输出删除条数。
- 出错时打印中文错误，退出码 1，不打印 Traceback。
- B2 没有后台服务；以后部署时应由定时任务或应用启动任务调用。仅仅存在清理函数不算真正落实保留期。

## 8. 隐私和安全边界

1. **租户隔离**：所有表都有 `tenant_id`，所有查询都按它过滤。B2 只负责数据层过滤，不负责登录权限。
2. **对话最小化**：只存会话 id、消息 id、角色、用户 id、内容、时间。主动拉取员工姓名、手机号、邮箱、头像、部门都属于超范围。
3. **日志最小化**：日志不能出现完整 `content`、`question`、报告正文、密钥、数据库密码。
4. **保留期**：对话默认 90 天，按租户配置。runs / reports / question 暂时没有自动保留期，先允许长期保存；这必须在 `DATABASE.md` 里写明，由客户或产品后续确认。
5. **删除范围**：`purge` 只删除在线数据库当前数据，不删除数据库备份、日志备份、对象存储备份。真实客户要求彻底删除时，部署方还要处理备份。
6. **加密和网络安全**：应用层不实现数据库加密。生产环境应使用云磁盘/数据库加密、内网访问和备份权限控制；这些写进部署说明，不属于 B2 代码。
7. **外部 id**：`chat_id`、`message_id`、`user_id` 来自飞书，查询时作为绑定参数处理；不用它们拼文件路径或 SQL 字符串。

## 9. 时间规则

- 应用层统一使用带时区的 UTC `datetime`。
- PostgreSQL 保存为带时区时间。
- SQLite 可能把读出来的时间变成 naive datetime；数据库层读取后要补上 UTC，不能让上层拿到错误时间。
- 判断保留期时不能用服务器本地时间。

## 10. 不做的事

- 不做 ORM、迁移框架、数据库连接池调优、读写分离。
- 不保存真实公司员工资料。
- 不实现登录、权限、API 密钥签发。
- 不对接飞书；这里只是为 A2 准备消息表。
- 不自动删除 runs / reports。
- 不把 `purge` 暴露给普通用户。
