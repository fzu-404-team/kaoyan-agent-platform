<template>
  <div class="page home">
    <div class="greet">
      <h2 class="page-title">{{ greeting }}，{{ userStore.userInfo?.username }}</h2>
    </div>

    <!-- 主角：接着上次做。批次号只是本机便利记录，状态与进度一律向服务端确认 -->
    <section v-if="resume" class="card resume" aria-labelledby="resume-title">
      <div class="resume-main">
        <div class="label">接着上次做</div>
        <h3 id="resume-title" class="resume-title">{{ resume.title }}</h3>
        <p class="resume-sub">
          第 {{ resume.current + 1 }} / {{ resume.cells.length }} 题 · 已提交 {{ resume.submitted }} 题<template v-if="resume.drafts"> · {{ resume.drafts }} 份草稿</template>
        </p>
        <div class="cells" aria-hidden="true">
          <span v-for="(c, i) in resume.cells" :key="i" class="cell" :class="[c, { now: i === resume.current }]">{{ String(i + 1).padStart(2, '0') }}</span>
        </div>
      </div>
      <div class="resume-act">
        <el-button type="primary" size="large" @click="continuePractice">继续作答<span class="glyph" aria-hidden="true">↵</span></el-button>
        <router-link to="/practice">换一组题</router-link>
      </div>
    </section>
    <section v-else class="card resume" aria-labelledby="resume-title">
      <div class="resume-main">
        <div class="label">开始今天的一组</div>
        <h3 id="resume-title" class="resume-title">按科目和难度抽题</h3>
        <p class="resume-sub">刷题设置会自动带入你上次的选择。</p>
      </div>
      <div class="resume-act">
        <el-button type="primary" size="large" @click="router.push('/practice')">开始刷题<span class="glyph" aria-hidden="true">↵</span></el-button>
      </div>
    </section>

    <DiagnosticEntry embedded />

    <div class="home-grid">
      <section class="plain-sec" aria-labelledby="today-title">
        <h3 id="today-title" class="sec-title">今日</h3>
        <div class="kpis">
          <div v-for="s in stats" :key="s.label" class="kpi">
            <div class="num">{{ s.value }}<small>{{ s.unit }}</small></div>
            <div class="lbl">{{ s.label }}</div>
          </div>
        </div>
      </section>
      <section class="plain-sec" aria-labelledby="quick-title">
        <h3 id="quick-title" class="sec-title">快捷入口</h3>
        <nav class="quick-list">
          <router-link v-for="q in quick" :key="q.path" :to="q.path" class="quick">
            <span class="q-title">{{ q.title }}</span>
            <span class="q-desc">{{ q.desc }}</span>
          </router-link>
        </nav>
      </section>
    </div>
  </div>
</template>

<script setup lang="ts">
import DiagnosticEntry from '@/components/DiagnosticEntry.vue'
import { computed, onBeforeUnmount, onMounted, reactive, ref } from 'vue'
import { useRouter } from 'vue-router'
import { useUserStore } from '@/stores/user'
import { getTodayStat } from '@/api/stat'
import { peekManagedState } from '@/api/learning'
import { peekSessionDetail } from '@/api/practice'
import { clearLastSession, loadLastSession } from '@/utils/practice-preferences'

type CellState = 'ok' | 'bad' | 'done' | 'draft' | 'skip' | ''

interface Resume {
  sessionId: string
  title: string
  cells: CellState[]
  current: number
  submitted: number
  drafts: number
}

const router = useRouter()
const userStore = useUserStore()
const account = () => userStore.userInfo?.id ?? userStore.userInfo?.username
const today = reactive({ questionCount: 0, correctCount: 0, studyMinutes: null as number | null })
const resume = ref<Resume | null>(null)

// 按本地时间切换问候语
const hour = new Date().getHours()
const greeting = hour >= 5 && hour < 11 ? '早上好' : hour >= 11 && hour < 13 ? '中午好' : hour >= 13 && hour < 18 ? '下午好' : '晚上好'

// 只展示后端已有的数据：学习时长没有记录时不显示这一项
const stats = computed(() => {
  const rate = today.questionCount ? Math.round(today.correctCount / today.questionCount * 100) : 0
  const list = [
    { label: '已判作答', value: String(today.questionCount || 0), unit: '题' },
    { label: '答对', value: String(today.correctCount || 0), unit: '题' },
    { label: '正确率', value: String(rate), unit: '%' }
  ]
  if (today.studyMinutes != null) list.push({ label: '学习', value: String(today.studyMinutes), unit: '分钟' })
  return list
})

const quick = [
  { title: '错题本', desc: '回看已判错的题目', path: '/wrong' },
  { title: '学习统计', desc: '学情画像与作答趋势', path: '/stat' },
  { title: '院校查询', desc: '院校信息与招生链接', path: '/schools' },
  { title: '备考资料', desc: '浏览已发布的资料', path: '/documents' }
]

