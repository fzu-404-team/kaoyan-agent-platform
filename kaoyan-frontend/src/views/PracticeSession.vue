<template>
  <div class="page">
    <el-page-header @back="router.push('/practice')" title="返回刷题" :icon="ArrowLeft" />
    <el-alert v-if="skippedIds.size" class="notice" type="warning" :closable="false"
      :title="`题目已不可用，已跳过 ${skippedIds.size} 题；跳过不会提交答案或修改作答统计。`" />
    <div v-if="loadError" class="notice" role="alert">
      <el-alert :title="loadError" type="error" :closable="false" />
      <el-button :loading="loading" :disabled="answering || reviewLoading" @click="navigate(true)">重试加载</el-button>
    </div>

    <!-- 回顾模式（分页）：一张回顾报告，逐题分节，不再一题一卡 -->
    <article v-if="reviewMode" class="report review">
      <header class="report-head">
        <div><div class="report-label">练习回顾</div><h3 class="report-title">本组共 {{ reviewTotal }} 题</h3></div>
        <el-button v-if="hasPending" class="head-act" type="primary" :loading="loading" :disabled="answering || reviewLoading" @click="navigate(true)">继续作答<span class="glyph" aria-hidden="true">↵</span></el-button>
      </header>
      <div class="form-cells summary">
        <div class="sum-item"><span class="sum-lbl">总题数</span><b class="sum-num">{{ reviewTotal }}</b></div>
        <div class="sum-item"><span class="sum-lbl">答对</span><b class="sum-num ok">{{ correctCount }}</b></div>
        <div class="sum-item"><span class="sum-lbl">答错</span><b class="sum-num bad">{{ wrongCount }}</b></div>
        <div class="sum-item"><span class="sum-lbl">未作答</span><b class="sum-num">{{ unansweredCount }}</b></div>
        <div class="sum-item"><span class="sum-lbl">正确率</span><b class="sum-num">{{ accuracy }}%</b></div>
      </div>

      <section v-for="(rec, i) in reviewItems" :key="rec.questionId" class="q-card review-sec">
        <div class="q-head">
          <span class="q-no">{{ String(i + 1).padStart(2, '0') }}</span>
          <span class="q-content">{{ rec.content || '历史题目内容不可用' }}</span>
          <span v-if="rec.isCorrect === 1" class="verdict ok">✓ 答对</span>
          <span v-else-if="rec.isCorrect === 0" class="verdict bad">✕ 答错</span>
          <span v-else class="verdict">未作答</span>
        </div>
        <div class="opts">
          <div
            v-for="opt in optionsFor(rec)"
            :key="opt.key"
            class="opt static"
            :class="optClass(rec, opt.key)"
          >
            <span class="opt-key">{{ opt.key }}</span>
            <span class="opt-text">{{ opt.text }}</span>
            <span v-if="canShowAnswer(rec) && opt.key === rec.answer" class="opt-mark">✓ 正确答案</span>
            <span v-else-if="opt.key === rec.userAnswer" class="opt-mark">你的选择</span>
          </div>
        </div>
        <div v-if="canShowAnswer(rec)" class="saved-answer">
          <p>正确答案：{{ rec.answer }}</p>
          <p v-if="rec.userAnswer">你的选择：{{ rec.userAnswer }}</p>
        </div>
        <div v-if="canShowAnswer(rec) && rec.analysis" class="analysis">
          <b>解析</b>{{ rec.analysis }}
        </div>
        <p v-if="historyNotice(rec.snapshotStatus)" class="analysis">{{ historyNotice(rec.snapshotStatus) }}</p>
        <WrongQuestionTutor v-if="rec.isCorrect === 0 && rec.recordId && rec.snapshotStatus === 'AVAILABLE'"
          :record-id="rec.recordId" />
      </section>
      <div v-if="reviewItems.length < reviewTotal" class="more">
        <el-button size="large" :loading="reviewLoading" @click="loadReviewMore">加载更多</el-button>
      </div>
    </article>

    <!-- 答题模式 -->
    <template v-else>
      <div v-if="!finished" class="card q-card" v-loading="loading">
        <div class="progress-row">
          <span class="p-text">第 {{ idx + 1 }} / {{ records.length }} 题</span>
          <el-progress :percentage="percent" :stroke-width="4" :show-text="false" style="flex:1; margin:0 16px" />
          <span v-if="today" :key="todayStamp" class="today-live" aria-live="polite">今日已判 <b>{{ today.questionCount }}</b> 题 · 正确率 <b>{{ todayRate }}%</b></span>
        </div>
        <div v-if="cur?.subject || cur?.difficulty" class="q-tags">
          <el-tag v-if="cur?.subject" size="small" round>{{ cur.subject }}</el-tag>
          <el-tag v-if="cur?.difficulty" size="small" type="info" round>{{ difficultyLabels[cur.difficulty] }}</el-tag>
        </div>
        <h3 id="q-title" class="q-title">{{ cur?.content }}</h3>
        <!-- 原生单选框：方向键切换，读屏可读出选中状态；视觉上由整行卡片表示 -->
        <div class="opts" role="radiogroup" aria-labelledby="q-title">
          <label
            v-for="(opt, i) in optionsFor(cur)"
            :key="opt.key"
            class="opt"
            :class="{ picked: answer === opt.key, locked: optionsLocked }"
          >
            <input v-model="answer" class="sr-only" type="radio" name="practice-answer" :value="opt.key" :disabled="optionsLocked">
            <span class="opt-key">{{ opt.key }}</span>
            <span class="opt-text">{{ opt.text }}</span>
            <kbd class="opt-kbd" aria-hidden="true">{{ i + 1 }}</kbd>
          </label>
        </div>
        <p class="answer-status" role="status">{{ answerStatus }}</p>
        <div v-if="revealed" ref="feedbackEl" class="feedback" :class="lastCorrect ? 'ok' : 'bad'">
          {{ lastCorrect ? '回答正确' : `回答错误，正确答案：${feedback?.answer}` }}
          <p v-if="feedback?.analysis">解析：{{ feedback.analysis }}</p>
        </div>
        <WrongQuestionTutor v-if="revealed && feedback?.isCorrect === 0 && feedback.recordId"
          :key="feedback.recordId" :record-id="feedback.recordId" />
        <div class="actions">
          <el-button type="primary" size="large" :disabled="!answer || busy || !cur || !!loadError" :loading="answering" @click="submit">
            {{ !revealed ? '提交答案' : (idx === records.length - 1 ? '完成，查看结果' : '下一题') }}<span class="glyph" aria-hidden="true">↵</span>
          </el-button>
          <el-button :disabled="busy" @click="enterReview">查看已保存作答</el-button>
        </div>
        <p class="kbd-hint">
          快捷键：<kbd>A</kbd>–<kbd>D</kbd> 或 <kbd>1</kbd>–<kbd>4</kbd> 选择 · <kbd>Enter</kbd> 提交或进入下一题 · 输入框中不生效
        </p>
      </div>

      <!-- 完成页：交卷后的答题卡 + 成绩格，主操作是“查看回顾” -->
      <article v-else class="report graded q-card">
        <header class="report-head">
          <div>
            <div class="report-label">{{ canSummarize ? '已交卷' : '暂停作答' }}</div>
            <h3 class="report-title">{{ canSummarize ? '本次练习完成' : '暂无可继续作答的题目' }}</h3>
          </div>
        </header>
        <p v-if="!canSummarize" class="graded-sub">不可用题目未提交，不计为答错。可查看已保存作答或重新检查题目。</p>
        <template v-else>
          <div class="sheet-cells" aria-hidden="true">
            <span v-for="(r, i) in records" :key="r.questionId" class="cell" :class="r.isCorrect === 1 ? 'ok' : r.isCorrect === 0 ? 'bad' : 'skip'">{{ String(i + 1).padStart(2, '0') }}</span>
          </div>
          <div class="form-cells">
            <div><span>答对</span><b>{{ correctCount }}<small>题</small></b></div>
            <div><span>答错</span><b>{{ wrongCount }}<small>题</small></b></div>
            <div><span>未作答</span><b>{{ unansweredCount }}<small>题</small></b></div>
            <div><span>正确率</span><b>{{ accuracy }}<small>%</small></b></div>
          </div>
        </template>
        <div class="actions">
          <el-button type="primary" size="large" :disabled="busy" @click="enterReview">查看回顾<span class="glyph" aria-hidden="true">↵</span></el-button>
          <el-button v-if="!canSummarize" :loading="loading" :disabled="answering || reviewLoading" @click="navigate(true)">重新检查题目</el-button>
          <el-button :loading="aiLoading" :disabled="busy || !canSummarize" @click="doAiSummary">生成 AI 总结</el-button>
          <router-link class="again" to="/practice">再来一组</router-link>
        </div>
        <div v-if="aiResult" class="ai-summary" role="status"><b>总结</b>{{ aiResult }}</div>
        <TaskReferencesView v-if="summaryResult" :result="summaryResult" />
      </article>
    </template>
  </div>
