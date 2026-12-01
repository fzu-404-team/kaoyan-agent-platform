<template>
  <ul class="programs">
    <li v-for="program in programs" :key="program.programId" class="program">
      <div class="program-head">
        <h3>
          <el-tag v-if="program.scoreMatch" :type="TIER_TAG_TYPES[program.scoreMatch.tier]" size="small" effect="plain" class="tier">
            {{ TIER_LABELS[program.scoreMatch.tier] }}
          </el-tag>
          {{ program.school }}
        </h3>
        <span>{{ program.region || '地区未登记' }} · {{ studyModeLabel(program.studyMode) }}</span>
      </div>
      <p>{{ program.college }} · {{ program.major }}（{{ program.majorCode }}）</p>
      <p class="muted">
        {{ program.year }} 年 · {{ program.degreeType === 'academic' ? '学硕' : '专硕' }}
        <template v-if="program.examSubjects.length"> · 初试 {{ program.examSubjects.join(' / ') }}</template>
      </p>
      <p v-if="program.track || program.admissionCategory === 'special'" class="muted">
        <template v-if="program.track">{{ program.track }}</template>
        <template v-if="program.track && program.admissionCategory === 'special'"> · </template>
        <template v-if="program.admissionCategory === 'special'">专项资格待核对</template>
      </p>
      <p v-if="program.scoreMatch" class="score">{{ scoreMatchLine(program.scoreMatch) }}</p>
      <p v-else-if="scores[program.programId]" class="score">
        {{ scores[program.programId].year }} 年参考复试线 {{ scores[program.programId].retestLine }} 分
        <span v-if="scores[program.programId].gap != null"> · 模考分差 {{ signed(scores[program.programId].gap!) }} 分</span>
      </p>
      <p v-if="verificationStatus(program)" class="muted">{{ verificationStatus(program) }}</p>
      <p v-if="'explanation' in program && (showLegacyExplanation || ['SUPPORTED', 'PARTIAL'].includes(program.citationSupport?.status ?? ''))">
        {{ program.explanation }}
      </p>
      <p v-if="schoolLinks?.has(program.school)">
        <router-link :to="schoolLinks.get(program.school)!">院校详情</router-link>
      </p>
    </li>
  </ul>
</template>

<script setup lang="ts">
import type { RouteLocationRaw } from 'vue-router'

import type { RecommendationScoreReference, SchoolCandidate, SchoolCatalogCandidate, ScoreMatch } from '@/types/api'
import { TIER_LABELS, scoreMatchLine, signed } from '@/utils/score-match'

const TIER_TAG_TYPES: Record<ScoreMatch['tier'], 'danger' | 'primary' | 'success'> = {
  REACH: 'danger', MATCH: 'primary', SAFE: 'success',
}

defineProps<{
  programs: (SchoolCandidate | SchoolCatalogCandidate)[]
  scores: Record<string, RecommendationScoreReference>
  schoolLinks?: ReadonlyMap<string, RouteLocationRaw>
  showLegacyExplanation?: boolean
}>()

function verificationStatus(program: SchoolCandidate | SchoolCatalogCandidate) {
  const level = 'evidenceLevel' in program ? program.evidenceLevel : program.catalogReview
  if (level === 'SCORE_HISTORY') return '仅有往年录取统计，报考年招生待核对'
  if (level === 'USER_APPROVED' || level === 'CATALOG_CHECKED') return '报考条件及目录待官网核对'
  return ''
}

function studyModeLabel(mode: string) {
  return { part_time: '非全日制', full_time: '全日制' }[mode] ?? '学习方式未知'
}
</script>

<style scoped>
.programs { list-style: none; padding: 0; margin: 10px 0; display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 10px; }
.program { padding: 12px 14px; border: 1px solid var(--rule); border-radius: 4px; background: var(--paper); overflow-wrap: anywhere; }
.program-head { display: flex; align-items: baseline; justify-content: space-between; flex-wrap: wrap; gap: 4px 10px; }
.program h3, .program p { margin: 0; }
.program h3 { font-size: 16px; }
.tier { margin-right: 6px; vertical-align: 2px; }
.program p { margin-top: 6px; line-height: 1.5; }
.program-head span, .muted { color: var(--c-ink-2); font-size: 13px; }
.score { color: var(--c-primary); font-weight: 600; font-size: 13px; }
@media (max-width: 680px) { .programs { grid-template-columns: minmax(0, 1fr); } }
</style>
