# API.md —— market-sim 后端接口说明

这份文档写给要调用后端的人（前端开发、以后的飞书机器人、手动测试）。
接口实现以 `market_sim/api/app.py` 为准；本文是它的「说明书」。

**给新手的一句话**：这套接口只干三件事——把租户和商品读出来、发起一次模拟、把模拟结果读出来。
模拟是异步的：发起到完成要几十秒到几分钟，所以中间有个「状态 + 进度」接口给前端轮询。

## 基本信息

- 本地开发地址：`http://127.0.0.1:8000`（`python -m market_sim serve` 启动）
- Docker 里通过前端 nginx 反代：`http://localhost:8080/api/...`
- 所有错误统一形状：`{"detail": "中文说明"}`，状态码只用 400 / 404 / 409 / 500
- **接口不接受 tenant_id 参数**：租户由服务启动时的 `MARKET_SIM_TENANT` 定死。
  以后接登录时租户从身份取，接口形状不用变。

## 一览

| 方法 | 路径 | 干什么 |
|---|---|---|
| GET | `/healthz` | 容器健康检查（不查数据库） |
| GET | `/api/tenant` | 当前租户基本信息 |
| GET | `/api/products` | 商品下拉列表 |
| POST | `/api/briefs` | 根据问题起草简报（不落库） |
| POST | `/api/runs` | 发起一次模拟，返回 `run_id` |
| GET | `/api/runs` | 最近 20 次运行列表 |
| GET | `/api/runs/{run_id}/status` | 运行状态和进度（轮询用） |
| GET | `/api/runs/{run_id}` | 完整结果（`SimulationRunView`） |
| GET | `/api/runs/{run_id}/report.md` | Markdown 报告下载 |

## 逐接口说明

### GET `/healthz`

永远返回 `{"ok": true}`。故意不查数据库：数据库抖一下不该让健康检查把容器杀死。

### GET `/api/tenant`

```json
{ "id": "demo_company", "display_name": "示例公司", "team_label": "增长团队" }
```

### GET `/api/products`

```json
[{ "id": "pulppal-juicer", "name": "PulpPal 慢速榨汁机", "price_usd": 89.0 }]
```

前端商品下拉框用这个。价格来自知识库商品卡的 `search_card.price_usd`。

### POST `/api/briefs`

请求：`{"question": "为什么用户在比价环节流失？"}`

根据知识库自动生成一份简报草稿（规则式，不调用大模型、不花钱），
返回内容写入数据库前的草稿形状。**不落库**——只是帮用户少打字。

### POST `/api/runs`

请求：

```json
{
  "product_id": "pulppal-juicer",
  "platform_id": "amazon_us",
  "questions": ["为什么比价环节流失？"],
  "n_personas": 20,
  "compare": null
}
```

返回：`{"run_id": "run-..."}`，HTTP 200（不是 201——排队成功，不是已建好结果）。

**校验规则（全部返回 400 + 中文提示）：**

- `product_id` 不在知识库 → `商品不存在：xxx`
- `platform_id` 不在知识库 → `平台未开通：xxx`
- `n_personas` 超出 1 到租户配置上限 → `模拟人数必须在 1 到 N 之间…`
- 单个问题超过 500 字 → `单个问题不能超过 500 字`
- **`compare` 非 null → 400**：对照实验暂未开放（流水线还没有变体运行能力，
  悄悄忽略比明确拒绝更害人）

`questions` 目前只有第一个会传给流水线（流水线只接受单个 question）。

### GET `/api/runs`

最近 20 次运行的列表，用于历史入口：

```json
[{
  "run_id": "run-...",
  "title": "PulpPal 慢速榨汁机 · 20 人模拟",
  "subtitle": "Amazon 美国站 · 2026-12-22 14:03",
  "is_compare": false,
  "href": "/runs/run-..."
}]
```

### GET `/api/runs/{run_id}/status`

```json
{
  "run_id": "run-...",
  "status": "running",
  "progress": { "done": 7, "total": 20 },
  "error": null
}
```

前端每约 1.5 秒轮询一次。`status` 取值：`queued` / `running` / `completed` / `failed`。

进度来源：**在内存队列里能找到就用队列的实时进度**；已经完成（或重启后队列丢失）
就退化为「完成 = total，排队/失败 = 0」。`error` 只在 `failed` 时非 null。

### GET `/api/runs/{run_id}`

返回完整的 `SimulationRunView`（形状见 `web/src/types.ts`，前后端共用一份合同）。

- 运行不存在或属于别的租户 → **404** `找不到这次运行`
  （不区分「不存在」和「别人的」，防止探测）
- `queued` / `running` → **409** `模拟还在进行中，请稍后再试`
- `failed` → **409** `这次模拟失败了，请重新发起`

### GET `/api/runs/{run_id}/report.md`

下载 Markdown 报告，`Content-Disposition: attachment`。
状态规则和上面一样：进行中/失败都是 409。

## 并发和重启语义

- 任务是内存队列 + 单 worker 线程串行执行。同时只跑一个模拟，其余排队。
  这是刻意设计：模拟要并发调用大模型，串行排队能自然限制花费速度。
- **进程重启时**，没跑完的任务（`queued`/`running`）会被标记为 `failed`，
  错误信息写明「服务重启中断」。这是明确的取舍：不实现断点续跑，
  让失败显式可见，用户重新发起即可。

## 怎么本地手动验证

```powershell
# 终端 1：启动（SQLite，不用装 PostgreSQL）
python -m market_sim serve

# 终端 2
curl http://127.0.0.1:8000/api/products
curl -X POST http://127.0.0.1:8000/api/runs -H "Content-Type: application/json" -d '{"product_id":"pulppal-juicer","platform_id":"amazon_us","questions":["测试"],"n_personas":2,"compare":null}'
curl http://127.0.0.1:8000/api/runs/<run_id>/status
curl http://127.0.0.1:8000/api/runs/<run_id>
```

fastapi 自带的交互文档在 `http://127.0.0.1:8000/docs`，可以逐个点着试。
