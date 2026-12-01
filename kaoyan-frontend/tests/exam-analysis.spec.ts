import { test, expect, type Page } from '@playwright/test'

const user = { id: 51, username: 'exam-analysis', role: 'STUDENT', status: 1 }

async function setup(page: Page) {
  await page.addInitScript(value => {
    localStorage.setItem('token', 'exam-analysis-token')
    localStorage.setItem('userInfo', JSON.stringify(value))
  }, user)
  const apiPaths: string[] = []
  await page.route('http://127.0.0.1:4173/api/**', async route => {
    const path = new URL(route.request().url()).pathname
    apiPaths.push(path)
    const data = path.endsWith('/users/me') ? user : { list: [], total: 0 }
    await route.fulfill({ json: { code: 0, message: 'ok', data } })
  })
  return apiPaths
}

test('exam analysis renders five tabs from bundled statistics without a visible source notice', async ({ page }) => {
  const apiPaths = await setup(page)
  await page.goto('/exam-analysis')

  await expect(page.locator('.kpi-num').first()).toHaveText('846题')
  await expect(page.getByTestId('chart-subject-trend').locator('canvas')).toHaveCount(1)
  await expect(page.getByTestId('chart-subject-share').locator('canvas')).toHaveCount(1)
  await expect(page.getByRole('cell', { name: '虚拟内存管理' })).toBeVisible()
  // Source and data-quality notes live in code comments only; nothing is rendered on the page.
  await expect(page.getByText('口径未公开')).toHaveCount(0)
  await expect(page.locator('a[href*="408os.cn"]')).toHaveCount(0)

  await page.getByRole('tab', { name: '知识点分析' }).click()
  await expect(page.getByTestId('chart-point-rank').locator('canvas')).toHaveCount(1)

  await page.getByRole('tab', { name: '章节分析' }).click()
  await expect(page.getByTestId('chapter-card')).toHaveCount(27)
  const sortCard = page.getByTestId('chapter-card').filter({ hasText: '排序' }).first()
  await expect(sortCard).toContainText('高频必考')
  await expect(sortCard).toContainText('近年上升')
  const stringCard = page.getByTestId('chapter-card').filter({ has: page.getByText('串', { exact: true }) })
  await expect(stringCard).toContainText('间歇考察')

  await page.getByRole('tab', { name: '科目专项' }).click()
  await page.getByRole('radio', { name: '操作系统' }).click({ force: true })
  await expect(page.getByText('操作系统 TOP10 知识点')).toBeVisible()
  await expect(page.locator('.rank-list li').first()).toContainText('虚拟内存管理')

  await page.getByRole('tab', { name: '大纲分析' }).click()
  await expect(page.getByText('红黑树（数据结构）')).toBeVisible()
  await expect(page.getByTestId('intermittent-row')).toHaveCount(6)

  // Pure frontend display: no exam-analysis API is called.
  expect(apiPaths.filter(path => path.includes('exam'))).toEqual([])
  const overflow = await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth)
  expect(overflow).toBeLessThanOrEqual(1)
})
