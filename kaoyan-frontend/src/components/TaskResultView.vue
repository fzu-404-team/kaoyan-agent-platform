<template>
  <section class="task-result" aria-live="polite">
    <el-alert v-if="task.status === 'FAILED'" type="error" :closable="false" :title="task.errorMessage || '任务失败，请稍后重试'" />
    <el-alert v-else-if="task.status === 'CANCELLED'" type="info" :closable="false" title="已停止生成" />
    <template v-else-if="result">
      <div v-if="task.status === 'SUCCESS'" class="export-actions">
        <ExportButton :source="{ source: 'TASK_RESULT', taskId: task.id, part: 'ANSWER' }" label="导出回答" />
        <ExportButton v-if="result.studyPlan" :source="{ source: 'TASK_RESULT', taskId: task.id, part: 'STUDY_PLAN' }" label="导出复习计划" />
        <ExportButton v-if="result.documentProposal" :source="{ source: 'TASK_RESULT', taskId: task.id, part: 'NOTE_PROPOSAL' }" label="导出笔记建议" />
      </div>
      <section v-if="result.sections?.length" class="expert-sections" aria-label="分项处理结果">
        <p v-if="result.partial">部分事项已完成，其他事项请查看下方提示。</p>
        <ul>
          <li v-for="item in result.sections" :key="item.agent">
            <strong>{{ expertLabels[item.agent] }}</strong> · {{ sectionOutcomeLabels[item.outcome] }} · {{ modeLabels[item.explanationMode] }}<template v-if="fallbackReasonLabel(item.fallbackReason)">（{{ fallbackReasonLabel(item.fallbackReason) }}）</template>
            <p v-if="item.notice">{{ item.notice }}</p>
          </li>
        </ul>
      </section>
      <div v-if="!legacyAdmission && result.outcome !== 'COMPLETED'" class="meta">
        <el-tag>{{ result.retrievalStatus && retrievalLabels[result.retrievalStatus] || outcomeLabels[result.outcome] }}</el-tag>
      </div>
      <p v-if="result.resolvedTaskType === 'WRONG_QUESTION_TUTOR'" class="tutor-mode">{{ result.explanationMode === 'ai' ? 'AI解释' : result.explanationMode === 'fallback' ? 'AI降级 · 原题解析' : '原题解析' }}</p>
      <p v-if="result.resolvedTaskType === 'WRONG_QUESTION_TUTOR'" class="answer">{{ displayAnswer }}</p>
      <p v-if="result.resolvedTaskType === 'WRONG_QUESTION_TUTOR'" class="saved-result">已保存作答 · 题目版本 {{ result.questionVersion }} · 你的选择 {{ result.userAnswer }} · 标准答案 {{ result.standardAnswer }}</p>
      <SafeMarkdown v-if="result.resolvedTaskType !== 'WRONG_QUESTION_TUTOR'" :navigation="navigation" :content="displayAnswer" :allowed-urls="registeredAdmissionUrls()" />
      <TaskReferencesView :key="task.id" :result="result" />
      <nav v-if="resourceLinks.length" class="resource-links" aria-label="相关页面">
        <router-link v-for="item in resourceLinks" :key="`${item.type}:${item.id}`" :to="item.to">
          {{ resourceLinkLabels[item.type] }}{{ item.type === 'document' ? `《${item.title}》` : item.title }}
        </router-link>
      </nav>
      <SchoolCatalogView v-if="!legacyAdmission && result.schoolCatalog" :catalog="result.schoolCatalog" />
      <AdmissionLinksView v-if="links" :links="links" />
      <section v-if="result.studyPlan" class="study-plan" aria-label="复习安排">
        <h3>每日安排（{{ result.studyPlan.days.length }}天）</h3>
        <details v-for="day in result.studyPlan.days" :key="day.day" :open="day.day === 1">
          <summary>第 {{ day.day }} 天 · {{ day.topic }}</summary>
          <ul><li v-for="(item, index) in day.tasks" :key="index">{{ item }}</li></ul>
        </details>
        <p class="muted">这是可调整的学习建议，不会自动创建练习或保存笔记。</p>
      </section>
      <nav v-if="navigation.length" class="navigation-links" aria-label="相关功能入口"><router-link v-for="item in navigation" :key="item.target" :to="item.path" class="navigation-link">前往{{ item.label }}</router-link></nav>
      <el-alert v-if="!legacyAdmission && !legacySummary && (notice || (!knowledge && !onlineAnswer && result.explanationMode === 'fallback'))" type="warning" :closable="false" :title="notice || 'AI解释暂不可用，已保留资料与规则结果。'" :description="!knowledge && fallbackReasonLabel(result.fallbackReason) ? `原因：${fallbackReasonLabel(result.fallbackReason)}` : undefined" />
      <ul v-if="!legacyAdmission && followUp.length"><li v-for="item in followUp" :key="item">{{ item }}</li></ul>
      <div v-if="hasRecommendation">
        <template v-if="scoreGroups.length">
          <section v-for="group in scoreGroups" :key="group.tier" class="recommendation-detail">
            <h3>{{ TIER_LABELS[group.tier] }} · 历史分数分层</h3>
            <RecommendationCandidateList v-if="group.current.length" :programs="group.current" :scores="scoreReferences" :school-links="schoolLinks" :show-legacy-explanation="legacyAdmission" />
            <details v-if="group.history.length">
              <summary>往年分数参考（{{ group.history.length }} 所）</summary>
              <RecommendationCandidateList :programs="group.history" :scores="scoreReferences" :school-links="schoolLinks" :show-legacy-explanation="legacyAdmission" />
            </details>
          </section>
        </template>
        <template v-else>
          <section v-if="currentCandidates.length" class="recommendation-detail">
            <h3>报考年候选（{{ currentCandidates.length }} 所）</h3>
            <RecommendationCandidateList :programs="currentCandidates" :scores="scoreReferences" :school-links="schoolLinks" :show-legacy-explanation="legacyAdmission" />
          </section>
          <details v-if="historyCandidates.length" class="recommendation-detail">
            <summary>往年分数参考（{{ historyCandidates.length }} 所）</summary>
            <RecommendationCandidateList :programs="historyCandidates" :scores="scoreReferences" :school-links="schoolLinks" :show-legacy-explanation="legacyAdmission" />
          </details>
        </template>
        <details v-if="result.unverifiedCandidates?.length" class="recommendation-detail">
          <summary>其他目录线索（{{ result.unverifiedCandidates.length }} 所）</summary>
          <RecommendationCandidateList :programs="result.unverifiedCandidates" :scores="scoreReferences" :school-links="schoolLinks" />
        </details>
        <p v-if="result.scoreFilter?.notice">{{ result.scoreFilter.notice }}</p>
        <p>报考资格及最新调整请核对当年招生章程。</p>
        <details v-if="result.learningSnapshot || result.historicalComparisons?.length" class="recommendation-detail">
          <summary>学情与历史 408 单科对照</summary>
          <p v-if="result.learningSnapshot">
            408 实验性参考分：{{ result.learningSnapshot.referenceScore ?? '证据不足' }}，未经整卷校准。
          </p>
          <p v-for="comparison in result.historicalComparisons" :key="comparison.programId">
            {{ candidates.find(candidate => candidate.programId === comparison.programId)?.school || comparison.programId }}
            · {{ comparison.year ? `${comparison.year}年408单科线：${comparison.score}` : '暂无可比资料' }}
            <span v-if="comparison.gap != null"> · 实验性参考差值 {{ comparison.gap }}</span>
          </p>
        </details>
      </div>
      <p v-if="result.accuracy !== undefined">本次有效作答正确率：{{ result.accuracy }}%（不代表考试能力）</p>
      <p v-if="result.weakPoints?.length">本次错题涉及：{{ result.weakPoints.join('、') }}</p>
    </template>
    <template v-else-if="task.resultPayload">
      <el-alert type="info" :closable="false" title="此历史回答使用旧格式" />
      <SafeMarkdown v-if="typeof task.resultPayload.answer === 'string'" :content="answerWithoutSources(task.resultPayload.answer)" />
      <TaskReferencesView :key="task.id" :result="task.resultPayload" />
    </template>
    <el-empty v-else description="处理中，请稍后刷新任务历史" />
  </section>
