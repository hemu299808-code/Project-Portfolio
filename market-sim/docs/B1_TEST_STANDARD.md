# B1 测试标准（知识库）

> 配套文档：[B1 计划](B1_PLAN.md) · [B1 规格](B1_SPEC.md)
>
> 一句话：**CI 全绿 = B1 完成。** 测试由仓库主人编写并锁定，开发者只写实现，不改测试。做法和 F2 一样，原因见 [F2 测试标准 · 为什么这样做](F2_TEST_STANDARD.md#为什么这样做)。

## 三层检查

| 层 | 检查什么 | 怎么跑 | 谁写 | 能不能改 |
|---|---|---|---|---|
| ① 验收测试 | 规格里的每一条：加载、报错、隔离、环节视图、密钥、`check` 命令 | `pytest` | 仓库主人 | 🔒 不能改 |
| ①b 你自己的测试 | 验收测试没覆盖到的细节，至少 5 条 | `pytest` | 开发者 | 可以改 |
| ② 原有测试 | M0 的模型配置测试（`tests/test_config.py`、`tests/test_llm_client.py`） | `pytest` | — | 不许改 |
| ③ 代码检查 | 格式和常见错误 | `ruff check .`、`ruff format --check .` | — | — |

B1 没有页面，所以没有截图、不用人工看图。

### 锁定的文件

在 F2 的基础上新增：

```
market-sim/tests/acceptance/      # ① B1 验收测试
market-sim/tenants/               # 租户配置和商品资料（含测试租户 test_company_b）
market-sim/platforms/             # 平台规则
market-sim/docs/ci-workflow.yml   # CI 配置的标准版本
```

**关于 CI 文件**：仓库主人的账号暂时没法直接推送 `.github/workflows/` 下的文件，所以 `main` 上现在还没有 CI。B1 的 PR 里由开发者把 `market-sim/docs/ci-workflow.yml` **原样复制**到 `.github/workflows/ci.yml`。CI 会检查两份一字不差，以后想改 CI，两份都得改，而 `docs/ci-workflow.yml` 是锁定的，所以等于 CI 也锁定了。

F2 锁定的文件（`gen_fixture.py`、`web/src/mock/` 等）继续锁定。CI 里的 `locked-files` 检查会对比 PR 和 `main`，有任何改动就标红。

**觉得测试或数据错了怎么办？** 不改，也不为了过测试写特殊代码（比如判断「如果是测试租户就……」、写死 id）。在 PR 描述的「文档问题」里写清楚：哪条测试、为什么不对、建议怎么改。

## ① 验收测试（`tests/acceptance/test_b1_knowledge.py`，54 条）

| 组 | 条数 | 检查什么 |
|---|---|---|
| 1. 样例数据能加载 | 6 | 两个租户都能加载；平台的 5 个环节、18 个顾虑分类、5 个人群维度；租户参数；**和前端标准示例数据对得上**（公司名、平台名、环节名、商品名和价格） |
| 2. 报错能看懂 | 15 | 价格写成文字、评分 6 分、缺商品名、id 和文件名不一致、JSON / YAML 写坏、比例加起来不是 1、环节重复、缺 `other`、环节露出 `internal`、平台文件不存在、缺 `display_name`、默认人数超过上限、租户用了不存在的平台、商品缺环节要的分块。每条都检查：是 `ConfigError`、有中文、点名文件 / 字段、不是 pydantic 原文 |
| 3. 租户隔离 | 15 | A 读不到 B 的商品，B 也读不到 A 的；商品列表互不包含；`../`、`..\`、大写、空格、空字符串这些 id 都被拒绝 |
| 4. 环节视图 | 6 | 评价区看不到配送、结账和内部信息；每个环节恰好是自己的字段；返回的是拷贝；未知环节、缺分块报错 |
| 命令行 | 2 | `check --tenant demo_company` 成功并列出内容；不存在的租户返回 1、有中文、没有 Traceback |
| 5. 密钥 | 10 | 文件和环境变量都有时用文件；只有环境变量时用环境变量；都没有返回空；文件不存在 / 是空的报错；打码规则；`repr` 和 `to_log_dict()` 看不到完整密钥 |

这些测试已经用一份参考实现验证过：**都能通过**；故意做错的 8 种写法（不检查 id、浅拷贝、环境变量优先、原样抛 pydantic 报错、不做交叉检查、返回整个商品……）里，至少 7 种会被测试抓到（剩下的那种会被另一道检查挡住）。

测试不联网、不需要任何密钥。

## 本地怎么跑（提交前必须全绿）

在 `market-sim/` 目录下：

```bash
pip install -e ".[dev]"
ruff check .
ruff format --check .
pytest
python -m market_sim check --tenant demo_company
```

CI 里还有 F2 的前端检查（lint、单元测试、构建、Playwright）。B1 不改前端，它们应该保持绿色；如果你碰巧改了 `web/` 下的东西，也要在本地跑一遍 F2 测试标准里的命令。

## 通过标准（全部满足才算完成）

- [ ] CI 全绿：python（ruff + pytest 全部通过，其中 B1 验收 54 条）、locked-files、frontend
- [ ] `.github/workflows/ci.yml` 和 `docs/ci-workflow.yml` 一字不差，CI 在 PR 上实际跑了（PR 页面能看到 python、locked-files、frontend 三项检查）
- [ ] `tests/test_knowledge.py` 至少 5 条自己的测试，PR 描述里列出每条测什么
- [ ] `tests/test_config.py`、`tests/test_llm_client.py` 没有改动，并且通过
- [ ] PR 描述里贴出 `python -m market_sim check --tenant demo_company` 的输出
- [ ] PR 描述里贴出一次**故意写错**的输出（比如把价格改成文字），让仓库主人看到报错长什么样（改完记得改回来，不要提交）
- [ ] `docs/KNOWLEDGE.md` 写好（见计划）
- [ ] PR 描述按 `AGENTS.md` 模板写，包括「给新手的说明」和「值得记进知识库的经验」
