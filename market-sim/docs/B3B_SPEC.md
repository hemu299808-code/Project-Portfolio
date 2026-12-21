# B3b 详细规格：FastAPI 接口 + 前端联调 + 容器化

> 这份文档回答「具体做成什么样」。施工顺序看 [B3B_PLAN.md](B3B_PLAN.md)，验收看 [B3B_TEST_STANDARD.md](B3B_TEST_STANDARD.md)。

## 1. 总体结构

```text
浏览器
  │  http://localhost:8080（docker）或 vite dev server（本地开发）
  ▼
前端静态文件（nginx / vite）── /api/* 反向代理 ──▶ FastAPI（uvicorn，8000 端口）
                                                     │  ├── 只读接口：直接查数据库/知识库
                                                     │  ├── POST /api/briefs：纯规则起草，不调用模型
                                                     │  └── POST /api/runs：进内存队列
                                                     │         ▼
                                                     │    后台 worker 线程（一个）
                                                     │      └── run_simulation(..., fake_llm=True)
                                                     │             ▼
                                                     └──────▶ PostgreSQL / SQLite
```

关键事实（实现前已核对）：

- `run_simulation` 是**同步**函数，内部自己调用 `asyncio.run`。所以它**必须放在独立线程里执行**，绝不能在 uvicorn 的事件循环线程里直接调用，否则整个服务卡死。
- 报告的结构化 JSON 在入库时就是前端需要的 `SimulationRunView` 形状，`load_report` 能原样取出，`GET /api/runs/{run_id}` 直接返回它，**不做二次加工**。
- B3b 全程 `fake_llm=True`，不联网、不花钱。容器里也不需要任何模型密钥。

## 2. 新增/修改的文件

| 文件 | 说明 |
|---|---|
| `market_sim/api/__init__.py` | 空或 re-export |
| `market_sim/api/app.py` | FastAPI app、全部路由、错误处理、启动/关闭事件 |
| `market_sim/api/tasks.py` | 内存队列 + worker 线程 + 进度登记 |
| `market_sim/api/brief.py` | 简报的规则起草（纯函数，好测试） |
| `market_sim/api/schemas.py` | 请求/响应的 pydantic 模型 |
| `market_sim/core/pipeline.py` | **只加两个可选参数** `run_id` 和 `progress_callback`，见第 5 节 |
| `market_sim/__main__.py` | 新增 `serve` 子命令 |
| `pyproject.toml` | 新增依赖 `fastapi`、`uvicorn`（版本固定，见第 10 节） |

## 3. 接口详细设计

统一约定：

- 应用工厂：`create_app()` 返回配置好的 FastAPI 实例（启动事件里做租户校验、`init_db`、重启恢复、启动 worker 线程）。测试每次用临时数据库新建 app；`serve` 命令也走同一个工厂。这样「重启恢复」可以用「销毁旧 app、新建 app」直接测试。
- 所有错误返回 JSON `{"detail": "中文说明"}`，HTTP 状态码语义正确（400 参数错、404 找不到、409 状态冲突、500 服务器错）。**绝不把 Python traceback 或 SQLAlchemy 原始错误返回给前端。**
- 所有查询按「默认租户」过滤（见 3.1）。
- 时间字段序列化为 ISO 8601 字符串（和 B3a 的 run_view 一致）。

### 3.1 租户解析

- 启动时读环境变量 `MARKET_SIM_TENANT`，未设置时用 `demo_company`。
- 用 B1 的 `check` 逻辑校验该租户配置存在且合法；不合法则**拒绝启动**并用中文说明原因。
- 全部接口都用这个 tenant_id 查询。URL 和请求体里**不接受** tenant_id 参数——这是刻意设计：以后接了登录，tenant 从身份来，接口形状不用变。

### 3.2 接口清单