</template>
<script setup lang="ts">
import ExportButton from './ExportButton.vue'
import AdmissionLinksView from './AdmissionLinksView.vue'
import SchoolCatalogView from './SchoolCatalogView.vue'
import RecommendationCandidateList from './RecommendationCandidateList.vue'
import TaskReferencesView from './TaskReferencesView.vue'
import { computed } from 'vue'
import { resultNavigation } from '@/utils/assistant-navigation'
import { resourceRoute } from '@/utils/assistant-resource'
import { useUserStore } from '@/stores/user'
import type { SchoolCandidate, ScoreMatch, Task } from '@/types/api'
import SafeMarkdown from '@/components/SafeMarkdown.vue'
import { answerWithoutSources } from '@/utils/assistant-answer'
import { fallbackReasonLabel } from '@/utils/fallback-reason'
import { TIER_LABELS } from '@/utils/score-match'
import { ADMISSION_LEGACY_NO_LINK, ADMISSION_SAFE_ANSWER, ADMISSION_LINK_UNVERIFIED, legacyLinks, projectLinks, registeredAdmissionUrls } from '@/utils/admission-links'
const props = defineProps<{ task: Task }>()
const result = computed(() => {
  const value = props.task.resultPayload
  return value && ((value.outcome && value.explanationMode) || value.admissionLinks || value.admissionCheck) ? value : null
})
const resourceLinkLabels = { document: '在备考资料中查看', question: '在题库中查看：', school: '查看院校详情：' }
const resourceLinks = computed(() => (result.value?.resourceLinks ?? []).flatMap(item => {
  const to = resourceRoute(item)
  return to ? [{ ...item, to }] : []
}))
const schoolLinks = computed(() => new Map(resourceLinks.value
  .filter(item => item.type === 'school')
  .map(item => [item.title, item.to])))
