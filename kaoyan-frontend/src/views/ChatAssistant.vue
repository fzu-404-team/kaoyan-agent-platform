<template>
  <div class="assistant" :class="{ compact }">
    <aside class="conversation-list">
      <el-button class="new-conversation" type="primary" @click="newConversation">新建会话</el-button>
      <div class="list-label">最近会话</div>
      <ConversationListItem v-for="item in conversations" :key="item.id" :item="item" :active="item.id === conversationId" :busy="!!deletingConversation" @open="openConversation" @delete="removeConversation" />
      <el-button v-if="conversations.length < conversationTotal" class="more-conversations" text :loading="loadingConversations" :disabled="loadingConversations || !!deletingConversation" @click="moreConversations">展开更多</el-button>
      <router-link class="history-link" to="/tasks/history">任务历史</router-link>
    </aside>
    <section class="chat-main">
      <header class="chat-heading">
        <el-button class="mobile-menu" text @click="drawer = true">会话</el-button>
        <h2>考研助手</h2>
        <div class="heading-pills">
          <span class="pill" :class="{ muted: !privacy?.modelAllowed }" :title="privacyTitle">{{ privacy?.modelAllowed ? '模型已授权' : '外部模型未授权 · 使用本地规则' }}</span>
          <span v-if="conditionEntries.length" class="pill" :title="conditionTitle" aria-label="当前会话条件">{{ conditionSummary }}</span>
          <span v-if="assistant.pageContext" class="pill muted">{{ pageLabels[assistant.pageContext.page] }}{{ ['wrong', 'favorite', 'practice'].includes(assistant.pageContext.page) ? ' · 所选 ' + (assistant.pageContext.selectedQuestionIds?.length || 0) + ' 题' : '' }}</span>
        </div>
        <div class="heading-actions">
          <el-button text @click="openPrivacy">隐私</el-button>
          <el-button text @click="router.push('/notes')">个人笔记</el-button>
          <el-button v-if="compact" text @click="assistant.open = false">关闭</el-button>
        </div>
      </header>
      <div v-if="tutoring" class="tutoring-focus" role="status">已选择一条已判分错题，后续问题将围绕这次作答。<el-button size="small" text type="primary" @click="clearTutoring">清除错题上下文</el-button></div>
      <div ref="scrollArea" class="messages" @scroll="trackScroll">
        <el-button v-if="messages.length < messageTotal" class="older-messages" text @click="olderMessages">加载更早消息</el-button>
        <div v-if="!messages.length" class="welcome">
          <svg class="welcome-mark" width="36" height="36" viewBox="0 0 24 24" aria-hidden="true"><path fill="currentColor" d="M12 2c.6 4.9 2.6 7.4 10 10-7.4 2.6-9.4 5.1-10 10-.6-4.9-2.6-7.4-10-10 7.4-2.6 9.4-5.1 10-10z" /></svg>
          <h3>今天想聊什么？</h3>
          <p>可以询问408知识、分析学情、安排复习和练习、咨询择校，或整理学习笔记</p>
          <div class="suggestions" aria-label="开始使用考研助手">
            <button v-for="item in suggestions" :key="item.title" type="button" class="suggestion" @click="useSuggestion(item.prompt)">
              <strong>{{ item.title }}</strong><small>{{ item.description }}</small>
              <svg class="suggestion-arrow" width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" aria-hidden="true"><path d="M7 17 17 7M8 7h9v9" /></svg>
            </button>
          </div>
        </div>
        <article v-for="message in messages" :key="message.id" class="turn">
          <div class="user-message">{{ message.content }}</div>
          <div v-for="attempt in message.attempts" :key="attempt.taskId" class="assistant-message">
            <template v-if="attempt.status === 'RUNNING'">
              <el-tag>生成中</el-tag><small>{{ attempt.stage }}</small>
              <SafeMarkdown :content="draftText(attempt)" />
              <el-button @click="stop(attempt.taskId)">停止生成</el-button>
              <small v-if="connectionNotice" role="status">{{ connectionNotice }}</small>
              <el-button v-if="connectionFailed" @click="connect(attempt)">重新连接</el-button>
            </template>
            <TaskResultView v-else :task="asTask(attempt)" />
            <div v-if="canClarify(message, attempt)" class="quick-prompts" aria-label="请选择处理方式">
              <el-button v-for="option in attempt.result?.clarificationOptions" :key="option.label" size="small" :disabled="sending || !!activeGeneration || loadingDocument" @click="send(option.reply)">{{ option.label }}</el-button>
            </div>
            <div v-if="attempt.status === 'SUCCESS' && !attempt.result?.actions?.some(action => action.type === 'PRACTICE_CREATE')" class="question-actions">
              <template v-for="item in attempt.result?.evidence" :key="item.ref">
                <el-button v-if="item.resource?.type === 'question'" size="small" @click="referenceQuestion(attempt, item.ref)">收藏 {{ item.title }}</el-button>
              </template>
            </div>
            <div v-for="action in attempt.result?.actions" :key="action.id" class="action-card">
              <strong>{{ action.title }}</strong>
              <p>{{ action.type === 'PRACTICE_CREATE' ? '本批' : '涉及' }} {{ action.result?.actualCount ?? action.count }} 题 · {{ actionLabels[action.status] }}</p>
              <p v-if="action.type === 'PRACTICE_CREATE' && (attempt.result?.total ?? 0) > action.count" class="muted">共匹配 {{ attempt.result?.total }} 题</p>
              <p v-if="action.requestedCount && action.requestedCount > action.count">请求 {{ action.requestedCount }} 题，当前可用 {{ action.count }} 题。</p>
              <component :is="action.type === 'PRACTICE_CREATE' ? 'details' : 'div'" v-if="action.targets?.length"><summary v-if="action.type === 'PRACTICE_CREATE'">题目预览（{{ action.count }}）</summary><ul><li v-for="(target, index) in action.targets" :key="index"><router-link v-if="resourceRoute(target.resource)" :to="resourceRoute(target.resource)!">{{ target.title }}</router-link><span v-else>{{ target.title }}</span></li></ul></component>
              <template v-if="action.status === 'PENDING'"><el-button type="primary" :loading="busyAction === action.id" :disabled="!!busyAction || invalidActions[action.id]" @click="handleAction(action, true)">{{ action.type === 'PRACTICE_CREATE' ? '开始练习' : '确认操作' }}</el-button><el-button :disabled="!!busyAction" @click="handleAction(action, false)">放弃</el-button></template>
              <p v-if="actionErrors[action.id]" role="alert">{{ actionErrors[action.id] }}</p>
              <router-link v-if="action.status === 'SUCCESS' && action.result?.sessionId && resourceRoute({ type: 'practice', id: action.result.sessionId })" :to="resourceRoute({ type: 'practice', id: action.result.sessionId })!">继续练习（{{ action.result.actualCount ?? action.count }}题）</router-link>
            </div>
            <el-button v-if="attempt.result?.documentProposal" @click="previewProposal(attempt)">预览笔记建议</el-button>
            <el-button v-if="canRetry(message, attempt)" :disabled="sending" @click="retry(message)">重试此问题</el-button>
          </div>
        </article>
      </div>
      <footer class="composer">
        <div v-if="assistant.pageContext && assistant.pageContext.page !== 'notes'" class="quick-prompts"><el-button size="small" round @click="useSuggestion('分析当前页面的学习情况')">分析学习情况</el-button><el-button size="small" round @click="useSuggestion('推荐相关复习资料')">推荐资料</el-button><el-button size="small" round @click="useSuggestion('用这些题目安排练习')">安排练习</el-button></div>
        <div v-if="referenceTaskId" class="reference-selection">已引用所选回答中的题目<el-button size="small" text type="primary" @click="referenceTaskId = undefined">取消引用</el-button></div>
        <div class="composer-box">
          <el-input ref="inputRef" v-model="input" type="textarea" :autosize="{ minRows: 2, maxRows: 8 }" :maxlength="8000"
            placeholder="问我任何问题，或要求创建笔记、修改选中的笔记" aria-label="聊天输入"
            @keydown="onKeydown" @compositionstart="composing = true" @compositionend="composing = false" />
          <small v-if="exampleTopicMissing" class="composer-hint" role="status">请填写要讲解的知识点。</small>
          <div class="composer-bar">
            <div class="document-selection">
              <el-select v-model="selectedDocumentId" class="note-select" size="small" clearable placeholder="附加个人笔记" aria-label="选择个人笔记">
                <el-option v-for="document in selectableDocuments" :key="document.id" :label="document.title" :value="document.id" />
              </el-select>
              <el-button v-if="personalDocuments.length < documentTotal" size="small" text @click="moreDocuments">更多笔记</el-button>
              <small v-if="selectedDocument" class="composer-hint">已选 v{{ selectedDocument.version }} · {{ selectedDocument.title }}</small>
              <span v-else class="composer-hint shortcut-hint">Enter 发送 · Shift+Enter 换行</span>
            </div>
            <small v-if="input.length" class="composer-count" :class="{ warn: input.length > 7500 }">{{ input.length }} / 8000</small>
            <el-button class="send-button" type="primary" circle aria-label="发送" title="发送" :loading="sending" :disabled="!input.trim() || exampleTopicMissing || !!activeGeneration || loadingDocument" @click="send()">
              <svg v-if="!sending" width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M12 19V5M5 12l7-7 7 7" /></svg>
            </el-button>
          </div>
        </div>
      </footer>
    </section>
    <el-drawer v-model="drawer" title="会话" direction="ltr" size="min(300px,90vw)">
      <el-button type="primary" @click="newConversation">新建会话</el-button>
      <ConversationListItem v-for="item in conversations" :key="item.id" :item="item" :active="item.id === conversationId" :busy="!!deletingConversation" @open="openConversation" @delete="removeConversation" />
      <el-button v-if="conversations.length < conversationTotal" :loading="loadingConversations" :disabled="loadingConversations || !!deletingConversation" @click="moreConversations">展开更多</el-button>
      <router-link to="/tasks/history">任务历史</router-link>
    </el-drawer>
    <el-dialog v-model="privacyDialog" title="考研助手隐私设置" width="min(640px,94vw)">
      <p>接收服务：{{ privacy?.provider || '尚未获取，暂不能授权' }}。启用后，本轮提问与必要历史将发送给该服务。下面的私人记录仅在相应类别获准后使用。</p>
      <el-switch v-model="privacyDraft.modelAllowed" active-text="允许调用外部模型" aria-label="允许调用外部模型" />
      <el-checkbox-group v-model="privacyDraft.scopes" class="scope-options"><el-checkbox v-for="(label, key) in scopeLabels" :key="key" :value="key">{{ label }}</el-checkbox></el-checkbox-group>
      <p>个人笔记还需在发送前逐份选择。关闭类别后，不再向模型发送含该类信息的历史；已发送至服务方的数据无法追溯收回。</p>
      <p>助手消息、上下文和操作记录保存30天。清除仅覆盖在线助手记录，原始作答、收藏和已保存个人笔记独立保留。备份和模型服务方的数据按各自保留规则处理。</p>
      <div class="clear-controls"><el-button :disabled="!conversationId || !!deletingConversation" type="danger" plain @click="clearChat(false)">清除当前会话</el-button><el-button :disabled="!!deletingConversation" type="danger" plain @click="clearChat(true)">清除全部助手记录</el-button></div>
      <template #footer><el-button @click="privacyDialog = false">关闭</el-button><el-button type="primary" :disabled="!privacy" :loading="savingPrivacy" @click="savePrivacy">保存隐私设置</el-button></template>
    </el-dialog>
    <el-dialog v-model="editor" :title="proposalTask ? '笔记建议 · 预览后保存' : '编辑个人笔记'" width="min(1000px,96vw)">
      <el-input v-model="editTitle" maxlength="100" placeholder="笔记标题" aria-label="笔记标题" />
      <div class="document-editor"><el-input v-model="editContent" type="textarea" :rows="14" maxlength="40000" aria-label="笔记正文" /><SafeMarkdown :content="editContent" /></div>
      <details v-if="baseDocument"><summary>查看修改差异（基于 v{{ baseDocument.version }}）</summary><pre class="diff"><span v-for="(part,index) in differences" :key="index" :class="{ added: part.added, removed: part.removed }">{{ part.value }}</span></pre></details>
      <template #footer><el-button @click="editor = false">关闭</el-button><el-button type="primary" :loading="saving" :disabled="!editTitle.trim()" @click="saveDocument">{{ proposalTask ? '确认保存建议' : '保存新版本' }}</el-button></template>
    </el-dialog>
  </div>
