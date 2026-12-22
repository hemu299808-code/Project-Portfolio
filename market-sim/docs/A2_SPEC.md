# A2 规格：接飞书

> 做成什么样。计划见 [A2_PLAN.md](A2_PLAN.md)，测试标准见 [A2_TEST_STANDARD.md](A2_TEST_STANDARD.md)。
> 上游合同：[ARCHITECTURE.md](ARCHITECTURE.md) 第 6/7 节、[SECURITY.md](SECURITY.md) 第 4 节、
> `prompts/orchestrator_agent.md`、`docs/design/Feishu.dc.html`。

## 1. 总览：一条消息的完整旅程

```
飞书用户发消息
  → 长连接事件 im.message.receive_v1 到达 channels/feishu.py
  → 按 message_id 去重（重复推送直接丢弃）
  → 立即确认收到（飞书要求几秒内响应），消息进后台队列
  → worker 取出 → 按 (tenant_id, chat_id) 取最近 20 条历史
  → agent/loop.py 智能体循环（最多 6 轮工具调用）
  → 智能体的文字回复发回飞书；对话落 chat_messages 表
  → 若期间 start_simulation 被调用：API 后台跑模拟
  → watcher 轮询到完成 → 构建卡片 + 取报告 → 发到同一聊天
```

租户映射：一个飞书应用 = 一个租户。`channels.feishu.app_id_env` 指向的环境变量
取不到值时，启动报中文错（不静默失败）。

## 2. `chat()` 工具调用扩建（`llm/client.py`）

OpenAI 标准的 function calling：

- 请求：`chat(messages, tools=[...])`，tools 是 OpenAI 格式的工具描述列表
  （`{"type": "function", "function": {"name": ..., "description": ..., "parameters": {...}}}`）
- 响应：`ChatResult` 增加 `tool_calls` 字段——模型要求调工具时，
  是 `[{"id": ..., "name": ..., "arguments": <已解析的 dict>}]`；直接回文字时为空列表。
  arguments 是 JSON 字符串，解析失败时按空 dict 处理并把原文留在 `arguments_raw`
  （不让一次解析失败炸掉整个循环）。
- 不加 tools 参数时行为完全不变（A1 的 36 条验收不受影响）。
- 思考模式通道（extra_body）和工具调用可以同时在请求里出现。

## 3. 智能体工具（`agent/tools.py`）

五个工具，签名和 ARCHITECTURE 6.1 一致。全部返回 dict（会被 JSON 序列化回给模型）。
**`tenant_id` 不是工具参数**——创建工具集时绑定在执行环境里：

```python
tools = build_tools(tenant_id="demo_company", api_base="http://localhost:8000")
# tools.schemas → 给模型的工具描述（不含 tenant_id）
# tools.execute(name, arguments) → 执行并返回 dict
```

| 工具 | 行为 | 拒绝/边界 |
|---|---|---|
| `list_products(keyword?)` | 列本租户商品（id/名称/一句话简介），keyword 过滤 | 无商品时返回空列表和中文说明 |
| `get_product(product_id)` | 商品摘要：价格、评分、核心卖点、库存感 | id 不存在 → 中文错误 dict |
| `list_platforms()` | 本租户开通的平台（id/名称/国家） | — |
| `estimate_cost(n_personas, platform)` | 按 eval_pricing.yaml 预估 token/费用/耗时 | n 超上限照样估，但在结果里标明超限 |
| `start_simulation(product_id, platform, n_personas, overrides?)` | **HTTP POST 到 B3b API** 发起运行，立即返回 run_id | n > 租户上限 → 拒绝并说明上限和原因；商品/平台不存在 → 中文错误；API 不可达 → 中文错误不抛栈 |

安全红线：工具实现里所有数据访问都走绑定的 tenant_id；
`start_simulation` 的 `overrides` 参数本阶段**不支持**——收到就拒绝
（对照实验是 A3，流水线能力对齐见 B3b 决定 3 的先例）。

## 4. 智能体循环（`agent/loop.py`）

```
def run_agent_turn(tenant_id, chat_id, user_text, *, llm_client, tools, engine) -> str
```

- 系统提示词：`prompts/orchestrator_agent.md`，变量来自租户配置
  （company_name / max_personas / default_personas）+ 当天日期。
- 历史：`list_chat_messages` 取最近 20 条，按时间正序拼进 messages。
- 循环最多 6 轮：模型要调工具 → `tools.execute` → 结果以 tool 角色追加 → 继续；
  模型回文字 → 把用户消息和助手回复都 `append_chat_message` 落库 → 返回文字。
- 6 轮用完还在要工具：返回中文兜底文案（「这个问题我处理不了，换个说法试试」），
  不死循环。
- 工具执行异常： catches 后以错误 dict 回给模型（让模型自己圆），不炸线程。
- 模型调用失败（超时/500）：中文错误文案返回给用户，错误记 stderr，不泄露细节。
- 模拟被启动后：loop 不负责等结果（提示词已写明「报告不由你来发」）；
  由调用方（通道层）注册 watcher。

