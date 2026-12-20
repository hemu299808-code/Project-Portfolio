# 知识库接入说明：新公司要准备哪些文件？

> 这份文档写给“要接入一家新公司”的人看，不需要会写 Python。
>
> 一句话：把公司资料、商品资料、平台规则填进固定格式的文件，然后运行 `python -m market_sim check --tenant <租户id>`。程序会告诉你哪个文件、哪个字段写错了。

## 1. 三类文件分别管什么

### 租户配置：`tenants/<租户id>/config.yaml`

一家公司一个文件夹。它回答的问题是：**这家公司是谁、用哪些平台、模拟时最多用多少人。**

最常改的字段：

| 字段 | 什么意思 | 示例 |
|---|---|---|
| `tenant_id` | 公司文件夹的名字，必须完全一致 | `demo_company` |
| `display_name` | 网页左上角显示的公司名 | `演示公司` |
| `team_label` | 报告给哪个团队看 | `产品与运营` |
| `platforms` | 这家公司要在哪些平台模拟 | `[amazon_us]` |
| `simulation.default_personas` | 默认模拟多少位买家 | `20` |
| `simulation.max_personas` | 最多允许模拟多少位买家 | `50` |
| `simulation.max_concurrency` | 最多同时跑几位买家 | `5` |
| `simulation.confirm_if_cost_over_cny` | 预计费用超过多少元要先确认 | `5` |
| `chat_retention_days` | 对话记录保留多少天 | `90` |

注意：`default_personas` 不能大于 `max_personas`。比如默认 60 人、上限 50 人，程序会拒绝，因为这个配置本身就互相矛盾。

文件里还有 `llm`、`llm_profiles`、`providers` 等模型配置。B1 只负责保留这些配置，后续阶段会继续用它们连接大模型。

### 商品资料：`tenants/<租户id>/products/<商品id>.json`

一个商品一个 JSON 文件。它回答的问题是：**买家在购物过程中能看到什么？**

必须有的基础字段：

| 字段 | 什么意思 |
|---|---|
| `product_id` | 商品 id，必须和文件名一致；例如 `pulppal-juicer.json` 里就写 `pulppal-juicer` |
| `name` | 网页上显示的中文商品名，不能为空 |
| `fictional` | 是否虚构；仓库示例必须是 `true`，真实客户数据不能提交进仓库 |
| `category` | 商品类目 |
| `search_query` | 买家搜索这个词时看到商品 |
| `search_card` | 搜索结果卡片，至少有标题、价格、评分、评价数 |

`search_card` 里面：

| 字段 | 要求 |
|---|---|
| `title` | 商品标题 |
| `price_usd` | 美元价格，必须是大于 0 的数字；不要写 `"便宜"` 这种文字 |
| `rating` | 评分，0 到 5 |
| `review_count` | 评价数量，不能小于 0 |

商品资料通常还按环节分成几块：

| 分块 | 买家什么时候看到 |
|---|---|
| `search_card` | 搜索结果页 |
| `market_alternatives` | 搜索结果页上旁边的同类商品 |
| `detail_page` | 商品详情页 |
| `reviews` | 评价区 |
| `shipping_returns` | 配送、退货、保修信息 |
| `checkout` | 结账时的最终价格 |
| `internal` | 公司内部信息，**永远不给模拟买家看** |

### 平台规则：`platforms/<平台id>.yaml`

一个平台一个文件。它回答的问题是：**这个平台的购物环节是什么、每个环节允许看到商品的哪些信息、模拟人群怎么分布。**

重要字段：

| 字段 | 什么意思 |
|---|---|
| `id` | 平台 id，必须和文件名一致 |
| `name` | 完整平台名 |
| `label` | 网页上显示的短名字 |
| `currency` | 货币，例如 `USD` |
| `market_context` | 给模拟买家的市场背景 |
| `stages` | 按顺序排列的购物环节 |
| `persona_dimensions` | 人群维度及比例 |
| `concern_topics` | 顾虑分类表，必须包含 `other` |

`stages` 里每个环节都有 `product_fields`。例如评价区只写：

```yaml
product_fields: [reviews]
```

意思是模拟买家在评价区只能看到 `reviews` 这一块，看不到后面的配送政策，也看不到内部成本。

`persona_dimensions` 里每个维度的比例加起来必须是 1，允许有很小误差（±0.01）。例如：

```yaml
income_band:
  low: 0.30
  middle: 0.45
  high: 0.25
```

这三个数加起来是 1。如果只加到 0.92，程序会指出 `income_band` 写错了。

## 2. 接入一家新公司的步骤

### 第一步：复制示例租户

复制整个文件夹：

```text
tenants/demo_company
```

改成新的公司 id，例如：

```text
tenants/acme_home
```

公司 id 只能用小写字母、数字和下划线，例如 `acme_home`。不要用大写、空格、中文或斜杠。

### 第二步：改 `config.yaml`

