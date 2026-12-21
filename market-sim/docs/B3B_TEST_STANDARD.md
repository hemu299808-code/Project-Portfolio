# B3b 测试标准：后端接口 + 前端联调 + 容器化

> 这份文档回答「怎么算做完」。施工顺序看 [B3B_PLAN.md](B3B_PLAN.md)，做成什么样看 [B3B_SPEC.md](B3B_SPEC.md)。
>
> 规矩和前几期一样：`tests/acceptance_b3b/test_api.py` 首次随实现 PR 进入 main 后**立刻锁定**（靠 `b3b_bootstrap` 一次性例外），之后任何人修改它 CI 都会失败。

## 1. 总验收标准（对照 ROADMAP 逐条）

| ROADMAP 验收 | 怎么证明 |
|---|---|
| 后端用 `--fake-llm` 启动后，在前端发起一次模拟，跑完能看到结果页，所有数字来自后端 | CI 的 compose 冒烟自动做一遍（n=2，走 nginx 代理）；另外 PR 贴出本地手动验证的终端+浏览器记录 |
| 接口的单元测试（FastAPI TestClient） | 第 2 节的验收用例全部通过 |
| 前端切回假数据开关后仍能运行 | 锁定的 e2e + 单元验收测试（它们跑在默认的假数据模式）全部原样通过；PR 说明已重跑 |
| 干净机器上 `docker compose up` 跑起完整系统，PR 贴 `docker compose ps` | CI docker job 的日志截图/链接贴进 PR（GitHub runner 就是干净机器；本机无 Docker，见 PLAN 4.2） |
| `docker compose exec api id` 不是 root；文件系统只读 | CI docker job 自动断言，日志贴进 PR |
| Trivy 扫描结果贴在 PR 里 | CI job 输出 + PR 描述 |

## 2. 验收测试用例（`tests/acceptance_b3b/test_api.py`）

用 FastAPI TestClient，临时 SQLite 数据库，全程 fake LLM，不联网。每个用例的 docstring 用中文写清「防的是什么」。

### 2.1 健康和租户（5 条）

1. `GET /healthz` 返回 200 和 `{"ok": true}`，**不依赖数据库**（用一个指向不存在路径的 DATABASE_URL 也要能 200——健康检查不该被数据库抖动连累）。
2. `GET /api/tenant` 返回的 id/display_name/team_label 和 demo 租户 config.yaml 一致。
3. 服务以 `MARKET_SIM_TENANT` 指定 test_company_b 启动时，tenant 接口返回 B 的信息——证明租户不是写死的。
4. 租户配置损坏（指向不存在的租户 id）时 `create_app` 拒绝启动并用中文说明，不是 traceback 崩溃。
5. 所有接口 URL/请求体里**不接受** tenant_id 参数：请求体里塞 `tenant_id` 字段被忽略或拒绝，绝不生效。

### 2.2 商品和简报（8 条）

6. `GET /api/products` 返回 demo 租户的商品，含 id/name/price_usd 三个字段。
7. B 租户的 products 是 B 的商品——跨租户不串。
8. `POST /api/briefs` 空问题/纯空白 → 400，中文提示「请先输入」。
9. 问题提到商品名 → brief 里是那个商品；没提 → 默认第一个商品。
10. 问题里写「30 位」→ n_personas=30；写「500 位」（超上限）→ 回落默认值而不是 500；没写 → 租户默认值。
11. brief 的 `compare` 永远是 null；`questions` 恰为用户原句一条，不编造。
12. brief 的 platform：问题提到平台关键词则匹配，否则默认第一个平台。
13. `draft_brief` 是纯函数：同样输入同样输出，不碰数据库不碰网络（测试直接调用函数本身）。

### 2.3 发起模拟的校验（8 条）

14. 正常 brief（compare=null，n 合法）→ 200 且立即返回 run_id（**立即**：fake 模拟再快也有耗时，响应不该等它跑完）。
15. `compare` 非 null → 400，中文说明对照实验暂未开放。
16. n_personas 为 0 / 负数 / 超过租户上限 / 字符串 → 400，中文说明上限是多少。
17. product_id 不存在 → 400 或 404，中文说明哪个商品不对。
18. platform 不在租户配置里 → 400 中文说明。
19. questions 单条超过 500 字 → 400。
20. 连续 POST 两个合法 run，两个都被接受（排队），状态接口都能查到——证明不拒绝并发提交。
21. 返回的 run_id 符合 run id 格式，且立刻能在数据库里查到 status=queued 或 running。

### 2.4 后台执行和状态（10 条）

22. 完整生命周期：POST 后轮询 status，最终变成 completed；progress.done 单调不减；完成时 done == total。
23. run 进行中时 `GET /api/runs` 列表、products、tenant 等其他接口**照常响应**——证明后台线程没有卡死事件循环。（用 n 稍大 + 慢速脚本化的 fake 制造窗口，或 threading 事件控制。）
24. queued/running 状态下 `GET /api/runs/{id}` → 409，detail 是中文且**不含** traceback。
25. completed 后 `GET /api/runs/{id}` 返回的 JSON 通过 B3a 的 `assert_run_view_consistent` 一致性检查——接口返回的就是报告数据本身。
26. completed 后 `GET /api/runs/{id}/report.md` 返回 200，Content-Type 含 `text/markdown`，正文以 `#` 标题开头。
27. n=2 的运行，view 里 `n_personas == 2`、funnel 第一行 entered == 2——证明真的按请求的人数跑，不是写死。
28. 模拟中途失败（用 fake client 的 failure plan 让所有买家失败或让 pipeline 抛错）→ 状态最终是 failed，error 是中文摘要且**不含** traceback 路径。
29. failed 的 run 再访问 `GET /api/runs/{id}` → 409 中文说明失败，不是 500 不是崩溃。
30. **重启恢复**：手工往数据库写一条 status=running 的记录，重新 create_app，该记录变成 failed 且 error 为「服务重启，任务中断」。
31. 进度回调：pipeline 的 `progress_callback` 被调用次数 == 买家数（含失败买家），最后一次 done == total；不传 callback 时 B3a 行为不变（跑一个现有 B3a 测试即可证明）。

