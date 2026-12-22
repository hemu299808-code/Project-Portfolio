# A3 规格：对照实验闭环 + 部署指南

> 做成什么样。计划见 [A3_PLAN.md](A3_PLAN.md)，测试标准见 [A3_TEST_STANDARD.md](A3_TEST_STANDARD.md)。
> 章节编号对应计划的施工顺序。

## 1. 实验实体与编排（`core/experiment.py`）

### 1.1 数据模型

新增 `experiments` 表（**新增表，不动既有表**——B2 锁定验收天然不受影响）：

| 列 | 类型 | 说明 |
|---|---|---|
| experiment_id | TEXT 主键 | `exp-日期-随机` |
| tenant_id | TEXT | 隔离红线 |
| product_id / platform_id | TEXT | 实验对象 |
| overrides_json | TEXT | 变体改了哪些字段（JSON） |
| baseline_run_id | TEXT | 基准臂 run_id |
| variant_run_id | TEXT | 变体臂 run_id（完成后填） |
| status | TEXT | queued / running_baseline / running_variant / analyzing / completed / failed |
| n_personas | INTEGER | |
| question | TEXT | |
| comparison_json | TEXT | 对比分析结果（完成后填） |
| error | TEXT | 失败原因 |
| created_at / updated_at | TEXT | |

CRUD 函数进 `db.py`：`create_experiment / update_experiment / get_experiment /
list_experiments`，风格与既有函数一致（SQLAlchemy Core、按 tenant_id 过滤）。

### 1.2 编排逻辑（`run_experiment`）

```
run_experiment(tenant_id, product_id, platform_id, n, overrides, question, seed):
  1. 基准臂：run_simulation(..., seed=seed) —— 正常生成人设
  2. 从数据库读出基准臂的人设正文
  3. 变体臂：run_simulation(..., seed=seed, product_overrides=overrides,
     personas_override=基准臂人设) —— 同一批人，只看改动后的商品
  4. 对比分析（见第 3 节）
  5. 写回 experiments 表
```

- 两臂**串行**（决定 1）；任一步失败整个实验 failed，error 写中文
- fake 模式全程离线；real 模式 token 记账照旧（各臂记各臂的，实验汇总）
- 进度：实验进度 = 两臂买家进度合计（API status 接口透出）

## 2. pipeline 扩展（additive，不碰锁定行为）

`run_simulation` 新增一个可选关键字参数：

- `personas_override: list[dict] | None = None`——给定后**跳过人设生成**，
  直接使用这批人设（变体臂专用）。B3a 全部锁定行为不变：
  不传时与现在逐字节一致。

验证红线：传了 personas_override 时， persona 用途的 LLM 调用次数必须是 0
（验收测试断言）。

## 3. 对比分析（`analysis/compare.py`）

输入：两臂的 stats + 买家原声 + overrides。输出结构：

```
{
  "baseline": {"purchased": 6, "n": 20, "rate": 0.30},
  "variant":  {"purchased": 9, "n": 20, "rate": 0.45},
  "delta_pp": 15.0,
  "noise_floor_pp": 15.0,
  "verdict": "inconclusive" | "variant_better" | "variant_worse",
  "verdict_text": "差异在噪声范围内，不能下结论" | "变体明显更好/更差（附免责）",
  "funnel_diff": [{"stage": "...", "baseline_left": 11, "variant_left": 5}, ...],
  "qualitative": "LLM 写的定性对比（标注：定性参考）",
  "usage": {...}
}
```

- **verdict 判定是代码算的不是 LLM 算的**：|delta| < noise_floor → inconclusive。
  n≠20 时 noise_floor 按 n 缩放（近似：15 × √(20/n)）；n<10 一律 inconclusive
- LLM 只写定性对比（哪类买家的态度变了、原声例证），prompt 里禁止它下定量结论
- 数字一致性检查：qualitative 文本里的数字必须能在两臂 stats 里找到
  （A1 一致性检查器同款思路），找不到就丢掉重生成一次，再不行留空并标注

## 4. API 开放（`api/app.py` + `api/tasks.py`）

