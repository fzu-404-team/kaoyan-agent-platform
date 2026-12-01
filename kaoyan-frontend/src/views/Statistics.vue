<template>
  <div class="page">
    <div class="page-head stat-head">
      <h2 class="page-title">学习统计</h2>
      <ExportButton :source="{ source: 'LEARNING_REPORT' }" label="导出学情报告" />
    </div>
    <!-- 学情报告单：一整张纸，按“一、二、三……”分节；各组件的卡片外壳在纸面上变成细线分隔 -->
    <article class="report" aria-label="学情报告单">
      <header class="report-head">
        <div><div class="report-label">学情报告单</div><h3 class="report-title">{{ userStore.userInfo?.username }} · 408 计算机学科专业基础</h3></div>
        <dl class="report-meta"><dt>作答区间</dt><dd>{{ stats?.from ?? '—' }} 至 {{ stats?.to ?? '—' }}</dd></dl>
      </header>
      <LearningEstimateCard />
      <LearningProfilePanel />
      <section class="card overview" aria-labelledby="overview-title">
        <h3 id="overview-title" class="rsec-h">作答概况<small>近 30 天（含今天，上海日期）有效已提交作答</small></h3>
        <div class="form-cells stats">
          <div><span>有效作答次数</span><b>{{ stats?.questionCount ?? 0 }}<small>次</small></b></div>
          <div><span>正确次数</span><b>{{ stats?.correctCount ?? 0 }}<small>次</small></b></div>
          <div><span>正确率</span><b>{{ stats?.questionCount && stats.accuracy != null ? Math.round(stats.accuracy * 100) : '—' }}<small v-if="stats?.questionCount">%</small></b></div>
          <div><span>错题标记</span><b>{{ stats?.wrongCount ?? 0 }}<small>道</small></b></div>
        </div>
        <p class="cells-note">去重题数：{{ stats?.uniqueQuestions ?? 0 }} 题（同一题多次作答只计一次）</p>
        <figure class="fig">
          <figcaption><b>图</b>每日有效作答次数</figcaption>
          <div ref="chartEl" class="trend" />
        </figure>
      </section>
      <ExamPriorityCard :points="stats?.knowledgePoints" />
      <footer class="report-foot">
        <b>注</b>
        <p>作答概况按有效提交次数计算；启用学情后，画像按去重独立证据计算，二者分母不同。</p>
      </footer>
    </article>
  </div>
</template>

<script setup lang="ts">
import ExportButton from '@/components/ExportButton.vue'
import LearningProfilePanel from '@/components/LearningProfilePanel.vue'
import LearningEstimateCard from '@/components/LearningEstimateCard.vue'
import ExamPriorityCard from '@/components/ExamPriorityCard.vue'
import { onMounted, onUnmounted, ref } from 'vue'
import echarts, { PAPER_THEME, type EChartsInstance } from '@/lib/echarts'
import { getLearningStat, type LearningStat } from '@/api/stat'
import { useAssistantPage } from '@/composables/assistant-page'
import { useUserStore } from '@/stores/user'
const userStore = useUserStore()
const stats = ref<LearningStat>()
const chartEl = ref<HTMLDivElement>()
let chart: EChartsInstance | undefined
async function load() {
  stats.value = await getLearningStat()
  if (!chartEl.value) return
  chart ??= echarts.init(chartEl.value, PAPER_THEME)
  // 图表配色跟随答题纸：钢笔蓝折线、细线网格
  chart.setOption({ tooltip: { trigger: 'axis' }, grid: { left: 40, right: 20, top: 20, bottom: 30 }, color: ['#2f4a7a'],
    textStyle: { color: '#5c574e' },
    xAxis: { type: 'category', data: stats.value.daily.map(day => day.statDate), axisLine: { lineStyle: { color: '#d8d1c2' } } },
    yAxis: { type: 'value', minInterval: 1, splitLine: { lineStyle: { color: '#ece7dc', type: 'dashed' } } },
    series: [{ name: '有效作答次数', type: 'line', symbolSize: 6, data: stats.value.daily.map(day => day.questionCount) }] })
}
useAssistantPage(() => ({ page: 'stat', from: stats.value?.from, to: stats.value?.to }), load)
const resize = () => chart?.resize()
onMounted(() => { void load(); window.addEventListener('resize', resize) })
onUnmounted(() => { chart?.dispose(); window.removeEventListener('resize', resize) })
</script>

<style scoped>
/* 学情报告单：纸面整张，分节编号用 CSS 计数器挂在各组件自己的标题上 */
.stat-head { display: flex; align-items: flex-end; gap: 16px; flex-wrap: wrap; }
.stat-head .page-title { margin-right: auto; }
/* 通用报告排版见 styles/report.scss；这里只把各组件的卡片外壳压平，并让它们的标题参与“一、二、三”编号 */
.report > :deep(.card), .report > .card {
  background: transparent; border: 0; border-radius: 0; box-shadow: none;
  margin: 0; padding: 22px 0 24px; border-bottom: 1px solid var(--rule);
}
.report :deep(.estimate > header h2), .report :deep(.profile-head h3), .report :deep(.exam-priority .head h3) {
  counter-increment: rsec;
  display: flex; align-items: baseline; gap: 12px; flex-wrap: wrap;
  font: 700 18px/1.3 var(--serif); margin: 0;
}
.report :deep(.estimate > header h2)::before, .report :deep(.profile-head h3)::before, .report :deep(.exam-priority .head h3)::before {
  content: counter(rsec, cjk-ideographic); color: var(--pen); font-size: 15px; min-width: 18px;
}
.cells-note { margin: 8px 0 0; font-size: 12px; color: var(--ink-3); }
.fig { margin-top: 18px; }
.trend { height: 300px; }
@media (max-width: 760px) {
  .trend { height: 240px; }
}
</style>
