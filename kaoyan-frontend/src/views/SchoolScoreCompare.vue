<template>
  <div class="page comparison-page">
    <router-link class="back" :to="{ name: 'schools' }">← 返回院校库</router-link>
    <h1>院校分数对比</h1>
    <p class="muted">用本次初试总分情景比较往年分数。各项成绩只用于当次试算。</p>
    <p v-if="checking" role="status">正在检查分数对比是否可用…</p>
    <p v-else-if="statusFailed" role="alert">
      加载失败。 <el-button size="small" @click="checkStatus">重试</el-button>
    </p>
    <el-empty v-else-if="!enabled" description="实验性分数对比尚未启用" />
    <template v-else>
      <form class="card filters" @submit.prevent="compare()">
        <fieldset>
          <legend>院校与考试科目</legend>
          <div class="fields">
            <label>考试组合
              <select v-model="filters.examCombo" required>
                <option value="" disabled>请选择</option>
                <option v-for="item in examCombinations" :key="item.code" :value="item.code">{{ item.label }}</option>
              </select>
            </label>
            <label>院校
              <select v-model.number="filters.schoolId">
                <option value="">全部院校</option>
                <option v-if="selectedSchoolMissing" :value="filters.schoolId">院校编号 {{ filters.schoolId }}</option>
                <option v-for="school in schools" :key="school.id" :value="school.id">{{ school.name }}</option>
              </select>
            </label>
            <label>地区
              <select v-model="filters.province">
                <option value="">全部地区</option>
                <option v-for="province in provinces" :key="province">{{ province }}</option>
              </select>
            </label>
            <label>专业代码
              <input v-model.trim="filters.majorCode" inputmode="numeric" maxlength="6" pattern="[0-9]{6}" placeholder="如 085404" />
            </label>
            <label>学位类型
              <select v-model="filters.degreeType">
                <option value="">全部学位类型</option>
                <option value="academic">学硕（081200）</option>
                <option value="professional">专硕（085404）</option>
              </select>
            </label>
          </div>
          <p v-if="optionsFailed" role="alert">院校与地区选项加载失败。 <el-button size="small" @click="loadSchools">重试</el-button></p>
        </fieldset>
        <fieldset>
          <legend>本次初试成绩</legend>
          <p class="muted compact">政治、英语或数学有缺项时，显示另外三科合计需达到的分数。</p>
          <div class="fields">
            <label>408 分数来源
              <select v-model="filters.scoreSource">
                <option value="ESTIMATE">本人系统估分（实验性）</option>
                <option value="MOCK">临时填写整卷模考分</option>
              </select>
            </label>
            <label v-if="filters.scoreSource === 'MOCK'">408 整卷模考分
              <input v-model.number="filters.mock408" type="number" min="0" max="150" step="0.01" required placeholder="0–150" />
            </label>
            <label v-for="subject in otherSubjects" :key="subject.key">{{ subject.name }}
              <input v-model.number="filters[subject.key]" type="number" min="0" :max="subject.max" step="0.01" :placeholder="`0–${subject.max}`" />
            </label>
          </div>
        </fieldset>
        <el-button type="primary" native-type="submit" :loading="busy">试算分差</el-button>
      </form>

      <p v-if="error" role="alert">{{ error }}</p>
      <p v-if="busy" role="status">正在比较往年分数…</p>
      <template v-if="result">
        <el-empty v-if="result.mode === 'DATA_UNAVAILABLE'" description="历史分数数据暂不可用" />
        <template v-else>
          <section class="card summary" aria-label="试算摘要">
            <p>{{ result.notice }}</p>
            <p v-if="result.score408">
              {{ result.scoreSource === 'MOCK' ? '本次 408 模考分' : '实验性 408 估分情景' }}
              <strong>{{ formatScoreRange(result.score408) }} 分</strong>
              <span v-if="result.totalScore"> · 初试总分 <strong>{{ formatScoreRange(result.totalScore) }} 分</strong></span>
            </p>
            <p v-if="result.estimate?.range">章节分值来自第三方考情统计，综合题换算未经整卷验证。<span v-if="result.estimate.lowCoverage">当前章节覆盖偏低。</span></p>
            <p v-if="result.mode === 'DIFFERENCE'">正分差表示高于该项历史统计值。</p>
            <p v-if="result.mode === 'OTHER_SUBJECTS_REQUIRED'">下方显示另外三科合计所需分数，满分 350。</p>
            <p v-if="result.mode === 'NO_408_SCORE'">
              本人独立作答样本不足，当前仅显示往年分数。
              <el-button link type="primary" @click="filters.scoreSource = 'MOCK'">填写整卷模考分</el-button>
            </p>
          </section>
          <el-empty v-if="!result.groups.length" description="没有符合当前筛选条件的历史分数" />
          <section v-for="group in result.groups" :key="group.id" class="card result-card">
            <header class="result-header">
              <h2><router-link :to="{ name: 'school-detail', params: { id: group.schoolId } }">{{ group.schoolName }}</router-link></h2>
              <span class="muted">{{ group.province || '地区未登记' }}</span>
            </header>
            <p v-if="group.possibleSamePool" class="muted">这些统计可能与其他专业共用录取池，人数不可相加。</p>
            <article v-for="item in group.items" :key="item.statistic.id" class="program">
              <h3>{{ item.statistic.majorName || '专业未登记' }} <span>{{ item.statistic.majorCode || '代码未登记' }}</span></h3>
              <p class="muted">
                {{ item.statistic.year }} 年 · {{ item.statistic.college || '学院未登记' }} · {{ item.statistic.examCombo }} ·
                {{ item.degreeType === 'academic' ? '学硕' : item.degreeType === 'professional' ? '专硕' : '学位类型待核实' }}
              </p>
              <p v-if="item.conflict" class="warning">统计值存在矛盾，当前仅展示原值。</p>
              <p v-if="item.smallSample" class="warning">录取样本少于 5 人，波动可能较大。</p>
              <dl class="metric-grid">
                <div v-for="metric in metrics" :key="metric.key">
                  <dt>{{ metric.label }}</dt>
                  <dd>{{ item.statistic[metric.score] ?? '未登记' }}<span v-if="item.statistic[metric.score] !== null"> 分</span></dd>
                  <dd v-if="item[metric.key]" class="comparison-value">{{ metricText(item[metric.key]!) }}</dd>
                  <dd v-if="item[metric.key]?.exceedsOtherSubjectsMaximum" class="warning">
                    {{ item[metric.key]!.range.lower > 350 ? '超出三科满分' : '部分情景超出三科满分' }}
                  </dd>
                </div>
              </dl>
              <p class="muted">平均 {{ item.statistic.avgScore ?? '未登记' }} · 最高 {{ item.statistic.maxScore ?? '未登记' }} · 公布录取 {{ item.statistic.admittedCount }} 人</p>
              <p v-if="item.statistic.flags.includes('SAME_SCORES_DIFFERENT_CODES')" class="muted">不同专业代码的分数相同，需核对适用范围。</p>
            </article>
          </section>
          <nav v-if="result.total > result.pageSize" class="pagination" aria-label="试算结果分页">
            <el-button :disabled="result.pageNum <= 1" @click="compare(result.pageNum - 1)">上一页</el-button>
            <span>第 {{ result.pageNum }} / {{ Math.ceil(result.total / result.pageSize) }} 页</span>
            <el-button :disabled="result.pageNum * result.pageSize >= result.total" @click="compare(result.pageNum + 1)">下一页</el-button>
          </nav>
        </template>
      </template>
    </template>
  </div>
