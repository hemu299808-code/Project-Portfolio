// 端到端验收测试（仓库主人编写，开发者不得修改）。
// 每个页面都在电脑宽度（desktop，1440）和手机宽度（mobile，390）各跑一遍：
//   1) 没有横向滚动条；2) 设计稿上的关键文字和数字都在；3) 没有报错；4) 存一张整页截图。
// 交互测试只在电脑宽度跑。
import { expect, test, type Page } from '@playwright/test'

const RUN = '/runs/pulppal-3'

// 收集页面报错：任何未捕获异常或 console.error 都算不通过（包括 React 的 key 警告）
function watchErrors(page: Page): string[] {
  const errors: string[] = []
  page.on('pageerror', (e) => errors.push(`pageerror: ${e.message}`))
  page.on('console', (m) => {
    if (m.type() === 'error') errors.push(`console.error: ${m.text()}`)
  })
  return errors
}

async function expectNoHorizontalOverflow(page: Page) {
  const { scrollWidth, clientWidth } = await page.evaluate(() => ({
    scrollWidth: document.documentElement.scrollWidth,
    clientWidth: document.documentElement.clientWidth,
  }))
  expect(scrollWidth, '页面出现了横向滚动条').toBeLessThanOrEqual(clientWidth)
}

// 页面主体必须放在 <main> 里；只在主体里找文字（手机宽度下侧边栏可能是收起的）
async function expectTexts(page: Page, texts: string[]) {
  const main = page.locator('main')
  for (const t of texts) await expect(main.getByText(t, { exact: false }).first(), `找不到文字：${t}`).toBeVisible()
}

async function screenshot(page: Page, name: string) {
  const width = page.viewportSize()!.width
  await page.screenshot({ path: `../docs/screenshots/f2/${name}-${width}.png`, fullPage: true })
}