</template>

<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { ElMessage, ElMessageBox } from 'element-plus'
import { useAssistantStore } from '@/stores/assistant'
import * as privacyApi from '@/api/privacy'
import type { PrivacySettings, PrivacyScope } from '@/api/privacy'
import type { AssistantAction } from '@/types/api'
import { resourceRoute } from '@/utils/assistant-resource'
import { diffLines } from 'diff'
import { useUserStore } from '@/stores/user'
import type { Task } from '@/types/api'
import * as api from '@/api/conversation'
import type { ChatMessage, Conversation, Generation, PersonalDocument } from '@/api/conversation'
import { answerWithoutSources, missingExampleTopic } from '@/utils/assistant-answer'
import SafeMarkdown from '@/components/SafeMarkdown.vue'
import ConversationListItem from '@/components/ConversationListItem.vue'
import TaskResultView from '@/components/TaskResultView.vue'

defineProps<{ compact?: boolean }>()
const route = useRoute(), router = useRouter(), user = useUserStore(), assistant = useAssistantStore()
const privacy = ref<PrivacySettings>(), privacyDialog = ref(false), savingPrivacy = ref(false), busyAction = ref('')
const privacyDraft = ref({ modelAllowed: false, scopes: [] as PrivacyScope[] })
const scopeLabels: Record<PrivacyScope, string> = { wrong: '错题', favorite: '收藏', stats: '学习统计', profile: '个人档案', document: '个人笔记' }
const pageLabels = { wrong: '错题本', favorite: '我的收藏', stat: '学习统计', documents: '备考资料', practice: '练习', notes: '个人笔记' }
const actionLabels = { PENDING: '待确认', SUCCESS: '执行成功', DISMISSED: '已放弃', FAILED: '执行失败' }
async function refreshPrivacy(stamp = epoch) { const result = await privacyApi.getPrivacySettings(); if (guard(stamp)) privacy.value = result }
async function openPrivacy() { await refreshPrivacy(); if (!user.token || !privacy.value) return; privacyDraft.value = { modelAllowed: privacy.value.modelAllowed, scopes: [...privacy.value.scopes] }; privacyDialog.value = true }
async function savePrivacy() {
  if (!privacy.value || savingPrivacy.value) return
  const stamp = epoch; savingPrivacy.value = true
  try { const result = await privacyApi.savePrivacySettings({ ...privacyDraft.value, provider: privacy.value.provider }); if (!guard(stamp)) return; privacy.value = result; privacyDialog.value = false; stream?.abort(); await loadMessages(stamp); ElMessage.success('隐私设置已保存') } finally { if (guard(stamp)) savingPrivacy.value = false }
}
async function clearChat(all: boolean) {
  if (deletingConversation.value) return
  if (!all) { await removeConversation(conversationId.value); return }
  const stamp = epoch, id = conversationId.value
  try { await ElMessageBox.confirm(all ? '清除全部在线助手聊天及上下文？原始学习记录和个人笔记独立保留。' : '清除当前在线会话及上下文？原始学习记录和个人笔记独立保留。', '确认清除', { type: 'warning' }) } catch { return }
  if (!guard(stamp)) return
  if (all) await api.clearConversations(); else await api.deleteConversation(id)
  if (!guard(stamp)) return
  stream?.abort(); messages.value = []; current.value = undefined; input.value = ''; editContent.value = ''; editTitle.value = ''; baseDocument.value = undefined; selectedDocument.value = undefined; selectedDocumentId.value = undefined; pending = undefined; retryPending = undefined; assistant.conversationId = ''; privacyDialog.value = false; await refreshConversations(true);
  if (route.path === '/tasks') await router.replace('/tasks')
}
const actionErrors = ref<Record<string, string>>({}), invalidActions = ref<Record<string, boolean>>({})
async function handleAction(action: AssistantAction, confirm: boolean) {
  if (busyAction.value) return
  const stamp = epoch, origin = conversationId.value; busyAction.value = action.id
  delete actionErrors.value[action.id]
  try {
    const result = confirm ? await api.confirmAction(origin, action.id) : await api.dismissAction(origin, action.id)
    if (!guard(stamp) || conversationId.value !== origin) return
    Object.assign(action, result)
    if (result.status === 'SUCCESS') {
      refreshSuccessfulActions()
      if (confirm && result.type === 'PRACTICE_CREATE' && result.result?.sessionId) {
        const destination = resourceRoute({ type: 'practice', id: result.result.sessionId })
        if (destination) { assistant.open = false; await router.push(destination) }
      }
    }
  } catch (error) {
    if (!guard(stamp) || conversationId.value !== origin) return
    const response = (error as { response?: { status?: number; data?: { message?: string } } }).response
    invalidActions.value[action.id] = response?.status === 409
    actionErrors.value[action.id] = response?.status === 409 ? '题目或来源记录已变化，请重新发送组题请求。' : response?.data?.message || '操作未完成，请重试；已创建的练习会返回原批次。'
  } finally { if (guard(stamp)) busyAction.value = '' }
}
const deletingConversation = ref('')
const deletedConversations = new Set<string>()
let listRevision = 0, listRequest = 0, sessionRevision = 0, unmounted = false
const conversations = ref<Conversation[]>([]), current = ref<Conversation>(), messages = ref<ChatMessage[]>([])
const loadingConversations = ref(false)
const conversationPage = ref(1), conversationTotal = ref(0), messagePage = ref(1), messageTotal = ref(0)
const documentPage = ref(1), documentTotal = ref(0), personalDocuments = ref<PersonalDocument[]>([])
const input = ref(typeof route.query.query === 'string' ? route.query.query.slice(0, 8000) : ''), sending = ref(false), composing = ref(false), drawer = ref(false)
const referenceTaskId = ref<string>()
const tutoring = ref<api.TutorSelection>()
function clearTutoring() { tutoring.value = undefined; pending = undefined; const query = { ...route.query }; delete query.tutorRecordId; delete query.tutorParentTaskId; void router.replace({ path: route.path, query }) }
const connectionNotice = ref(''), connectionFailed = ref(false), scrollArea = ref<HTMLElement>(), atBottom = ref(true)
const selectedDocumentId = computed<string | undefined>({ get: () => assistant.selectedNoteId || undefined, set: id => { assistant.selectedNoteId = id || '' } }), selectedDocument = ref<PersonalDocument>(), loadingDocument = ref(false)
const selectableDocuments = computed(() => selectedDocument.value && !personalDocuments.value.some(note => note.id === selectedDocument.value?.id) ? [selectedDocument.value, ...personalDocuments.value] : personalDocuments.value)
const editor = ref(false), editTitle = ref(''), editContent = ref(''), editingId = ref<string>(), baseDocument = ref<PersonalDocument>()
const proposalTask = ref<string>(), proposalConversation = ref<string>(), saving = ref(false)
const observedActions = new Set<string>()
function refreshSuccessfulActions() { let changed = false; for (const action of messages.value.flatMap(message => message.attempts).flatMap(attempt => attempt.result?.actions || [])) { if (action.status === 'SUCCESS' && !observedActions.has(action.id)) { observedActions.add(action.id); changed = true } } if (changed) assistant.changed() }
let epoch = 0, stream: AbortController | undefined, selectionEpoch = 0
let pending: Parameters<typeof api.sendMessage>[1] | undefined
let retryPending: { messageId: string; requestId: string } | undefined
let creatingForSend = false
let messageLoad = 0
const conversationId = computed(() => assistant.conversationId)
const activeGeneration = computed(() => messages.value.flatMap(message => message.attempts).find(attempt => attempt.status === 'RUNNING'))
const conditionLabels: Record<string,string> = { examYear: '年份', majorCodes: '专业', degreeType: '学位', regions: '地区', regionConstraint: '地区要求', studyMode: '学习方式', examSubjects: '考试科目' }
const conditionValues: Record<string,string> = { academic: '学硕', professional: '专硕', required: '必须满足', preferred: '优先考虑', full_time: '全日制', part_time: '非全日制' }
const conditionEntries = computed(() => Object.entries(current.value?.conditions || {}).filter(([key,value]) => key in conditionLabels && value != null && value !== '' && (!Array.isArray(value) || value.length)).map(([key,value]) => [conditionLabels[key]!, conditionValues[String(value)] || (Array.isArray(value) ? value.join('、') : String(value))]))
// 头部只保留简短状态，完整的外发类别与条件说明放在悬停提示中
const privacyTitle = computed(() => privacy.value?.modelAllowed ? '外发类别：' + (privacy.value.scopes.map(scope => scopeLabels[scope]).join('、') || '仅提问与必要历史') + '\n可在“隐私”中调整' : '未开启外部模型，回答使用本地规则；可在“隐私”中开启')
const conditionSummary = computed(() => '本会话 · ' + conditionEntries.value.map(([label, value]) => label === '地区要求' ? '地区' + value : value).join(' · '))
const conditionTitle = computed(() => conditionEntries.value.map(([label, value]) => label + '：' + value).join('\n') + '\n仅用于本会话，不修改个人档案')
const suggestions = [
  { title: '分析学情并安排复习', description: '结合薄弱点、进度与可用时间', prompt: '分析我的薄弱点，安排下周复习' },
  { title: '安排题库练习', description: '按知识点组题，确认后开始', prompt: '给我出5道有关排序的题' },
  { title: '一起看看择校', description: '院校、专业与招生条件', prompt: '根据我的档案推荐几所适合的计算机考研院校' },
  { title: '讲清一个知识点', description: '理解原理，串联相关知识', prompt: '请用具体例子讲解：' }
]
const exampleTopicMissing = computed(() => missingExampleTopic(input.value))
const inputRef = ref<{ focus: () => void }>()
function useSuggestion(prompt: string) { input.value = prompt; void nextTick(() => inputRef.value?.focus()) }
const differences = computed(() => diffLines(baseDocument.value?.content || '', editContent.value))
const guard = (stamp: number) => stamp === epoch && !!user.token
function trackScroll() { const node = scrollArea.value; if (node) atBottom.value = node.scrollHeight - node.scrollTop - node.clientHeight < 90 }
async function scrollIfNeeded() { if (!atBottom.value) return; await nextTick(); if (scrollArea.value) scrollArea.value.scrollTop = scrollArea.value.scrollHeight }
function draftText(attempt: Generation) { return answerWithoutSources(Object.values(attempt.draft || {}).join('\n\n')) }
function asTask(attempt: Generation): Task { return { id: attempt.taskId, userId: 0, taskType: 'CHAT', status: attempt.status, resultPayload: attempt.result, errorMessage: attempt.errorMessage, createdAt: '' } }
function canRetry(message: ChatMessage, attempt: Generation) {
  const result = attempt.result
  const pendingPractice = result?.partial && !result.actions?.length && result.sections?.some(item => item.agent === 'PRACTICE' && item.outcome === 'UNSUPPORTED')
  const retrySearch = ['BUILDING','BUSY','FAILED','UNAVAILABLE'].includes(result?.retrievalStatus || '') && (result?.outcome === 'UNSUPPORTED' || pendingPractice)
  return !activeGeneration.value && message.id === messages.value.at(-1)?.id && attempt.taskId === message.attempts.at(-1)?.taskId && (['FAILED','CANCELLED'].includes(attempt.status) || attempt.status === 'SUCCESS' && retrySearch)
}
function referenceQuestion(attempt: Generation, ref: string) { referenceTaskId.value = attempt.taskId; input.value = '收藏 ' + ref }
// List requests belong to the account, not to the currently selected chat.
function listGuard() {
  const token = user.token, session = sessionRevision, revision = listRevision, serial = ++listRequest
  return () => !unmounted && !!token && token === user.token && session === sessionRevision && revision === listRevision && serial === listRequest
}
async function refreshConversations(reset = false) {
  if (reset) listRevision++
  const valid = listGuard(), pages = reset ? 1 : conversationPage.value
  loadingConversations.value = true
  try {
    const items = new Map<string, Conversation>()
    let total = 0, loaded = 0
    // Replace atomically so refreshing titles/order never briefly collapses the list.
    for (let page = 1; page <= pages; page++) {
      const data = await api.listConversations(page)
      if (!valid()) return
      for (const item of Array.isArray(data?.list) ? data.list : []) {
        if (!deletedConversations.has(item.id)) items.set(item.id, item)
      }
      total = Number(data?.total) || 0; loaded = page
      if (page * 5 >= total) break
    }
    conversations.value = [...items.values()]
    conversationTotal.value = total; conversationPage.value = loaded
  } finally {
    if (valid()) loadingConversations.value = false
  }
}
async function refreshDocuments(stamp = epoch) { const data = await api.listPersonalDocuments(); if (guard(stamp)) { personalDocuments.value = Array.isArray(data?.list) ? data.list : []; documentTotal.value = Number(data?.total) || 0; documentPage.value = 1 } }
async function moreConversations() {
  if (loadingConversations.value || deletingConversation.value || conversations.value.length >= conversationTotal.value) return
  const valid = listGuard(), page = conversationPage.value + 1
  loadingConversations.value = true
  try {
    const data = await api.listConversations(page)
    if (valid()) {
      conversations.value.push(...data.list.filter(item => !deletedConversations.has(item.id) && !conversations.value.some(existing => existing.id === item.id)))
      conversationPage.value = page; conversationTotal.value = data.total
    }
  } catch { /* The shared request layer reports errors; keep the page for retry. */ }
  finally {
    if (valid()) loadingConversations.value = false
  }
}
async function moreDocuments() { const stamp = epoch, data = await api.listPersonalDocuments(documentPage.value + 1); if (guard(stamp)) { personalDocuments.value.push(...data.list); documentPage.value++; documentTotal.value = data.total } }
async function openConversation(id: string) {
  if (deletedConversations.has(id)) return
  drawer.value = false; assistant.conversationId = id
  if (route.path === '/tasks') { const query = { ...route.query }; if (id) query.conversationId = id; else delete query.conversationId; await router.replace({ path: '/tasks', query }) }
}
async function removeConversation(id: string) {
  if (!id || deletingConversation.value) return
  const token = user.token, session = sessionRevision
  const valid = () => !unmounted && !!token && token === user.token && session === sessionRevision
  deletingConversation.value = id
  try {
    try { await ElMessageBox.confirm('删除此对话？聊天记录将被清除，无法恢复；已保存的个人笔记不受影响。', '删除对话', { type: 'warning', confirmButtonText: '删除', cancelButtonText: '取消' }) } catch { return }
    if (!valid()) return
    await api.deleteConversation(id)
    if (!valid()) return
    deletedConversations.add(id); listRevision++; listRequest++
    conversations.value = conversations.value.filter(item => item.id !== id)
    conversationTotal.value = Math.max(0, conversationTotal.value - 1)
    if (conversationId.value === id) {
      ++epoch; ++messageLoad; stream?.abort()
      messages.value = []; current.value = undefined; input.value = ''; referenceTaskId.value = undefined
      pending = undefined; retryPending = undefined; sending.value = false
      connectionNotice.value = ''; connectionFailed.value = false
      editor.value = false; editContent.value = ''; editTitle.value = ''; baseDocument.value = undefined
      proposalTask.value = undefined; proposalConversation.value = undefined; privacyDialog.value = false
      await openConversation(conversations.value[0]?.id || '')
    } else if (proposalConversation.value === id) {
      editor.value = false; proposalTask.value = undefined; proposalConversation.value = undefined
    }
    ElMessage.success('对话已删除')
    // Refresh from page one after removing a row: offset pagination otherwise skips a row.
    try { await refreshConversations(true) } catch { /* Keep the successful local removal; the request layer reports refresh errors. */ }
    if (valid() && !conversationId.value && conversations.value[0]) await openConversation(conversations.value[0].id)
  } catch { /* The shared request layer reports deletion errors; keep the original conversation. */ }
  finally { if (valid()) deletingConversation.value = '' }
}
async function openNewConversation(id: string) {
  const token = user.token, session = sessionRevision
  await openConversation(id)
  if (token === user.token && session === sessionRevision && !unmounted) {
    try { await refreshConversations(true) } catch { /* Keep the new chat usable when the list refresh fails. */ }
  }
}
async function newConversation() { const stamp = epoch; const created = await api.createConversation(); if (guard(stamp)) await openNewConversation(created.id) }
async function loadMessages(stamp = epoch) {
  const serial = ++messageLoad
  const id = conversationId.value
  if (!id) return
  const data = await api.listMessages(id)
  if (!guard(stamp) || id !== conversationId.value || serial !== messageLoad) return
  current.value = data.conversation; messages.value = data.list.reverse(); if (data.list.length) { const selected = messages.value[messages.value.length - 1]?.tutoring; tutoring.value = selected ? { recordId: selected.recordId } : undefined }; messageTotal.value = data.total; messagePage.value = 1; refreshSuccessfulActions()
  await scrollIfNeeded()
  if (activeGeneration.value) void connect(activeGeneration.value)
}
async function olderMessages() {
  const stamp = epoch, id = conversationId.value, node = scrollArea.value, height = node?.scrollHeight || 0
  const data = await api.listMessages(id, messagePage.value + 1)
  if (!guard(stamp) || id !== conversationId.value) return
  messages.value.unshift(...data.list.reverse()); messagePage.value++
  await nextTick(); if (node) node.scrollTop += node.scrollHeight - height
}
async function connect(attempt: Generation) {
  stream?.abort(); const controller = new AbortController(); stream = controller
  const stamp = epoch, id = conversationId.value
  connectionFailed.value = false
  for (let count = 0; count < 6 && guard(stamp) && !controller.signal.aborted; count++) {
    try {
      connectionNotice.value = count ? '正在重新连接…' : '正在连接…'
      await api.subscribeGeneration(id, attempt.taskId, controller.signal, (event, value) => {
        if (!guard(stamp) || controller.signal.aborted || value.taskId !== attempt.taskId) return
        const version = Number(value.version)
        if (event === 'snapshot') {
          if (version < attempt.version) return
          Object.assign(attempt, value); connectionNotice.value = ''
        } else if (version <= attempt.version) return
        else if (['completed','failed','cancelled'].includes(event)) {
          Object.assign(attempt, value); attempt.draft = {}
          if (attempt.result?.conditions && current.value) current.value.conditions = attempt.result.conditions
          connectionNotice.value = ''; controller.abort(); refreshSuccessfulActions(); void refreshConversations().catch(() => { /* Keep the expanded list on refresh failure. */ })
        } else {
          if (version !== attempt.version + 1) throw new Error('消息版本不连续，重新获取快照')
          attempt.version = version
          if (event === 'delta') {
            const slot = String(value.slot), previous = attempt.draft?.[slot] || ''
            if (Array.from(previous).length !== Number(value.offset)) throw new Error('消息位置不连续')
            attempt.draft = { ...attempt.draft, [slot]: previous + String(value.text) }
          } else if (event === 'stage') attempt.stage = String(value.stage)
        }
        if (attempt.status === 'SUCCESS') refreshSuccessfulActions()
        void scrollIfNeeded()
      })
      if (attempt.status !== 'RUNNING') return
    } catch { if (controller.signal.aborted || !guard(stamp)) return }
    if (attempt.status !== 'RUNNING') return
    await new Promise<void>(resolve => { const timeout = setTimeout(resolve, Math.min(500 * 2 ** count, 4000)); controller.signal.addEventListener('abort', () => { clearTimeout(timeout); resolve() }, { once: true }) })
  }
  if (guard(stamp) && !controller.signal.aborted && attempt.status === 'RUNNING') { connectionNotice.value = '连接中断，生成可能仍在继续'; connectionFailed.value = true }
}
function onKeydown(event: KeyboardEvent) { if (event.key === 'Enter' && !event.shiftKey && !event.isComposing && !composing.value && event.keyCode !== 229) { event.preventDefault(); void send() } }
function canClarify(message: ChatMessage, attempt: Generation) {
  return attempt.status === 'SUCCESS' && message.id === messages.value.at(-1)?.id && attempt.taskId === message.attempts.at(-1)?.taskId && !!attempt.result?.clarificationOptions?.length
}
async function send(choice?: string) {
  const query = (choice ?? input.value).trim()
  if (sending.value || creatingForSend || activeGeneration.value || !query || missingExampleTopic(query) || loadingDocument.value) return
  const data = { query, documentId: selectedDocument.value?.id, documentVersion: selectedDocument.value?.version, referenceTaskId: referenceTaskId.value, tutoring: tutoring.value ? { ...tutoring.value } : undefined, pageContext: assistant.pageContext ? JSON.parse(JSON.stringify(assistant.pageContext)) as api.AssistantPageContext : undefined }
  if (!conversationId.value) {
    creatingForSend = true
    const token = user.token
    try { const created = await api.createConversation(); if (token !== user.token) return; await openNewConversation(created.id); await nextTick(); if (token !== user.token) return }
    finally { creatingForSend = false }
  }
  const stamp = epoch, id = conversationId.value
  if (!pending || pending.query !== data.query || pending.documentId !== data.documentId || pending.documentVersion !== data.documentVersion || pending.referenceTaskId !== data.referenceTaskId || JSON.stringify(pending.pageContext) !== JSON.stringify(data.pageContext) || JSON.stringify(pending.tutoring) !== JSON.stringify(data.tutoring)) pending = { ...data, clientRequestId: crypto.randomUUID() }
  sending.value = true; atBottom.value = true
  try { await api.sendMessage(id, pending); if (guard(stamp)) { if (choice === undefined) input.value = ''; referenceTaskId.value = undefined; pending = undefined; await loadMessages(stamp) } }
  catch { if (guard(stamp)) ElMessage.warning('发送未确认；可再次发送相同内容，或刷新查看记录') }
  finally { if (guard(stamp)) sending.value = false }
}
async function retry(message: ChatMessage) {
  if (sending.value || activeGeneration.value) return
  const stamp = epoch
  if (retryPending?.messageId !== message.id) retryPending = { messageId: message.id, requestId: crypto.randomUUID() }
  sending.value = true
  try { await api.retryMessage(conversationId.value, message.id, retryPending.requestId); if (guard(stamp)) { retryPending = undefined; await loadMessages(stamp) } }
  finally { if (guard(stamp)) sending.value = false }
}
async function stop(taskId: string) { const stamp = epoch; await api.cancelGeneration(conversationId.value, taskId); if (guard(stamp)) { stream?.abort(); await loadMessages(stamp) } }
async function selectDocument() {
  const stamp = epoch, selection = ++selectionEpoch, id = selectedDocumentId.value
  selectedDocument.value = undefined; loadingDocument.value = !!id; if (!id) return
  try { const document = await api.getPersonalDocument(id); if (guard(stamp) && selection === selectionEpoch) selectedDocument.value = document }
  finally { if (guard(stamp) && selection === selectionEpoch) loadingDocument.value = false }
}
async function previewProposal(attempt: Generation) {
  const proposal = attempt.result?.documentProposal; if (!proposal) return
  const stamp = epoch
  let original: PersonalDocument | undefined
  if (proposal.documentId) {
    original = await api.getDocumentVersion(proposal.documentId, proposal.baseVersion!)
  }
  if (!guard(stamp)) return
  baseDocument.value = original; editingId.value = proposal.documentId; proposalTask.value = attempt.taskId; proposalConversation.value = conversationId.value
  editTitle.value = proposal.title; editContent.value = proposal.content; editor.value = true
}
async function saveDocument() {
  if (saving.value) return
  const stamp = epoch; saving.value = true
  try {
    const document = proposalTask.value ? await api.applyDocument(proposalConversation.value!, proposalTask.value, { title: editTitle.value, content: editContent.value })
      : await api.savePersonalDocument({ title: editTitle.value, content: editContent.value, baseVersion: baseDocument.value?.version }, editingId.value)
    if (!guard(stamp)) return
    ElMessage.success('已保存'); editor.value = false; selectedDocumentId.value = document.id; selectedDocument.value = document; assistant.notesChanged(); await refreshDocuments(stamp)
  } finally { if (guard(stamp)) saving.value = false }
}
watch(() => route.path, async path => { drawer.value = false; editor.value = false; privacyDialog.value = false; if (path === '/tasks' && conversationId.value && !route.query.conversationId && !route.query.tutorRecordId) await router.replace({ path, query: { conversationId: conversationId.value } }) })
watch([() => route.query.tutorRecordId, () => route.query.tutorParentTaskId], ([rawId, rawParent]) => {
  if (typeof rawId !== 'string' || !/^[1-9]\d*$/.test(rawId) || !Number.isSafeInteger(Number(rawId))) return
  tutoring.value = { recordId: Number(rawId), ...(typeof rawParent === 'string' && /^[A-Za-z0-9_-]{1,64}$/.test(rawParent) ? { parentTaskId: rawParent } : {}) }
  input.value = '请解释这次错题，指出我的选择错在哪里，并给出复习建议。'
  pending = undefined; referenceTaskId.value = undefined; assistant.conversationId = ''
}, { immediate: true })
watch(() => route.query.conversationId, value => { if (route.path === '/tasks' && typeof value === 'string' && !deletedConversations.has(value)) assistant.conversationId = value }, { immediate: true })
watch([() => assistant.conversationId, () => user.token], async (values, previous) => {
  const initializeList = !previous.length || values[1] !== previous[1]
  const stamp = ++epoch; stream?.abort(); messages.value = []; current.value = undefined; messageTotal.value = 0
  selectedDocument.value = undefined; loadingDocument.value = false; selectionEpoch++; referenceTaskId.value = undefined
  personalDocuments.value = []; sending.value = false; saving.value = false
  editor.value = false; busyAction.value = ''; privacyDialog.value = false; pending = undefined; retryPending = undefined; atBottom.value = true
  if (previous.length && values[1] !== previous[1]) { sessionRevision++; deletingConversation.value = ''; deletedConversations.clear(); listRevision++; selectedDocumentId.value = undefined; observedActions.clear(); tutoring.value = undefined; privacy.value = undefined; privacyDraft.value = { modelAllowed: false, scopes: [] }; input.value = ''; editContent.value = ''; editTitle.value = ''; baseDocument.value = undefined; }
  if (initializeList) { listRequest++; conversations.value = []; conversationPage.value = 1; conversationTotal.value = 0; loadingConversations.value = false }
  if (!user.token) { input.value = ''; return }
  try {
    await Promise.all([...(initializeList ? [refreshConversations(true)] : []), refreshDocuments(stamp), refreshPrivacy(stamp).catch(() => { if (guard(stamp)) privacy.value = undefined })])
    if (!guard(stamp)) return
    if (selectedDocumentId.value) await selectDocument()
    if (!conversationId.value && !loadingConversations.value && conversations.value[0] && !tutoring.value) await openConversation(conversations.value[0].id)
    else await loadMessages(stamp)
  } catch { /* Unified request layer shows authentication and network errors. */ }
}, { immediate: true })
watch([() => assistant.selectedNoteId, () => assistant.noteRevision], async () => { if (!user.token) return; await selectDocument(); await refreshDocuments() }, { immediate: true })
onBeforeUnmount(() => { unmounted = true; epoch++; stream?.abort() })
</script>