</template>

<script setup lang="ts">
import { computed, onBeforeUnmount, reactive, ref, watch } from 'vue'
import { useRoute } from 'vue-router'
import { compareSchoolScores, type ComparisonMetric, type DegreeType, type ScoreComparisonResult, type ScoreSource } from '@/api/estimate'
import { searchSchools } from '@/api/school'
import { useEstimateAvailability } from '@/composables/estimate-availability'
import { useUserStore } from '@/stores/user'
import type { School } from '@/types/api'
import { formatScoreRange } from '@/utils/estimate-format'

const route = useRoute()
const user = useUserStore()
const { enabled, loading: checking, failed: statusFailed, load: checkStatus } = useEstimateAvailability()
const examCombinations = [11, 12, 13, 21, 22, 23].map(combo => {
  const english = combo < 20 ? '一' : '二'
  const math = ['一', '二', '三'][combo % 10 - 1]
  return { code: combo + '408', label: `${combo}408 · 英${english}数${math}` }
})
const otherSubjects = [
  { key: 'politics', name: '政治', max: 100 },
  { key: 'english', name: '英语', max: 100 },
  { key: 'math', name: '数学', max: 150 }
] as const
const metrics = [
  { key: 'retest', score: 'retestLine', label: '复试线' },
  { key: 'minimum', score: 'minScore', label: '录取最低分' },
  { key: 'median', score: 'medianScore', label: '录取中位分' }
] as const