test.describe('每个页面：关键内容 + 不横向溢出 + 无报错 + 截图', () => {
  test('总览 /runs/pulppal-3', async ({ page }) => {
    const errors = watchErrors(page)
    await page.goto(RUN)
    await expect(page.getByRole('heading', { name: '这款榨汁杯在美国亚马逊能卖吗？' })).toBeVisible()

    await expectTexts(page, [
      '亚马逊美国',
      '20 位模拟买家',
      '售价 $39.99',
      '12月20日 14:32 · 用时 6 分钟',
      '示例数据',
      '先解决漏液，再考虑降价',
      '模拟结果 ≠ 真实用户。',
    ])

    // 4 张关键数字卡片
    const kpis = page.getByTestId('kpi-card')
    await expect(kpis).toHaveCount(4)
    await expect(kpis.nth(0)).toContainText('模拟下单率')
    await expect(kpis.nth(0)).toContainText('15%')
    await expect(kpis.nth(0)).toContainText('20 位里有 3 位下单')
    await expect(kpis.nth(1)).toContainText('流失最多的环节')
    await expect(kpis.nth(1)).toContainText('评价区')
    await expect(kpis.nth(1)).toContainText('进来 11 位，走了 5 位（45%）')
    await expect(kpis.nth(2)).toContainText('平均购买意愿')
    await expect(kpis.nth(2)).toContainText('42')
    await expect(kpis.nth(2)).toContainText('下单的 3 位平均 72')
    await expect(kpis.nth(3)).toContainText('本次花费')
    await expect(kpis.nth(3)).toContainText('¥0.6')
    await expect(kpis.nth(3)).toContainText('约 4 万 token · 千问')

    // 漏斗：5 个环节 + 最后一行「下单」
    const rows = page.getByTestId('funnel-row')
    await expect(rows).toHaveCount(6)
    await expect(rows.nth(0)).toContainText('搜索结果')
    await expect(rows.nth(0)).toContainText('20 位看到')
    await expect(rows.nth(0)).toContainText('走了 4 位 · 主要原因：价格比同类贵')
    await expect(rows.nth(1)).toContainText('16 位进入')
    await expect(rows.nth(1)).toContainText('走了 5 位 · 主要原因：续航没写清')
    await expect(rows.nth(2)).toContainText('11 位进入')
    await expect(rows.nth(2)).toContainText('流失最多')
    await expect(rows.nth(2)).toContainText('走了 5 位 · 主要原因：漏液差评')
    await expect(rows.nth(3)).toContainText('走了 2 位 · 主要原因：保修只有 90 天')
    await expect(rows.nth(4)).toContainText('走了 1 位 · 主要原因：加税后比预期贵')
    await expect(rows.nth(5)).toContainText('下单')
    await expect(rows.nth(5)).toContainText('3 位')

    // 人群对比：百分比由前端用人数算出
    await expectTexts(page, ['按价格敏感度', '25% · 3/12', '0% · 0/8', '按购买目的', '15% · 2/13', '14% · 1/7', '按年龄', '22% · 2/9', '9% · 1/11'])

    // 顾虑表
    const concerns = page.getByTestId('concern-row')
    await expect(concerns).toHaveCount(5)
    for (const t of ['漏液', '9 / 20', '评价区', '高', '连着三条说漏液']) await expect(concerns.nth(0)).toContainText(t)
    await expect(concerns.nth(4)).toContainText('店铺太新')
    await expect(concerns.nth(4)).toContainText('4 / 20')
    await expect(concerns.nth(4)).toContainText('低')

    // 买家原声：3 张
    const quotes = page.getByTestId('quote-card')
    await expect(quotes).toHaveCount(3)
    await expect(quotes.nth(0)).toContainText('Emily R. · 34 岁')
    await expect(quotes.nth(0)).toContainText('奥斯汀 · 在评价区离开')
    await expect(quotes.nth(1)).toContainText('Marcus T.')
    await expect(quotes.nth(1)).toContainText('已下单')
    await expect(quotes.nth(2)).toContainText('坦帕 · 在搜索结果离开')

    await expectNoHorizontalOverflow(page)
    await screenshot(page, 'overview')
    expect(errors).toEqual([])
  })

  test('模拟买家 /runs/pulppal-3/buyers', async ({ page }) => {
    const errors = watchErrors(page)
    await page.goto(`${RUN}/buyers`)
    await expect(page.getByTestId('persona-item')).toHaveCount(20)
    await expectTexts(page, ['全部 20 位', '下单 3 位', '中途离开 17 位'])
    // 没有指定时，默认打开第一位
    const detail = page.getByTestId('persona-detail')
    await expect(detail).toContainText('Emily R.')
    await expect(detail).toContainText('最后的购买意愿')
    await expect(detail).toContainText('38 / 100')
    await expect(page.getByTestId('journey-step')).toHaveCount(5)

    await expectNoHorizontalOverflow(page)
    await screenshot(page, 'buyers')
    expect(errors).toEqual([])
  })

  test('建议报告 /runs/pulppal-3/report', async ({ page }) => {
    const errors = watchErrors(page)
    await page.goto(`${RUN}/report`)
    const cards = page.getByTestId('rec-card')
    await expect(cards).toHaveCount(3)
    for (const t of ['先做', '解决漏液，并让买家看到你解决了', '9 / 20 位提到', '评价区', '建议怎么做', '看这些买家 →'])
      await expect(cards.nth(0)).toContainText(t)
    await expect(cards.nth(1)).toContainText('其次')
    await expect(cards.nth(2)).toContainText('可考虑')

    const table = page.getByTestId('compare-table')
    await expect(table).toBeVisible()
    for (const t of ['原方案 $39.99', '降价 $29.99', '模拟下单率', '15%（3 位）', '30%（6 位）', '0 / 8', '3 / 8', '高 13'])
      await expect(table).toContainText(t)
    const leakRow = table.getByRole('row', { name: /提到漏液/ })
    await expect(leakRow).toContainText('9 位')
    await expect(leakRow).toContainText('没变')
    await expectTexts(page, ['如果把价格降到 $29.99 会怎样？', '降价治不了漏液', '方法与局限'])

    await expectNoHorizontalOverflow(page)
    await screenshot(page, 'report')
    expect(errors).toEqual([])
  })

  test('发起模拟 /new', async ({ page }) => {
    const errors = watchErrors(page)
    await page.goto('/new')
    await expect(page.getByLabel('你的问题')).toBeVisible()
    await page.getByRole('button', { name: '生成简报' }).click()
    await expect(page.getByTestId('brief')).toBeVisible()
    await expectNoHorizontalOverflow(page)
    await screenshot(page, 'new')
    expect(errors).toEqual([])
  })

  test('找不到的模拟 → 404 页', async ({ page }) => {
    await page.goto('/runs/does-not-exist')
    await expect(page.getByText('没找到这次模拟').first()).toBeVisible()
    await expectNoHorizontalOverflow(page)
    await page.getByRole('link', { name: '返回总览' }).click()
    await expect(page).toHaveURL(new RegExp(`${RUN}$`))
  })
})

