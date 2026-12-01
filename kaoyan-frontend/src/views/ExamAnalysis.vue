<!--
  数据来源提醒（仅在代码中保留，页面不显示，2026-11-18 用户决定）：
  - 数值来自 408os.cn 登录后“真题分析”页的第三方统计（config/exam-analysis-408.json 的 source），
    未取得权利人授权，仅用于非商用课堂演示；不含题目、答案、解析或原站文案。
  - 原站口径未公开且各层合计不一致（见 config/exam-analysis-408.json 的 dataQuality）：章节逐年合计不等于150，
    科目、章节、总分三级合计互不相等。只宜比较相对高低，不能当作逐题核实的精确分值，
    也不能用于估分、录取判断或学情蓝图权重。
    例外（2026-11-19 用户决定）：估分蓝图在科目内部按章节累计分的相对高低分配权重，
    科目之间仍按大纲分值，见搭建文档“四科408估分蓝图发布契约（2026-11-19）”。
  - 趋势标签按 TREND_RULES（本项目自定规则）计算，并非原站结论。
-->
<template>
  <div class="page exam-analysis">
    <div class="page-head">
      <h2 class="page-title">408 真题考情</h2>
      <p class="page-sub">{{ data.years[0] }}—{{ data.years[data.years.length - 1] }} 共 {{ data.years.length }} 年 · 按科目、章节、知识点查看历年考情</p>
    </div>

    <!-- 考情手册：左侧编号目录，右侧一页手册；图表按“图 1、图 2”编号，不再一图一卡 -->
    <div class="manual">
      <nav class="toc" role="tablist" aria-label="考情手册目录" @keydown="onTocKey">
        <div class="toc-label">目录</div>
        <button
          v-for="(tab, index) in TABS" :key="tab.name" :id="`exam-tab-${tab.name}`" type="button" role="tab"
          :aria-selected="activeTab === tab.name" :aria-controls="`exam-panel-${tab.name}`" :tabindex="activeTab === tab.name ? 0 : -1"
          @click="activeTab = tab.name"
        ><span aria-hidden="true">{{ CN_NUM[index] }}</span>{{ tab.label }}</button>
      </nav>

      <article :id="`exam-panel-${activeTab}`" class="report manual-body" role="tabpanel" :aria-labelledby="`exam-tab-${activeTab}`">
        <div class="form-cells">
          <div><span>总题量</span><b class="kpi-num">{{ data.summary.totalQuestions }}<small>题</small></b></div>
          <div><span>收录知识点 · 实际考察 {{ data.summary.testedKnowledgePoints }} 个</span><b>{{ data.summary.totalKnowledgePoints }}<small>个</small></b></div>
          <div><span>高频知识点 · 考察 ≥10 年</span><b>{{ data.knowledgePointTiers.high.length }}<small>个</small></b></div>
          <div><span>近年上升章节 · 共 {{ trends.length }} 章</span><b>{{ risingCount }}<small>章</small></b></div>
        </div>

        <!-- 大盘总览 -->
        <section v-if="activeTab === 'overview'" class="rsec">
          <h3 class="rsec-h">大盘总览<small>{{ data.years[0] }}—{{ data.years[data.years.length - 1] }} 共 {{ data.years.length }} 年</small></h3>
          <div class="fig-row">
            <ChartFrame class="fig" title="各科目历年分值趋势" subtitle="单位：分；由章节逐年分值相加得到" :option="subjectTrendOption" :height="300" test-id="chart-subject-trend" />
            <ChartFrame class="fig" title="科目分值占比" subtitle="按章节分值合计计算" :option="subjectShareOption" :height="300" test-id="chart-subject-share" />
          </div>
          <figure class="fig fig-sep">
            <figcaption><b>表 1</b>高频知识点 TOP15<small>按分值排序</small></figcaption>
            <el-table :data="top15" size="small">
              <el-table-column type="index" label="排名" width="64" />
              <el-table-column prop="name" label="知识点" min-width="160" />
              <el-table-column label="科目" min-width="120"><template #default="{ row }"><span class="subj-dot" :style="{ background: subjectColor(row.subject) }" />{{ row.subject }}</template></el-table-column>
              <el-table-column prop="questions" label="题量" width="80" align="right" />
              <el-table-column prop="score" label="分值" width="80" align="right" />
              <el-table-column label="考察年数" width="100" align="right"><template #default="{ row }">{{ row.yearCount }} 年</template></el-table-column>
            </el-table>
          </figure>
        </section>

        <!-- 知识点分析 -->
        <section v-else-if="activeTab === 'points'" class="rsec">
          <h3 class="rsec-h">知识点分析<small>共 {{ data.summary.totalKnowledgePoints }} 个知识点</small></h3>
          <dl class="tier-line">
            <div v-for="key in tierKeys" :key="key"><dt>{{ TIER_META[key].label }}<small>{{ TIER_META[key].rule }}</small></dt><dd>{{ data.knowledgePointTiers[key].length }}</dd></div>
          </dl>
          <ChartFrame class="fig" title="知识点分值排行 TOP30" subtitle="颜色区分科目，可按科目筛选" :option="pointRankOption" :height="720" test-id="chart-point-rank">
            <template #actions>
              <el-checkbox-group v-model="pointSubjects" size="small" class="chip-group">
                <el-checkbox-button v-for="subject in data.subjects" :key="subject" :value="subject">{{ subject }}</el-checkbox-button>
              </el-checkbox-group>
            </template>
          </ChartFrame>
          <div class="fig-row even fig-sep">
            <ChartFrame class="fig" title="各科目已考察知识点数量" :option="pointCountOption" :height="260" />
            <ChartFrame class="fig" title="各科目知识点平均分值" subtitle="知识点累计分值的平均数" :option="pointAverageOption" :height="260" />
          </div>
        </section>

        <!-- 章节分析 -->
        <section v-else-if="activeTab === 'chapters'" class="rsec">
          <h3 class="rsec-h">章节分析<small>趋势标签按本项目规则计算</small></h3>
          <ChartFrame class="fig" title="各章节历年分值热力图" :subtitle="`${data.years[0]}—${data.years[data.years.length - 1]}，颜色越深分值越高`" :option="chapterHeatmapOption" :height="760" test-id="chart-chapter-heatmap" />
          <section v-for="subject in data.subjects" :key="subject" class="chapter-group">
            <h4><span class="subj-dot" :style="{ background: subjectColor(subject) }" />{{ subject }}</h4>
            <div class="chapter-cards">
              <div v-for="item in trendsOf(subject)" :key="item.name" class="chapter-card" data-testid="chapter-card">
                <div class="chapter-head">
                  <strong>{{ item.name }}</strong>
                  <span class="chapter-meta">{{ item.questions }} 题 · {{ item.totalScore }} 分</span>
                </div>
                <div class="tags">
                  <span v-for="tag in item.tags" :key="tag" class="badge" :class="tagClass(tag)">{{ tag }}</span>
                </div>
                <p class="chapter-text">年均 {{ item.average }} 分；前 {{ TREND_RULES.earlyYears }} 年年均 {{ item.earlyAverage }} 分，近 {{ TREND_RULES.recentYears }} 年年均 {{ item.recentAverage }} 分；{{ item.zeroYears ? `${item.zeroYears} 年未考察` : '每年均有考察' }}。占全部章节分值 {{ percent(item.share) }}。</p>
              </div>
            </div>
          </section>
        </section>

        <!-- 科目专项 -->
        <section v-else-if="activeTab === 'subject'" class="rsec">
          <h3 class="rsec-h">科目专项
            <el-radio-group v-model="focusSubject" size="small" class="chip-group subject-switch">
              <el-radio-button v-for="subject in data.subjects" :key="subject" :value="subject">{{ subject }}</el-radio-button>
            </el-radio-group>
          </h3>
          <div class="fig-row">
            <ChartFrame class="fig" :title="`${focusSubject} · 历年分值变化`" :option="focusTrendOption" :height="320" test-id="chart-focus-trend" />
            <figure class="fig">
              <figcaption><b>表 1</b>{{ focusSubject }} TOP10 知识点</figcaption>
              <ol class="rank-list">
                <li v-for="(point, index) in focusTop10" :key="point.name">
                  <span class="rank" :class="{ hot: index < 3 }">{{ index + 1 }}</span>
                  <span class="rank-name">{{ point.name }}</span>
                  <span class="rank-score">{{ point.score }} 分 · {{ point.yearCount }} 年</span>
                </li>
              </ol>
            </figure>
          </div>
          <ChartFrame class="fig fig-sep" :title="`${focusSubject} · 章节分值对比`" :option="focusChapterOption" :height="300" />
        </section>

        <!-- 大纲分析 -->
        <section v-else class="rsec">
          <h3 class="rsec-h">大纲分析<small>覆盖率 {{ percent(coverage) }} · 从未考察 {{ data.neverTested.length }} 个 · 间歇考察 {{ data.intermittent.length }} 个</small></h3>
          <el-collapse v-model="openTiers" class="tier-collapse">
            <el-collapse-item v-for="key in tierKeys" :key="key" :name="key">
              <template #title>
                <span class="tier-title">{{ TIER_META[key].label }}考点（{{ TIER_META[key].rule }}）· {{ data.knowledgePointTiers[key].length }} 个，占已考察 {{ percent(data.knowledgePointTiers[key].length / data.summary.testedKnowledgePoints) }}</span>
              </template>
              <el-table :data="data.knowledgePointTiers[key]" size="small" max-height="360">
                <el-table-column prop="name" label="知识点" min-width="180" />
                <el-table-column prop="subject" label="科目" min-width="120" />
                <el-table-column :label="key === 'rare' ? '年份' : '考察年数'" width="110">
                  <template #default="{ row }">{{ key === 'rare' ? row.years?.join('、') : `${row.yearCount} 年` }}</template>
                </el-table-column>
                <el-table-column label="分值" width="90" align="right"><template #default="{ row }">{{ row.score }} 分</template></el-table-column>
              </el-table>
            </el-collapse-item>
          </el-collapse>
          <figure class="fig fig-sep">
            <figcaption><b>表 1</b>间歇考察规律<small>平均间隔取自原站统计；深色格为当年考察</small></figcaption>
            <div v-for="item in data.intermittent" :key="item.name + item.subject" class="timeline-row" data-testid="intermittent-row">
              <div class="timeline-name">
                <strong>{{ item.name }}</strong>
                <span>{{ item.subject }} · 平均间隔 {{ item.avgGap }} 年</span>
              </div>
              <div class="timeline">
                <span v-for="year in data.years" :key="year" class="year" :class="{ on: pointYears(item.name).includes(year) }" :title="String(year)">{{ String(year).slice(2) }}</span>
              </div>
            </div>
          </figure>
          <figure class="fig fig-sep">
            <figcaption><b>表 2</b>从未考察的知识点</figcaption>
            <div class="tags">
              <span v-for="point in data.neverTested" :key="point.name" class="badge">{{ point.name }}（{{ point.subject }}）</span>
            </div>
            <p class="never-note">从未考察不代表不会考，复习时仍按大纲覆盖。</p>
          </figure>
        </section>
      </article>
    </div>
  </div>
