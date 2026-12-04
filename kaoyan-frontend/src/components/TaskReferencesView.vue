<template>
  <details v-if="references.length" class="task-references">
    <summary>依据来源（{{ references.length }}）</summary>
    <ul>
      <li v-for="reference in references" :key="reference.id">
        <a v-if="reference.href" :href="reference.href" target="_blank" rel="noopener noreferrer">{{ reference.title }}</a>
        <span v-else>{{ reference.title }}</span>
        <el-tag v-if="reference.live" size="small" type="info">联网来源</el-tag>
        <span v-if="reference.locator" class="reference-locator">{{ reference.locator }}</span>
      </li>
    </ul>
  </details>
</template>

<script setup lang="ts">
import { computed } from 'vue'
import type { TaskResult } from '@/types/api'
import { safeSourceUrl } from '@/utils/assistant-resource'

const props = defineProps<{ result: Pick<TaskResult, 'references' | 'sections'> }>()
const references = computed(() => {
  const sources = [
    ...(props.result.references ?? []),
    ...(props.result.sections ?? []).flatMap(section => section.references ?? []),
  ]
  const seen = new Set<string>()
  return sources.flatMap(reference => {
    if (seen.has(reference.id)) return []
    seen.add(reference.id)
    const live = reference.version === 'live-web'
    return [{
      id: reference.id,
      title: live ? reference.title.replace(/^【([^】]+?)\s*·\s*联网来源】\s*/, '$1 · ') : reference.title,
      locator: reference.locator,
      live,
      href: live ? safeSourceUrl(reference.url) : undefined,
    }]
  })
})
</script>

<style scoped>
.task-references { margin: 12px 0; font-size: .875rem; overflow-wrap: anywhere; }
summary { cursor: pointer; font-weight: 600; }
ul { margin: 8px 0 0; padding-inline-start: 1.25rem; }
li + li { margin-top: 6px; }
.el-tag { margin-inline-start: 8px; }
.reference-locator { display: block; color: var(--el-text-color-secondary); }
</style>