</template>

<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, onMounted, ref } from 'vue'
import { useAssistantPage } from '@/composables/assistant-page'
import axios from 'axios'
import { ElMessage } from 'element-plus'
import { useRoute, useRouter } from 'vue-router'
import { getSessionDetail, answerQuestion, getReviewPage, triggerAiSummary, type ReviewRecord, type AnswerResult } from '@/api/practice'
import { getQuestionDetail } from '@/api/question'
import type { StudentQuestion, PracticeRecord, Task } from '@/types/api'
import { historyNotice } from '@/utils/question-history'
import { fallbackReasonLabel } from '@/utils/fallback-reason'
import { ArrowLeft } from '@element-plus/icons-vue'
import WrongQuestionTutor from '@/components/WrongQuestionTutor.vue'
import TaskReferencesView from '@/components/TaskReferencesView.vue'
import { getTodayStat } from '@/api/stat'
import type { StudyStat } from '@/types/api'

const route = useRoute()
const router = useRouter()
const sessionId = route.params.sessionId as string

const loading = ref(false)
const answering = ref(false)
const records = ref<PracticeRecord[]>([])
const qMap = ref<Record<number, StudentQuestion>>({})
const feedback = ref<AnswerResult | null>(null)
const skippedIds = ref(new Set<number>())
const loadError = ref('')