</template>

<script setup lang="ts">
import { computed, ref } from 'vue'
import ChartFrame from '@/components/learning-profile/ChartFrame.vue'
import { subjectColor } from '@/components/learning-profile/profile-data'
import type { EChartsOption } from '@/lib/echarts'
import {
  TIER_META, TREND_RULES, allChapterTrends, examData, percent, pointYears, pointsOfSubject,
  subjectShares, subjectYearScores, type ChapterTag, type TierKey,
} from '@/utils/exam-analysis'

const data = examData
const SUBJECT_SHORT: Record<string, string> = { 数据结构: '数据结构', 计算机组成原理: '计组', 操作系统: '操作系统', 计算机网络: '计网' }
const tierKeys: TierKey[] = ['high', 'medium', 'low', 'rare']
type ExamTab = 'overview' | 'points' | 'chapters' | 'subject' | 'syllabus'
const TABS: { name: ExamTab, label: string }[] = [
  { name: 'overview', label: '大盘总览' }, { name: 'points', label: '知识点分析' }, { name: 'chapters', label: '章节分析' },
  { name: 'subject', label: '科目专项' }, { name: 'syllabus', label: '大纲分析' },
]
const CN_NUM = ['一', '二', '三', '四', '五']
const activeTab = ref<ExamTab>('overview')
const focusSubject = ref(data.subjects[0])
const pointSubjects = ref<string[]>([...data.subjects])
const openTiers = ref<TierKey[]>(['high'])

