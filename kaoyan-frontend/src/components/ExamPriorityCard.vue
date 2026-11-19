<!--
  结合真题考情的复习优先（exam-priority-rules-v1，与 Agent 学情分析同一规则）。
  真题累计分为第三方统计、口径未公开；按用户决定，来源提醒只保留在代码中，页面不显示。
  只调整复习顺序，不改规则画像、估分或掌握指数。
-->
<template>
  <section class="card exam-priority" data-testid="exam-priority">
    <header class="head">
      <h3>结合真题考情的复习优先</h3>
      <router-link to="/exam-analysis" class="link">查看真题分析</router-link>
    </header>
    <p class="rule">按错题证据排序，并按该章 408 真题累计分在 0.5—1 倍之间加权；没有错题的章节不进入复习优先。</p>
    <p v-if="!result.hasEvidence" class="empty">所选区间暂无有效作答，完成练习后会结合真题考情给出复习顺序。</p>
    <template v-else>
      <ol v-if="result.priorities.length" class="list">
        <li v-for="(item, index) in result.priorities" :key="item.chapter.label" data-testid="exam-priority-item">
          <span class="rank" :class="{ hot: index < 3 }">{{ index + 1 }}</span>
          <div class="body">
            <div class="title">
              <strong>{{ item.chapter.label }}</strong>
              <el-tag v-if="item.chapter.highFrequency" size="small" type="danger" effect="light">高频必考</el-tag>
              <el-tag v-if="item.smallSample" size="small" type="info" effect="light">样本不足</el-tag>
            </div>
            <div class="meta">
              区间作答 {{ item.attempts }} 次，错 {{ item.wrong }} 次 · 真题累计 {{ item.chapter.totalScore }} 分
              <span v-if="item.points.length"> · 涉及 {{ item.points.join('、') }}</span>
            </div>
          </div>
        </li>
      </ol>
      <p v-else class="empty">所选区间没有错题，暂无需要优先复习的章节。</p>
      <div v-if="result.untouchedHot.length" class="hot-block">
        <span class="hot-label">真题高频、本区间未练到：</span>
        <el-tag v-for="chapter in result.untouchedHot" :key="chapter.label" class="hot-tag" effect="plain" data-testid="exam-hot-chapter">{{ chapter.label }}（{{ chapter.totalScore }} 分）</el-tag>
      </div>
      <p v-if="result.unmapped.length" class="note">另有 {{ result.unmapped.length }} 个知识点未能对应到真题章节，未参与加权。</p>
    </template>
  </section>
</template>

<script setup lang="ts">
import { computed } from 'vue'
import { analyzeExamPriority, type PointEvidence } from '@/utils/exam-priority'

const props = defineProps<{ points?: PointEvidence[] }>()
const result = computed(() => analyzeExamPriority(props.points ?? []))
</script>

<style scoped>
.exam-priority { padding: 18px 20px; margin-bottom: 16px; }
.head { display: flex; align-items: center; justify-content: space-between; gap: 12px; }
.head h3 { margin: 0; font-size: 16px; }
.link { color: var(--c-primary); font-size: 13px; text-decoration: none; white-space: nowrap; }
.rule { margin: 6px 0 12px; color: var(--c-ink-2); font-size: 12px; line-height: 1.6; }
.empty, .note { margin: 8px 0 0; color: var(--c-ink-2); font-size: 13px; }
.list { margin: 0; padding: 0; list-style: none; }
.list li { display: flex; gap: 12px; padding: 10px 0; border-bottom: 1px solid var(--c-line); }
.list li:last-child { border-bottom: none; }
.rank { display: inline-flex; flex: 0 0 24px; height: 24px; align-items: center; justify-content: center; border-radius: 6px; background: var(--c-bg); color: var(--c-ink-2); font-size: 12px; font-weight: 600; }
.rank.hot { background: var(--c-primary-light); color: var(--c-primary); }
.body { min-width: 0; flex: 1; }
.title { display: flex; flex-wrap: wrap; align-items: center; gap: 6px; }
.meta { margin-top: 4px; color: var(--c-ink-2); font-size: 12px; line-height: 1.6; overflow-wrap: anywhere; }
.hot-block { display: flex; flex-wrap: wrap; align-items: center; gap: 6px; margin-top: 12px; }
.hot-label { color: var(--c-ink-2); font-size: 13px; }
</style>