test.describe('交互（电脑宽度）', () => {
  test.skip(({ viewport }) => (viewport?.width ?? 0) < 1000, '交互只在电脑宽度测')

  test('首页跳到总览；侧边栏', async ({ page }) => {
    await page.goto('/')
    await expect(page).toHaveURL(new RegExp(`${RUN}$`))
    await expect(page.getByText('market-sim', { exact: true }).first()).toBeVisible()
    await expect(page.getByText('演示公司 · 产品与运营').first()).toBeVisible()
    await page.getByRole('link', { name: /模拟买家/ }).first().click()
    await expect(page).toHaveURL(new RegExp(`${RUN}/buyers`))
    await page.getByRole('link', { name: '建议报告' }).first().click()
    await expect(page).toHaveURL(new RegExp(`${RUN}/report`))
    await page.getByRole('link', { name: '总览' }).first().click()
    await expect(page).toHaveURL(new RegExp(`${RUN}$`))
    // 最近运行里的对照实验，直接跳到报告的对照部分
    await page.getByRole('link', { name: /对照：改价 \$29\.99/ }).click()
    await expect(page).toHaveURL(new RegExp(`${RUN}/report#compare$`))
    await expect(page.locator('#compare')).toBeInViewport()
  })

  test('总览上的跳转链接', async ({ page }) => {
    await page.goto(RUN)
    await page.getByRole('link', { name: '看完整建议 →' }).click()
    await expect(page).toHaveURL(new RegExp(`${RUN}/report`))
    await page.goto(RUN)
    await page.getByRole('link', { name: '查看全部 20 位 →' }).click()
    await expect(page).toHaveURL(new RegExp(`${RUN}/buyers`))
  })

  test('还没接后端的按钮是灰的，并说明原因', async ({ page }) => {
    for (const url of [RUN, `${RUN}/report`]) {
      await page.goto(url)
      for (const name of ['导出 Markdown', '发送到飞书']) {
        const btn = page.getByRole('button', { name })
        await expect(btn).toBeDisabled()
        await expect(btn).toHaveAttribute('title', '接入后端后可用')
      }
    }
  })

  test('买家筛选、点选、浏览路径', async ({ page }) => {
    await page.goto(`${RUN}/buyers`)
    const items = page.getByTestId('persona-item')
    await expect(items).toHaveCount(20)

    const buy = page.getByRole('button', { name: '下单 3 位' })
    await buy.click()
    await expect(buy).toHaveAttribute('aria-pressed', 'true')
    await expect(items).toHaveCount(3)
    await page.getByRole('button', { name: '中途离开 17 位' }).click()
    await expect(items).toHaveCount(17)
    await page.getByRole('button', { name: '全部 20 位' }).click()
    await expect(items).toHaveCount(20)

    await items.filter({ hasText: 'David L.' }).click()
    await expect(page).toHaveURL(/persona=P06/)
    await expect(page.getByTestId('persona-detail')).toContainText('David L.')
    await expect(page.getByTestId('persona-detail')).toContainText('已下单')

    // 直接用链接打开某一位：Emily 在第 3 步评价区离开
    await page.goto(`${RUN}/buyers?persona=P01`)
    const steps = page.getByTestId('journey-step')
    await expect(steps).toHaveCount(5)
    await expect(steps.nth(2)).toContainText('评价区')
    await expect(steps.nth(2)).toContainText('在这里离开')
    await expect(steps.nth(2)).toContainText('漏液')
    await expect(steps.nth(3)).toContainText('没有走到这一步')
    await expect(steps.nth(4)).toContainText('没有走到这一步')
  })

  test('只看某条建议相关的买家', async ({ page }) => {
    await page.goto(`${RUN}/buyers?ids=P01,P03`)
    await expect(page.getByTestId('persona-item')).toHaveCount(2)
    await expect(page.getByText('只显示与该建议相关的 2 位').first()).toBeVisible()
    await page.getByRole('button', { name: '显示全部' }).click()
    await expect(page.getByTestId('persona-item')).toHaveCount(20)
  })

  test('报告：切换产品篇/运营篇，跳到相关买家', async ({ page }) => {
    await page.goto(`${RUN}/report`)
    await page.getByRole('tab', { name: '运营篇 · 给运营' }).click()
    await expect(page).toHaveURL(/tab=ops/)
    await expect(page.getByRole('tab', { name: '运营篇 · 给运营' })).toHaveAttribute('aria-selected', 'true')
    await expect(page.getByTestId('rec-card').nth(0)).toContainText('13 / 20 位提到')
    await page.reload()
    await expect(page.getByRole('tab', { name: '运营篇 · 给运营' })).toHaveAttribute('aria-selected', 'true')

    await page.getByRole('tab', { name: '产品篇 · 给产品' }).click()
    await page.getByTestId('rec-card').nth(0).getByRole('link', { name: '看这些买家 →' }).click()
    await expect(page).toHaveURL(/\/buyers\?ids=/)
    await expect(page.getByTestId('persona-item')).toHaveCount(9)
  })

  test('报告链接带 #compare 时，自动滚到对照实验', async ({ page }) => {
    await page.goto(`${RUN}/report#compare`)
    await expect(page.getByTestId('compare-table')).toBeVisible()
    await expect(page.locator('#compare')).toBeInViewport()
  })

  test('发起模拟：生成简报、选人数、预估花费、开始', async ({ page }) => {
    await page.goto('/new')
    await expect(page.getByTestId('brief')).toHaveCount(0)
    await page.getByRole('button', { name: '生成简报' }).click()
    await expect(page.getByRole('button', { name: '生成中…' })).toBeDisabled()
    const brief = page.getByTestId('brief')
    await expect(brief).toBeVisible()
    for (const t of ['PulpPal 便携榨汁杯', '售价 $39.99', '亚马逊美国', '买家在哪一步离开，为什么？', '降到 $29.99 能挽回多少人？'])
      await expect(brief).toContainText(t)

    const n20 = page.getByRole('button', { name: '20 位（推荐）' })
    await expect(n20).toHaveAttribute('aria-pressed', 'true')
    const compare = page.getByLabel('同时做一组对照实验')
    await expect(compare).toBeChecked()
    const est = page.getByTestId('estimate')
    await expect(est).toHaveText('¥1.2 · 约 12 分钟')

    await page.getByRole('button', { name: '10 位' }).click()
    await expect(page.getByRole('button', { name: '10 位' })).toHaveAttribute('aria-pressed', 'true')
    await expect(n20).toHaveAttribute('aria-pressed', 'false')
    await expect(est).toHaveText('¥0.6 · 约 6 分钟')
    await compare.click()
    await expect(compare).not.toBeChecked()
    await expect(est).toHaveText('¥0.3 · 约 3 分钟')
    await page.getByRole('button', { name: '50 位' }).click()
    await expect(est).toHaveText('¥1.5 · 约 15 分钟')
    await compare.click()
    await expect(est).toHaveText('¥3 · 约 30 分钟')

    await page.getByRole('button', { name: '开始模拟' }).click()
    await expect(page).toHaveURL(new RegExp(`${RUN}$`))
  })
})