const trends = allChapterTrends(data)
const yearScores = subjectYearScores(data)
const shares = subjectShares(data)
const yearLabels = data.years.map(String)
const risingCount = trends.filter(item => item.tags.includes('近年上升')).length
const coverage = data.summary.testedKnowledgePoints / data.summary.totalKnowledgePoints
const top15 = [...data.topKnowledgePoints].sort((a, b) => b.score - a.score).slice(0, 15)

function trendsOf(subject: string) {
  return trends.filter(item => item.subject === subject)
}

/** 趋势标签只用中性徽标区分；红色只留给判错，不用于“高频必考”。 */
function tagClass(tag: ChapterTag): string {
  return ({ 高频必考: 'pen', 近年上升: 'green', 近年下降: 'ochre', 间歇考察: '', 分值较少: '', 相对稳定: '' } as const)[tag]
}

/** 目录按 WAI-ARIA tabs 约定支持方向键切换。 */
function onTocKey(event: KeyboardEvent) {
  const step = event.key === 'ArrowDown' || event.key === 'ArrowRight' ? 1 : event.key === 'ArrowUp' || event.key === 'ArrowLeft' ? -1 : 0
  if (!step) return
  event.preventDefault()
  const index = (TABS.findIndex(tab => tab.name === activeTab.value) + step + TABS.length) % TABS.length
  activeTab.value = TABS[index].name
  document.getElementById(`exam-tab-${TABS[index].name}`)?.focus()
}

