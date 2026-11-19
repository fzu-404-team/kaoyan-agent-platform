import { expect, test } from '@playwright/test'

const student = { id: 1, username: 'estimate-test', role: 'STUDENT', status: 1 }
const school = { id: 21, name: '测试大学', province: '广东', level: null }
const statistic = {
  id: 12, year: 2026, college: '计算机学院', majorCode: '085404', majorName: '计算机技术',
  examCombo: '22408', retestLine: null, minScore: 300, medianScore: 345, avgScore: null, maxScore: 402,
  admittedCount: 20, flags: []
}
const notice = '用户提供数据，经用户审核批准，非学校官网原文，待核实。'
const score = {
  version: 'estimate-v1', dataVersion: 'test-config', asOf: '2026-11-18T18:00:00',
  latestEvidenceAt: '2026-11-18T10:00:00', coverage: 0.1, lowCoverage: true,
  range: { lower: 10, upper: 145 }, point: null
}

test.beforeEach(async ({ page }) => {
  await page.addInitScript(value => {
    localStorage.setItem('token', 'estimate-test-token')
    localStorage.setItem('userInfo', JSON.stringify(value))
  }, student)
  await page.route('**/api/**', route => {
    const path = new URL(route.request().url()).pathname
    const fixtures: Record<string, unknown> = {
      '/api/learning/estimate/status': { enabled: true },
      '/api/learning/status': { enabled: false },
      '/api/schools': [school],
      '/api/schools/options': { provinces: ['广东'], majorNames: ['计算机技术'] },
      '/api/schools/21': { school, details: [], scoreStatistics: [statistic] },
      '/api/stats/learning': { from: '2026-10-20', to: '2026-11-18', daily: [], knowledgePoints: [] }
    }
    return route.fulfill({ json: { code: 0, data: fixtures[path] ?? null } })
  })
})

test('list opens cross-school comparison and detail preselects its school', async ({ page }) => {
  await page.goto('/schools')
  await page.getByRole('button', { name: '分数对比', exact: true }).click()
  await expect(page.getByRole('heading', { name: '院校分数对比' })).toBeVisible()
  await expect(page.getByRole('combobox', { name: '院校', exact: true })).toHaveValue('')

  await page.goto('/schools/21')
  await page.getByRole('button', { name: '分数对比', exact: true }).click()
  await expect(page).toHaveURL(/schoolId=21$/)
  const schoolSelect = page.getByRole('combobox', { name: '院校', exact: true })
  await expect(schoolSelect).toHaveValue('21')
  await expect(schoolSelect.locator('option:checked')).toHaveText('测试大学')
})

test('manual 408 changes between signed total gap and the required sum for three subjects', async ({ page }) => {
  await page.route('**/api/schools/score-comparisons', route => {
    const input = route.request().postDataJSON()
    expect(input).toMatchObject({ examCombo: '22408', schoolId: 21, scoreSource: 'MOCK', mock408: 100 })
    const complete = input.math !== undefined
    const point = (value: number) => ({ lower: value, upper: value })
    return route.fulfill({ json: { code: 0, data: {
      mode: complete ? 'DIFFERENCE' : 'OTHER_SUBJECTS_REQUIRED', scoreSource: 'MOCK', score408: point(100),
      totalScore: complete ? point(340) : null, estimate: null, notice, total: 1, pageNum: 1, pageSize: 20,
      groups: [{ id: 12, schoolId: 21, schoolName: school.name, province: school.province, possibleSamePool: false,
        items: [{ statistic, degreeType: 'professional', conflict: false, smallSample: false, retest: null,
          minimum: { range: point(complete ? 40 : 200), exceedsOtherSubjectsMaximum: false },
          median: { range: point(complete ? -5 : 245), exceedsOtherSubjectsMaximum: false } }] }]
    } } })
  })
  await page.goto('/schools/score-compare?schoolId=21')
  await page.getByLabel('考试组合').selectOption('22408')
  await page.getByLabel('408 分数来源').selectOption('MOCK')
  await page.getByLabel('408 整卷模考分').fill('100')
  await page.getByLabel('政治', { exact: true }).fill('70')
  await page.getByLabel('英语', { exact: true }).fill('70')
  await page.getByRole('button', { name: '试算分差' }).click()
  await expect(page.getByText('三科需 245 分')).toBeVisible()
  await page.getByLabel('数学', { exact: true }).fill('100')
  await page.getByRole('button', { name: '试算分差' }).click()
  await expect(page.getByText('分差 +40 分')).toBeVisible()
  await expect(page.getByText('分差 -5 分')).toBeVisible()
  await expect(page.getByText('非学校官网原文', { exact: false })).toBeVisible()
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(await page.evaluate(() => window.innerWidth))
})

test('learning statistics shows range and inventory limits for partial coverage', async ({ page }) => {
  await page.route('**/api/learning/estimate?*', route => {
    const count = Number(new URL(route.request().url()).searchParams.get('questionCount'))
    return route.fulfill({ json: { code: 0, data: { score, requestedQuestions: count, unallocatedQuestions: count - 2,
      chapters: [{ subject: '操作系统', chapter: '进程管理', weight: 14.81, independentSamples: 1, weightedSamples: 0.5,
        covered: false, availableQuestions: 2, recommendedQuestions: 2, inventoryLimit: true }] } } })
  })
  await page.goto('/stat')
  await expect(page.getByRole('heading', { name: '408 估分情景' })).toBeVisible()
  await expect(page.getByText('10 ～ 145 分')).toBeVisible()
  await expect(page.getByText('每章加权样本量需达到 1', { exact: false })).toBeVisible()
  await expect(page.getByText('单点估计')).toHaveCount(0)
  await expect(page.getByText('剩余 48 题未分配', { exact: false })).toBeVisible()
  await page.getByLabel('计划题量').fill('20')
  await page.getByRole('button', { name: '更新练习建议' }).click()
  await expect(page.getByText('剩余 18 题未分配', { exact: false })).toBeVisible()
})

test('disabled feature hides the list entry and explains a direct route', async ({ page }) => {
  await page.route('**/api/learning/estimate/status', route => route.fulfill({ json: { code: 0, data: { enabled: false } } }))
  await page.goto('/schools')
  await expect(page.getByText('测试大学')).toBeVisible()
  await expect(page.getByRole('button', { name: '分数对比', exact: true })).toHaveCount(0)
  await page.goto('/schools/score-compare')
  await expect(page.getByText('实验性分数对比尚未启用')).toBeVisible()
})
