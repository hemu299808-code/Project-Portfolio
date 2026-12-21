# B3b 施工计划：后端接口 + 前端联调 + 容器化

> 这份文档回答「做什么、按什么顺序做」。具体做成什么样看 [B3B_SPEC.md](B3B_SPEC.md)，怎么算做完看 [B3B_TEST_STANDARD.md](B3B_TEST_STANDARD.md)。
>
> 2026-12-21 初版。写之前已核对：ROADMAP 的 B3b 一节、ARCHITECTURE、SECURITY 第 1~2 节、TECH_STACK、FRONTEND_SPEC v2、`web/src/types.ts`、`web/src/api.ts`、锁定的端到端验收测试、`market_sim/db.py` 和 `core/pipeline.py` 的实际接口。

## 1. 一句话

给模拟引擎套上 **FastAPI 接口**，让前端从「读假数据」切换成「读后端算出来的真实数据」，然后把整个系统（前端 + 后端 + PostgreSQL）**装进容器**，做到在任何一台干净的机器上 `docker compose up` 就能跑。

## 2. 这一步做什么

1. **FastAPI 后端**（`market_sim/api/`，假模型模式）：8 个接口，返回格式和 `web/src/types.ts` 一致。
2. **后台任务**：`POST /api/runs` 立即返回 run_id，模拟在后台排队执行，状态存数据库，前端轮询进度。
3. **前端联调**：`api.ts` 加「假数据 / 真后端」开关；发起模拟后显示进度，完成自动跳到结果页；「导出 Markdown」按钮在真后端模式下可用。
4. **容器化**：后端 Dockerfile、前端 Dockerfile（nginx-unprivileged）、nginx 配置、`.dockerignore`、`docker-compose.yml`（web + api + PostgreSQL，按 SECURITY.md 第 1 节逐条落实）。
5. **CI 增加 docker 检查**：构建两个镜像、Trivy 扫描（高危失败）、compose 冒烟（启动整套系统、跑通一次小模拟、验证非 root）。

## 3. 这一步明确不做什么

| 不做 | 原因 | 什么时候做 |
|---|---|---|
| 真实大模型 | B3b 全程 fake LLM，不联网、不花钱 | A1 |
| 对照实验（compare） | B3a 流水线还不支持变体运行（`overrides` 只是存起来，没有真正改商品字段）；前端在 compare 为 null 时本来就不渲染对照区，可以平稳退化 | A1 之后另行规划 |
| 登录和权限 | ROADMAP 明确「租户先用配置里的默认租户，不做登录」 | 商业化之前 |
| 飞书 | — | A2 |
| 多进程/多副本任务队列 | 单进程单 worker 足够演示；多副本需要分布式队列，过度设计 | 真实客户有需要时 |

## 4. 四个需要仓库主人预先确认的决定

### 4.1 CI 需要第三次一次性例外（`b3b_bootstrap`）

B3b 要改 `.github/workflows/ci.yml`（加 docker 构建 + Trivy + compose 冒烟），还要首次加入 `tests/acceptance_b3b/`。这个文件是锁定文件，所以沿用 b2/b3a 的做法：加一次性的 `b3b_bootstrap` 检测，只有「验收文件首次进 main」这一个 PR 允许同时改 CI，合并后立刻锁死。**风险照旧：workflow 无法真正独立验证自身，合并时需要你人工核对该 diff。**

### 4.2 Docker 验收在 CI 里做，不在本机做

验收标准写着「在一台干净的机器上 `docker compose up`」。本机（Windows）**没有安装 Docker**。建议：GitHub Actions 的 runner 就是一台每次全新的干净机器，把「compose 启动 → 健康检查 → 跑通小模拟 → 验证非 root 和只读」做成 CI 的 docker job，每个 PR 自动验证，比本机手动验证更可靠。本机是否装 Docker Desktop 由你 later 自行决定（学习用个人免费，但需要 WSL2，安装包 500MB+）。

### 4.3 对照实验在 B3b 明确拒绝，不是悄悄忽略