const subjectTrendOption = computed<EChartsOption>(() => ({
  tooltip: { trigger: 'axis' },
  // Single scrollable legend line on top so it never covers the year axis on narrow screens.
  legend: { type: 'scroll', top: 0, formatter: (name: string) => SUBJECT_SHORT[name] ?? name },
  grid: { left: 40, right: 16, top: 40, bottom: 28 },
  xAxis: { type: 'category', data: yearLabels },
  yAxis: { type: 'value' },
  series: data.subjects.map(subject => ({
    name: subject, type: 'line', smooth: true, symbolSize: 6,
    data: yearScores[subject], itemStyle: { color: subjectColor(subject) },
  })),
}))

const subjectShareOption = computed<EChartsOption>(() => ({
  tooltip: { trigger: 'item', formatter: '{b}<br/>{c} 分（{d}%）' },
  legend: { bottom: 0 },
  series: [{
    type: 'pie', radius: ['36%', '72%'], center: ['50%', '45%'],
    // Names live in the legend; percentages sit inside the ring so they never truncate on narrow screens.
    label: { position: 'inside', color: '#fff', fontWeight: 600, formatter: (params: any) => `${params.percent.toFixed(1)}%` },
    labelLine: { show: false },
    data: shares.map(item => ({ name: item.subject, value: item.score, itemStyle: { color: subjectColor(item.subject) } })),
  }],
}))

const pointRankOption = computed<EChartsOption>(() => {
  const points = [...data.topKnowledgePoints]
    .filter(point => pointSubjects.value.includes(point.subject))
    .sort((a, b) => a.score - b.score)
  return {
    tooltip: { trigger: 'axis', axisPointer: { type: 'shadow' } },
    grid: { left: 150, right: 40, top: 8, bottom: 24 },
    xAxis: { type: 'value', name: '分值' },
    yAxis: { type: 'category', data: points.map(point => point.name), axisLabel: { width: 140, overflow: 'truncate' } },
    series: [{
      type: 'bar', barMaxWidth: 16, label: { show: true, position: 'right' },
      data: points.map(point => ({ value: point.score, itemStyle: { color: subjectColor(point.subject) } })),
    }],
  }
})