<style scoped>
.assistant { display:flex; height:calc(100vh - 56px); min-height:400px; background:var(--c-surface) }
/* 左侧会话列表 */
.conversation-list { width:240px; flex-shrink:0; padding:16px 12px; border-right:1px solid var(--c-line); background:var(--paper); overflow:auto; display:flex; flex-direction:column }
.new-conversation { width:100%; height:40px; margin:0 0 14px; border-radius:10px; font-weight:600 }
.list-label { padding:0 12px 4px; font-size:12px; color:var(--c-ink-3) }
.conversation-list :deep(.conversation-row) { margin:2px 0 }
.conversation-list :deep(.conversation) { font-size:14px }
.more-conversations { align-self:flex-start; margin:6px 0 0; padding:0 12px; color:var(--c-ink-2) }
.history-link { margin-top:auto; padding:12px 12px 0; font-size:13px; color:var(--c-ink-2); text-decoration:none }
.history-link:hover { color:var(--c-primary) }
/* 主区域 */
.chat-main { min-width:0; flex:1; display:flex; flex-direction:column }
.chat-heading { display:flex; align-items:center; gap:10px; min-height:56px; padding:8px 20px; border-bottom:1px solid var(--c-line) }
.chat-heading h2 { margin:0; font-size:16px; font-weight:600; white-space:nowrap }
.heading-pills { flex:1; min-width:0; display:flex; gap:6px; overflow:hidden }
.pill { flex-shrink:1; min-width:0; max-width:320px; padding:3px 10px; border-radius:999px; font-size:12px; line-height:18px; color:var(--c-primary-strong); background:var(--c-primary-light); white-space:nowrap; overflow:hidden; text-overflow:ellipsis; cursor:default }
.pill.muted { color:var(--c-ink-2); background:var(--c-bg) }
.heading-actions { display:flex; flex-shrink:0 }
.chat-heading .el-button { margin:0 }
.tutoring-focus { display:flex; align-items:center; justify-content:center; flex-wrap:wrap; gap:4px 8px; padding:6px 16px; font-size:13px; color:var(--c-primary-strong); background:var(--c-primary-light) }
.messages { overflow:auto; flex:1; padding:20px 24px; overflow-wrap:anywhere }
.older-messages { display:flex; margin:0 auto 12px }
/* 空会话欢迎区 */
.welcome { max-width:720px; min-height:100%; margin:0 auto; display:flex; flex-direction:column; align-items:center; justify-content:center; padding:24px 0; text-align:center }
.welcome-mark { color:var(--c-primary) }
.welcome h3 { margin:16px 0 8px; font-size:26px; font-weight:600; color:var(--c-ink) }
.welcome p { margin:0 0 28px; font-size:14px; color:var(--c-ink-2) }
.suggestions { width:100%; display:grid; grid-template-columns:repeat(2,minmax(0,1fr)); gap:12px }
.suggestion { position:relative; display:flex; flex-direction:column; gap:6px; padding:16px 40px 16px 18px; text-align:left; border:1px solid var(--c-line); border-radius:var(--r-md); background:var(--c-surface); color:var(--c-ink); cursor:pointer; transition:border-color .15s, background .15s, box-shadow .15s; font:inherit }
.suggestion strong { font-size:15px; font-weight:600 }
.suggestion small { font-size:12px; color:var(--c-ink-3) }
.suggestion:hover { border-color:var(--c-primary); background:var(--c-primary-light); box-shadow:var(--shadow-md) }
.suggestion:focus-visible { outline:2px solid var(--c-primary); outline-offset:2px }
.suggestion-arrow { position:absolute; top:18px; right:16px; color:var(--c-primary) }
/* 消息 */
.turn { max-width:820px; margin:0 auto 24px }
.user-message { margin:0 0 12px auto; padding:10px 16px; width:fit-content; max-width:85%; background:var(--c-primary-light); border-radius:16px 16px 4px 16px; white-space:pre-wrap; line-height:1.7 }
.assistant-message { margin-bottom:16px; padding:16px 18px; border:1px solid var(--c-line); border-radius:var(--r-md); background:var(--c-surface) }
.assistant-message > small { margin-right:8px; color:var(--c-ink-2) }
.quick-prompts { display:flex; flex-wrap:wrap; gap:6px; padding:8px 0 }.quick-prompts .el-button { margin:0 }
.action-card { padding:12px; margin:10px 0; border:1px solid var(--c-line); border-radius:8px }
/* 输入框：居中卡片，底栏放笔记选择、提示与发送 */
.composer { padding:4px 24px 18px }
.composer > * { max-width:820px; margin-left:auto; margin-right:auto }
.composer .quick-prompts { padding:0 0 8px }
.reference-selection { display:flex; align-items:center; gap:8px; margin-bottom:8px; font-size:13px; color:var(--c-ink-2) }
.composer-box { border:1px solid var(--c-line); border-radius:var(--r-lg); background:var(--c-surface); box-shadow:var(--shadow-md); transition:border-color .15s, box-shadow .15s }
.composer-box:focus-within { border-color:var(--c-primary); box-shadow:0 0 0 3px var(--c-primary-light), var(--shadow-md) }
.composer-box :deep(.el-textarea__inner) { padding:14px 16px 4px; border:0; box-shadow:none; background:transparent; resize:none; font-size:15px; line-height:1.7 }
.composer-bar { display:flex; align-items:center; gap:8px; padding:6px 10px 10px 12px }
.document-selection { flex:1; min-width:0; display:flex; align-items:center; gap:8px }
.note-select { width:170px; flex-shrink:0 }
.composer-bar .el-button { margin:0 }
.composer-hint { flex:1; min-width:0; font-size:12px; color:var(--c-ink-3); white-space:nowrap; overflow:hidden; text-overflow:ellipsis }
.composer-count { flex-shrink:0; font-size:12px; color:var(--c-ink-3) }.composer-count.warn { color:var(--c-warning) }
.send-button { flex-shrink:0; width:36px; height:36px }
/* 弹窗 */
.scope-options { display:flex; flex-wrap:wrap; margin:14px 0 }.clear-controls { display:flex; flex-wrap:wrap; gap:8px }
.document-editor { display:grid; grid-template-columns:1fr 1fr; gap:16px; margin-top:12px; max-height:55vh; overflow:auto }
.diff { white-space:pre-wrap; overflow-wrap:anywhere }.added { background:var(--green-tint) }.removed { background:var(--paper-3); color:var(--ink-3); text-decoration:line-through }
/* 其他页面右侧浮层 */
.assistant.compact { position:fixed; top:56px; bottom:0; right:0; width:440px; max-width:100vw; height:auto; z-index:100; box-shadow:-4px 0 20px #0002 }
.compact .conversation-list { display:none }.compact .mobile-menu { display:inline-flex }
.compact .chat-heading { flex-wrap:wrap; gap:6px 8px; padding:8px 10px }.compact .heading-pills { order:3; flex-basis:100%; flex-wrap:wrap }
.compact .messages { padding:12px 10px }.compact .composer { padding:4px 10px 10px }
.compact .suggestions { grid-template-columns:1fr }.compact .welcome h3 { font-size:20px }.compact .note-select { width:130px }
@media(max-width:640px) { .assistant.compact { top:0; width:100vw; height:100dvh } }
.mobile-menu { display:none }
@media(max-width:900px) {
  .conversation-list { display:none }.mobile-menu { display:inline-flex }
  .chat-heading { flex-wrap:wrap; padding:8px 10px }.heading-pills { order:3; flex-basis:100%; flex-wrap:wrap }
  .messages { padding:12px 10px }.composer { padding:4px 10px 10px }
  .suggestions { grid-template-columns:1fr }.welcome h3 { font-size:22px }
  .document-editor { grid-template-columns:1fr }.assistant-message { padding:12px }
  .note-select { width:130px }.shortcut-hint { display:none }
}
</style>