| 方法 | 路径 | 返回 | 说明 |
|---|---|---|---|
| GET | `/healthz` | `{"ok": true}` | 容器健康检查用，**不查数据库**（数据库抖动不该让容器重启） |
| GET | `/api/tenant` | `Tenant` | id、display_name、team_label，从租户 config.yaml 读 |
| GET | `/api/products` | `ProductOption[]` | 该租户全部商品：id、name、price_usd |
| GET | `/api/runs` | `RunSummary[]` | 最近 20 次运行，映射规则见 3.3 |
| POST | `/api/briefs` | `Brief` | 请求体 `{"question": "..."}`；规则起草见第 4 节 |
| POST | `/api/runs` | `{"run_id": "..."}` | 请求体是 `Brief`；校验后立即入库 queued 并返回，后台执行 |
| GET | `/api/runs/{run_id}` | `SimulationRunView` | 只有 completed 才能取；否则 409 |
| GET | `/api/runs/{run_id}/status` | 见 3.4 | 任何状态都能查，前端轮询用 |
| GET | `/api/runs/{run_id}/report.md` | markdown 文本 | `Content-Type: text/markdown; charset=utf-8`，带 `Content-Disposition` 下载文件名 |

错误细节：

- `GET /api/runs/{run_id}`：run 不存在 → 404「找不到这次运行」；状态是 queued/running → 409「模拟还在进行中」+ `detail` 里带当前状态；failed → 409「这次模拟失败了」+ 中文错误摘要。
- `GET /api/runs/{run_id}/report.md` 同理；completed 但报告缺失（数据异常）→ 500「报告数据缺失」。
- `POST /api/runs` 校验失败（见 3.5）→ 400，中文逐条说明。
- 找不到时**不能说**「这是其他租户的数据」——统一「找不到」。

### 3.3 RunSummary 映射规则

数据库里的 run 记录 → 前端 `RunSummary`：

```text
run_id     → 原样
title      → "{商品名} · {n_personas} 人模拟"（与报告 run_label 的口径一致；商品已被删除时用 product_id）
subtitle   → "{平台显示名} · {created_at 格式化为 YYYY-MM-DD HH:mm}"
is_compare → 固定 false（B3b 不做对照实验）
href       → "/runs/{run_id}"
```

### 3.4 状态接口的返回形状

```json
{
  "run_id": "run-...",
  "status": "queued | running | completed | failed",
  "progress": { "done": 7, "total": 20 },
  "error": null
}
```

- `progress.done`：已完成模拟的买家数。queued 时 done=0；completed 时 done=total；failed 时保留中断时的计数。
- 进度数据来源是**内存登记表**（见第 5 节）；服务重启后内存丢失，此时：completed/failed 从数据库还原进度（completed → done=total）；queued/running 在启动时已被标记为 failed（见 5.4），`error` 为「服务重启，任务中断」。

### 3.5 POST /api/runs 的校验规则

按顺序校验，全部用中文报错：

1. `product_id` 必须存在于该租户的商品库；`platform_id` 必须在该租户配置的 platforms 列表里。
2. `n_personas`：整数，1 ≤ n ≤ 租户配置 `simulation.max_personas`（demo 是 50）。超过时提示「最多模拟 N 位买家」。
3. `compare` **必须为 null**，否则 400「对照实验暂未开放：当前版本还不支持在变体上重新模拟，请先把 compare 设为 null」。
4. `questions` 允许为空列表（流水线有默认问题）；单个问题超过 500 字拒绝。
5. 同一个 tenant 已有 `queued/running` 的运行时，**仍然接受**新任务（排队执行），不做并发拒绝——队列本来就是干这个的。

## 4. 简报起草规则（POST /api/briefs）

B3b 用**纯规则**，不调用任何模型（真实理解是 A1/A2 的事）。规则必须简单到能背下来：

1. 问题文本去掉首尾空白；为空 → 400「请先输入你的问题」。
2. `product_id`：问题里提到某个商品名的连续片段（简单的子串匹配，对租户每个商品名检查）→ 用那个商品；否则用租户商品库里的**第一个**商品。
3. `platform_id`：问题里出现平台显示名或平台 id 的关键词 → 对应平台；否则用租户配置的第一个平台。
4. `n_personas`：问题里出现「N 位/N 个/N 人」且 1≤N≤max → N；否则用租户配置 `simulation.default_personas`。
5. `questions`：`[用户原句]`，一条。不编造额外问题。
6. `compare`：固定 null。

