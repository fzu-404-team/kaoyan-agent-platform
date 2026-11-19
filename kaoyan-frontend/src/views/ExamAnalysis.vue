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
      <h2 class="page-title">408 真题分析</h2>
      <p class="page-sub">{{ data.years[0] }}—{{ data.years[data.years.length - 1] }} 共 {{ data.years.length }} 年 · 按科目、章节、知识点查看历年考情</p>
    </div>

    <el-tabs v-model="activeTab" class="tabs">
      <!-- 大盘总览 -->
      <el-tab-pane label="大盘总览" name="overview">
        <div class="kpis">
          <div class="card kpi"><div class="kpi-label">总题量</div><div class="kpi-num">{{ data.summary.totalQuestions }}<span>题</span></div><div class="kpi-sub">{{ data.years[0] }}—{{ data.years[data.years.length - 1] }} 共 {{ data.years.length }} 年</div></div>
          <div class="card kpi"><div class="kpi-label">收录知识点</div><div class="kpi-num">{{ data.summary.totalKnowledgePoints }}<span>个</span></div><div class="kpi-sub">实际考察 {{ data.summary.testedKnowledgePoints }} 个</div></div>
          <div class="card kpi"><div class="kpi-label">高频知识点</div><div class="kpi-num">{{ data.knowledgePointTiers.high.length }}<span>个</span></div><div class="kpi-sub">考察 ≥10 年</div></div>
          <div class="card kpi"><div class="kpi-label">近年上升章节</div><div class="kpi-num">{{ risingCount }}<span>个</span></div><div class="kpi-sub">共 {{ trends.length }} 个章节</div></div>
        </div>
        <div class="grid two">
          <ChartFrame title="各科目历年分值趋势" subtitle="单位：分；由章节逐年分值相加得到" :option="subjectTrendOption" :height="320" test-id="chart-subject-trend" />
          <ChartFrame title="科目分值占比" subtitle="按章节分值合计计算" :option="subjectShareOption" :height="320" test-id="chart-subject-share" />
        </div>
        <div class="card table-card">
          <h4>高频知识点 TOP15 <small>按分值排序</small></h4>
          <el-table :data="top15" size="small" stripe>
            <el-table-column type="index" label="排名" width="64" />
            <el-table-column prop="name" label="知识点" min-width="160" />
            <el-table-column label="科目" min-width="120"><template #default="{ row }"><span class="dot" :style="{ background: subjectColor(row.subject) }" />{{ row.subject }}</template></el-table-column>
            <el-table-column prop="questions" label="题量" width="80" />
            <el-table-column prop="score" label="分值" width="80" />
            <el-table-column label="考察年数" width="100"><template #default="{ row }">{{ row.yearCount }} 年</template></el-table-column>
          </el-table>
        </div>
      </el-tab-pane>

      <!-- 知识点分析 -->
      <el-tab-pane label="知识点分析" name="points">
        <div class="kpis five">
          <div class="card kpi"><div class="kpi-label">总知识点数</div><div class="kpi-num">{{ data.summary.totalKnowledgePoints }}</div></div>
          <div v-for="key in tierKeys" :key="key" class="card kpi">
            <div class="kpi-label">{{ TIER_META[key].label }}（{{ TIER_META[key].rule }}）</div>
            <div class="kpi-num">{{ data.knowledgePointTiers[key].length }}</div>
          </div>
        </div>
        <ChartFrame title="知识点分值排行 TOP30" subtitle="不同颜色代表不同科目，可按科目筛选" :option="pointRankOption" :height="720" test-id="chart-point-rank">
          <template #actions>
            <el-checkbox-group v-model="pointSubjects" size="small">
              <el-checkbox-button v-for="subject in data.subjects" :key="subject" :value="subject">{{ subject }}</el-checkbox-button>
            </el-checkbox-group>
          </template>
        </ChartFrame>
        <div class="grid two">
          <ChartFrame title="各科目已考察知识点数量" :option="pointCountOption" :height="280" />
          <ChartFrame title="各科目知识点平均分值" subtitle="知识点累计分值的平均数" :option="pointAverageOption" :height="280" />
        </div>
      </el-tab-pane>

      <!-- 章节分析 -->
      <el-tab-pane label="章节分析" name="chapters">
        <ChartFrame title="各章节历年分值热力图" :subtitle="`${data.years[0]}—${data.years[data.years.length - 1]}，颜色越深分值越高`" :option="chapterHeatmapOption" :height="760" test-id="chart-chapter-heatmap" />
        <section v-for="subject in data.subjects" :key="subject" class="chapter-group">
          <h3><span class="dot" :style="{ background: subjectColor(subject) }" />{{ subject }}</h3>
          <div class="chapter-cards">
            <div v-for="item in trendsOf(subject)" :key="item.name" class="card chapter-card" data-testid="chapter-card">
              <div class="chapter-head">
                <strong>{{ item.name }}</strong>
                <span class="chapter-meta">{{ item.questions }} 题 · {{ item.totalScore }} 分</span>
              </div>
              <div class="tags">
                <el-tag v-for="tag in item.tags" :key="tag" size="small" :type="tagType(tag)" effect="light">{{ tag }}</el-tag>
              </div>
              <p class="chapter-text">年均 {{ item.average }} 分；前 {{ TREND_RULES.earlyYears }} 年年均 {{ item.earlyAverage }} 分，近 {{ TREND_RULES.recentYears }} 年年均 {{ item.recentAverage }} 分；{{ item.zeroYears ? `${item.zeroYears} 年未考察` : '每年均有考察' }}。占全部章节分值 {{ percent(item.share) }}。</p>
            </div>
          </div>
        </section>
      </el-tab-pane>

      <!-- 科目专项 -->
      <el-tab-pane label="科目专项" name="subject">
        <el-radio-group v-model="focusSubject" class="subject-switch">
          <el-radio-button v-for="subject in data.subjects" :key="subject" :value="subject">{{ subject }}</el-radio-button>
        </el-radio-group>
        <div class="grid two">
          <div class="card table-card">
            <h4>{{ focusSubject }} TOP10 知识点</h4>
            <ol class="rank-list">
              <li v-for="(point, index) in focusTop10" :key="point.name">
                <span class="rank" :class="{ hot: index < 3 }">{{ index + 1 }}</span>
                <span class="rank-name">{{ point.name }}</span>
                <span class="rank-score">{{ point.score }} 分 · {{ point.yearCount }} 年</span>
              </li>
            </ol>
          </div>
          <ChartFrame :title="`${focusSubject} · 历年分值变化`" :option="focusTrendOption" :height="340" test-id="chart-focus-trend" />
        </div>
        <ChartFrame :title="`${focusSubject} · 章节分值对比`" :option="focusChapterOption" :height="300" />
      </el-tab-pane>

      <!-- 大纲分析 -->
      <el-tab-pane label="大纲分析" name="syllabus">
        <div class="kpis">
          <div class="card kpi"><div class="kpi-label">知识点总数</div><div class="kpi-num">{{ data.summary.totalKnowledgePoints }}</div><div class="kpi-sub">覆盖四科</div></div>
          <div class="card kpi"><div class="kpi-label">实际考察</div><div class="kpi-num">{{ data.summary.testedKnowledgePoints }}</div><div class="kpi-sub">覆盖率 {{ percent(coverage) }}</div></div>
          <div class="card kpi"><div class="kpi-label">从未考察</div><div class="kpi-num">{{ data.neverTested.length }}</div><div class="kpi-sub">占 {{ percent(1 - coverage) }}</div></div>
          <div class="card kpi"><div class="kpi-label">间歇考察知识点</div><div class="kpi-num">{{ data.intermittent.length }}</div><div class="kpi-sub">平均间隔 1.5—2.5 年</div></div>
        </div>
        <el-collapse v-model="openTiers" class="card tier-collapse">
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
              <el-table-column label="分值" width="90"><template #default="{ row }">{{ row.score }} 分</template></el-table-column>
            </el-table>
          </el-collapse-item>
        </el-collapse>
        <div class="card table-card">
          <h4>从未考察的知识点</h4>
          <div class="tags">
            <el-tag v-for="point in data.neverTested" :key="point.name" type="info">{{ point.name }}（{{ point.subject }}）</el-tag>
          </div>
        </div>
        <div class="card table-card">
          <h4>间歇考察规律 <small>平均间隔取自原站统计</small></h4>
          <div v-for="item in data.intermittent" :key="item.name + item.subject" class="timeline-row" data-testid="intermittent-row">
            <div class="timeline-name">
              <strong>{{ item.name }}</strong>
              <span>{{ item.subject }} · 平均间隔 {{ item.avgGap }} 年</span>
            </div>
            <div class="timeline">
              <span v-for="year in data.years" :key="year" class="year" :class="{ on: pointYears(item.name).includes(year) }" :title="String(year)">{{ String(year).slice(2) }}</span>
            </div>
          </div>
        </div>
      </el-tab-pane>
    </el-tabs>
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
const activeTab = ref('overview')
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