const knowledge = computed(() => result.value?.resolvedTaskType === 'KNOWLEDGE_QA' || props.task.taskType === 'KNOWLEDGE_QA')
const legacySummary = computed(() => knowledge.value && result.value?.answer?.startsWith('以下为来源摘要'))
const notice = computed(() => {
  const value = result.value?.notice
  return knowledge.value && value && result.value?.answer?.startsWith(value.replace(/。$/, '') + '\n')
    ? undefined : value
})
const legacyAdmission = computed(() => Boolean(props.task.resultPayload?.admissionCheck))
const links = computed(() => projectLinks(result.value?.admissionLinks) ?? legacyLinks(result.value?.admissionCheck))
const hasRecommendation = computed(() => Boolean(result.value?.candidates?.length || result.value?.unverifiedCandidates?.length))
const scoreReferences = computed(() => Object.fromEntries((result.value?.scoreReferences ?? []).map(item => [item.programId, item])))
const candidates = computed(() => result.value?.candidates ?? [])
const examYear = computed(() => result.value?.profileSnapshot?.examYear ?? result.value?.conditions?.examYear)
const isHistorical = (candidate: SchoolCandidate) => candidate.evidenceLevel === 'SCORE_HISTORY'
  || (typeof examYear.value === 'number' && candidate.year !== examYear.value)
