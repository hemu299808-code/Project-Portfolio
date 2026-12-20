# 容器与数据安全规范

> 写给零基础的人：这些规定是大多数公司运维和安全部门的要求。不满足的话，你的系统在客户那里**上不了线**。所以从开发阶段就照着做，不要等部署时再改。
>
> 法规相关的内容（第 3 节）整理自官方文件和律所解读，**不构成法律意见，以官方原文和法务意见为准**。

## 1. 容器规则（B3b 起，写进 Dockerfile 和 compose）

依据：Kubernetes「受限」安全标准、OWASP Docker 安全清单、国内等保的容器安全扩展要求（团体标准）。

| 规则 | 我们怎么做 |
|---|---|
| 不能用 root 运行 | Dockerfile 里创建普通用户，并写上 `USER app` |
| 不能用特权模式 | 不使用 `--privileged`，不挂载 `docker.sock`；compose 里写 `cap_drop: [ALL]` 和 `security_opt: [no-new-privileges:true]` |
| 不能碰宿主机 | 不挂载宿主机目录（数据库用命名数据卷），不使用 `network_mode: host` |
| 不监听 80 以下的端口 | 后端监听 8000；前端用官方的 **`nginxinc/nginx-unprivileged`** 镜像，监听 8080。**不用普通 nginx 镜像**，它以 root 启动、监听 80 端口 |
| 只读文件系统 | `read_only: true`，再给 `/tmp` 挂一个临时目录；Python 设置 `PYTHONDONTWRITEBYTECODE=1` |
| 基础镜像版本固定 | 比如 `python:3.11-slim-bookworm`，不用 `latest` |
| 构建时扫描漏洞 | CI 里用 Trivy 扫描，发现高危（HIGH / CRITICAL）漏洞就让构建失败 |
| 限制资源 | compose 里设置内存和 CPU 上限 |
| 健康检查 | 后端提供 `/healthz`，compose 里配置 `healthcheck` |
| 日志 | 直接输出到屏幕（stdout），由 Docker 统一收集，不在容器里写日志文件 |

## 2. 密钥

- **不能出现在**：代码、镜像、Dockerfile 的 `ARG` / `ENV`、git 仓库、日志、PR 描述、聊天记录。
- **读取方式**：`config.py` 对每个密钥都支持两种方式：
  1. `DASHSCOPE_API_KEY_FILE=/run/secrets/dashscope`：从文件读，部署时优先使用这种
  2. `DASHSCOPE_API_KEY=...`：从环境变量读，本地开发方便

  两种都提供时，以文件为准。有些公司规定环境变量里不能放密码，所以必须支持文件方式。
- 仓库里要有 `.dockerignore`，排除 `.env`、`.env.*`、`outputs/`、`.git/`。
- 日志里打印配置时，密钥要打码，只显示前 3 位。
- 密钥泄露后立刻到厂商控制台作废，然后再处理代码。

## 3. 隐私和数据合规

### 3.1 我们系统里有哪些数据

| 数据 | 是不是个人信息 | 说明 |
|---|---|---|
| 虚构买家（人设） | 不是 | 由模型生成的虚构人物 |
| 商品资料 | 不是，但可能是商业机密 | 会发给大模型厂商 |
| 飞书对话记录 | **是** | 包含员工的姓名和 ID |
| 模拟结果、报告 | 不是 | |

### 3.2 规则
- **按租户隔离**：所有表都带 `tenant_id`，所有查询都按它过滤，并写测试证明查不到其他租户的数据。
- **对话记录有保留期限**：默认 90 天（写在租户配置里），过期自动删除；提供按租户删除全部数据的命令。
- **只存必要的信息**：飞书对话只存用户 ID 和消息内容，不另外拉取员工的手机号、邮箱等资料。
- 日志里不能出现完整的对话内容。

### 3.3 数据出境
- 国家网信办和香港政府联合发布的大湾区指引，把内地和香港之间的个人信息传输称为「跨境流动」。所以**服务器放在香港，传过去的飞书对话记录就算出境**。
- 2024 年《促进和规范数据跨境流动规定》：每年出境的非敏感个人信息不满 10 万人时，可以免于安全评估和签订标准合同，但告知等义务仍要履行。很多公司的内部规定直接要求「数据不出境」。
- 结论：**演示只用虚构数据，可以用香港服务器；给真实公司用，要用内地服务器，或者部署在客户自己的云账号里。**

### 3.4 大模型
- 据第三方调查报告转述，百炼的服务协议写明：未经客户明确授权，不会用对话数据训练模型。但百炼会按法规存储调用数据。客户对商品资料保密要求很高时，可以选择专属部署，或者在客户自己的服务器上运行开源模型。
- **生成式 AI 登记**：调用已备案的大模型 API，**面向境内公众提供服务**时，调用方要向省级网信办办理登记；只在企业内部使用的一般不需要。作品集演示不对外提供服务，不涉及登记。**如果要卖给多家公司，上线前请法务确认。**

## 4. 飞书权限（A2）

只申请这三项：
- 读取用户发给机器人的单聊消息：`im:message.p2p_msg:readonly`
- 接收群里 @机器人 的消息：`im:message.group_at_msg:readonly`
- 以机器人身份发消息：`im:message:send_as_bot`

发送报告文件时再加 `im:resource`。**不申请「获取群组中所有消息」**，这是敏感权限，客户的 IT 部门很可能不批，而且我们用不到。权限名称以飞书官方文档为准。

## 5. 上线前检查清单

- [ ] `docker compose config` 里没有密钥明文
- [ ] 所有容器以普通用户运行，没有 privileged，Linux 能力全部去掉，文件系统只读
- [ ] Trivy 扫描没有高危漏洞
- [ ] `/healthz` 正常
- [ ] 数据库只能从容器内部网络访问，没有映射到公网端口
- [ ] 对话记录保留期限已配置
- [ ] 服务器地域符合数据出境的要求
- [ ] 飞书应用只申请了第 4 节的权限

## 参考来源

- [Kubernetes Pod Security Standards](https://kubernetes.io/docs/concepts/security/pod-security-standards/)
- [OWASP Docker Security Cheat Sheet](https://cheatsheetseries.owasp.org/cheatsheets/Docker_Security_Cheat_Sheet.html)
- [等保2.0 容器安全扩展要求测评（FreeBuf）](https://www.freebuf.com/articles/container/398239.html)
- [《促进和规范数据跨境流动规定》](https://www.cac.gov.cn/2024-03/22/c_1712776612187994.htm)
- [粤港澳大湾区个人信息跨境流动标准合同实施指引](https://cagd.gov.cn/v/2023/12/4295.html)
- [大模型备案与登记（简深律所）](https://jianshenlaw.com/articles/llm-filing-vs-registration/)
- [飞书：接收消息事件](https://open.feishu.cn/document/server-docs/im-v1/message/events/receive?lang=zh-CN)