const idx = ref(0)
const answer = ref('')
const revealed = ref(false)
const lastCorrect = ref(false)
const finished = ref(false)
const reviewMode = ref(false)

// 回顾分页
const reviewItems = ref<ReviewRecord[]>([])
const reviewTotal = ref(0)
const reviewPage = ref(1)
const reviewSize = 10
const reviewLoading = ref(false)
const aiLoading = ref(false)
const summaryTask = ref<Task>()
const summaryResult = computed(() => summaryTask.value?.status === 'SUCCESS' ? summaryTask.value.resultPayload : undefined)
const aiResult = computed(() => {
  if (!summaryTask.value) return ''
  const result = summaryResult.value
  if (!result) return 'AI 总结失败：' + (summaryTask.value.errorMessage || '未知错误')
  const weakPoints = result.weakPoints?.length ? '本次错题涉及：' + result.weakPoints.join('、') : ''
  const reason = fallbackReasonLabel(result.fallbackReason)
  const mode = result.explanationMode === 'ai' ? 'AI解释' : reason ? `规则总结（AI未采用：${reason}）` : '规则总结'
  return `${result.answer || '无总结内容'}\n${weakPoints}\n${mode}`
})
const busy = computed(() => loading.value || answering.value || reviewLoading.value || aiLoading.value)
const valid = (record: PracticeRecord) => record.gradingStatus == null || record.gradingStatus === 'valid'
const hasPending = computed(() => records.value.some(r => valid(r) && r.isCorrect == null))
const canSummarize = computed(() => records.value.some(valid) && !hasPending.value)

const cur = computed<StudentQuestion | undefined>(() => {
  const rec = records.value[idx.value]
  return rec ? qMap.value[rec.questionId] : undefined
})
const optionsFor = (q?: StudentQuestion | ReviewRecord) => [
  { key: 'A', text: q?.optionA },
  { key: 'B', text: q?.optionB },
  { key: 'C', text: q?.optionC },
  { key: 'D', text: q?.optionD }
].filter(opt => opt.text != null)
const percent = computed(() => Math.round((idx.value / (records.value.length || 1)) * 100))
const difficultyLabels: Record<string, string> = { EASY: '简单', MEDIUM: '中等', HARD: '困难' }
const optionsLocked = computed(() => revealed.value || busy.value || Boolean(loadError.value))
const answerStatus = computed(() => !revealed.value && answer.value
  ? `已选择 ${answer.value}，提交前可以修改。`
  : '')
const feedbackEl = ref<HTMLElement>()