- `POST /api/runs` 的 `compare` 字段开放：`{"overrides": {"price_usd": 29.99, ...}}`
  ——不再是 400，而是创建实验并入队，返回 `experiment_id` + `baseline_run_id`
- 新增 `GET /api/experiments/{id}`：实验状态 + 完成后含 comparison
- 新增 `GET /api/experiments`：列表（按租户）
- 校验：overrides 只允许白名单字段（price_usd、rating、review_count、
  shipping_time、return_window_days 等商品标量字段；**不允许改商品 identity**），
  非法字段中文 400；overrides 为空 dict 按「未传 compare」处理
- 实验在队列里是**一个任务**（内部串行两臂）——队列语义、重启恢复逻辑不变；
  重启后 running_* 状态的实验标 failed（和 run 同款）

## 5. 报告与前端

- 变体臂的 run_view.json 照旧（它本身就是一次合法运行）
- 实验对比渲染在**实验维度**：`GET /api/experiments/{id}` 的 comparison_json
  已含全部展示数据；markdown 报告 `outputs/<tenant>/<experiment_id>/compare.md`
- 前端：**本阶段不改前端页面**（run_view 的 compare 键保持原样；
  对比结果通过飞书卡片/CLI/markdown 消费）。理由：前端任何改动都要过
  锁定 e2e 的窄门，而对比展示的最小 viable 载体已经存在。如果实施后段
  发现前端预留的 compare 键就是为此设计的且改动极小，在 PR 里单独说明

## 6. 智能体与 CLI 入口

### 6.1 新工具 `start_compare_experiment`

```
参数：product_id, platform, n_personas?, overrides(object, 白名单字段)
行为：调 API POST /api/runs（带 compare）；成功注册 watcher（实验完成推送）
```

- 智能体系统提示词加一段：用户说「对比/试试涨价/降价会怎样」时用这个工具；
  人话 → overrides 的翻译举例（「降到 29.99」→ `{"price_usd": 29.99}`）
- 实验完成卡片：两臂下单率对比 + verdict_text + 定性摘要 + 免责声明
- CLI `chat` 通道的假智能体加对应规则（离线闭环可演示）

### 6.2 CLI `compare` 命令

```
python -m market_sim compare --tenant demo_company --product pulppal-juicer \
  --platform amazon_us --set price_usd=29.99 [--set rating=4.7] [--n 20] \
  [--fake-llm] [--yes]
```

- 真实模式必须 `--yes`（和 run 同款防误花）；先打印费用粗估
- `--set` 重复多次=多字段；非白名单字段中文报错

## 7. `docs/DEPLOY.md`（配菜）

零基础手把手，风格对齐 FEISHU_SETUP.md：

1. 买服务器：香港地域、最低配（1C2G）、Ubuntu 22.04——两家主流厂商的具体点击路径
2. 装 Docker：官方一键脚本 + 验证
3. 拉代码：git clone（或本机 build 镜像推送 docker hub 二选一，写明取舍）
4. 密钥文件：deploy/secrets/ 三个文件 + .env 最小集
5. 启动：`docker compose --profile feishu up -d` + 看日志验证 + healthz
6. 飞书 bot 常驻：restart: unless-stopped 已有；服务器重启后自动恢复
7. （可选）HTTPS：Caddy 一行配置，不展开
8. 更新流程：git pull → rebuild → 重启；数据库备份一句话（pgdata 卷）
9. 常见问题：拉不动镜像（镜像加速）、内存不够（1G 及以下要关 web 健康检查频率）、
   飞书收不到（服务器地域与长连接无关，长连接是 bot 主动连出去）

## 8. 安全核对清单（A3 新增部分）

- [ ] experiments 表所有查询按 tenant_id 过滤
- [ ] overrides 白名单之外的字段拒绝——防注入非预期字段进商品数据
- [ ] 对比报告写 outputs 时按租户分目录（既有约定）
- [ ] DEPLOY.md 不出现任何真实密钥/真实服务器 IP
- [ ] 实验入队大小校验同 run（n ≤ max_personas）

## 9. 明确边界（再强调）

- 只做两臂对比；只做白名单标量字段 override
- 不做显著性检验实现；噪声判定用固定地板公式
- 不动任何锁定文件；pipeline 改动全部 additive
