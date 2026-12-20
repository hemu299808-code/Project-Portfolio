# AGENTS.md —— 给编码智能体（Devin 等）的仓库规则

你在这个仓库里负责**实现**。产品设计、架构和提示词已经写好，放在各项目的 `docs/` 和 `prompts/` 目录下；按文档实现即可，不要擅自改需求。如果发现文档有错、自相矛盾或实现不了，**在 PR 描述里写明问题和你的建议**，然后按你认为最合理的方式继续，不要卡住。

## 仓库主人的情况

仓库主人是**零基础学习者**，正在学做 FDE。他会读你的每一个 PR 来学习。所以：
- 代码写得**简单直白**，宁可多几行，也不要炫技（不用元编程，不做没必要的抽象）。
- 关键函数写简短的**中文注释**，说明"为什么这样做"。
- 每个 PR 描述里都要有一节「给新手的说明」（见下方模板）。

## 工作流程

1. 每个阶段开一个分支：`<阶段编号小写>-<简短英文名>`，比如 `f2-frontend`、`b1-knowledge-base`。
2. 一个里程碑对应一个 PR，目标分支是 `main`。**不要自己合并**，等仓库主人审核。
3. 按 `market-sim/docs/ROADMAP.md` 的顺序做（先前端，再知识库、数据库、后端，最后接 API）。上一个 PR 没合并之前，可以在它的基础上继续开下一个分支，PR 描述里写明依赖关系。
4. 每个 PR 都必须满足该里程碑列出的**验收标准**，并在描述里逐条说明怎么验证的。

## 硬性规则

- **绝不提交密钥。** 密钥只放在本地 `.env` 或 Devin 的 Secrets 里，仓库里只放 `.env.example`。
- **绝不提交真实公司数据。** 仓库只放虚构样例（`tenants/demo_company`）。
- **单元测试不联网、不花钱**：调用大模型的地方一律用假的（mock）客户端替代。
- **真实调用大模型时控制花费**：手动验证默认 `n_personas ≤ 5`，除非里程碑另有要求。在 PR 描述里写上这次验证用了多少 token、大约花了多少钱。
- **模型名称和接口地址以官方文档为准。** 文档里写的模型名可能已经过时，实现前先去官方文档核对，并且**只写在配置文件里**，代码里不写死。
- **代码里不写死任何公司信息**，全部从 `tenants/<租户id>/` 读取（这是多租户复用的前提）。
- Python 3.11；依赖写在 `pyproject.toml`；格式化用 `ruff format`，检查用 `ruff check`；测试用 `pytest`。
- 前端在 `market-sim/web/`：React + TypeScript + Vite，npm 管理依赖并提交 `package-lock.json`；检查用 `npm run lint`，测试用 Vitest。不引入 UI 组件库和 Tailwind，样式用普通 CSS + CSS 变量（见 `market-sim/docs/FRONTEND_SPEC.md`）。
- 前端页面只通过 `src/api.ts` 取数据；`src/types.ts` 是前后端的数据合同，后端必须按它返回。
- **验收测试和标准示例数据由仓库主人编写，不许修改**：`.github/workflows/ci.yml`（必须和 `market-sim/docs/ci-workflow.yml` 一字不差）、`market-sim/docs/ci-workflow.yml`、`market-sim/tools/gen_fixture.py`、`market-sim/web/src/mock/`、`market-sim/web/src/test/acceptance/`、`market-sim/web/e2e/`、`market-sim/web/playwright.config.ts`、`market-sim/tests/acceptance/`、`market-sim/tenants/`、`market-sim/platforms/`。CI 会检查。觉得它们有错，写进 PR 描述的「文档问题」。也不许为了过测试作弊（写死数字、把文字藏起来只给测试看）。
- 提交前在本地把 CI 里的检查全部跑一遍（见各阶段的测试标准），**全绿再提交**。
- **安全与容器**：遵守 `market-sim/docs/SECURITY.md`。要点：密钥同时支持 `*_FILE` 文件方式；日志里不能出现密钥和个人信息；所有数据按 `tenant_id` 隔离；容器用普通用户、只读、不用特权；数据库地址只从 `DATABASE_URL` 读取。技术栈以 `market-sim/docs/TECH_STACK.md` 为准，想换要在 PR 里说明理由。

## PR 描述模板

```markdown
## 做了什么
（3~5 条）

## 怎么验证
- [ ] 验收标准 1：……（命令 + 结果）
- [ ] 验收标准 2：……

## 真实 API 花费
模型：…… / 输入 token：…… / 输出 token：…… / 约 ¥……（没调用就写"无"）

## 给新手的说明
（用大白话讲清楚：这一步解决什么问题？核心思路是什么？哪个文件最值得读？读的时候注意什么？）

## 文档问题 / 遗留事项
（没有就写"无"）

## 值得记进知识库的经验
（这次踩过的坑、做出的取舍、学到的规则，1~3 条，每条写清楚「规则 + 为什么」。仓库主人会整理进 FDE-Knowledge-Base。没有就写"无"）
```
