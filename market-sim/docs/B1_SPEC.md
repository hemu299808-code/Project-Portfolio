# B1 规格：知识库（读进来 + 校验）

> 配套文档：[B1 计划](B1_PLAN.md)（做什么、按什么顺序）· [B1 测试标准](B1_TEST_STANDARD.md)（怎么算做完）
>
> 带 🔒 的文件由仓库主人维护，开发者不许改。

## 1. 这一步要解决什么

模拟要用到的背景资料都放在文件里：

| 资料 | 文件 | 🔒 |
|---|---|---|
| 租户配置（公司名、用哪些平台、模拟参数、保留天数、模型档案） | `tenants/<租户>/config.yaml` | 🔒 |
| 商品资料（按浏览环节分块） | `tenants/<租户>/products/<商品id>.json` | 🔒 |
| 平台规则（浏览环节、每个环节能看到的字段、人群分布、顾虑分类） | `platforms/<平台>.yaml` | 🔒 |
| 测试用的第二个租户（只用来测隔离） | `tenants/test_company_b/` | 🔒 |

B1 负责把它们**读进来、检查有没有写错、按租户隔离**，并提供「某个环节能看到哪些商品字段」的函数。后面的模拟引擎（B3a）只通过这里的函数拿资料，不自己读文件。

数据文件已经由仓库主人补好了 B1 需要的字段（`display_name`、`team_label`、`chat_retention_days`、商品 `name`、平台和环节的 `label`），**开发者只写代码，不改数据**。

## 2. 数据结构（`market_sim/schemas.py`，pydantic v2）

字段名必须和下面一致（测试按名字取）。表里没列的字段：Product、PlatformConfig、TenantConfig、SearchCard 允许多出来的字段（`extra="allow"`），原样保留。

### Stage（一个浏览环节）

| 字段 | 类型 | 规则 |
|---|---|---|
| `id` | str | |
| `name` | str | 给模型看的环节名 |
| `label` | str | 网页上显示的短名字 |
| `description` | str | |
| `product_fields` | list[str] | 至少 1 个 |

### PlatformConfig（平台）

| 字段 | 类型 | 规则 |
|---|---|---|
| `id`、`name`、`label`、`currency`、`market_context` | str | |
| `stages` | list[Stage] | 至少 1 个；`id` 不能重复；任何环节的 `product_fields` 都不能包含 `internal` |
| `persona_dimensions` | dict[str, dict[str, float]] | 每个维度至少 1 个选项，比例 ≥ 0，**加起来等于 1（误差 ±0.01）** |
| `concern_topics` | dict[str, str] | 必须包含 `other` |

### SearchCard（搜索结果卡片）

| 字段 | 类型 | 规则 |
|---|---|---|
| `title` | str | |
| `price_usd` | float | > 0 |
| `rating` | float | 0 ~ 5 |
| `review_count` | int | ≥ 0 |

### Product（商品）

| 字段 | 类型 | 规则 |
|---|---|---|
| `product_id` | str | 必须和文件名一致 |
| `name` | str | 不能为空（网页上显示的中文名） |
| `fictional` | bool | |
| `category`、`search_query` | str | |
| `search_card` | SearchCard | |

`detail_page`、`reviews`、`shipping_returns`、`checkout`、`market_alternatives`、`internal` 等其余分块作为额外字段保留。不强制每个分块都在，**哪些分块必须有，由平台的 `product_fields` 决定**，在 `load_knowledge` 里交叉检查。

### SimulationSettings / TenantConfig（租户）

| 字段 | 类型 | 规则 |
|---|---|---|
| `simulation.default_personas` | int | ≥ 1，**不能大于** `max_personas` |
| `simulation.max_personas`、`simulation.max_concurrency` | int | ≥ 1 |
| `simulation.confirm_if_cost_over_cny` | float | ≥ 0 |
| `tenant_id`、`display_name`、`team_label` | str | |
| `platforms` | list[str] | 至少 1 个 |
| `chat_retention_days` | int | 1 ~ 3650，默认 90 |

`llm`、`llm_profiles`、`providers` 等模型配置作为额外字段保留，继续由现有的 `resolve_llm_settings` 读取。

### Knowledge（一个租户的全部资料）

`tenant: TenantConfig`、`platforms: dict[平台id, PlatformConfig]`（顺序同 `tenant.platforms`）、`products: dict[商品id, Product]`（按商品 id 排序）。

## 3. 函数（`market_sim/config.py`）

所有读文件的函数都有可选参数 `root: Path | None = None`（项目根目录，默认 `project_root()`）。测试会把数据复制到临时目录，用 `root=` 指过去。

