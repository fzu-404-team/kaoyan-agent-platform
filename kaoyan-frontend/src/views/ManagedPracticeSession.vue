<template>
  <div class="page" v-loading="loading">
    <el-page-header title="返回练习" @back="router.push('/practice')" />
    <el-alert v-if="error" :title="error" type="error" :closable="false" />
    <el-button v-if="error" @click="load">重新读取服务端进度</el-button>
    <template v-if="state">
      <h2>{{ state.kind === 'DIAGNOSTIC' ? '单选诊断' : '练习' }} · {{ state.state === 'RUNNING' ? '进行中' : '已结束' }}</h2>
      <el-alert v-if="state.kind === 'DIAGNOSTIC'" title="诊断结束后统一展示正误与解析。局部诊断不能估计完整408分数。" :closable="false" />
      <p v-for="m in state.blueprint.missing" :key="m.subject + m.difficulty">缺题：{{ m.subject }} / {{ m.difficulty }}，缺 {{ m.missing }} 题</p>
      <div class="answer-card">
        <el-button
          v-for="({ item, type, label }, i) in answerCard"
          :key="item.itemId"
          :type="type"
          :aria-current="i === index ? 'step' : undefined"
          :aria-label="`第 ${i + 1} 题，${label}${!item.withdrawn && item.hintLevelUsed ? '，已使用提示' : ''}`"
          plain
          @click="move(i)"
        >{{ i + 1 }}{{ item.withdrawn ? '撤回' : item.hintLevelUsed ? '提示' : '' }}</el-button>
      </div>
      <section v-if="current" class="card question">
        <p class="q-meta"><strong>第 {{ index + 1 }} 题</strong><span>共 {{ state.items.length }} 题</span><span>{{ current.subject }}</span><span>{{ current.knowledgePoint }}</span><span>{{ difficultyLabel[current.difficulty] ?? current.difficulty }}</span>
          <span v-if="today" :key="todayStamp" class="today-live" aria-live="polite">今日已判 <b>{{ today.questionCount }}</b> 题 · 正确率 <b>{{ todayRate }}%</b></span></p>
        <h3 class="q-stem">{{ current.content }}</h3>
        <el-alert v-if="current.withdrawn" title="该版本已撤回，不参与作答与有效统计。" type="warning" :closable="false" />
        <el-radio-group v-else v-model="answer" :disabled="current.submitted || state.state !== 'RUNNING' || loading" @change="draft">
          <el-radio v-for="option in options" :key="option.key" :value="option.key">
            <span class="opt-key" aria-hidden="true">{{ option.key }}</span><span class="opt-text"><span class="sr-only">{{ option.key }}. </span>{{ option.text }}</span>
            <span v-if="currentGrade === 0 && option.key === current.userAnswer" class="option-mark wrong">你的选择</span>
            <span v-if="currentGrade === 0 && option.key === current.answer" class="option-mark correct">正确答案</span>
          </el-radio>
        </el-radio-group>
        <p v-if="saveMessage" role="status">{{ saveMessage }}</p>
        <p v-if="current.submitted">已提交：{{ current.userAnswer }}</p>
        <template v-if="currentGrade != null">
          <el-tag :type="currentGrade === 1 ? 'success' : 'danger'">{{ currentGrade === 1 ? '答对' : '答错' }}</el-tag>
          <p>标准答案：{{ current.answer }}</p><p>{{ current.analysis }}</p>
          <WrongQuestionTutor v-if="currentGrade === 0" :key="current.itemId" :record-id="current.itemId" />
        </template>
        <p v-if="hintText">提示：{{ hintText }}</p>
        <div class="actions" v-if="state.state === 'RUNNING'">
          <el-button type="primary" :disabled="!answer || current.submitted || current.withdrawn || loading || !!error" @click="submit">提交本题<span class="glyph" aria-hidden="true">↵</span></el-button>
          <el-button v-if="state.kind !== 'DIAGNOSTIC' && !current.submitted && !current.withdrawn" :disabled="loading" @click="hint">{{ current.hintLevelUsed >= 1 ? '查看解题方向' : '查看概念提示' }}</el-button>
          <el-button :disabled="loading" @click="finish">结束批次并查看结果</el-button>
        </div>
        <p v-if="state.state === 'RUNNING'" class="kbd-hint">快捷键：<kbd>A</kbd>–<kbd>D</kbd> 或 <kbd>1</kbd>–<kbd>4</kbd> 选择并保存草稿 · <kbd>Enter</kbd> 提交本题 · <kbd>←</kbd> <kbd>→</kbd> 切换题目 · 输入框中不生效</p>
      </section>
      <!-- 批次结果：成绩格 + 注；独立与辅助分开统计 -->
      <article v-if="result && state.state !== 'RUNNING'" class="report batch-result">
        <header class="report-head">
          <div><div class="report-label">{{ state.kind === 'DIAGNOSTIC' ? '诊断结果' : '批次结果' }}</div><h3 class="report-title">批次结果</h3></div>
          <dl v-if="result.diagnosticReferenceScore != null" class="report-meta"><dt>单选诊断参考分</dt><dd>{{ result.diagnosticReferenceScore }} / 150</dd></dl>
        </header>
        <div class="form-cells result-cells">
          <div><span>有效已答 · 未答 {{ result.unanswered }}</span><b>{{ result.answered }}<small>题</small></b></div>
          <div><span>正确</span><b>{{ result.correct }}<small>题</small></b></div>
          <div><span>正确率</span><b>{{ percent(result.accuracy) }}</b></div>
          <div><span>独立正确率 · 提示辅助 {{ result.assisted }}</span><b>{{ percent(result.independentAccuracy) }}</b></div>
        </div>
        <p class="result-line">有效已答 {{ result.answered }} · 未答 {{ result.unanswered }} · 撤回 {{ result.withdrawn }} · 正确 {{ result.correct }}</p>
        <footer class="report-foot">
          <b>注</b>
          <div>
            <p>{{ result.notice }}</p>
            <p v-if="result.profilePending">学情正在后台更新，可在学习统计中查看。</p>
            <p v-if="result.profileUpdateFailed" role="alert" class="warn">学情更新失败，已保留判分记录，请联系维护者检查后台事件。</p>
          </div>
        </footer>
        <div class="actions">
          <el-button type="primary" @click="router.push('/stat')">查看学情画像<span class="glyph" aria-hidden="true">↵</span></el-button>
          <router-link class="again" to="/practice">再来一组</router-link>
        </div>
      </article>
    </template>
  </div>