## 5. CLI 通道（`channels/cli.py`）

`python -m market_sim chat`：本机终端里和智能体多轮对话。

- 每轮打印助手回复；输入空行或 `quit` 退出。
- chat_id 固定为 `cli-local`（对话历史照样落库，行为与飞书一致）。
- 模拟完成时 watcher 在终端打印卡片摘要（文字版）和报告路径。
- 默认 fake 模型模式可跑通完整闭环（`--real` 才用真模型，真实模式要 `--yes`，
  和 run 命令同一套防误花纪律）。

## 6. 飞书通道（`channels/feishu.py`）

- `lark-oapi` 长连接（websocket）模式，订阅 `im.message.receive_v1`。
- 只处理单聊文本消息；群聊 @ 消息本阶段回复一句「请在单聊里找我」（权限照申请，
  行为从简，见 PLAN 第 6 节）。
- 去重：内存里存最近 1000 个 message_id（够用：重推发生在秒级），
  重复的直接丢弃不回复。
- 收到消息立即返回（SDK 回调里不做任何耗时操作），消息进 `queue.Queue`，
  后台 worker 线程逐条处理：run_agent_turn → 文字回复发回飞书。
- 回复用「以机器人身份发消息」接口；发送失败重试一次，仍失败记 stderr 中文日志
  （不泄露 secret）。
- watcher：`start_simulation` 成功后登记 (run_id, chat_id)，
  后台线程每 15 秒轮询 API；完成 → 发卡片 + 报告 md 文件；失败 → 发中文失败说明。
  watcher 超时上限 30 分钟，超时发「模拟超时」说明。
- 启动命令：`python -m market_sim feishu`；缺凭证中文报错退出。

## 7. 卡片（`channels/feishu_card.py`）

按 `docs/design/Feishu.dc.html` 手写 card JSON 2.0 模板，字段全部参数化：

```
标题：模拟完成 · {商品名}
副标题：{平台名} · {n} 位买家
模拟下单率 {purchased/n 百分比}     流失最多 {环节名}
结论：{分析结论第一段，截 100 字}
买家最担心：top1 {n}位 · top2 {n}位 · top3 {n}位
先改这 3 件事：①②③（建议前 3 条，各截 40 字）
[打开完整报告] 按钮 → 网页报告链接（web 地址可配，默认 http://localhost:8080）
页脚：模拟结果 ≠ 真实用户，用于发现问题，不代表销量。花费 ¥X。
```

数据来源是 API 的报告 JSON，**不是**重新解析 markdown。
任何字段缺失时卡片降级：缺啥省啥，但下单率、链接、免责声明三个必须在。

## 8. compose 与配置

- compose 增加 `bot` 服务：同一后端镜像，启动命令 `python -m market_sim feishu`，
  环境变量 `FEISHU_APP_ID_FILE` / `FEISHU_APP_SECRET_FILE` 走 secrets 文件方式
  （SECURITY.md 要求），`API_BASE_URL=http://api:8000`，依赖 api 健康。
  和其他容器一样：普通用户、只读文件系统、cap_drop ALL、no-new-privileges。
- 本地开发：`python -m market_sim feishu` 直接跑（.env 里配凭证），
  `API_BASE_URL` 默认 `http://localhost:8000`。
- 没有飞书凭证时 compose 的 bot 服务不启动（profiles 或注释说明，
  不能让整个 compose up 因为没配飞书而失败——冒烟 CI 也没有飞书凭证）。

## 9. 文档

- `docs/FEISHU_SETUP.md`：零基础手把手。从「打开 open.feishu.cn 用飞书账号登录」
  开始，每步写清在哪个页面点什么按钮：创建企业自建应用 → 拿到 app_id/secret →
  开权限（按 SECURITY.md 三项 + im:resource）→ 启用机器人能力 →
  事件订阅选长连接 → 版本发布（测试企业内免审或创建测试企业）→ 填进 .env。
  附每一步的界面截图占位（实际验收时补真截图）和常见问题
  （连接失败、收不到消息、权限不足分别怎么查）。
- `docs/DEMO.md`：录演示视频照着说的脚本——从飞书里一句话开始，
  到点开网页报告结束，每句台词和预期画面。包含兜底台词
  （模拟慢的时候说什么）。

## 10. 安全核对清单（A2 新增部分，实现时逐条自查）

- [ ] app secret 只从 `*_FILE` 或环境变量读，日志绝不打印
- [ ] 工具层碰不到其他租户：tenant_id 由通道绑定，模型无法指定
- [ ] 用户消息内容进 `<product_data>` 式隔离？——不适用（用户消息本来就是指令），
      但商品资料进模型时仍按 ARCHITECTURE 第 9 节包标签
- [ ] 对话历史按 `chat_retention_days` 清理（B2 已有函数，启动时注册定期任务或
      每次启动跑一次）
- [ ] bot 容器安全基线与其他容器一致
- [ ] 飞书权限不超 SECURITY.md 第 4 节清单