至少改这几处：

1. `tenant_id`：改成新文件夹名，必须一字不差；
2. `display_name`：网页上显示的公司名；
3. `team_label`：报告给哪个团队看；
4. `platforms`：确认使用的平台已经存在于 `platforms/`；
5. `simulation`：设置默认人数、上限和并发。

### 第三步：放商品 JSON

把商品文件放到：

```text
tenants/acme_home/products/
```

文件名就是商品 id，例如：

```text
tenants/acme_home/products/coffee-maker.json
```

商品 id 只能用小写字母、数字和连字符。文件里的 `product_id` 也必须写 `coffee-maker`。

### 第四步：运行检查

在 `market-sim/` 目录下运行：

```powershell
python -m market_sim check --tenant acme_home
```

成功时会看到类似：

```text
租户：演示公司（demo_company）
平台：amazon_us
商品：pulppal-juicer
全部通过校验
```

失败时程序会用中文指出哪个文件、哪个字段有问题。例如价格写成了文字：

```text
商品资料有误：tenants\demo_company\products\pulppal-juicer.json
- search_card.price_usd：类型不对，实际是 '便宜'
```

看到这种报错，就打开对应文件，找到对应字段修改，然后再跑一次。

## 3. 常见报错怎么改

| 报错里出现 | 常见原因 | 怎么改 |
|---|---|---|
| `找不到平台 'amazon_xx'` | 租户写了平台，但 `platforms/amazon_xx.yaml` 不存在 | 检查平台 id 拼写，或新增平台文件 |
| `tenant_id` | 文件夹名和文件里的 `tenant_id` 不一致 | 两边改成完全一致 |
| `product_id` | 文件名和文件里的 `product_id` 不一致 | 两边改成完全一致 |
| `search_card.price_usd` | 价格写成了文字、负数或 0 | 改成大于 0 的数字，例如 `39.99` |
| `search_card.rating` | 评分超过 5 或小于 0 | 改成 0 到 5 之间的数字 |
| `name` | 商品中文名缺失或为空 | 补上 `name` |
| `persona_dimensions` / 某个维度名 | 人群比例加起来不是 1 | 调整比例，使总和为 1 |
| `环节 id 重复` | `stages` 里两个环节用了同一个 id | 给每个环节一个唯一 id |
| `other` | 顾虑分类表缺少 `other` | 在 `concern_topics` 里补回 `other` |
| `internal` | 某个环节的 `product_fields` 泄露了内部信息 | 从 `product_fields` 删除 `internal` |
| 缺少某个分块 | 平台环节要求展示它，但商品 JSON 没有这个分块 | 给商品补上对应分块，或检查平台配置是否写错 |

## 4. 为什么商品资料要按环节分块？

真实买家不是一开始就能看到所有信息。通常他会这样逛：

1. 先在搜索结果里看到一张卡片；
2. 感兴趣才点进详情页；
3. 再往下看评价；
4. 再查配送和退货；
5. 最后才到结账价格。

所以商品资料也按这些环节分块。这样模拟买家在“评价区”时，只能看到评价，不能提前看到退货政策。这样更接近真实购物过程，也能判断买家到底在哪一步流失。

## 5. 为什么 `internal` 永远不给买家看？

`internal` 放的是公司内部信息，例如进货成本、供应商、上线目标。真实买家在平台上看不到这些内容；如果模拟买家看到了，他的判断就会被污染。例如他知道进货成本很低，可能会故意质疑定价，但真实买家并不知道成本。

所以平台规则明确禁止任何环节的 `product_fields` 包含 `internal`。这不是多此一举，而是在保护模拟结果的真实性。

## 6. 为什么程序先检查 id 格式再读文件？

这是安全要求。假设有人把商品 id 写成：

```text
../../test_company_b/products/desk-lamp
```

如果程序直接拿它拼路径，就可能读出另一家公司的商品文件。 program 会先检查 id：只允许小写字母、数字和规定符号；一旦出现 `/`、`\`、`..`、空格或大写字母，就立刻报错，**不会碰文件系统**。

这就是“先检查 id 格式再读文件”的原因：把危险输入挡在门外，而不是读完了再补救。

## 7. 密钥怎么放？

密钥不要写进 YAML、JSON 或代码里。本地开发放在 `.env`，服务器上可以放在密钥文件里。

程序支持两种方式，例如：

```text
DASHSCOPE_API_KEY=你的密钥
```

或者：

```text
DASHSCOPE_API_KEY_FILE=/run/secrets/dashscope
```

如果两种方式同时存在，程序优先读 `*_FILE`。如果文件路径写错或文件是空的，程序会直接报错，不会悄悄退回环境变量。这样部署时更容易发现“密钥文件根本没挂上”的问题，而不是误用了另一把旧密钥。

打印配置时，密钥会被打码，例如 `sk-abcdef123456` 会显示成 `sk-***`。