const pointCountOption = computed<EChartsOption>(() => ({
  tooltip: { trigger: 'axis' },
  grid: { left: 40, right: 16, top: 16, bottom: 28 },
  xAxis: { type: 'category', data: data.subjects },
  yAxis: { type: 'value', minInterval: 1 },
  series: [{
    type: 'bar', barMaxWidth: 36, label: { show: true, position: 'top' },
    data: data.subjects.map(subject => ({ value: pointsOfSubject(subject, data).length, itemStyle: { color: subjectColor(subject) } })),
  }],
}))

const pointAverageOption = computed<EChartsOption>(() => ({
  tooltip: { trigger: 'axis' },
  grid: { left: 40, right: 16, top: 16, bottom: 28 },
  xAxis: { type: 'category', data: data.subjects },
  yAxis: { type: 'value', name: '分' },
  series: [{
    type: 'bar', barMaxWidth: 36, label: { show: true, position: 'top' },
    data: data.subjects.map(subject => {
      const points = pointsOfSubject(subject, data)
      const average = points.length ? points.reduce((sum, point) => sum + point.score, 0) / points.length : 0
      return { value: Math.round(average * 10) / 10, itemStyle: { color: subjectColor(subject) } }
    }),
  }],
}))

const chapterHeatmapOption = computed<EChartsOption>(() => {
  const rows = trends.map(item => `${SUBJECT_SHORT[item.subject] ?? item.subject}·${item.name}`)
  const cells = trends.flatMap((item, row) => item.scores.map((score, column) => [column, row, score]))
  const max = Math.max(...trends.flatMap(item => item.scores))
  return {
    tooltip: { position: 'top', formatter: (params: any) => `${rows[params.value[1]]}<br/>${yearLabels[params.value[0]]} 年：${params.value[2]} 分` },
    grid: { left: 150, right: 16, top: 8, bottom: 72 },
    xAxis: { type: 'category', data: yearLabels },
    yAxis: { type: 'category', data: rows, inverse: true, axisLabel: { width: 140, overflow: 'truncate' } },
    visualMap: { min: 0, max, calculable: true, orient: 'horizontal', left: 'center', bottom: 0, inRange: { color: ['#f4f1ea', '#c9d0db', '#5d7299', '#1e3152'] } },
    series: [{ type: 'heatmap', data: cells, label: { show: false } }],
  }
})

const focusTop10 = computed(() => pointsOfSubject(focusSubject.value, data).slice(0, 10))

const focusTrendOption = computed<EChartsOption>(() => ({
  tooltip: { trigger: 'axis' },
  grid: { left: 40, right: 16, top: 24, bottom: 28 },
  xAxis: { type: 'category', data: yearLabels },
  yAxis: { type: 'value', name: '分值' },
  series: [{
    name: focusSubject.value, type: 'line', smooth: true, areaStyle: { opacity: 0.08 },
    data: yearScores[focusSubject.value], itemStyle: { color: subjectColor(focusSubject.value) },
  }],
}))

const focusChapterOption = computed<EChartsOption>(() => {
  const chapters = trendsOf(focusSubject.value)
  return {
    tooltip: { trigger: 'axis' },
    grid: { left: 40, right: 16, top: 24, bottom: chapters.length > 5 ? 80 : 40 },
    xAxis: { type: 'category', data: chapters.map(item => item.name), axisLabel: { interval: 0, rotate: chapters.length > 5 ? 35 : 0 } },
    yAxis: { type: 'value', name: '分值' },
    series: [{
      type: 'bar', barMaxWidth: 36, label: { show: true, position: 'top' },
      data: chapters.map(item => item.totalScore), itemStyle: { color: subjectColor(focusSubject.value) },
    }],
  }
})
</script>

