<template>
  <div class="page schools-page">
    <div class="page-head">
      <h2 class="page-title">院校与专业</h2>
      <p class="page-sub">筛选院校，查看专业目录与招生资料</p>
    </div>
    <!-- 检索条件像一张登记表：纸面卡片 + 细线输入框，主操作是“搜索院校库”键帽 -->
    <div class="filter-sheet">
      <div class="search-bar">
        <el-select v-model="q.province" placeholder="省份" aria-label="省份" filterable clearable :loading="optionsLoading" no-data-text="暂无选项">
          <el-option v-for="province in options.provinces" :key="province" :label="province" :value="province" />
        </el-select>
        <el-select v-model="q.level" placeholder="层次" aria-label="层次" clearable><el-option v-for="level in ['985','211','双一流','普通本科']" :key="level" :label="level" :value="level" /></el-select>
        <el-select v-model="q.majorName" placeholder="专业名" aria-label="专业名" filterable clearable :loading="optionsLoading" no-data-text="暂无选项">
          <el-option v-for="major in options.majorNames" :key="major" :label="major" :value="major" />
        </el-select>
        <el-button type="primary" @click="load">搜索院校库<span class="glyph" aria-hidden="true">↵</span></el-button>
        <el-button v-if="estimateEnabled" @click="router.push({ name: 'school-score-compare' })">分数对比</el-button>
      </div>
      <div v-if="optionsError" class="options-error" role="alert">
        筛选选项加载失败 <el-button size="small" :loading="optionsLoading" @click="loadOptions">重试</el-button>
      </div>
    </div>
    <p class="source-note"><b>注</b>院校库包含已核对资料与“采集待核实”记录，请查看专业备注中的状态、年份和来源。请以当年官方目录确认报考条件。</p>
    <div class="rows" v-loading="loading">
      <router-link v-for="school in list" :key="school.id" :to="`/schools/${school.id}`" class="school-row">
        <strong>{{ school.name }}</strong><span>{{ [school.province, school.level || '层次未登记'].filter(Boolean).join(' · ') }}</span><span class="go" aria-hidden="true">→</span>
      </router-link>
      <el-empty v-if="!loading && !list.length" description="没有匹配的院校" />
    </div>
  </div>
</template>
<script setup lang="ts">
import { onMounted, reactive, ref } from 'vue'
import { useRouter } from 'vue-router'
import { useEstimateAvailability } from '@/composables/estimate-availability'
import { getSchoolOptions, searchSchools, type SchoolOptions } from '@/api/school'
import { useUserStore } from '@/stores/user'
import type { School } from '@/types/api'
const user = useUserStore()
const router = useRouter()
const { enabled: estimateEnabled } = useEstimateAvailability()
const q = reactive({ province: '', level: '', majorName: '' })
const options = ref<SchoolOptions>({ provinces: [], majorNames: [] })
const optionsLoading = ref(false), optionsError = ref(false)
const list = ref<School[]>([])
const loading = ref(false)
let searchVersion = 0
async function loadOptions() {
  if (optionsLoading.value) return
  const token = user.token
  optionsLoading.value = true
  try {
    const data = await getSchoolOptions()
    if (token !== user.token) return
    options.value = data
    optionsError.value = false
  } catch {
    if (token === user.token) optionsError.value = true
  } finally { optionsLoading.value = false }
}
async function load() {
  const version = ++searchVersion
  loading.value = true
  try { const data = await searchSchools(q); if (version === searchVersion) list.value = data } finally { if (version === searchVersion) loading.value = false }
}
onMounted(() => { void loadOptions(); void load() })
</script>
<style scoped>
.schools-page { max-width: 1000px; }
.filter-sheet { background: var(--paper-card); border-radius: 4px; box-shadow: 0 0 0 1px var(--rule), 0 24px 48px -40px rgba(35, 33, 29, .5); padding: 20px 22px; }
.search-bar { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 12px; }
.search-bar .el-input, .search-bar .el-select { width: 100%; }
.search-bar .el-button + .el-button { margin-left: 0; }
.options-error { display: flex; align-items: center; gap: 12px; margin-top: 12px; color: var(--ochre-text); font-size: 13px; }
.source-note { display: flex; gap: 10px; margin: 14px 2px 0; font-size: 12.5px; line-height: 1.7; color: var(--ink-3); }
.source-note b { font-family: var(--serif); color: var(--ink-2); flex: none; }
.rows { margin: 18px 0; min-height: 80px; border-top: 1px solid var(--rule); }
.school-row { display: flex; align-items: baseline; gap: 16px; padding: 14px 4px; border-bottom: 1px solid var(--rule); color: var(--ink); text-decoration: none; }
.school-row strong { font-family: var(--serif); font-size: 16px; }
.school-row span { color: var(--ink-3); font-size: 13px; }
.school-row .go { margin-left: auto; color: var(--ink-3); }
.school-row:hover { background: var(--paper-2); text-decoration: none; }
.school-row:hover .go { color: var(--pen); }
.school-row:focus-visible { outline: 2px solid var(--pen); outline-offset: 2px; }
@media (max-width: 600px) {
  .search-bar { grid-template-columns: 1fr; }
  .filter-sheet { padding: 16px; }
  .school-row { flex-wrap: wrap; gap: 4px 12px; }
}
</style>