/** 向服务端确认上次批次是否仍可继续；已结束、已删除或读取失败时不显示。 */
async function loadResume() {
  const last = loadLastSession(account())
  if (!last) return
  try {
    if (last.sessionId.startsWith('L-')) {
      const state = await peekManagedState(last.sessionId)
      if (state.state !== 'RUNNING') { clearLastSession(account()); return }
      const cells: CellState[] = state.items.map(item => item.withdrawn ? 'skip'
        : item.submitted ? (item.isCorrect === 1 ? 'ok' : item.isCorrect === 0 ? 'bad' : 'done')
          : item.draftAnswer ? 'draft' : '')
      resume.value = {
        sessionId: last.sessionId, title: state.kind === 'DIAGNOSTIC' ? '单选诊断' : last.title, cells,
        current: Math.min(state.currentIndex, Math.max(cells.length - 1, 0)),
        submitted: state.items.filter(item => item.submitted).length,
        drafts: state.items.filter(item => !item.submitted && item.draftAnswer).length
      }
    } else {
      const list = (await peekSessionDetail(last.sessionId)).slice().sort((a, b) => (a.orderIndex || 0) - (b.orderIndex || 0))
      if (!list.length || list.every(r => r.isCorrect != null)) { clearLastSession(account()); return }
      const cells: CellState[] = list.map(r => r.isCorrect === 1 ? 'ok' : r.isCorrect === 0 ? 'bad' : '')
      resume.value = {
        sessionId: last.sessionId, title: last.title, cells,
        current: Math.max(cells.findIndex(c => c === ''), 0),
        submitted: list.filter(r => r.isCorrect != null).length,
        drafts: 0
      }
    }
  } catch {
    resume.value = null
  }
}

function continuePractice() {
  if (resume.value) void router.push(`/practice/session/${resume.value.sessionId}`)
}

// 主按键上印着 ↵：焦点不在输入框、按钮、链接或弹窗时，回车等同于点主按钮
function onEnter(event: KeyboardEvent) {
  if (event.key !== 'Enter' || event.isComposing || event.metaKey || event.ctrlKey || event.altKey) return
  const target = event.target instanceof HTMLElement ? event.target : null
  if (target?.closest('input, textarea, select, button, a, [role="dialog"]')) return
  event.preventDefault()
  if (resume.value) continuePractice()
  else void router.push('/practice')
}

onMounted(async () => {
  window.addEventListener('keydown', onEnter)
  void loadResume()
  try { Object.assign(today, await getTodayStat()) } catch { /* ignore */ }
})
onBeforeUnmount(() => window.removeEventListener('keydown', onEnter))
</script>

<style scoped lang="scss">
/* 答题纸首页：只有“接着上次做”是卡片，其余直接落在纸面上，用细线分组 */
.home { display: flex; flex-direction: column; gap: 18px; }
.greet .page-title { font-size: 28px; }

.resume { display: grid; grid-template-columns: minmax(0, 1fr) auto; gap: 24px; align-items: end; padding: 26px 24px; }
.label { font-size: 12px; color: var(--ink-3); letter-spacing: .12em; margin-bottom: 8px; }
.resume-title { font-family: var(--serif); font-size: 26px; line-height: 1.25; margin: 0; }
.resume-sub { color: var(--ink-2); margin: 6px 0 16px; }
.cells { display: flex; flex-wrap: wrap; gap: 6px; }
.cell {
  position: relative; width: 36px; height: 36px; border-radius: 4px;
  display: grid; place-items: center; font: 12px var(--mono); color: var(--ink-2);
  border: 1px solid var(--rule);
}
.cell.ok, .cell.bad, .cell.done { background: var(--paper-3); border-color: var(--paper-3); color: var(--ink); }
.cell.bad { color: var(--red-text); }
/* 判错：红色 ✕ 填满整格，题号仍可读 */
.cell.bad::after { content: ""; position: absolute; inset: 4px; pointer-events: none; opacity: .85;
  background:
    linear-gradient(to top right, transparent calc(50% - 1px), var(--red) calc(50% - 1px), var(--red) calc(50% + 1px), transparent calc(50% + 1px)),
    linear-gradient(to top left, transparent calc(50% - 1px), var(--red) calc(50% - 1px), var(--red) calc(50% + 1px), transparent calc(50% + 1px)); }
.cell.draft { border-style: dashed; border-color: var(--pen); color: var(--pen); }
.cell.skip { color: var(--ink-3); background: repeating-linear-gradient(135deg, transparent 0 4px, rgba(35, 33, 29, .06) 4px 6px); }
.cell.now { border: 2px solid var(--ink); color: var(--ink); font-weight: 700; }
.resume-act { display: grid; gap: 12px; justify-items: end; }
.resume-act a { font-weight: 600; font-size: 14px; }

.home-grid { display: grid; grid-template-columns: minmax(0, 1fr) minmax(0, 1fr); gap: 40px; }
.plain-sec { padding-top: 16px; border-top: 1px solid var(--rule); }
.sec-title { font-family: var(--serif); font-size: 17px; margin: 0 0 14px; }
.kpis { display: flex; flex-wrap: wrap; gap: 28px; }
.kpi .num { font-family: var(--serif); font-size: 32px; font-weight: 700; line-height: 1; }
.kpi .num small { font-family: inherit; font-size: 13px; font-weight: 400; color: var(--ink-2); margin-left: 3px; }
.kpi .lbl { color: var(--ink-3); font-size: 12px; margin-top: 6px; }
.quick-list { display: grid; }
.quick { display: flex; align-items: baseline; gap: 12px; padding: 10px 2px; border-bottom: 1px solid var(--paper-2); color: var(--ink); }
.quick:hover { text-decoration: none; background: var(--paper-2); }
.quick:focus-visible { outline: 2px solid var(--pen); outline-offset: 2px; }
.q-title { font-weight: 600; min-width: 72px; }
.q-desc { color: var(--ink-3); font-size: 13px; }

@media (max-width: 760px) {
  .greet .page-title { font-size: 22px; }
  .resume { grid-template-columns: 1fr; padding: 18px; }
  .resume-act { justify-items: stretch; }
  .resume-act .el-button { width: 100%; }
  .resume-act a { text-align: center; }
  .home-grid { grid-template-columns: 1fr; gap: 20px; }
}
</style>
