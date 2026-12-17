# 交给 Devin 的任务指令

这份文档写给**仓库主人**：按顺序把下面的指令复制、粘贴给 Devin。每次只交一个里程碑，审核并合并 PR 之后再交下一个。

## 开始之前（仓库主人要做的准备）

1. **给 Devin 仓库权限**：在 Devin 里连接 GitHub，授权它访问 `Project-Portfolio` 仓库。
2. **把密钥放进 Devin 的 Secrets**（不要写进聊天，更不要写进仓库）：
   - `DASHSCOPE_API_KEY`：阿里云百炼的 API Key（M0 开始需要）
   - `FEISHU_APP_ID`、`FEISHU_APP_SECRET`：飞书应用凭证（M6 开始需要，到时候按 `docs/FEISHU_SETUP.md` 申请）
3. **在百炼控制台设置花费提醒或额度上限**，防止意外多花钱。

---

## 第一条消息（M0）

```
你好。请阅读仓库 Project-Portfolio 中的以下文件，了解项目和规则：
- AGENTS.md（仓库规则，必须遵守）
- market-sim/README.md
- market-sim/docs/PRD.md
- market-sim/docs/ARCHITECTURE.md
- market-sim/docs/ROADMAP.md

读完后，先用不超过 10 条要点回复我：你对这个项目的理解，以及你发现的文档问题或疑问（没有就说没有）。

然后开始做 ROADMAP 里的 M0。要求：
- 分支名 m0-skeleton，完成后向 main 提交 PR，不要自己合并。
- 密钥使用 Secrets 里的 DASHSCOPE_API_KEY。
- 先去阿里云百炼官方文档核对 OpenAI 兼容接口的 base_url 和当前可用的模型名，再填进配置；DeepSeek 和 MiniMax 的也一并核对。
- PR 描述按 AGENTS.md 里的模板写，「给新手的说明」要写得让零基础的人看得懂。
```

## 后续里程碑（M1 ~ M7）

把 `<编号>` 和 `<英文名>` 换掉后发送：

```
M<编号-1> 的 PR 已经合并。请开始 ROADMAP 里的 M<编号>。
- 分支名 m<编号>-<英文名>，完成后向 main 提交 PR。
- 严格按照 M<编号> 的验收标准逐条验证，并写在 PR 描述里。
- 真实调用大模型时遵守 AGENTS.md 的花费规则，并在 PR 里写明花费。
- 如果文档有问题，写进 PR 的「文档问题 / 遗留事项」，不要卡住。
```

建议的分支名：

| 里程碑 | 分支名 |
|---|---|
| M1 | m1-schemas-config |
| M2 | m2-persona-generator |
| M3 | m3-shopper-simulation |
| M4 | m4-report |
| M5 | m5-evaluation |
| M6 | m6-feishu-echo-bot |
| M7 | m7-agent-feishu |

## 特别提醒

- **M4 允许用 `--n 20` 真实运行**（生成示例报告）；**M5 需要跑好几组**，开始前请 Devin 先预估费用并告诉你。
- **M6 需要你自己先去飞书开放平台创建应用。** 可以先让 Devin 只写 `docs/FEISHU_SETUP.md`，你照着做完，再让它写代码。
- **M6、M7 的验收需要你在飞书里亲自测试**：Devin 在它的机器上运行机器人后，你在飞书里发消息试一下。

## 审核 PR 时看什么（给仓库主人）

不用逐行读代码，按这个顺序看就行：
1. **「给新手的说明」**：能看懂吗？看不懂就在 PR 里留言，让它重新解释。这是你学习的主要材料。
2. **「怎么验证」**：每条验收标准都打勾了吗？有没有贴出实际的输出结果？
3. **花费**：和你的预期相符吗？
4. **「Files changed」页面**：有没有出现 `.env` 文件或者长得像密钥的字符串（比如 `sk-` 开头）？**有的话不要合并，立刻在百炼控制台作废这个密钥。**
5. 自己挑一个最核心的文件读一读，有不懂的地方直接在那一行上留言提问，Devin 会回答。

没问题就点 **Merge pull request**，然后发送下一个里程碑的指令。