### 2.5 租户隔离和错误格式（7 条）

32. A 租户完成的 run，在以 B 租户启动的 app 上 `GET /api/runs/{id}` → 404「找不到」，**不提示**数据属于谁。
33. 同上验证 report.md 和 status 两个接口。
34. `GET /api/runs` 列表只含本租户记录（向数据库手工插入另一租户记录后验证）。
35. 所有 4xx 响应体都是 `{"detail": "中文"}` 形状；抓若干错误断言 detail 是中文、无英文 traceback、无 SQL 片段。
36. 任意错误响应里不出现数据库连接串、文件绝对路径（正则扫描响应体）。
37. 恶意字符串测试：question 里塞 `x' OR '1'='1` 和 `{{7*7}}`，被当普通文本处理，不报错不执行。
38. run_id 不存在时三个接口都是 404 而不是 500。

### 2.6 回归（3 条）

39. B3a 的 `run_simulation` 不传 progress_callback 时，既有验收测试不受影响（CI 全量 pytest 覆盖，此条是声明）。
40. `python -m market_sim serve --help` 中文说明正常，不是 argparse 英文 usage 直接糊脸。
41. CLI 的 `run`/`check`/`purge`/`cleanup-chat` 老命令全部照常工作（抽查 check 和 purge 预览）。

**合计 41 条底线；实现时可以根据接口拆分微调，但条数不许少，场景不许缺。**

## 3. 前端测试要求

1. **锁定的验收测试全部原样通过**（`web/src/test/acceptance/` + `web/e2e/`），它们跑在默认假数据模式——这本身就证明了「切回假数据仍能运行」。
2. 开发者在 `web/src/test/`（非锁定目录）新增真后端模式单元测试，至少覆盖：
   - api.ts 真后端模式：fetch 被调用到正确路径；404 → NotFoundError；409 → RunNotReadyError 且携带 status。
   - 假数据模式行为不变：delay 仍在、mock run id 之外抛 NotFoundError。
   - 进度卡片组件：done/total 渲染正确；failed 时显示中文错误。
3. `npm run lint` 和 vitest 全绿。

## 4. Docker / CI 验证（每个 PR 自动做）

CI 的 docker job 必须依次断言（失败任一即红）：

1. 两个镜像构建成功。
2. Trivy 扫描两镜像，`HIGH,CRITICAL` + `ignore-unfixed` 下无命中；**有命中则构建失败**，不许调宽阈值蒙混（确有误报时在 PR 里写明 CVE 编号和理由，由仓库主人决定）。
3. `docker compose up -d --build` 后所有服务 healthy；`docker compose ps` 输出留在日志（PR 引用）。
4. 通过 web 容器的 8080 端口 `curl /api/products` 返回商品 JSON——验证 nginx 反代链路。
5. 通过 8080 端口完成一次 n=2 全流程：POST → 轮询 status 至 completed（3 分钟超时）→ GET run view 断言自洽。
6. `docker compose exec -T api id` 输出**不含** `uid=0`；`touch /app/x` 失败（只读）；web 容器同样非 root（nginx-unprivileged 本身满足，断言即可）。
7. `docker compose config` 输出中无密钥明文（grep 常见密钥前缀 sk-/key 等）。
8. `docker compose down -v` 清理，job 不留垃圾。

## 5. 提交前检查清单（本地全绿再提交）

```powershell
# market-sim 目录下
ruff check .
ruff format --check .
pytest                                   # 全量，含 B3a/B2/B1 回归
python -m market_sim check --tenant demo_company
python -m market_sim serve               # 手动起一次，浏览器或 curl 走一遍：products → briefs → runs(n小) → status → run → report.md
# web 目录下
npm run lint
npm run test                              # vitest，含新写的真后端模式测试
npm run build                             # 确认 TypeScript 编译过
npx playwright test                       # 锁定的 e2e（假数据模式）
# 真后端模式手动联调一遍：VITE_USE_MOCK=false 起前端 + 起后端，发起一次小模拟，截图进度页和结果页放进 PR
```

数据库覆盖：验收测试用 SQLite 跑通即可；PostgreSQL 的兼容性由 B2 已锁定的测试继续保证（API 层不直接写 SQL，全部复用 B2 函数）。compose 冒烟里的 PostgreSQL 是真实验证。

## 6. CI 通过标准

- `python` job：全量 pytest 绿（含新增 41+ 条）。
- `frontend` job：lint + vitest + build 绿。
- `locked-files` job：绿（`b3b_bootstrap` 例外仅本 PR 生效；锁定清单从此多了 `docs/B3B_TEST_STANDARD.md`）。
- `docker` job：第 4 节全部断言绿。
- 真实 API 花费：无（全程 fake）。PR 描述按模板写清。

## 7. 明确不算验收内容（防止范围蔓延）

- 不要求真实模型跑通（A1）。
- 不要求对照实验可用（compare 必须是拒绝）。
- 不要求登录、多租户切换 UI。
- 不要求 Alembic 迁移、不要求多副本部署、不要求 CI 推镜像到镜像仓库（A3 部署阶段再说）。