function tagType(tag: ChapterTag): 'danger' | 'success' | 'warning' | 'info' | 'primary' {
  return ({ 高频必考: 'danger', 近年上升: 'success', 近年下降: 'warning', 间歇考察: 'info', 分值较少: 'info', 相对稳定: 'primary' } as const)[tag]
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
    xAxis: { type: 'category', data: yearLabels, splitArea: { show: true } },
    yAxis: { type: 'category', data: rows, inverse: true, axisLabel: { width: 140, overflow: 'truncate' } },
    visualMap: { min: 0, max, calculable: true, orient: 'horizontal', left: 'center', bottom: 0, inRange: { color: ['#f5f7fa', '#bfcef8', '#3b6cff', '#1f47c2'] } },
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
    name: focusSubject.value, type: 'line', smooth: true, areaStyle: { opacity: 0.12 },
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
.kpis { display: grid; grid-template-columns: repeat(4, minmax(0, 1fr)); gap: 16px; margin-bottom: 16px; }
.kpis.five { grid-template-columns: repeat(5, minmax(0, 1fr)); }
.kpi { padding: 18px 20px; }
.kpi-label { color: var(--c-ink-2); font-size: 13px; }
.kpi-num { margin-top: 6px; font-size: 30px; font-weight: 700; color: var(--c-ink); }
.kpi-num span { margin-left: 4px; font-size: 14px; font-weight: 400; color: var(--c-ink-2); }
.kpi-sub { margin-top: 4px; color: var(--c-ink-3); font-size: 12px; }
.grid.two { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 16px; margin: 16px 0; }
.table-card { padding: 16px; margin: 16px 0; }
.table-card h4 { margin: 0 0 12px; font-size: 15px; }
.table-card h4 small { margin-left: 8px; color: var(--c-ink-3); font-weight: 400; font-size: 12px; }
.dot { display: inline-block; width: 8px; height: 8px; margin-right: 6px; border-radius: 50%; vertical-align: middle; }
.chapter-group { margin-top: 20px; }
.chapter-group h3 { margin: 0 0 12px; font-size: 16px; }
.chapter-cards { display: grid; grid-template-columns: repeat(auto-fill, minmax(260px, 1fr)); gap: 12px; }
.chapter-card { padding: 14px 16px; }
.chapter-head { display: flex; justify-content: space-between; gap: 8px; align-items: baseline; }
.chapter-meta { color: var(--c-ink-2); font-size: 12px; white-space: nowrap; }
.tags { display: flex; flex-wrap: wrap; gap: 6px; margin: 8px 0; }
.chapter-text { margin: 0; color: var(--c-ink-2); font-size: 12px; line-height: 1.6; }
.subject-switch { margin-bottom: 4px; }
.rank-list { margin: 0; padding: 0; list-style: none; }
.rank-list li { display: flex; align-items: center; gap: 10px; padding: 8px 0; border-bottom: 1px solid var(--c-line); }
.rank-list li:last-child { border-bottom: none; }
.rank { display: inline-flex; width: 22px; height: 22px; align-items: center; justify-content: center; border-radius: 6px; background: var(--c-bg); color: var(--c-ink-2); font-size: 12px; font-weight: 600; }
.rank.hot { background: var(--c-primary-light); color: var(--c-primary); }
.rank-name { flex: 1; min-width: 0; overflow-wrap: anywhere; }
.rank-score { color: var(--c-ink-2); font-size: 12px; white-space: nowrap; }
.tier-collapse { padding: 0 16px; margin: 16px 0; }
.tier-title { font-weight: 600; }
.timeline-row { display: flex; flex-wrap: wrap; gap: 8px 16px; align-items: center; padding: 10px 0; border-bottom: 1px solid var(--c-line); }
.timeline-row:last-child { border-bottom: none; }
.timeline-name { display: flex; flex-direction: column; width: 220px; }
.timeline-name span { color: var(--c-ink-2); font-size: 12px; }
.timeline { display: flex; flex-wrap: wrap; gap: 4px; }
.year { display: inline-flex; width: 30px; height: 22px; align-items: center; justify-content: center; border-radius: 4px; background: var(--c-bg); color: var(--c-ink-3); font-size: 11px; }
.year.on { background: var(--c-primary); color: #fff; }
@media (max-width: 900px) {
  .kpis, .kpis.five { grid-template-columns: repeat(2, minmax(0, 1fr)); }
  .grid.two { grid-template-columns: minmax(0, 1fr); }
}
</style>
