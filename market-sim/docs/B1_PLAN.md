# B1 计划：知识库

> 配套文档：[B1 规格](B1_SPEC.md)（做成什么样）· [B1 测试标准](B1_TEST_STANDARD.md)（怎么算做完）
>
> F2 前端已合并（PR #6）。这一阶段**只做知识库**，合并之后才开始 B2 数据库（见 [ROADMAP](ROADMAP.md)）。

## 1. 目标

把模拟要用到的背景资料（租户配置、商品资料、平台规则）**读进来、校验、按租户隔离**，给后面的模拟引擎提供干净的数据。

做完以后：
- 接入一家新公司时，复制一个租户文件夹、填好资料，跑 `python -m market_sim check --tenant <公司>`，写错了会看到**中文报错，指出哪个文件、哪个字段**。
- 模拟某个环节时，只拿得到这个环节该看的商品信息（买家在评价区看不到退货政策，更看不到我们的进货成本）。
- 一家公司读不到另一家公司的商品，用 `../` 之类的路径也绕不过去。

## 2. 分工

| 谁 | 做什么 |
|---|---|
| 仓库主人（+ Claude） | 写规格；补好数据文件并锁定；写并锁定验收测试；维护 CI；看 PR |
| Devin | 按规格写代码；补自己的测试；在 PR 里加上 CI 配置；让所有测试通过，提交 PR |

和 F2 一样：**验收标准就是锁定的测试**，全绿再提交，不用来回对文字。

## 3. 交付物

1. `market_sim/schemas.py`：Stage、PlatformConfig、SearchCard、Product、SimulationSettings、TenantConfig、Knowledge
2. `market_sim/config.py`：`load_tenant`、`load_platform`、`load_product`、`list_products`、`load_knowledge`、`get_stage_view`、`read_secret`、`mask_secret`；`LLMSettings.to_log_dict()`；`resolve_llm_settings` 改用 `read_secret`
3. `market_sim/__main__.py`：`check` 子命令
4. `docs/KNOWLEDGE.md`：**写给接入新公司的人看**的说明（零基础能看懂）：
   - 三类文件各管什么、每个字段什么意思（可以引用规格里的表，用大白话补充）
   - 接入新公司的步骤：复制文件夹 → 改哪几处 → 跑 `check` → 常见报错和怎么改
   - 为什么商品资料按环节分块、为什么 `internal` 永远不给买家看
5. **你自己写的测试（必做，至少 5 条）**：放在 `tests/test_knowledge.py`。锁定的验收测试检查「结果对不对」，你自己的测试补它没覆盖到的地方，比如报错翻译函数对各种 pydantic 错误类型的输出、`list_products` 遇到空文件夹、`check` 命令列出多个商品。PR 描述里列出每条测的是什么
6. **CI 配置**：把 `market-sim/docs/ci-workflow.yml` **原样复制**到 `.github/workflows/ci.yml`（一个字都不改）。仓库主人的账号暂时没法直接推送 CI 文件，所以由你在 PR 里加上；CI 会检查两份是否一字不差
7. `market-sim/README.md`：补一节「知识库」，链接到 `KNOWLEDGE.md`，写上 `check` 命令
8. PR 描述（按 `AGENTS.md` 模板）

## 4. 开发顺序（建议）

每一步做完跑一下 `pytest tests/acceptance -k <关键词>`，红的先修好再往下走。

0. **CI**：先把 `docs/ci-workflow.yml` 复制到 `.github/workflows/ci.yml`，提一个 Draft PR，让 CI 跑起来（这时 B1 的验收测试是红的，正常）
1. **数据结构**：`schemas.py` 的 7 个类和自定义校验。→ 可以先在 Python 里 `PlatformConfig.model_validate(yaml.safe_load(...))` 试一下
2. **加载函数**：id 格式检查 → `load_tenant` / `load_platform` / `load_product` / `list_products`。→ `-k "loads or settings or escape or cannot or lists"` 通过
3. **报错翻译**：把 `ValidationError` 转成规格第 4 节的中文报错。→ `-k "names or must or rejected or broken"` 通过
4. **交叉检查和环节视图**：`load_knowledge`、`get_stage_view`。→ `-k "stage or caught"` 通过
5. **密钥**：`read_secret`、`mask_secret`、`to_log_dict`，改 `resolve_llm_settings`。→ `-k "key or secret or printing"` 通过，`tests/test_config.py` 仍然通过
6. **命令行**：`check` 子命令。→ `-k check` 通过
7. **自己的测试**：写 `tests/test_knowledge.py`（至少 5 条）
8. **收尾**：`ruff check .`、`ruff format --check .`、`pytest` 全绿；写 `KNOWLEDGE.md`、README、PR 描述

## 5. 规则

- **不改锁定的文件**（列表见测试标准）。数据文件已经补好了 B1 要的字段。
- **不为了过测试作弊**：不写死 id、不判断「是不是测试租户」、不针对测试写特殊分支。
- 代码简单直白：每个函数做一件事，关键地方写中文注释讲「为什么」（比如为什么先检查 id 格式再读文件）。
- 不加新依赖，不做缓存、数据库、接口。
- 不提交密钥；测试里的假密钥用 `test-...`、`sk-test-...` 这种明显是假的值。

## 6. 分支和 PR

- 从最新的 `main` 开新分支 `b1-knowledge-base`，新开一个 PR，目标 `main`。
- 先提 Draft PR，让 CI 跑起来；全部测试通过后改成 Ready for review。
- **不要自己合并**，仓库主人审核后在网页上合并。
- PR 描述里写 `Closes #<B1 的 Issue 号>`。

## 7. 完成标准

见 [B1 测试标准 · 通过标准](B1_TEST_STANDARD.md#通过标准全部满足才算完成)。简单说：**CI 全绿 + 自己写的测试至少 5 条 + PR 里贴出 `check` 的正常输出和一次故意写错的输出 + `KNOWLEDGE.md` 写好。**

## 8. 留到后面的事（这次不做）

- 前端示例数据里的顾虑（`battery_info` 续航没写清、`price_high` 比同类贵……）比平台的顾虑分类表（`battery`、`price`……）更细。报告里的顾虑怎么从分类表生成，B3a 再定。
- 人群维度在网页上的中文名（`income_band_label`「$6–9 万」、`purchase_for_label`「自用」……）B3a 生成报告时再补到平台配置里。
