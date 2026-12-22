# A3 测试标准：对照实验闭环 + 部署指南

> 怎么算做完。计划见 [A3_PLAN.md](A3_PLAN.md)，规格见 [A3_SPEC.md](A3_SPEC.md)。
> 沿用 A1/A2 结构：验收测试逐条编号 + 每条写明「防什么」，
> 进 main 后锁定（CI `a3_bootstrap` 例外见第 4 节）。

## 1. 离线验收测试（`tests/acceptance_a3/test_compare.py`）

铁律不变：**不联网、不花钱、不靠运气**。
pipeline 用 fake 引擎真跑（B3a 的既有模式）；LLM 对比分析用剧本式假客户端；
API 用 TestClient 真跑（with 上下文管理器——A2 踩过的 lifespan 坑）。

### 1.1 实验实体与编排（1~8）

1. **experiments 表 CRUD**：创建/读/更新状态/写回 comparison，字段完整往返。
   【防的：实验记录写进去读不出来，完成推送拿不到数据】
2. **租户隔离**：list_experiments 只返回本租户；get_experiment 跨租户返回 None。
   【防的：A 公司看到 B 公司的实验——红线】
3. **编排顺序正确**：fake 引擎跑 run_experiment，先基准臂后变体臂（用调用顺序桩断言），
   两臂都 completed 才进分析。
   【防的：并行抢跑导致人设复用拿不到基准臂人设】
4. **变体臂人设复用**：变体臂运行时 persona 用途的 LLM 调用次数为 0，
   且变体臂 personas 正文的 persona_id 与基准臂完全一致。
   【防的：同一批人变成同一批骨架——对照被污染（决定 1 的核心）】
5. **变体臂商品真的改了**：变体臂旅程输入里的价格（或对应字段）是 override 值，
   基准臂是原值。
   【防的：overrides 没生效，实验变成同一商品跑两遍的闹剧】
6. **基准臂失败即失败**：基准臂跑挂时实验 status=failed、error 是中文、
   **变体臂没有启动**（无浪费）。
   【防的：失败还硬跑变体，白花钱】
7. **变体臂失败留证据**：变体臂挂时实验 failed，但基准臂报告完好保留。
   【防的：半成品数据被清掉，没法排查】
8. **seed 可复现**：同 seed 两次实验，两臂骨架一致；不传 seed 两次不同。
   【防的：实验结果不可复现，排查时死无对证】

### 1.2 pipeline personas_override（9~11）

9. **跳过人设生成**：传 personas_override 时 persona 用途调用 0 次，
   购物旅程照常跑完。
   【防的：复用机制形同虚设——变体臂又自己生成了一批人】
10. **人数以 override 为准**：personas_override 给多少人就跑多少人，
    与 n 参数不一致时以 override 为准（或中文报错——实现二选一，测试跟着实现走，
    但必须是显式行为不是静默）。
    【防的：人数对不上导致统计口径混乱】
11. **不传时行为不变**：B3a 既有 81 条全绿即为此条证据，不单独写。
    【防的：回归】

### 1.3 对比分析（12~18）

12. **噪声内判 inconclusive**：delta 5pp（n=20）→ verdict=inconclusive，
    verdict_text 含「噪声」字样。
    【防的：工具睁眼说瞎话——「涨 5 个百分点」其实是随机波动（诚信红线）】
13. **超地板判有效**：delta 20pp（n=20）→ variant_better/worse 方向正确。
    【防的：该说话时不说话，工具失去存在意义】
14. **方向不能反**：变体下单率更低时 verdict 是 variant_worse 不是 better。
    【防的：符号错误——全盘皆输的低级bug】
15. **地板随 n 缩放**：n=80 时 delta 8pp 可以判有效（地板约 7.5pp）；
    n=20 时同样 8pp 判 inconclusive。
    【防的：公式写死 15pp，大样本被冤枉】
16. **n<10 一律 inconclusive**：哪怕 delta 30pp。
    【防的：个位数样本下任何结论都是占卜】
17. **funnel_diff 正确**：两臂各环节离开人数差值计算正确、环节顺序与平台定义一致。
    【防的：对比报告数字错位】