// 答题快捷键：A–D / 1–4 选择，Enter 提交或进入下一题。
// 焦点在输入框、按钮、链接内时交给浏览器默认行为，避免与追问输入、按钮回车重复触发。
function onKeydown(event: KeyboardEvent) {
  if (reviewMode.value || finished.value || event.defaultPrevented || event.isComposing) return
  if (event.altKey || event.ctrlKey || event.metaKey) return
  const target = event.target instanceof HTMLElement ? event.target : null
  const onAnswerRadio = target instanceof HTMLInputElement && target.name === 'practice-answer'
  if (target && !onAnswerRadio && (target.isContentEditable || target.closest('input, textarea, select, button, a, [role="dialog"]'))) return
  const options = optionsFor(cur.value)
  const key = event.key.toUpperCase()
  const option = /^[1-4]$/.test(key) ? options[Number(key) - 1] : options.find(opt => opt.key === key)
  if (option) {
    if (!optionsLocked.value) answer.value = option.key
    event.preventDefault()
    return
  }
  if (event.key !== 'Enter' || event.repeat) return
  if (busy.value || loadError.value || !cur.value || (!revealed.value && !answer.value)) return
  event.preventDefault()
  void submit()
}
// 学情实时更新：每提交一题重新读取今日统计（读失败只保留旧值，不影响作答）
const today = ref<StudyStat>()
const todayStamp = ref(0)
const todayRate = computed(() => today.value?.questionCount ? Math.round(today.value.correctCount / today.value.questionCount * 100) : 0)
async function refreshToday() {
  try { today.value = await getTodayStat(); todayStamp.value++ } catch { /* 保留旧值 */ }
}
const correctCount = computed(() => records.value.filter(r => r.isCorrect === 1).length)
const wrongCount = computed(() => records.value.filter(r => r.isCorrect === 0).length)
const unansweredCount = computed(() => records.value.filter(r => r.isCorrect == null).length)
const accuracy = computed(() =>
  correctCount.value + wrongCount.value ? Math.round(correctCount.value / (correctCount.value + wrongCount.value) * 100) : 0)

function optClass(rec: ReviewRecord, key: string) {
  const correct = canShowAnswer(rec) ? rec.answer : undefined
  return {
    'opt-correct': key === correct,
    'opt-wrong': Boolean(correct) && key === rec.userAnswer && key !== correct
  }
}

const canShowAnswer = (rec: ReviewRecord) => rec.isCorrect != null &&
  (rec.snapshotStatus === 'AVAILABLE' || rec.snapshotStatus === 'PARTIAL') && Boolean(rec.answer)

const readRecords = async () => (await getSessionDetail(sessionId))
  .slice().sort((a, b) => (a.orderIndex || 0) - (b.orderIndex || 0))

// Only explicit unavailability permits skipping. Transport failures keep a retry path.
async function findNext(list: PracticeRecord[], skipped: Set<number>) {
  for (let index = 0; index < list.length; index++) {
    const rec = list[index]
    if (rec.isCorrect != null) continue
    if (!valid(rec)) skipped.add(rec.questionId)
    if (skipped.has(rec.questionId)) continue
    try {
      return { index, question: await getQuestionDetail(rec.questionId), skipped }
    } catch (error) {
      if (!axios.isAxiosError(error) || error.response?.status !== 404) throw error
      skipped.add(rec.questionId)
    }
  }
  return { index: -1, question: undefined, skipped }
}

function showNext(list: PracticeRecord[], next: Awaited<ReturnType<typeof findNext>>) {
  records.value = list
  skippedIds.value = next.skipped
  if (next.question) {
    idx.value = next.index
    qMap.value[list[next.index].questionId] = next.question
  }
  answer.value = ''
  revealed.value = false
  feedback.value = null
  finished.value = next.index < 0
  reviewMode.value = false
}

async function showReview(list: PracticeRecord[]) {
  const result = await getReviewPage(sessionId, { pageNum: 1, pageSize: reviewSize })
  records.value = list
  reviewPage.value = 1
  reviewTotal.value = result.total
  reviewItems.value = result.list
  reviewMode.value = true
}

async function navigate(refresh = false, initial = false) {
  if (busy.value) return
  loading.value = true
  loadError.value = ''
  try {
    const list = refresh ? await readRecords() : records.value
    if (initial && list.length && list.every(r => r.isCorrect != null)) {
      await showReview(list)
    } else {
      const next = await findNext(list, refresh ? new Set<number>() : new Set(skippedIds.value))
      showNext(list, next)
    }
  } catch (error) {
    if (!axios.isCancel(error)) loadError.value = '加载题目失败，请重试。已保存的作答不会改变。'
  } finally { loading.value = false }
}