`POST /api/briefs` 返回的简报里 `compare` 永远是 null；如果 `POST /api/runs` 收到 `compare` 不为 null 的请求，返回 **400 + 中文说明**「对照实验暂未开放」。前端逻辑天然兼容：brief.compare 为 null 时复选框默认不勾选。这样比「悄悄不执行」诚实，也给 A1 之后接入留了明确的扩展点。

### 4.4 锁定的端到端测试和「导出按钮可用」表面冲突的解法

锁定的 `web/e2e/acceptance.spec.ts` 断言「导出 Markdown」按钮 **disabled 且 title 为『接入后端后可用』**。B3b 又要让按钮可用。解法：该测试在 CI 里跑的是**假数据模式**的前端——假数据模式下没有后端，按钮本来就该保持禁用，测试不用改；只有真后端模式下按钮才变为可用（title 去掉）。两不冲突。**前提：前端默认必须是假数据模式**，只有显式设置环境变量才切真后端。

## 5. 施工顺序

1. `market_sim/api/` 骨架：FastAPI app、`/healthz`、错误处理（统一中文 `{detail}`）、租户解析。
2. 只读接口：tenant / products / runs 列表 / run 详情 / report.md。
3. `POST /api/briefs` 规则起草。
4. 后台任务：内存队列 + 单 worker 线程 + 进度回调（pipeline 加一个可选参数）+ 状态接口 + 重启恢复。
5. 验收测试 `tests/acceptance_b3b/test_api.py`（用 FastAPI TestClient，全程 fake + 临时 SQLite）。
6. 前端：`api.ts` 开关 + 真后端实现、进度 UI、导出按钮、vite 开发代理。
7. Docker 四件套 + nginx 配置。
8. CI docker job + `b3b_bootstrap` 例外；本地全绿后提交。

依赖关系：1→2→3→4 是后端主线；5 在 2~4 完成后写（也可以穿插）；6 依赖 2~4 的接口形状但可与 5 并行；7 依赖 1；8 最后。

## 6. 交付物清单

- 后端：`market_sim/api/`（app、任务、简报、错误）；`pipeline.py` 增加可选进度回调；`__main__.py` 增加 `serve` 命令。
- 测试：`tests/acceptance_b3b/test_api.py`（验收标准列出的全部用例）+ 开发者补充测试；`web/src/test/` 下的真后端模式单元测试。
- 前端：`api.ts` 重写（保留假数据模式逐字不变的行为）、进度 UI、vite 代理配置。
- 容器：`Dockerfile`（后端）、`web/Dockerfile`、`web/nginx.conf`、`.dockerignore`、`docker-compose.yml`。
- CI：docker job + `b3b_bootstrap`（两份 CI 文件保持一字不差）。
- 文档：`docs/API.md`（新手向：每个接口是什么、怎么手动试）、README/ROADMAP 索引更新。

## 7. 主要风险和对策

| 风险 | 对策 |
|---|---|
| `run_simulation` 是同步函数且内部 `asyncio.run`，直接在 FastAPI 事件循环里调用会卡死整个服务 | 后台 worker 用独立线程执行，接口线程只负责排队和查询状态；验收测试覆盖「模拟进行中接口仍能响应」 |
| 前端真后端模式的进度 UI 破坏锁定的假数据模式测试 | 默认假数据模式行为一字不动；锁定 e2e 全部重跑验证 |
| 容器只读文件系统导致 SQLite/outputs 写不进去 | 容器里数据库一律用 PostgreSQL 服务；outputs 目录挂 tmpfs 或命名卷（规格里明确） |
| Trivy 扫出基础镜像高危漏洞导致 CI 反复失败 | 选 slim/alpine 小镜像减少攻击面；扫描结果和豁免理由必须贴在 PR 里，不许悄悄调宽阈值 |
| Windows 本机行尾/路径问题进容器后出错 | 镜像构建在 CI 的 Linux runner 上做；`.dockerignore` 排除 `.venv`、`outputs`、`.env` |
