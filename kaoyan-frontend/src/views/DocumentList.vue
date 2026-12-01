<template>
  <div class="page">
    <div class="page-head with-filter">
      <div>
        <h2 class="page-title">备考资料</h2>
        <p class="page-sub">已发布的复习资料</p>
      </div>
      <el-select v-model="subject" placeholder="全部科目" aria-label="按科目筛选" clearable class="subject-filter" @change="load">
        <el-option label="数据结构" value="数据结构" />
        <el-option label="操作系统" value="操作系统" />
        <el-option label="计算机网络" value="计算机网络" />
        <el-option label="计算机组成原理" value="计算机组成原理" />
      </el-select>
    </div>

    <!-- 资料目录：一张纸上的条目列表，标题宋体，摘要两行；阅读与来源都是文字链接 -->
    <div class="sheet" v-loading="loading">
      <article v-for="d in list" :key="d.id" class="item">
        <div class="item-top"><span class="subject">{{ d.subject }}</span></div>
        <div class="item-title">{{ d.title }}</div>
        <div class="item-content">{{ d.content?.slice(0, 80) }}{{ d.content?.length > 80 ? '…' : '' }}</div>
        <div class="item-acts">
          <el-button link type="primary" @click="openDocument(d)">阅读正文</el-button>
          <a v-if="safeSourceUrl(d.sourceUrl)" :href="safeSourceUrl(d.sourceUrl)" target="_blank" rel="noopener noreferrer" class="item-link">查看来源 →</a>
        </div>
      </article>
      <el-empty v-if="!loading && !list.length" description="暂无资料" :image-size="80" />
    </div>
    <el-dialog v-model="reading" :title="selectedDocument?.title || '备考资料'" width="min(860px,96vw)" @close="closeDocument"><p>平台已发布资料 · {{ selectedDocument?.subject }} · 版本及原文位置以已登记来源为准</p><SafeMarkdown :content="selectedDocument?.content || ''" :allowed-urls="selectedDocument?.sourceUrl ? [selectedDocument.sourceUrl] : []" /><p v-if="!selectedDocument?.sourceUrl">来源链接未登记，请核对原始出处。</p></el-dialog>
  </div>
</template>

<script setup lang="ts">
import { onMounted, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { useAssistantPage } from '@/composables/assistant-page'
import { safeSourceUrl } from '@/utils/assistant-resource'
import SafeMarkdown from '@/components/SafeMarkdown.vue'
import { getPublishedDocuments } from '@/api/document'
import type { Document } from '@/types/api'

const route = useRoute(), router = useRouter()
const reading = ref(false), selectedDocument = ref<Document>()
function openDocument(document: Document) { selectedDocument.value = document; reading.value = true; void router.replace({ query: { ...route.query, documentId: String(document.id) } }) }
function closeDocument() { if (route.query.documentId) { const { documentId: _documentId, ...query } = route.query; void router.replace({ query }) } }
function openLinkedDocument() { const document = list.value.find(item => String(item.id) === route.query.documentId); if (document) { selectedDocument.value = document; reading.value = true } }
const subject = ref('')
const list = ref<Document[]>([])
const loading = ref(false)
const load = async () => {
  loading.value = true
  try { list.value = await getPublishedDocuments({ subject: subject.value || undefined }); openLinkedDocument() }
  finally { loading.value = false }
}
watch(() => route.query.documentId, openLinkedDocument)
useAssistantPage(() => ({ page: 'documents', subject: subject.value || undefined, documentId: selectedDocument.value?.id }), load)
onMounted(load)
</script>

<style scoped>
.with-filter { display: flex; align-items: flex-end; gap: 16px; flex-wrap: wrap; }
.with-filter > div { margin-right: auto; }
.subject-filter { width: 200px; }
.sheet { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); column-gap: 40px; padding: 4px 28px; min-height: 120px;
  background: var(--paper-card); border-radius: 4px; box-shadow: 0 0 0 1px var(--rule), 0 24px 48px -40px rgba(35, 33, 29, .5); }
.sheet > .el-empty { grid-column: 1 / -1; }
.item { padding: 18px 0; border-bottom: 1px solid var(--rule); min-width: 0; }
.item-top { margin-bottom: 6px; }
.subject { font-size: 12px; color: var(--ink-3); letter-spacing: .06em; }
.item-title { font-family: var(--serif); font-weight: 700; font-size: 16px; margin-bottom: 6px; overflow-wrap: anywhere; }
.item-content { color: var(--ink-2); font-size: 13px; line-height: 1.7; min-height: 44px; overflow-wrap: anywhere; }
.item-acts { display: flex; align-items: center; gap: 16px; margin-top: 8px; }
.item-link { font-size: 13px; }
@media (max-width: 760px) {
  .sheet { grid-template-columns: 1fr; padding: 4px 16px; }
  .subject-filter { width: 100%; }
}
</style>