async function recoverSubmission(questionId: number) {
  const list = await readRecords()
  const record = list.find(r => r.questionId === questionId)
  if (!record) throw new Error('作答记录已不可用')
  if (record.isCorrect != null) {
    await showReview(list)
    ElMessage.info('该题已提交，已同步服务端保存的作答。')
    return
  }
  const skipped = new Set(skippedIds.value)
  let unavailable = !valid(record)
  if (!unavailable) {
    try {
      // Recheck even if a question was previously loaded: it may have been withdrawn.
      qMap.value[questionId] = await getQuestionDetail(questionId)
    } catch (error) {
      if (!axios.isAxiosError(error) || error.response?.status !== 404) throw error
      unavailable = true
    }
  }
  if (unavailable) {
    skipped.add(questionId)
    showNext(list, await findNext(list, skipped))
  } else {
    records.value = list
    // A configuration conflict is not a withdrawal and must not silently skip a valid item.
    loadError.value = '提交未成功，请核对错误提示后重试加载。'
  }
}

const submit = async () => {
  if (busy.value || loadError.value || !cur.value) return
  if (!revealed.value) {
    const rec = records.value[idx.value]
    answering.value = true
    try {
      const result = await answerQuestion(sessionId, { questionId: rec.questionId, answer: answer.value })
      feedback.value = result
      rec.isCorrect = result.isCorrect
      rec.userAnswer = result.userAnswer
      lastCorrect.value = result.isCorrect === 1
      revealed.value = true
      void refreshToday()
      // 手机上反馈可能落在选项下方视野外，提交后就地滚入视野
      await nextTick()
      feedbackEl.value?.scrollIntoView({
        block: 'nearest',
        behavior: window.matchMedia('(prefers-reduced-motion: reduce)').matches ? 'auto' : 'smooth'
      })
    } catch (error) {
      if (axios.isCancel(error)) return
      if (axios.isAxiosError(error) && [404, 409].includes(error.response?.status || 0)) {
        try { await recoverSubmission(rec.questionId) } catch (recoveryError) {
          if (!axios.isCancel(recoveryError)) loadError.value = '同步作答失败，请重试加载以确认服务端记录。'
        }
      }
    } finally {
      answering.value = false
    }
  } else {
    await navigate()
  }
}

const enterReview = async () => {
  if (busy.value) return
  loading.value = true
  try {
    await showReview(await readRecords())
    loadError.value = ''
  } catch {
    // Keep the current view; the request wrapper displays the error.
  } finally { loading.value = false }
}

const loadReviewMore = async () => {
  if (busy.value) return
  reviewLoading.value = true
  try {
    const r = await getReviewPage(sessionId, { pageNum: reviewPage.value + 1, pageSize: reviewSize })
    reviewPage.value++
    reviewItems.value = [...reviewItems.value, ...r.list]
  } catch {
    // Keep the current page and allow retrying the same next page.
  } finally { reviewLoading.value = false }
}

const doAiSummary = async () => {
  if (busy.value || !canSummarize.value) return
  aiLoading.value = true
  summaryTask.value = undefined
  try {
    summaryTask.value = await triggerAiSummary(sessionId)
  } catch {
    // The shared request wrapper displays the server's error, including missing snapshots.
  } finally { aiLoading.value = false }
}

useAssistantPage(() => ({ page: 'practice', sessionId, selectedQuestionIds: !reviewMode.value && cur.value ? [cur.value.id] : [], visibleQuestionIds: reviewMode.value ? reviewItems.value.map(item => item.questionId) : (cur.value ? [cur.value.id] : []) }))
onMounted(() => {
  window.addEventListener('keydown', onKeydown)
  void navigate(true, true)
  void refreshToday()
})
onBeforeUnmount(() => window.removeEventListener('keydown', onKeydown))
</script>

