# 前端设计稿（已定稿）

仓库主人已确认这份设计稿，F2 阶段照它开发。页面说明、数据格式和验收标准见 [`../FRONTEND_SPEC.md`](../FRONTEND_SPEC.md)。

| 文件 | 页面 | 对应路由 |
|---|---|---|
| `NewRun.dc.html` | ① 发起模拟 | `/new` |
| `Main.dc.html` | ② 模拟总览 | `/runs/:runId` |
| `Buyers.dc.html` | ③ 模拟买家 | `/runs/:runId/buyers` |
| `Report.dc.html` | ④ 建议报告 | `/runs/:runId/report` |
| `Feishu.dc.html` | ⑤ 飞书消息卡片（A2 阶段做，F2 不做） | — |

## 怎么看这些文件

这些是设计工具导出的源文件，结构就是普通 HTML 加行内样式，**颜色、字号、间距、文案以这里为准**。

- `Main.dc.html` 和 `Feishu.dc.html` 是纯静态的，直接用浏览器打开就能看到大致效果。控制台会报 `support.js` 404，忽略即可。
- 另外三个文件有交互，用了 `{{变量}}`、`<sc-for>`、`<sc-if>` 模板语法，直接打开会显示原始的花括号。示例数据和交互逻辑写在文件底部的 `<script>` 里（`renderVals()`），可以读那里的代码了解各个状态长什么样。
- 设计稿只放了 8 位买家，正式的假数据要有 20 位（见规格文档第 5 节）。
- 所有数字都是虚构的示例数据。
