<template>
  <div class="page">
    <div class="page-head with-act">
      <div>
        <h2 class="page-title">错题本</h2>
        <p class="page-sub">共 {{ total }} 道错题，坚持复习</p>
      </div>
      <!-- 主操作：直接把这些题组成一组练习（已有接口，按所选或当前列表前 50 题） -->
      <el-button v-if="items.length" type="primary" size="large" :loading="starting" @click="practice">
        {{ selected.length ? `重练所选 ${selected.length} 道` : `重练这 ${practiceIds.length} 道` }}<span class="glyph" aria-hidden="true">↵</span>
      </el-button>
    </div>
    <p v-if="items.length > 50" class="page-sub">助手按前50题识别列表序号；可勾选具体题目（最多50题）后操作。</p>
    <div v-loading="loading" class="sheet">
      <el-empty v-if="!items.length && !loading" description="暂时没有错题" :image-size="100" />
      <div v-for="(it, index) in items" :key="it.questionId" class="card item">
        <div class="item-head">
          <el-checkbox :model-value="selected.includes(it.questionId)" :aria-label="'选择题目 ' + it.questionId" @change="toggle(it.questionId)" />
          <span class="no" aria-hidden="true">{{ String(index + 1).padStart(2, '0') }}</span>
          <span class="mark bad" aria-label="错题">错<small v-if="it.wrongCount">×{{ it.wrongCount }}</small></span>
          <div class="q-main">
            <div v-if="it.subject || it.knowledgePoint" class="meta">{{ [it.subject, it.knowledgePoint].filter(Boolean).join(' · ') }}</div>
            <span class="q">{{ it.content || `[题目 #${it.questionId} 内容不可用]` }}</span>
          </div>
            <span v-if="it.isFavorite === 1" class="fav-badge">已收藏</span>
        </div>
        <div class="body">
          <p v-if="it.answer"><b>正确答案</b><span class="right-ans">{{ it.answer }}</span></p>
          <p v-if="historyNotice(it.snapshotStatus)" class="notice">{{ historyNotice(it.snapshotStatus) }}</p>
          <p v-if="it.analysis" class="why"><b>解析</b>{{ it.analysis }}</p>
        </div>
        <div class="foot row-acts">
          <button v-if="it.isFavorite !== 1" type="button" class="link" @click="fav(it.questionId)">收藏</button>
          <button type="button" class="link quiet" @click="remove(it.questionId)">移出错题</button>
        </div>
        <WrongQuestionTutor v-if="it.isCorrect === 0 && it.recordId && it.snapshotStatus === 'AVAILABLE'"
          :key="it.recordId" :record-id="it.recordId" />
      </div>
    </div>
    <div v-if="items.length < total" class="more">
      <el-button size="large" :loading="loading" @click="loadMore">加载更多</el-button>
    </div>
  </div>
</template>

<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { useRouter } from 'vue-router'
import WrongQuestionTutor from '@/components/WrongQuestionTutor.vue'
import { useAssistantPage } from '@/composables/assistant-page'
import { historyNotice } from '@/utils/question-history'
import { startSession } from '@/api/practice'
import { useUserStore } from '@/stores/user'
import { saveLastSession } from '@/utils/practice-preferences'
import { getWrongPage, removeWrong, addFavorite, type MarkItem } from '@/api/mark'

const loading = ref(false)
const items = ref<MarkItem[]>([])
const total = ref(0)
const page = ref(1)
const size = 20
const selected = ref<number[]>([])
const toggle = (id: number) => { selected.value = selected.value.includes(id) ? selected.value.filter(value => value !== id) : [...selected.value, id].slice(0,50) }

const router = useRouter()
const userStore = useUserStore()
const starting = ref(false)
/** 组卷范围：勾选了就练所选，否则练当前列表的前 50 题（接口上限）。 */
const practiceIds = computed(() => selected.value.length ? selected.value : items.value.slice(0, 50).map(item => item.questionId))
const practice = async () => {
  if (!practiceIds.value.length || starting.value) return
  starting.value = true
  try {
    const ids = [...practiceIds.value]
    const r = await startSession({ subject: '', count: ids.length, source: 'WRONG', questionIds: ids })
    saveLastSession(userStore.userInfo?.id ?? userStore.userInfo?.username, { sessionId: String(r.sessionId), title: `错题重练 · ${ids.length} 道`, startedAt: new Date().toISOString() })
    await router.push(`/practice/session/${r.sessionId}`)
  } finally { starting.value = false }
}