<style scoped lang="scss">
/* 答题纸：宋体题干、键帽选项、批改红只用于判错 */
.notice { margin: 16px 0; }
.notice .el-button { margin-top: 10px; }
.saved-answer { margin-top: 14px; font-size: 14px; }
/* 回顾报告与完成页的通用纸面排版见 styles/report.scss */
.report { margin-top: 16px; }
.head-act { margin-left: auto; }
.summary { grid-template-columns: repeat(5, minmax(0, 1fr)); margin-top: 18px; }
.sum-num.ok { color: var(--green); }
.sum-num.bad { color: var(--red-text); }
.review-sec.q-card { padding: 22px 0; margin: 0; border-bottom: 1px solid var(--rule); }
.review-sec:last-of-type { border-bottom: 0; }
.verdict { flex-shrink: 0; font-size: 13px; font-weight: 600; color: var(--ink-3); line-height: 1.8; }
.verdict.ok { color: var(--green); }
.verdict.bad { color: var(--red-text); }
.analysis b { font-family: var(--serif); color: var(--ink); margin-right: 8px; }
.graded.q-card { padding: 26px 40px 24px; }
.graded-sub { color: var(--ink-2); margin: 14px 0 0; }
.sheet-cells { display: flex; flex-wrap: wrap; gap: 6px; margin: 20px 0 18px; }
.cell {
  position: relative; width: 36px; height: 36px; border-radius: 4px;
  display: grid; place-items: center; font: 12px var(--mono); color: var(--ink-2);
  border: 1px solid var(--rule);
}
.cell.ok, .cell.bad { background: var(--paper-3); border-color: var(--paper-3); color: var(--ink); }
.cell.bad { color: var(--red-text); }
/* 判错：红色 ✕ 填满整格，题号仍可读 */
.cell.bad::after { content: ""; position: absolute; inset: 4px; pointer-events: none; opacity: .85;
  background:
    linear-gradient(to top right, transparent calc(50% - 1px), var(--red) calc(50% - 1px), var(--red) calc(50% + 1px), transparent calc(50% + 1px)),
    linear-gradient(to top left, transparent calc(50% - 1px), var(--red) calc(50% - 1px), var(--red) calc(50% + 1px), transparent calc(50% + 1px)); }
.cell.skip { color: var(--ink-3); background: repeating-linear-gradient(135deg, transparent 0 4px, rgba(35, 33, 29, .06) 4px 6px); }
.again { font-weight: 600; font-size: 14px; margin-left: auto; }
.ai-summary { margin-top: 18px; padding: 4px 0 4px 14px; border-left: 2px solid var(--pen); white-space: pre-wrap; line-height: 1.8; color: var(--ink); }
.ai-summary b { font-family: var(--serif); margin-right: 8px; }
.q-card { padding: 26px 30px; margin-bottom: 16px; }
.q-tags { display: flex; flex-wrap: wrap; gap: 8px; margin-bottom: 12px; }
.progress-row { display: flex; align-items: center; margin-bottom: 20px; }
.p-text { color: var(--ink-2); font-size: 13px; white-space: nowrap; font-family: var(--serif); font-weight: 700; }
.today-live { font-size: 12.5px; color: var(--ink-3); white-space: nowrap; animation: today-bump .6s ease; }
.today-live b { color: var(--ink); font-family: var(--mono); font-weight: 600; }
@keyframes today-bump { 30% { color: var(--pen); transform: translateY(-2px); } }
.q-title { font-family: var(--serif); font-size: 18px; font-weight: 400; margin: 0 0 20px; line-height: 1.85; }
.q-head { display: flex; align-items: flex-start; gap: 10px; margin-bottom: 16px; }
.q-head .el-tag { flex-shrink: 0; }
.q-no { width: 26px; height: 26px; display: grid; place-items: center; font: 600 13px var(--mono); color: var(--ink-3); flex-shrink: 0; }
.q-content { flex: 1; min-width: 0; overflow-wrap: anywhere; font-family: var(--serif); font-size: 16px; line-height: 1.8; }