<style scoped>
/* 通用的报告、目录、表格格与图注排版见 styles/report.scss */
.manual-body { counter-reset: fig; padding-top: 22px; }
.manual-body > .form-cells { margin-bottom: 4px; }
.manual-body .rsec { border-bottom: 0; }
/* 每个图表标题前自动编号“图 n” */
.manual-body :deep(.chart-frame h4)::before { counter-increment: fig; content: "图 " counter(fig); font-family: var(--serif); color: var(--pen); font-weight: 700; margin-right: 8px; }
.rsec-h .subject-switch { margin-left: auto; }
.fig-row.even { grid-template-columns: repeat(2, minmax(0, 1fr)); }
.chip-group :deep(.el-checkbox-button__inner), .chip-group :deep(.el-radio-button__inner) {
  background: var(--paper); border: 1px solid var(--rule) !important; border-radius: 999px !important; box-shadow: none !important;
  color: var(--ink-2); margin: 0 6px 6px 0; padding: 6px 12px; font-weight: 400;
}
.chip-group :deep(.is-checked .el-checkbox-button__inner), .chip-group :deep(.is-active .el-radio-button__inner) {
  background: var(--pen-tint); border-color: var(--pen) !important; color: var(--pen-deep); font-weight: 600;
}
.tier-line { display: flex; flex-wrap: wrap; gap: 10px 32px; margin: 0 0 18px; }
.tier-line dt { color: var(--ink-3); font-size: 12px; }
.tier-line dt small { margin-left: 6px; }
.tier-line dd { margin: 4px 0 0; font: 700 24px/1 var(--serif); }
.chapter-group { margin-top: 26px; }
.chapter-group h4 { margin: 0 0 4px; font: 700 15px var(--serif); }
.chapter-cards { display: grid; grid-template-columns: repeat(auto-fill, minmax(260px, 1fr)); column-gap: 28px; }
.chapter-card { padding: 12px 0; border-bottom: 1px solid var(--paper-3); }
.chapter-head { display: flex; justify-content: space-between; gap: 8px; align-items: baseline; }
.chapter-meta { color: var(--ink-3); font: 12px var(--mono); white-space: nowrap; }
.tags { display: flex; flex-wrap: wrap; gap: 6px; margin: 8px 0; }
.badge { display: inline-flex; align-items: center; padding: 1px 8px; border-radius: 3px; border: 1px solid var(--rule); background: var(--paper); color: var(--ink-2); font-size: 12px; line-height: 20px; }
.badge.pen { border-color: var(--pen); color: var(--pen-deep); background: var(--pen-tint); }
.badge.green { border-color: var(--green); color: var(--green); }
.badge.ochre { border-color: var(--ochre); color: var(--ochre-text); }
.chapter-text { margin: 0; color: var(--ink-2); font-size: 12px; line-height: 1.7; }
.rank-list { margin: 0; padding: 0; list-style: none; }
.rank-list li { display: flex; align-items: center; gap: 10px; padding: 8px 0; border-bottom: 1px solid var(--paper-3); }
.rank-list li:last-child { border-bottom: none; }
.rank { width: 22px; font: 12px var(--mono); color: var(--ink-3); text-align: right; }
.rank.hot { color: var(--pen); font-weight: 700; }
.rank-name { flex: 1; min-width: 0; overflow-wrap: anywhere; }
.rank-score { color: var(--ink-2); font: 12px var(--mono); white-space: nowrap; }
.tier-collapse { border-top: 1px solid var(--rule); border-bottom: 1px solid var(--rule); --el-collapse-header-bg-color: transparent; --el-collapse-content-bg-color: transparent; }
.tier-title { font-weight: 600; }
.timeline-row { display: flex; flex-wrap: wrap; gap: 8px 16px; align-items: center; padding: 10px 0; border-bottom: 1px solid var(--paper-3); }
.timeline-row:last-child { border-bottom: none; }
.timeline-name { display: flex; flex-direction: column; width: 220px; }
.timeline-name span { color: var(--ink-3); font-size: 12px; }
.timeline { display: flex; flex-wrap: wrap; gap: 4px; }
.year { display: inline-flex; width: 30px; height: 22px; align-items: center; justify-content: center; border-radius: 3px; border: 1px solid var(--paper-3); color: var(--ink-3); font: 11px var(--mono); }
.year.on { background: var(--pen); border-color: var(--pen); color: #fff; }
.never-note { margin: 10px 0 0; color: var(--ink-3); font-size: 12px; }
@media (max-width: 960px) {
  .fig-row.even { grid-template-columns: 1fr; }
  .rsec-h .subject-switch { margin-left: 0; width: 100%; }
}
</style>
