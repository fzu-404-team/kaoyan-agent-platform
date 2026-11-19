import { test, expect, type Page } from '@playwright/test'
import { readFileSync } from 'node:fs'

// Shared with kaoyan-agent/tests/test_exam_priority.py: both sides must produce this ranking.
const sample = JSON.parse(readFileSync(new URL('./exam-priority-sample.json', import.meta.url), 'utf-8'))
const user = { id: 52, username: 'exam-priority', role: 'STUDENT', status: 1 }

async function setup(page: Page, points: unknown[]) {
  await page.addInitScript(value => {
    localStorage.setItem('token', 'exam-priority-token')
    localStorage.setItem('userInfo', JSON.stringify(value))
  }, user)
  await page.route('http://127.0.0.1:4173/api/**', async route => {
    const path = new URL(route.request().url()).pathname
    let data: unknown = { list: [], total: 0 }
    if (path.endsWith('/users/me')) data = user
    else if (path.endsWith('/learning/status')) data = { enabled: false }
    else if (path.endsWith('/stats/learning')) {
      data = { questionCount: 38, correctCount: 20, uniqueQuestions: 30, wrongCount: 6, accuracy: 0.53,
        from: '2026-10-20', to: '2026-11-18', daily: [], knowledgePoints: points }
    }
    await route.fulfill({ json: { code: 0, message: 'ok', data } })
  })
}

test('statistics page ranks review chapters with the same exam-priority rules as the agent', async ({ page }) => {
  await setup(page, sample.points)
  await page.goto('/stat')
  const card = page.getByTestId('exam-priority')
  await expect(card).toBeVisible()
  const items = card.getByTestId('exam-priority-item')
  await expect(items).toHaveCount(sample.expected.priorities.length)
  for (const [index, label] of (sample.expected.priorities as string[]).entries()) {
    await expect(items.nth(index)).toContainText(label)
  }
  await expect(items.first()).toContainText('区间作答 4 次，错 3 次 · 真题累计 220 分')
  // 2026-11-19 演示门槛为 1：作答 4 次不再标“样本不足”；门槛恢复为 5 时改回 toContainText。
  await expect(items.first()).not.toContainText('样本不足')
  await expect(card.getByTestId('exam-hot-chapter')).toHaveText(
    (sample.expected.untouchedHot as string[]).map(label => new RegExp(`^${label}（\\d+ 分）$`)))
  await expect(card).toContainText(`另有 ${sample.expected.unmapped.length} 个知识点未能对应到真题章节`)
  // Source reminder stays in code only.
  await expect(card).not.toContainText('第三方')
  await card.getByRole('link', { name: '查看真题分析' }).click()
  await expect(page).toHaveURL(/\/exam-analysis$/)
})

test('statistics page explains the empty state without inventing a ranking', async ({ page }) => {
  await setup(page, [])
  await page.goto('/stat')
  const card = page.getByTestId('exam-priority')
  await expect(card).toContainText('所选区间暂无有效作答')
  await expect(card.getByTestId('exam-priority-item')).toHaveCount(0)
  await expect(card.getByTestId('exam-hot-chapter')).toHaveCount(0)
})