const load = async (append = false) => {
  loading.value = true
  try {
    const r = await getWrongPage({ pageNum: page.value, pageSize: size })
    total.value = r.total
    items.value = append ? [...items.value, ...r.list] : r.list
  } finally { loading.value = false }
}
const loadMore = () => { page.value++; load(true) }
const remove = async (id: number) => { await removeWrong(id); page.value = 1; load() }
const fav = async (id: number) => { await addFavorite(id); load() }
useAssistantPage(() => ({ page: 'wrong', selectedQuestionIds: selected.value, visibleQuestionIds: items.value.slice(0,50).map(item => item.questionId) }), () => { selected.value = []; page.value = 1; return load() })
onMounted(() => load())
</script>

<style scoped>
/* 答题纸列表：一整张纸，题与题之间细线分隔；行内操作降为文字链接，主操作只有右上角的键帽 */
.with-act { display: flex; align-items: flex-end; gap: 16px; flex-wrap: wrap; }
.with-act > div { margin-right: auto; }
.sheet { background: var(--paper-card); border-radius: 4px; box-shadow: 0 0 0 1px var(--rule), 0 24px 48px -40px rgba(35, 33, 29, .5); padding: 0 24px; min-height: 120px; }
.item.card { background: transparent; border: 0; border-radius: 0; box-shadow: none; margin: 0; padding: 18px 0; border-bottom: 1px solid var(--rule); }
.item.card:last-child { border-bottom: 0; }
.item-head { display: flex; gap: 12px; align-items: flex-start; }
.item-head .el-checkbox { height: 24px; }
.no { font: 12px/24px var(--mono); color: var(--ink-3); }
.mark { flex: none; display: inline-flex; align-items: baseline; gap: 2px; padding: 0 7px; border-radius: 3px; font: 700 13px/24px var(--serif); }
.mark small { font: 11px var(--mono); font-weight: 400; }
.mark.bad { color: var(--red-text, var(--red)); border: 1px solid var(--red); }
.mark.fav { color: var(--ochre-text); border: 1px solid var(--ochre); }
.fav-badge { flex: none; font-size: 12px; line-height: 24px; color: var(--ochre-text); }
.q-main { flex: 1; min-width: 0; }
.meta { font-size: 12px; color: var(--ink-3); margin-bottom: 2px; }
.q { font-family: var(--serif); line-height: 1.7; font-size: 15.5px; color: var(--ink); overflow-wrap: anywhere; }
.body { margin: 10px 0 0 66px; color: var(--ink-2); font-size: 14px; line-height: 1.8; }
.body p { margin: 4px 0; }
.body b { font-family: var(--serif); color: var(--ink); margin-right: 10px; }
.right-ans { color: var(--green); font: 700 14px var(--mono); }
.why { padding-left: 12px; border-left: 2px solid var(--rule); }
.notice { color: var(--ochre-text); font-size: 13px; }
.row-acts { display: flex; gap: 18px; align-items: center; margin: 10px 0 0 66px; }
.link { appearance: none; border: 0; background: none; padding: 2px 0; cursor: pointer; font: 600 13.5px inherit; color: var(--pen); }
.link:hover { text-decoration: underline; text-underline-offset: 3px; }
.link.quiet { color: var(--ink-2); font-weight: 400; }
.link:focus-visible { outline: 2px solid var(--pen); outline-offset: 2px; border-radius: 2px; }
.item :deep(.tutor) { margin-left: 66px; }
.more { text-align: center; margin: 20px 0; }
@media (max-width: 760px) {
  .sheet { padding: 0 14px; }
  .with-act .el-button { width: 100%; }
  .no { display: none; }
  .body, .row-acts, .item :deep(.tutor) { margin-left: 0; }
}
</style>