const currentCandidates = computed(() => candidates.value.filter(candidate => !isHistorical(candidate)))
const historyCandidates = computed(() => candidates.value.filter(isHistorical))
const tiers: ScoreMatch['tier'][] = ['REACH', 'MATCH', 'SAFE']
const scoreGroups = computed(() => {
  if (!candidates.value.length || !candidates.value.every(candidate => candidate.scoreMatch)) return []
  return tiers.map(tier => ({
    tier,
    current: currentCandidates.value.filter(candidate => candidate.scoreMatch?.tier === tier),
    history: historyCandidates.value.filter(candidate => candidate.scoreMatch?.tier === tier)
  })).filter(group => group.current.length || group.history.length)
})
const displayAnswer = computed(() => {
  if (!result.value) return ''
  if (legacyAdmission.value) return links.value ? ADMISSION_SAFE_ANSWER : ADMISSION_LEGACY_NO_LINK
  if (result.value.admissionLinks && !links.value) return ADMISSION_LINK_UNVERIFIED
  if (result.value.admissionLinks && !result.value.candidates?.length && !result.value.schoolCatalog) return ADMISSION_SAFE_ANSWER
  const answer = answerWithoutSources(result.value.answer, result.value.actions)
  if (!hasRecommendation.value) return answer
  const lines = answer.split('\n')
  const first = lines.findIndex(line => line.startsWith('院校目录中有'))
  if (first >= 0) {
    let last = first + 1
    while (lines[last]?.startsWith('- ')) last++
    lines.splice(first, last - first)
  }
  const oldSummary = /^以下为满足条件的候选清单.*$/
  const summary = currentCandidates.value.length
    ? `报考年目录候选 ${currentCandidates.value.length} 所。`
    : '本次展示的候选中暂无报考年目录记录。'
  const text = lines.map(line => oldSummary.test(line) ? summary : line).join('\n').trim()
  return text || summary
})
const onlineAnswer = computed(() => result.value?.outcome === 'COMPLETED'
  && result.value.references?.some(reference => reference.version === 'live-web'))
const followUp = computed(() => (result.value?.followUp ?? []).filter(item => !displayAnswer.value.includes(item)))
const user = useUserStore()
const navigation = computed(() => result.value ? resultNavigation(result.value, user.isAdmin) : [])
const outcomeLabels = { COMPLETED: '已完成', NEEDS_INPUT: '需补充条件', UNSUPPORTED: '资料未覆盖' }
const expertLabels = { LEARNING: '学情分析', SCHOOL: '院校比较', KNOWLEDGE: '知识辅导', PRACTICE: '练习建议', NOTE: '笔记建议', STUDY_PLAN: '复习安排' }
const sectionOutcomeLabels = { COMPLETED: '已完成', NEEDS_INPUT: '需补充条件', UNSUPPORTED: '未完成' }
const modeLabels = { rules: '规则结果', ai: 'AI解释', fallback: '已降级' }
const retrievalLabels = { READY: '', BUILDING: '题目索引准备中', BUSY: '题目索引准备中', FAILED: '题目索引构建失败', UNAVAILABLE: '题目检索暂不可用' }
</script>
<style scoped>
.export-actions { display:flex; flex-wrap:wrap; gap:8px; margin:12px 0 }.export-actions :deep(.el-button) { margin:0 }
.navigation-links { display:flex; flex-wrap:wrap; gap:8px; margin:12px 0 }
.resource-links { display:flex; flex-wrap:wrap; gap:4px 16px; margin:12px 0; font-size:.875rem }
.navigation-link { border:1px solid var(--c-line); border-radius:6px; padding:4px 10px; text-decoration:none }
.task-result { overflow-wrap: anywhere; }
.meta { display: flex; align-items: center; gap: 8px; flex-wrap: wrap; }
.answer { white-space: pre-wrap; line-height: 1.8; }
.recommendation-detail { padding: 9px 0; border-top: 1px solid var(--c-line); }
summary { cursor: pointer; font-weight: 600; }
</style>