.opts { display: flex; flex-direction: column; gap: 8px; }
.opt {
  position: relative; display: flex; align-items: center; gap: 16px;
  min-height: 52px; padding: 6px 10px 6px 6px; box-sizing: border-box;
  border-radius: 8px; background: transparent; cursor: pointer;
  font-family: var(--serif); font-size: 17px; color: var(--ink);
  transition: background-color .15s ease;
}
.opt:not(.static):not(.locked):hover { background: rgba(227, 221, 207, .45); }
.opt.picked { color: var(--pen); }
.opt.locked, .opt.static { cursor: default; }
.opt:has(input:focus-visible) { outline: 2px solid var(--pen); outline-offset: 2px; }
/* 选项字母是一颗键帽：有 2px 键程，选中时按下去 */
.opt-key {
  width: 42px; height: 42px; border-radius: 9px; flex-shrink: 0;
  display: grid; place-items: center; font: 700 16px var(--mono); color: var(--ink);
  background: linear-gradient(180deg, #fffdf8 0%, #f1ece1 100%);
  box-shadow: inset 0 1px 0 #fff, 0 0 0 1px #cfc6b3, 0 var(--travel) 0 1px #c6bca7, 0 calc(var(--travel) + 6px) 12px -6px rgba(35, 33, 29, .4);
  transition: transform .06s ease-out, box-shadow .06s ease-out;
}
.opt.picked .opt-key {
  color: #fff; background: linear-gradient(180deg, #3a5788, #2b4573); transform: translateY(var(--travel));
  box-shadow: inset 0 1px 0 rgba(255, 255, 255, .18), 0 0 0 1px #233a62, 0 2px 4px -2px rgba(30, 49, 82, .5);
}
.opt-text { flex: 1; line-height: 1.6; }
kbd, .opt-kbd { font: 11px var(--mono); color: var(--ink-3); padding: 1px 5px; border-radius: 4px; background: var(--paper-2); }
.answer-status { min-height: 20px; margin: 12px 0 0; font-size: 13px; color: var(--ink-2); }
.kbd-hint { margin: 16px 0 0; font-size: 12px; color: var(--ink-3); text-align: right; line-height: 2; }
@media (prefers-reduced-motion: reduce) { .opt, .opt-key { transition: none; } .today-live { animation: none; } }
@media (max-width: 640px) {
  .page { padding: 16px 12px; }
  .q-card { padding: 16px 14px; }
  .progress-row { margin-bottom: 12px; flex-wrap: wrap; row-gap: 6px; }
  .today-live { width: 100%; }
  .q-title { font-size: 17px; margin-bottom: 14px; }
  .opt { min-height: 48px; padding: 4px; gap: 12px; font-size: 16px; }
  .opt-key { width: 40px; height: 40px; }
  .opt-kbd, .kbd-hint { display: none; }
  .actions { flex-direction: column; align-items: stretch; margin-top: 14px; }
  .actions .el-button { width: 100%; min-height: 44px; }
  .summary { grid-template-columns: repeat(3, minmax(0, 1fr)); }
  .summary > div { border-bottom: 1px solid #cfc6b3; }
  .summary > div:nth-child(2n) { border-right: 1px solid #cfc6b3; }
  .summary > div:nth-child(3n) { border-right: 0; }
  .summary > div:nth-child(n+4) { border-bottom: 0; }
  .graded.q-card { padding: 18px 16px; }
  .again { margin-left: 0; text-align: center; }
}
.opt-mark { font: 600 12px -apple-system, 'PingFang SC', sans-serif; margin-left: auto; }
.opt-correct { color: var(--green); }
.opt-correct .opt-key { background: var(--green); color: #fff; box-shadow: 0 0 0 1px #24553e; transform: translateY(var(--travel)); }
.opt-correct .opt-mark { color: var(--green); }
.opt-wrong { color: var(--red-text); }
.opt-wrong .opt-key { background: var(--red); color: #fff; box-shadow: 0 0 0 1px #8f2e25; transform: translateY(var(--travel)); }
.opt-wrong .opt-mark { color: var(--red-text); }

.feedback {
  margin-top: 16px; padding: 14px 16px; border-radius: 8px; font-weight: 600;
  background: var(--paper-card); box-shadow: 0 0 0 1px var(--rule);
  animation: feedback-in .28s cubic-bezier(.2, .8, .2, 1);
}
.feedback.ok { color: var(--green); }
.feedback.bad { color: var(--red-text); }
.feedback p { margin: 8px 0 0; font-weight: 400; color: var(--ink); line-height: 1.8; }
@keyframes feedback-in { from { opacity: 0; transform: translateY(6px); } }
.actions { margin-top: 20px; padding-top: 18px; border-top: 1px solid var(--rule); display: flex; flex-wrap: wrap; gap: 12px; align-items: center; }
.actions .el-button + .el-button { margin-left: 0; }
.analysis {
  margin-top: 14px; padding: 4px 0 4px 14px; border-left: 2px solid var(--rule);
  color: var(--ink-2); font-size: 14px; line-height: 1.8;
}
.more { text-align: center; margin: 16px 0; }
@media (prefers-reduced-motion: reduce) { .feedback { animation: none; } }
</style>