这些规则写进 `api/brief.py` 的纯函数 `draft_brief(question, products, platforms, simulation_config)`，不碰网络不碰数据库，单元测试直接喂字典。

## 5. 后台任务设计

### 5.1 队列和 worker

- 进程内 `queue.Queue`；`POST /api/runs` 先用 `make_run_id()` 生成 run_id、往数据库写入 `status=queued` 的最小 run 记录（没有 personas/journeys），再入队，然后立即返回 run_id。
- 一个守护线程循环取任务执行：`run_simulation(...)` 在**这个线程**里跑（它内部自己开事件循环，和 uvicorn 的循环互不干扰）。
- 单 worker = 同一时刻只跑一个模拟，天然限流。文档里写清：这是刻意选择，不是缺陷。

### 5.2 pipeline 的两个新可选参数（实现前已核对现状）

现状（B3a 合并后的真实代码）：

- `run_simulation` **自己生成** run_id（`make_run_id(started_at)`），不接受外部传入；seed 缺省时从 run_id 末尾推导。
- pipeline 一开始就用 `save_run` 写入 `status="running"` 的最小记录；`save_run` **本身就是 upsert**（记录已存在时先删子表再重写）。
- 因此 queue 里的预写记录和 pipeline 的写入**天然衔接**：API 写 queued → pipeline 启动时同一条记录被覆盖成 running → 结束时覆盖成 completed/failed，全程不需要额外的状态补丁。

需要给 `run_simulation` 加的两个可选关键字参数：

```python
def run_simulation(
    ...,
    run_id: str | None = None,                              # 缺省时和现在一样自己生成
    progress_callback: Callable[[int, int], None] | None = None,
)
```

- `run_id`：API 把预写记录用的 id 传进来，保证「POST 返回的 id」和「数据库里的 id」是同一个。传入时校验格式（和 `make_run_id` 的输出同规）；CLI 老用法不传，行为不变。
- `progress_callback`：每完成一个买家（包括失败的买家）调用一次 `progress_callback(done, total)`。同步调用、不许抛异常影响主流程（callback 内部自己 try 住）。不传时行为和现在完全一样。
- **B3a 的全部验收测试不许动，也必须继续通过**。
- API 层注入的 callback 把进度写进内存登记表 `{run_id: (done, total)}`。

### 5.3 状态流转

```text
queued（API 预写）→ running（pipeline 启动时 upsert 覆盖）→ completed / failed（pipeline 自己的终态写入）
```

- 成功/失败终态：`run_simulation` 自己入库（B3a 已有逻辑），API 的 worker **不重复写**。
- worker 只补一种情况：`run_simulation` 抛出了它自己没处理掉的异常（比如数据库连接断）——catch 住，尝试 `update_run_status(..., "failed", error=中文摘要)`，这次再失败就只记日志。**错误摘要不带 traceback**；详细 traceback 只进服务端日志。

### 5.4 重启恢复

FastAPI 启动事件中：

```text
把数据库里该租户所有 status 为 queued/running 的 run 标记为 failed，
error = "服务重启，任务中断"
```

依据：TECH_STACK「容器重启后能看到任务失败了，而不是悄悄丢失」。注意启动恢复只处理**本租户**的记录。

### 5.5 serve 命令

```powershell
python -m market_sim serve [--host 127.0.0.1] [--port 8000]
```

启动 uvicorn（`reload=False`）。启动时打印：租户、数据库地址（打码）、fake 模式提示——密钥绝不打印。

## 6. 前端改动

### 6.1 api.ts 的双模式

```text
默认 = 假数据模式（现有行为逐字不变，包括 300~600ms 延迟和 NotFoundError）
当 import.meta.env.VITE_USE_MOCK === 'false' 时 = 真后端模式（fetch /api/...）
```

- 为什么默认假数据：锁定的 e2e/单元验收测试在没有环境变量时跑，必须继续通过（见 PLAN 4.4）。
- 真后端模式下：`getTenant/listRuns/listProducts/draftBrief/startRun/getRun` 一一对应到第 3 节的接口；404 响应对映 `NotFoundError`；409 响应在 `getRun` 里抛出一个新的 `RunNotReadyError`（携带 status），供页面区分「不存在」和「还没跑完」。
- 导出 markdown 不走 api.ts 函数，直接用链接（见 6.3）。

