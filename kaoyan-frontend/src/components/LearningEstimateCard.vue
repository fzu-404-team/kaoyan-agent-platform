<template>
  <section v-if="enabled" class="card estimate" aria-labelledby="estimate-title">
    <header>
      <div>
        <h2 id="estimate-title">408 估分情景</h2>
        <p>实验性结果。章节分值来自第三方考情统计，综合题换算未经整卷验证。</p>
      </div>
      <router-link :to="{ name: 'school-score-compare' }">对比院校往年分数 →</router-link>
    </header>
    <p v-if="error" role="alert">{{ error }}</p>
    <p v-if="loading" role="status">正在计算估分与练习建议…</p>
    <template v-if="result">
      <div class="metrics">
        <div><span>章节覆盖</span><strong>{{ coverageLabel }}</strong></div>
        <div><span>估分情景范围</span><strong>{{ result.score.range ? formatScoreRange(result.score.range) + ' 分' : '样本不足' }}</strong></div>
        <div v-if="result.score.point != null"><span>单点估计</span><strong>{{ result.score.point.toFixed(1) }} 分</strong></div>
      </div>
      <p v-if="result.score.lowCoverage">当前覆盖偏低。每章加权样本量需达到 {{ minimumWeightedSamples }}，近期独立作答权重更高。</p>
      <p v-if="result.score.range && result.score.point == null">情景范围把未达标章节按零分到章满分计入。</p>
      <p v-if="uncovered.length"><strong>优先补练</strong> {{ uncovered.map(chapter => chapter.chapter).join('、') }}</p>
    </template>
    <form class="plan" @submit.prevent="load">
      <label for="estimate-question-count">计划题量</label>
      <input id="estimate-question-count" v-model.number="questionCount" type="number" min="1" max="200" step="1" required />
      <el-button native-type="submit" :loading="loading">更新练习建议</el-button>
    </form>
    <template v-if="result">
      <p>本次建议 {{ result.requestedQuestions - result.unallocatedQuestions }} 题<span v-if="result.unallocatedQuestions">，可练新题不足，剩余 {{ result.unallocatedQuestions }} 题未分配</span>。</p>
      <ul v-if="assigned.length" class="chapters">
        <li v-for="chapter in assigned" :key="chapter.subject + chapter.chapter">
          <div>{{ chapter.chapter }} <small>{{ chapter.subject }}</small></div>
          <span>{{ chapter.recommendedQuestions }} 题<span v-if="chapter.inventoryLimit"> · 已达新题上限</span></span>
        </li>
      </ul>
      <p v-if="emptyUncovered.length">暂无新题的未达标章节为 {{ emptyUncovered.map(chapter => chapter.chapter).join('、') }}。</p>
    </template>
  </section>
</template>

<script setup lang="ts">
import { computed, onBeforeUnmount, ref, watch } from 'vue'
import { getLearningEstimate, type LearningEstimateResult } from '@/api/estimate'
import { useEstimateAvailability } from '@/composables/estimate-availability'
import { formatScoreRange } from '@/utils/estimate-format'
import estimateRules from '../../../config/estimate-v1.json'

const { minimumWeightedSamples } = estimateRules
const { enabled } = useEstimateAvailability()
const questionCount = ref(50)
const result = ref<LearningEstimateResult>()
const loading = ref(false)
const error = ref('')
const assigned = computed(() => result.value?.chapters.filter(chapter => chapter.recommendedQuestions > 0) ?? [])
const uncovered = computed(() => result.value?.chapters.filter(chapter => !chapter.covered).slice(0, 5) ?? [])
const emptyUncovered = computed(() => result.value?.chapters.filter(chapter => !chapter.covered && !chapter.availableQuestions) ?? [])
const coverageLabel = computed(() => {
  const coverage = result.value?.score.coverage ?? 0
  return coverage === 1 ? '100%' : `${Math.min(99.9, coverage * 100).toFixed(1)}%`
})
let active: AbortController | undefined

async function load() {
  active?.abort()
  const controller = new AbortController()
  active = controller
  loading.value = true
  result.value = undefined
  error.value = ''
  try {
    const data = await getLearningEstimate(questionCount.value, controller.signal)
    if (!controller.signal.aborted) result.value = data
  } catch {
    if (!controller.signal.aborted) error.value = '估分暂时无法加载，请重试。'
  } finally {
    if (!controller.signal.aborted) loading.value = false
  }
}

watch(enabled, allowed => {
  if (allowed) void load()
  else {
    active?.abort()
    result.value = undefined
    questionCount.value = 50
  }
}, { flush: 'sync' })
onBeforeUnmount(() => active?.abort())
</script>

<style scoped>
.estimate { margin-bottom: 24px; padding: 20px; }
header, .plan { display: flex; align-items: center; flex-wrap: wrap; gap: 12px; }
header { justify-content: space-between; }
h2 { margin: 0; font-size: 18px; }
p { color: var(--c-ink-2); font-size: 14px; }
header p { margin-bottom: 0; }
.metrics { display: flex; flex-wrap: wrap; gap: 14px 30px; margin-top: 18px; }
.metrics > div { display: grid; gap: 4px; }
.metrics span, small { color: var(--c-ink-2); }
.metrics strong { font-size: 20px; }
.plan { margin-top: 18px; }
input { width: 78px; height: 32px; padding: 0 8px; border: 1px solid var(--el-border-color); border-radius: 4px; color: inherit; background: var(--el-bg-color); }
.chapters { display: grid; grid-template-columns: repeat(auto-fit, minmax(min(245px, 100%), 1fr)); gap: 8px; padding: 0; }
.chapters li { display: flex; flex-wrap: wrap; justify-content: space-between; gap: 4px 10px; padding: 8px; background: var(--el-fill-color-light); border-radius: 6px; font-size: 14px; }
.chapters small { margin-left: 4px; }
</style>