18. **定性数字一致性**：qualitative 文本里出现的下单率/人数数字必须与两臂 stats
    一致（提取比对）；不一致时降级（留空+标注）而不是原样发出。
    【防的：A1 发现的「分析报告编数字」在对比场景重演】

### 1.4 API（19~25）

19. **compare 不再是 400**：POST /api/runs 带合法 compare → 200 + experiment_id；
    实验最终 completed（TestClient + fake 引擎真跑全程）。
    【防的：开放只开放了个壳】
20. **非白名单字段中文 400**：overrides 含 `description` 或 `product_id` 或乱写字段 →
    400 + 中文说明哪些字段允许。
    【防的：商品 identity 被改、任意字段注入】
21. **空 overrides 按未传处理**：`compare: {"overrides": {}}` → 中文 400
    （对照了个寂寞，必须报错而不是跑两遍一样的）。
    【防的：无意义实验浪费钱】
22. **GET /api/experiments/{id} 形状**：含 status、两臂 run_id、完成后含 comparison
    （verdict/delta_pp/noise_floor_pp 齐全）。
    【防的：前端/卡片无数据可用】
23. **列表租户隔离**：GET /api/experiments 不返回其他租户实验。
    【防的：红线】
24. **重启恢复**：running_* 状态的实验在服务重启后变 failed（构造中断场景）。
    【防的：僵尸实验永远显示「进行中」】
25. **费用记账**：实验完成后 usage 是两臂合计，cost_cny 正确（fake 为 0）。
    【防的：对照实验成费用黑洞】

### 1.5 智能体与 CLI（26~30）

26. **start_compare_experiment schema 无 tenant_id**；超上限（n=500）拒绝且未发起。
    【防的：红线 + 费用失控——和 start_simulation 同款】
27. **假智能体规则**：CLI 离线输入「对比 29.99 会怎样」→ 假智能体调
    start_compare_experiment 且 overrides 含 price_usd=29.99。
    【防的：离线演示闭环断裂】
28. **CLI compare --set 解析**：`--set price_usd=29.99` 正确进 overrides；
    非数字值中文报错；非白名单字段中文报错。
    【防的：静默吞掉用户输入】
29. **真实模式必须 --yes**：compare 不加 --yes 打印预估并退出码 1，未发起任何调用。
    【防的：误花钱——纪律】
30. **实验完成卡片**：含两臂下单率、verdict_text、免责声明；
    inconclusive 时**不得**出现「更好/更差」字样。
    【防的：卡片把噪声说成结论——诚信红线的最后一厘米】

### 1.6 自证离线（31）

31. **自证离线**：扫描测试与实现源码，断言无真实端点字符串
    （拼接构造禁词，防自指——A2 踩过的坑）；运行全程无网络连接。
    【防的：验收偷偷联网花钱】

## 2. 补充测试（不进锁定）

- `tests/test_experiment_db.py`：CRUD 边界（重复 id、缺字段）
- `tests/test_compare_analysis.py`：噪声公式边界值参数化

## 3. 手动真实验证清单（花钱，先报批）

1. 一次真实对照实验（n=20，免费模型 ¥0）：
   `price_usd` 39.99 → 59.99，验证全链路 + 报告可读性 + verdict 合理
2. CLI compare 真实跑通
3. DEPLOY.md 走查：你对着文档读一遍，每一步能不能看懂、有没有缺步
   （真实部署由你决定，非验收必须项）

## 4. CI 例外申请（`a3_bootstrap`）

和前五次同构：`tests/acceptance_a3/` 与 `docs/A3_TEST_STANDARD.md` 首次进 main
放行这一次；合并后例外失效。两文件字节一致。**本阶段承诺不动任何既有锁定文件。**

## 5. 完成定义（DoD）

1. 31 条验收测试 + 补充测试全绿；既有全部测试（365 条）不回归
2. ruff 全绿；CI 四项全绿
3. 手动清单第 1~2 条完成（免费模型，预估 ¥0）；第 3 条你走查
4. DEPLOY.md 写完；README/ROADMAP 更新
5. PR 按模板，含花费记账（预估又是 ¥0.00）