### 6.2 vite 开发代理

`vite.config.ts`（不是锁定文件）加：

```text
server.proxy = { '/api': 'http://localhost:8000' }
```

本地真后端开发流程：终端 1 跑 `python -m market_sim serve`，终端 2 跑 `VITE_USE_MOCK=false npm run dev`（Windows 下写法写进 API.md）。docker 里不需要这个代理——nginx 干同样的事。

### 6.3 进度 UI 和导出按钮

- **Overview 页**（真后端模式）：`getRun` 抛出 `RunNotReadyError` 时渲染进度卡片而不是报错页——显示「正在模拟买家 {done}/{total}」的进度条，每 2 秒轮询 status 接口；变成 completed 后自动重新加载完整数据；failed 显示中文错误和「重新发起」链接。queued/running 时页面其他部分不渲染（数据还不存在）。假数据模式：行为完全不变。
- 进度卡片是新 UI，设计稿里没有——样式从简（卡片 + 进度条 + 百分比文字），颜色用现有 CSS 变量，不引入新组件库。
- **导出 Markdown 按钮**：真后端模式下变为可用，点击打开 `/api/runs/{run_id}/report.md`（用 `<a>` 标签 + download 属性实现，浏览器直接下载）；`title` 属性去掉。假数据模式保持 disabled + `title="接入后端后可用"` 原样不动。「发送到飞书」按钮**两种模式都保持 disabled**（A2 才接）。
- Report 页的导出按钮同理。
- 「加一组对照实验」链接行为不变（跳到 /new；反正后端会拒绝 compare，用户看到 400 的中文提示——这算可接受的过渡体验，写进 PR 遗留事项）。

### 6.4 手机宽度和既有样式约束

新加的进度卡片同样不许产生横向滚动条，遵守 FRONTEND_SPEC 第 8 节。

## 7. 容器化

### 7.1 后端 Dockerfile（仓库根目录 `Dockerfile`）

逐条要求（对应 SECURITY.md 第 1 节）：

- 基础镜像 `python:3.11-slim-bookworm`（版本固定，不用 latest）。
- 创建普通用户 `app` 并 `USER app`。
- `PYTHONDONTWRITEBYTECODE=1`、`PYTHONUNBUFFERED=1`（日志直接到 stdout）。
- 只复制 `market-sim/` 里需要的文件：`pyproject.toml`、`market_sim/`、`tenants/`、`platforms/`、`prompts/`；先 `pip install` 再复制代码（利用构建缓存）。
- `EXPOSE 8000`；启动命令 `python -m market_sim serve --host 0.0.0.0 --port 8000`。
- 镜像里**不含** `.env`、`outputs/`、测试目录、`.git`。

### 7.2 前端 Dockerfile（`web/Dockerfile`）

两阶段构建：

1. `node:20-alpine`（或更新 LTS 的 alpine，版本固定）里 `npm ci` + `npm run build`，构建时传 `VITE_USE_MOCK=false`。
2. `nginxinc/nginx-unprivileged`（版本固定 tag，不用 latest）复制 `dist/` 和 `nginx.conf`。
3. 监听 8080，`EXPOSE 8080`。

### 7.3 nginx.conf（`web/nginx.conf`）

- `listen 8080`；静态文件指向 dist；前端路由 history 模式需要 `try_files $uri /index.html`。
- `location /api/` 和 `location = /healthz`（**不需要**——healthz 是后端的，nginx 只代理 /api）proxy_pass 到 `http://api:8000`。
- 加上基本的 `proxy_set_header`（Host、X-Real-IP、X-Forwarded-For）。
- gzip 开不开都行，不做硬性要求。

### 7.4 docker-compose.yml（仓库根目录）

三个服务，全部满足：`cap_drop: [ALL]`、`security_opt: [no-new-privileges:true]`、`read_only: true` + tmpfs `/tmp`、内存/CPU 上限、healthcheck、`restart: unless-stopped`。

