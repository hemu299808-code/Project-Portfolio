# 飞书应用配置手把手（零基础版）

> 这份文档假设你**从来没用过飞书开放平台**。跟着点一遍，大约 15~20 分钟。
> 配好后，机器人就能在飞书里收消息、回消息、推卡片。
> 遇到问题先看最后一节「常见问题」。

## 你会拿到什么

配完之后你手里会有两样东西：

1. **App ID** 和 **App Secret**（机器人的账号密码，打死不能进 git）
2. 一个能在飞书单聊里 @ 的机器人

## 第 1 步：登录开放平台

1. 浏览器打开 <https://open.feishu.cn>
2. 右上角点「登录」，用你的飞书账号扫码登录
3. 登录后点右上角「开发者后台」

> 界面占位截图：`docs/screenshots/a2/step1-login.png`（验收时补真截图）

## 第 2 步：创建企业自建应用

1. 在开发者后台点「创建应用」
2. 选「**企业自建应用**」（不是商店应用！商店应用要上架审核，我们用不到）
3. 应用名称随便写，比如「市场模拟助手」；描述随便写一句；图标可以不上传
4. 点「创建」

> 界面占位截图：`docs/screenshots/a2/step2-create-app.png`

## 第 3 步：拿到 App ID 和 App Secret

1. 创建完会进应用详情页。左侧菜单点「凭证与基础信息」
2. 页面上有两行：**App ID** 和 **App Secret**
3. App Secret 默认打码，点「查看」会要求扫码或输密码——这是正常的，
   它是机器人的密码，飞书当然要看管严一点
4. 把这两个值先复制到一个本地文本文件里（**不要发给任何人、不要截图分享**）

> 界面占位截图：`docs/screenshots/a2/step3-credentials.png`

## 第 4 步：开通权限（只开这四项，别多开）

1. 左侧菜单点「权限管理」
2. 在搜索框逐个搜下面四个权限，每个点「开通」：

   | 权限 | 干什么用 |
   |---|---|
   | `im:message.p2p_msg:readonly` | 读用户发给机器人的单聊消息 |
   | `im:message.group_at_msg:readonly` | 收群里 @机器人 的消息 |
   | `im:message:send_as_bot` | 以机器人身份发消息 |
   | `im:resource` | 发报告文件 |

3. **不要**开「获取群组中所有消息」——那是敏感权限，我们也用不到
   （SECURITY.md 第 4 节的规定）

> 界面占位截图：`docs/screenshots/a2/step4-permissions.png`

## 第 5 步：启用机器人能力 + 事件订阅（长连接）

1. 左侧菜单点「应用能力」→ 找到「机器人」，点「启用」
2. 左侧菜单点「事件订阅」
3. 订阅方式选「**使用长连接接收事件**」（不是 webhook！长连接不需要
   你有公网服务器，在本机跑就能收消息——这就是选它的原因）
4. 「添加事件」里搜「接收消息」，选 `im.message.receive_v1`（接收消息 v2.0），添加

> 界面占位截图：`docs/screenshots/a2/step5-events.png`

## 第 6 步：创建版本并发布

1. 左侧菜单点「版本管理与发布」→「创建版本」
2. 版本号随便写（1.0.0），更新说明随便写一句
3. 提交发布。**如果你不是企业管理员**，会提示需要管理员审批——
   两个解决办法：
   - 找你们企业的飞书管理员在管理后台点通过（最快）
   - 或者自己创建一个**测试企业**（开放平台有「测试企业」入口，
     测试企业里你自己就是管理员，免审）
4. 发布成功后，打开飞书 App，搜索你刚才起的应用名（比如「市场模拟助手」），
   应该能搜到这个机器人，点进去可以单聊

> 界面占位截图：`docs/screenshots/a2/step6-publish.png`

## 第 7 步：把凭证填进本机

两种方式选一种：

### 方式 A：本地开发（`.env` 文件）

在 `market-sim/.env` 里加两行（这个文件本来就在 .gitignore 里）：

```
FEISHU_APP_ID=cli_xxxxxxxxxxxxxxxx
FEISHU_APP_SECRET=xxxxxxxxxxxxxxxxxxxxxxxx
```

### 方式 B：docker compose（secrets 文件）

在仓库根目录建三个文件（`deploy/secrets/` 已在 .gitignore 里）：

```
deploy/secrets/feishu_app_id.txt        —— 内容就一行 App ID
deploy/secrets/feishu_app_secret.txt    —— 内容就一行 App Secret
deploy/secrets/siliconflow_api_key.txt  —— 内容就一行硅基流动密钥
```

注意：文件里**不要有多余的空格和换行**（一个 trailing 换行没关系，程序会 strip）。

## 第 8 步：启动验证

本地开发：

```
cd market-sim
python -m market_sim serve          # 终端 1：API 服务（机器人要通过它发起模拟）
python -m market_sim feishu         # 终端 2：机器人（默认离线假智能体）
python -m market_sim feishu --real --yes   # 想用真实模型智能体时
```

docker compose：

```
docker compose up                   # 不带 bot（没配凭证也能跑）
docker compose --profile feishu up  # 带 bot
```

然后在飞书里给机器人发一句「你好」，它应该几秒内回你。
发「帮我看看榨汁杯在美国亚马逊卖不卖得动」，它会走完整的智能体流程。

## 常见问题

### 启动报「缺少飞书凭证」

`.env` 没配对。检查：文件名是不是 exactly `.env`、是不是在 `market-sim/` 目录下、
两行 key 名有没有拼错（全大写、下划线）。

### 启动了但飞书里发消息没反应

按顺序查：

1. 机器人在线吗？终端里应该没有报错退出。长连接建立成功会有一行日志。
2. 事件订阅选的是不是「长连接」？选成 webhook 的话飞书会把消息推到
   一个不存在的 URL，你本机永远收不到。
3. `im.message.receive_v1` 事件加了吗？
4. 应用版本**发布了吗**？改了权限/事件之后必须重新创建版本并发布才生效！
   （这是最多人踩的坑）
5. 你发消息的这个飞书账号，和发布应用的是同一个企业吗？跨企业收不到。

### 报错「权限不足」/ 99991672 之类的错误码

权限没开全或者开了但没重新发布版本。回第 4 步核对四项权限，
然后第 6 步重新发布。

### 机器人回复了，但说「连不上模拟服务」

机器人要调 B3b 的 API 服务才能发起模拟。本地开发时 `python -m market_sim serve`
必须开着（默认 http://localhost:8000）。用 compose 时 bot 和 api 在同一个
容器网络里，自动能通。

### 想停掉机器人

终端里 Ctrl+C。长连接断开后飞书会把消息暂存一小会儿，重连后会补推——
机器人按 message_id 去重，不会重复回复。