</template>
<script setup lang="ts">
import WrongQuestionTutor from '@/components/WrongQuestionTutor.vue'
import { computed, onBeforeUnmount, onMounted, ref } from 'vue'
import { getTodayStat } from '@/api/stat'
import type { StudyStat } from '@/types/api'
import { onBeforeRouteLeave, useRoute, useRouter } from 'vue-router'
import { ElMessage, ElMessageBox } from 'element-plus'
import { managedState, managedResult, saveProgress, submitManaged, finishManaged, managedHint, type ManagedItem, type ManagedState, type ManagedResult } from '@/api/learning'
const route = useRoute(), router = useRouter(), id = String(route.params.sessionId)
const state = ref<ManagedState>(), result = ref<ManagedResult>(), index = ref(0), answer = ref('')
const loading = ref(false), error = ref(''), saveMessage = ref(''), hintText = ref('')
// Preserve the same request ID and content after an uncertain transport result.
let pending: { itemId: number; answer: string; id: string } | undefined
const current = computed(() => state.value?.items[index.value])
const diagnosticRunning = computed(() => state.value?.kind === 'DIAGNOSTIC' && state.value.state === 'RUNNING')

function publishedGrade(item: ManagedItem) {
  if (diagnosticRunning.value || item.withdrawn || !item.submitted) return null
  return item.isCorrect
}

const currentGrade = computed(() => current.value ? publishedGrade(current.value) : null)
const answerCard = computed(() => state.value?.items.map(item => {
  const grade = publishedGrade(item)
  if (grade === 1) return { item, type: 'success', label: '答对' } as const
  if (grade === 0) return { item, type: 'danger', label: '答错' } as const
  const label = item.withdrawn ? '已撤回' : item.submitted ? '已提交，待公布判分' : '未作答'
  return { item, type: 'info', label } as const
}) ?? [])