| 函数 | 做什么 |
|---|---|
| `load_tenant(tenant_id, root=None) -> TenantConfig` | 读 `tenants/<id>/config.yaml` 并校验；文件里的 `tenant_id` 必须和文件夹名一致 |
| `load_platform(platform_id, root=None) -> PlatformConfig` | 读 `platforms/<id>.yaml` 并校验 |
| `load_product(tenant_id, product_id, root=None) -> Product` | **只在该租户自己的** `products/` 里找；找不到就报错 |
| `list_products(tenant_id, root=None) -> list[Product]` | 该租户的全部商品，按 `product_id` 排序 |
| `load_knowledge(tenant_id, root=None) -> Knowledge` | 读租户 + 它用的所有平台 + 它的所有商品，并**交叉检查**：每个商品都要有每个平台每个环节 `product_fields` 里列的分块 |
| `get_stage_view(product, platform, stage_id) -> dict` | 只返回这个环节 `product_fields` 里的分块：`{分块名: 内容}`。内容是普通的 dict / list（能直接 `json.dumps`），并且是**深拷贝**（改结果不影响商品）。环节不存在、商品缺分块都报错 |
| `read_secret(env_name) -> str` | 见第 5 节 |
| `mask_secret(value) -> str` | 见第 5 节 |

现有的 `ConfigError`、`load_tenant_config`、`resolve_llm_settings` 保留，`tests/test_config.py` 现有的测试必须继续通过，不许改。

## 4. 报错规则

这是写给**接入新公司的人**看的：他改错了一个文件，要能一眼看出哪里错了。

- 所有错误都抛 `ConfigError`，**不要把 pydantic 的 `ValidationError` 原样抛出去**，也不要把它的英文原文整段拼进来（测试会检查报错里没有 `errors.pydantic.dev`）。
- 报错里要有：中文说明 + **出错的文件路径** + **出错的字段路径**（用点连接，比如 `search_card.price_usd`、`persona_dimensions`）。建议格式：

  ```
  商品资料有误：tenants/demo_company/products/pulppal-juicer.json
  - search_card.price_usd：应该是数字，实际是 '便宜'
  ```

  pydantic 的 `exc.errors()` 能拿到每个错误的 `loc`（字段路径）和 `type`，常见的 `type`（缺字段、类型不对、超出范围）翻译成中文，其余的可以用通用说法。
- 自己写的校验（比例加起来不是 1、环节重复、缺 `other`……），报错里要点名是哪个维度 / 哪个环节 / 哪两个字段。例如：`age_band 的比例加起来是 0.92，应该是 1`、`default_personas（60）不能大于 max_personas（50）`。
- JSON / YAML 本身写坏了（少括号）也要报 `ConfigError`，带文件路径。
- 找不到文件、找不到商品、找不到平台：报错里带上要找的那个 id。

## 5. 安全

### 5.1 id 格式（防止用 `../` 读到别的租户）

先检查格式，**格式不对直接报错，不去碰文件系统**：

| id | 格式 |
|---|---|
| `tenant_id`、`platform_id` | `^[a-z0-9_]+$` |
| `product_id` | `^[a-z0-9]+(-[a-z0-9]+)*$` |

大写字母也要拒绝：Windows 的文件名不分大小写，`Desk-Lamp` 也能打开 `desk-lamp.json`。

### 5.2 密钥（SECURITY.md 第 2 节）

`read_secret(env_name)`，比如 `read_secret("DASHSCOPE_API_KEY")`：

1. 如果设置了 `<env_name>_FILE`（比如 `DASHSCOPE_API_KEY_FILE=/run/secrets/dashscope`），就从这个文件读，去掉首尾空白后返回。**文件读不到或者是空的，直接报 `ConfigError`**（报错里写变量名 `DASHSCOPE_API_KEY_FILE` 和路径，**不写文件内容**），不要悄悄退回去用环境变量。
2. 否则读环境变量 `<env_name>`。
3. 都没有就返回空字符串，由调用方决定怎么报错。

`resolve_llm_settings` 里读密钥改成用 `read_secret`。

`mask_secret(value)`：空字符串返回 `""`；长度小于 8 返回 `"***"`；否则返回前 3 位 + `"***"`（`sk-abcdef…` → `sk-***`）。

`LLMSettings` 增加方法 `to_log_dict() -> dict`：返回全部字段，`api_key` 换成 `mask_secret` 的结果。打印或写日志时一律用它。`repr(settings)` 不能出现密钥（现在已经满足，别改坏）。

## 6. 命令行：`python -m market_sim check --tenant <租户id>`

接入新公司时，填好资料后先跑这一条。用 `argparse`，`__main__.py` 里加子命令 `check`：

- 调用 `load_knowledge`。通过：打印租户名（`display_name`）、平台 id、商品 id，最后一行写「全部通过校验」，退出码 0。
- 失败：把 `ConfigError` 的内容打印出来（stdout 或 stderr 都行），退出码 1，**不打印 Traceback**。
- 不读密钥、不联网。

以后 B3a 会在同一个入口里加 `run` 子命令，所以现在就用子命令的结构。

## 7. 不做的事

- 不改 `tenants/`、`platforms/` 里的数据（锁定的）。觉得数据有问题，写进 PR 的「文档问题」。
- 不做 Persona、StageResult、SimulationRun（B2 做）。
- 不做数据库、接口、缓存。每次调用都重新读文件就行，文件很小。
- 不加新的依赖（pydantic、PyYAML 已经有了）。