function initialFilters() {
  const school = typeof route.query.schoolId === 'string' ? Number(route.query.schoolId) : 0
  return {
    examCombo: '', schoolId: (Number.isSafeInteger(school) && school > 0 ? school : '') as number | '',
    majorCode: '', province: '', degreeType: '' as DegreeType | '', scoreSource: 'ESTIMATE' as ScoreSource,
    mock408: '' as number | '', politics: '' as number | '', english: '' as number | '', math: '' as number | ''
  }
}
const filters = reactive(initialFilters())
const schools = ref<School[]>([])
const provinces = computed(() => [...new Set(schools.value.map(school => school.province).filter(Boolean))].sort())
const selectedSchoolMissing = computed(() => !!filters.schoolId && !schools.value.some(school => school.id === filters.schoolId))
const optionsFailed = ref(false)
const busy = ref(false)
const error = ref('')
const result = ref<ScoreComparisonResult>()
let active: AbortController | undefined
let optionRequest = 0

async function loadSchools() {
  const current = ++optionRequest
  optionsFailed.value = false
  try {
    const data = await searchSchools({})
    if (current === optionRequest && Array.isArray(data)) schools.value = data
  } catch {
    if (current === optionRequest) optionsFailed.value = true
  }
}

function clearResult() {
  active?.abort()
  result.value = undefined
  error.value = ''
  busy.value = false
}

async function compare(pageNum = 1) {
  clearResult()
  const controller = new AbortController()
  active = controller
  busy.value = true
  const score = (input: number | '') => input === '' ? undefined : input
  try {
    const data = await compareSchoolScores({
      examCombo: filters.examCombo,
      schoolId: filters.schoolId || undefined,
      majorCode: filters.majorCode || undefined,
      province: filters.province || undefined,
      degreeType: filters.degreeType || undefined,
      scoreSource: filters.scoreSource,
      mock408: filters.scoreSource === 'MOCK' ? score(filters.mock408) : undefined,
      politics: score(filters.politics), english: score(filters.english), math: score(filters.math),
      pageNum
    }, controller.signal)
    if (!controller.signal.aborted) result.value = data
  } catch {
    if (!controller.signal.aborted) error.value = '分数对比暂时无法加载，请重试。'
  } finally {
    if (!controller.signal.aborted) busy.value = false
  }
}

function metricText(metric: ComparisonMetric) {
  const isDifference = result.value?.mode === 'DIFFERENCE'
  return `${isDifference ? '分差' : '三科需'} ${formatScoreRange(metric.range, isDifference)} 分`
}

watch(enabled, available => { if (available) void loadSchools() })
watch(filters, clearResult, { flush: 'sync' })
watch([() => route.query.schoolId, () => user.token], () => {
  optionRequest++
  Object.assign(filters, initialFilters())
  clearResult()
})
onBeforeUnmount(() => { optionRequest++; active?.abort() })
</script>

<style scoped>
.comparison-page { max-width: 1000px; }
h1 { margin: 12px 0 0; }
h2 { margin: 0; font-size: 18px; }
h3 { margin: 0; font-size: 16px; }
h3 span { font-size: 13px; font-weight: 400; color: var(--c-ink-2); }
.muted { color: var(--c-ink-2); font-size: 14px; }
.warning { color: var(--el-color-warning-dark-2); }
.compact { margin: 0 0 12px; }
.filters, .summary, .result-card { padding: 20px; margin: 16px 0; }
fieldset { min-width: 0; border: 0; padding: 0; margin: 0 0 24px; }
legend { font-weight: 600; margin-bottom: 10px; padding: 0; }
.fields { display: grid; grid-template-columns: repeat(auto-fit, minmax(min(175px, 100%), 1fr)); gap: 12px; }
label { display: grid; gap: 6px; min-width: 0; font-size: 14px; }
select, input { min-width: 0; width: 100%; height: 36px; padding: 0 8px; border: 1px solid var(--rule); border-radius: 4px; color: inherit; background: var(--field); font: inherit; }
select:focus-visible, input:focus-visible { outline: 2px solid var(--pen); outline-offset: 1px; }
.summary p:first-child { margin-top: 0; }
.summary p:last-child { margin-bottom: 0; }
.result-header { display: flex; align-items: baseline; flex-wrap: wrap; gap: 4px 12px; }
.program { padding-top: 14px; border-top: 1px solid var(--c-line); margin-top: 14px; }
.program p { margin: 6px 0; }
.metric-grid { display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: 8px; margin: 12px 0; }
.metric-grid div { padding: 10px 12px; border: 1px solid var(--rule); border-radius: 3px; background: var(--paper); font-size: 13px; }
.metric-grid dt { color: var(--ink-3); font-size: 12px; }
.metric-grid dd { font-family: var(--serif); font-size: 15px; }
.metric-grid dd { margin: 5px 0 0; overflow-wrap: anywhere; }
.comparison-value { font-weight: 600; }
.pagination { display: flex; justify-content: center; align-items: center; gap: 8px; }
</style>