const options = computed(() => ['A', 'B', 'C', 'D'].map(key => ({ key, text: current.value?.[`option${key}` as 'optionA'] })).filter(o => o.text))
const difficultyLabel: Record<string, string> = { EASY: '简单', MEDIUM: '中等', HARD: '困难' }
const percent = (v: number | null) => v == null ? '暂无数据' : `${Math.round(v * 100)}%`
function show() { answer.value = current.value?.userAnswer || current.value?.draftAnswer || ''; hintText.value = '' }
async function load() {
  loading.value = true; error.value = ''
  try {
    state.value = await managedState(id); index.value = Math.min(state.value.currentIndex, state.value.items.length - 1); show()
    if (state.value.state !== 'RUNNING') result.value = await managedResult(id)
  } catch { error.value = '读取失败，请重试。服务端已保存的进度不会丢失。' }
  finally { loading.value = false }
}
async function draft() {
  if (!state.value || !current.value || loading.value) return
  loading.value = true; saveMessage.value = '正在保存'; error.value = ''
  try { state.value = await saveProgress(id, state.value.revision, index.value, { [current.value.itemId]: answer.value }); saveMessage.value = '已保存到服务端' }
  catch { error.value = '草稿保存失败或版本冲突，请重新读取服务端进度后再操作。'; saveMessage.value = '尚未保存' }
  finally { loading.value = false }
}
async function move(value: number) {
  if (loading.value || error.value) return
  index.value = value; show(); saveMessage.value = ''
  if (state.value?.state === 'RUNNING') {
    loading.value = true
    try { state.value = await saveProgress(id, state.value.revision, index.value, {}) }
    catch { error.value = '位置保存失败，请重新读取。' }
    finally { loading.value = false }
  }
}
// 学情实时更新：提交后重新读取今日统计（失败只保留旧值，不影响作答）
const today = ref<StudyStat>(), todayStamp = ref(0)
const todayRate = computed(() => today.value?.questionCount ? Math.round(today.value.correctCount / today.value.questionCount * 100) : 0)
async function refreshToday() { try { today.value = await getTodayStat(); todayStamp.value++ } catch { /* 保留旧值 */ } }
async function submit() {
  if (!current.value || loading.value || error.value) return
  if (pending && (pending.itemId !== current.value.itemId || pending.answer !== answer.value)) {
    ElMessage.info('上次提交结果尚未确认，请先重新读取进度。'); return
  }
  pending ??= { itemId: current.value.itemId, answer: answer.value, id: crypto.randomUUID() }
  loading.value = true
  try { await submitManaged(id, current.value, pending.answer, pending.id); pending = undefined; await load(); void refreshToday() }
  catch { error.value = '提交结果尚未确认，请重新读取进度；相同内容重试不会重复计数。' }
  finally { loading.value = false }
}
async function finish() {
  try { await ElMessageBox.confirm('结束后不能继续作答。未提交选择不计作答，未答不计错题。', '结束批次') } catch { return }
  loading.value = true
  try { result.value = await finishManaged(id); state.value = result.value.session; show() }
  catch { error.value = '结束结果尚未确认，可重新读取或重复结束。' }
  finally { loading.value = false }
}
async function hint() {
  if (!current.value) return
  loading.value = true
  try {
    const response = await managedHint(id, current.value.itemId, Math.min(current.value.hintLevelUsed + 1, 2))
    hintText.value = response.available ? response.text || '' : '该题尚未提供已审核提示'
    current.value.hintLevelUsed = response.hintLevelUsed
  } finally { loading.value = false }
}
// 快捷键：A–D / 1–4 选择并保存草稿，Enter 提交本题，← → 切换题目（位置由服务端保存）
function onKeydown(event: KeyboardEvent) {
  if (!state.value || state.value.state !== 'RUNNING' || event.isComposing || event.metaKey || event.ctrlKey || event.altKey) return
  const target = event.target instanceof HTMLElement ? event.target : null
  const onRadio = target instanceof HTMLInputElement && target.type === 'radio'
  if (target && !onRadio && target.closest('input, textarea, select, button, a, [role="dialog"]')) return
  if (loading.value || error.value) return
  const item = current.value
  const key = event.key.toUpperCase()
  const option = /^[1-4]$/.test(key) ? options.value[Number(key) - 1] : options.value.find(o => o.key === key)
  if (option) {
    event.preventDefault()
    if (item && !item.submitted && !item.withdrawn && answer.value !== option.key) { answer.value = option.key; void draft() }
    return
  }
  if (event.key === 'Enter' && !event.repeat) {
    if (item && answer.value && !item.submitted && !item.withdrawn) { event.preventDefault(); void submit() }
    return
  }
  if (event.key === 'ArrowLeft' || event.key === 'ArrowRight') {
    const next = index.value + (event.key === 'ArrowLeft' ? -1 : 1)
    if (next >= 0 && next < state.value.items.length) { event.preventDefault(); void move(next) }
  }
}
onBeforeRouteLeave(() => !loading.value)
onMounted(() => { void load(); void refreshToday(); window.addEventListener('keydown', onKeydown) })
onBeforeUnmount(() => window.removeEventListener('keydown', onKeydown))
</script>
<style scoped>
/* 答题纸：宋体题干、键帽选项；答题卡格子沿用 Element 的语义色（答对绿、判错红） */
.page h2 { font-family: var(--serif); font-size: 22px; margin: 14px 0 10px; }
.question { padding: 26px 30px; margin-top: 16px; overflow-wrap: anywhere; }
.answer-card, .actions { display: flex; gap: 8px; flex-wrap: wrap; margin: 16px 0; }
.answer-card .el-button, .actions .el-button + .el-button { margin-left: 0; }
.answer-card .el-button { min-width: 42px; height: 40px; padding: 0 10px; font-family: var(--mono); }
.answer-card [aria-current="step"] { outline: 2px solid var(--ink); outline-offset: 2px; }
.actions { padding-top: 18px; border-top: 1px solid var(--rule); align-items: center; }
.q-meta { display: flex; flex-wrap: wrap; align-items: baseline; gap: 4px 14px; color: var(--ink-3); font-size: 13px; margin: 0 0 12px; }
.q-meta strong { color: var(--ink); font-family: var(--serif); font-size: 16px; }
.today-live { margin-left: auto; font-size: 12.5px; white-space: nowrap; animation: today-bump .6s ease; }
.today-live b { color: var(--ink); font-family: var(--mono); font-weight: 600; }
@keyframes today-bump { 30% { color: var(--pen); transform: translateY(-2px); } }
.q-stem { font-family: var(--serif); font-size: 18px; font-weight: 400; line-height: 1.85; margin: 0 0 18px; }
.el-radio-group { display: flex; flex-direction: column; align-items: stretch; gap: 8px; }
.el-radio { height: auto; white-space: normal; margin: 0; padding: 6px 10px 6px 6px; border-radius: 8px; }
.el-radio:hover { background: rgba(227, 221, 207, .45); }
/* 保留原生单选供键盘与读屏使用，只隐藏圆点外观；字母由键帽承担 */
:deep(.el-radio__input) { position: absolute; opacity: 0; pointer-events: none; }
:deep(.el-radio__label) { display: flex; align-items: center; gap: 16px; padding: 0; white-space: normal; line-height: 1.6; font-family: var(--serif); font-size: 17px; color: var(--ink); width: 100%; }
.el-radio.is-checked :deep(.el-radio__label) { color: var(--pen); }
.el-radio:has(input:focus-visible) { outline: 2px solid var(--pen); outline-offset: 2px; }
.opt-key {
  width: 42px; height: 42px; border-radius: 9px; flex-shrink: 0;
  display: grid; place-items: center; font: 700 16px var(--mono); color: var(--ink);
  background: linear-gradient(180deg, #fffdf8 0%, #f1ece1 100%);
  box-shadow: inset 0 1px 0 #fff, 0 0 0 1px #cfc6b3, 0 var(--travel) 0 1px #c6bca7, 0 calc(var(--travel) + 6px) 12px -6px rgba(35, 33, 29, .4);
  transition: transform .06s ease-out, box-shadow .06s ease-out;
}
.el-radio.is-checked .opt-key {
  color: #fff; background: linear-gradient(180deg, #3a5788, #2b4573); transform: translateY(var(--travel));
  box-shadow: inset 0 1px 0 rgba(255, 255, 255, .18), 0 0 0 1px #233a62, 0 2px 4px -2px rgba(30, 49, 82, .5);
}
.el-radio.is-disabled .opt-key { opacity: .85; }
.opt-text { flex: 1; }
.option-mark { display: inline-block; margin-inline-start: 8px; padding: 0 6px; border-radius: 4px; font: 600 12px/1.8 -apple-system, 'PingFang SC', sans-serif; }
.option-mark.wrong { background: var(--red-tint); color: var(--red-text); }
.option-mark.correct { background: var(--green-tint); color: var(--green); }
.batch-result { margin-top: 16px; }
.result-cells { margin-top: 18px; }
.result-line { margin: 10px 0 0; font-size: 12.5px; color: var(--ink-3); }
.batch-result .report-foot { margin-top: 14px; border-top: 1px solid var(--rule); }
.batch-result .warn { color: var(--ochre-text); }
.batch-result .actions { border-top: 0; padding-top: 0; }
.again { font-weight: 600; font-size: 14px; margin-left: auto; }
.kbd-hint { margin: 6px 0 0; font-size: 12px; color: var(--ink-3); line-height: 2; }
@media (max-width: 640px) {
  .question { padding: 16px 14px; }
  .q-stem { font-size: 17px; }
  :deep(.el-radio__label) { font-size: 16px; gap: 12px; }
  .opt-key { width: 40px; height: 40px; }
  .kbd-hint { display: none; }
  .today-live { margin-left: 0; width: 100%; }
}
@media (prefers-reduced-motion: reduce) { .opt-key { transition: none; } .today-live { animation: none; } }
</style>