| 服务 | 镜像 | 端口 | 要点 |
|---|---|---|---|
| `db` | `postgres:16-alpine`（固定 tag） | **不映射到宿主机** | 命名卷 `pgdata`；`POSTGRES_PASSWORD` 等用环境变量，compose 里写开发用默认值并在注释里说明「仅本地演示，生产用 secrets」；healthcheck 用 `pg_isready` |
| `api` | 本地 build | `127.0.0.1:8000:8000`（绑 localhost） | `DATABASE_URL=postgresql+psycopg://...db:5432/...`；`MARKET_SIM_TENANT=demo_company`；depends_on db healthy；healthcheck  curl `/healthz`；**read_only 模式下 outputs 写不进容器**——给 `/app/outputs` 挂命名卷 `api_outputs` |
| `web` | 本地 build | `8080:8080` | depends_on api healthy |

- `docker compose config` 输出里不许有任何真实密钥（B3b 全是 fake，本来就不需要模型密钥）。
- `.dockerignore`：`.env`、`.env.*`、`outputs/`、`.git/`、`node_modules/`、`.venv/`、`dist/`、`__pycache__/`。

### 7.5 数据库初始化

api 启动时执行 `init_db(engine)`（建表是幂等的）。PostgreSQL 第一次启动时自动建好表，不需要单独的迁移工具——这个简化写进 API.md，说明正式产品应该用 Alembic，作品集阶段不上。

## 8. CI 改动（`b3b_bootstrap` 例外内）

两份 CI 文件同步新增一个 `docker` job，保持一字不差：

1. 构建 api、web 两个镜像。
2. **Trivy 扫描**两个镜像：severity `HIGH,CRITICAL`，`ignore-unfixed: true`，发现即失败；扫描结果摘要输出到 job log（PR 里贴链接）。
3. **compose 冒烟**：
   - `docker compose up -d --build`，等待 web 健康。
   - `curl` 通过 nginx（8080）访问 `/api/products`，断言返回商品 JSON——**这同时验证了 nginx 代理链路**。
   - `POST /api/runs` 发起一次 n=2 的小模拟，轮询 status 到 completed（超时 3 分钟失败），然后 `GET /api/runs/{id}` 断言 `n_personas == 2` 且 funnel 数字自洽——**这是「干净机器上完整跑通」的验收**，每个 PR 都自动做。
   - `docker compose exec -T api id` 断言输出**不含** `uid=0`；`docker compose exec -T api touch /app/x` 断言失败（只读文件系统）。
   - 最后 `docker compose down -v` 清理。
4. locked-files 检查列表新增 `docs/B3B_TEST_STANDARD.md`；`b3b_bootstrap` 逻辑镜像 b2/b3a：只有验收文件首次进 main 时允许同时改 CI。

## 9. 依赖版本

新增依赖都要固定版本、发布超过 7 天（实现时先到 PyPI 核对）：

- `fastapi`：实现时查最新稳定版并固定（写 PR 时注明核对日期）。
- `uvicorn`：同上（标准版即可，不需要 uvicorn[standard] 的额外依赖，除非性能测试发现问题——作品集规模用不上）。

不引入：ORM 迁移工具、任务队列（celery/ dramatiq）、认证库、CORS 中间件以外的任何 FastAPI 插件。

**CORS**：开发期 vite 有代理、docker 里 nginx 有代理，同源就够了——**不开 CORS**。如果实现时发现确实需要，写进 PR 说明理由。

## 10. 安全核对清单（实现完逐条打勾）

- [ ] 接口错误不泄露 traceback、SQL、租户存在性
- [ ] 进度登记表、日志里没有密钥和买家/报告内容
- [ ] compose 里无密钥明文；db 端口不暴露宿主机
- [ ] 容器非 root、只读、cap_drop、no-new-privileges、资源上限、healthcheck 全齐
- [ ] `.dockerignore` 排除 `.env*`
- [ ] 所有数据库查询带 tenant_id（复用 B2 函数天然满足；新增查询必须同规）
- [ ] n_personas 上限校验存在（防有人网页上填 500）
- [ ] Trivy 无未豁免的 HIGH/CRITICAL
