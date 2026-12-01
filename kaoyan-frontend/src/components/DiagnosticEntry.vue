<template>
  <section v-if="enabled && !hidden && compact" class="diagnosis compact" v-loading="busy">
    <span class="diag-mark compact-icon" aria-hidden="true">诊</span>
    <p class="compact-text">
      <strong>{{ profile?.independentSamples ? '更新你的诊断' : '建立学情画像' }}</strong>
      <span>四科各5道单选，结束后统一判分。</span>
    </p>
    <div class="diag-actions">
      <el-button size="small" :disabled="busy" @click="start">开始单选诊断</el-button>
      <el-button size="small" :disabled="busy" @click="hidden = true">暂时跳过</el-button>
    </div>
    <p v-if="error" class="diag-error" role="alert">{{ error }}</p>
  </section>
  <section v-else-if="enabled && !hidden" class="diagnosis" :class="embedded ? 'embedded' : 'card'" v-loading="busy">
    <span v-if="embedded" class="diag-mark diag-icon" aria-hidden="true">诊</span>
    <div class="diag-body">
      <h3>{{ profile?.independentSamples ? '更新你的诊断' : '建立学情画像' }}</h3>
      <p>默认四科各5道单选题，缺题时进行局部诊断。结束后统一判分，参考分未经完整408考试校准。</p>
    </div>
    <div class="diag-actions">
      <el-button :disabled="busy" @click="start">开始单选诊断</el-button>
      <el-button :disabled="busy" @click="hidden = true">暂时跳过</el-button>
    </div>
    <p v-if="error" class="diag-error" role="alert">{{ error }}</p>
  </section>
</template>
<script setup lang="ts">
import { onMounted, ref } from 'vue'
import { useRouter } from 'vue-router'
import { learningStatus, learningProfile, startDiagnostic, type LearningProfile } from '@/api/learning'
import { useUserStore } from '@/stores/user'
import { saveLastSession } from '@/utils/practice-preferences'
// embedded：嵌入首页顶部卡片；compact：功能页顶部的一行提示；都不传时保持原卡片样式
withDefaults(defineProps<{ embedded?: boolean; compact?: boolean }>(), { embedded: false, compact: false })
const enabled = ref(false), hidden = ref(false), busy = ref(false), error = ref(''), profile = ref<LearningProfile>()
const router = useRouter()
const userStore = useUserStore()
onMounted(async () => { try { enabled.value = (await learningStatus()).enabled; if (enabled.value) profile.value = await learningProfile() } catch { error.value = '诊断状态读取失败，请稍后重试。' } })
async function start() {
  busy.value = true; error.value = ''
  try {
    const value = await startDiagnostic()
    // 记下本次诊断，首页可“接着上次做”；状态仍以服务端为准
    saveLastSession(userStore.userInfo?.id ?? userStore.userInfo?.username, { sessionId: value.sessionId, title: '单选诊断', startedAt: new Date().toISOString() })
    await router.push(`/practice/session/${value.sessionId}`)
  }
  catch { error.value = '暂时无法创建诊断，请检查是否有审核通过的可用题目。' }
  finally { busy.value = false }
}
</script>
<style scoped>
/* 诊断入口：次要操作，不与页面主按钮争抢；图标只留一个宋体“诊”字 */
.diagnosis { padding: 20px; margin-bottom: 20px; }
.diagnosis p { line-height: 1.7; }
.diag-mark { font: 700 26px/1 var(--serif); color: var(--pen); flex-shrink: 0; }
.embedded {
  display: flex; flex-wrap: wrap; align-items: center; gap: 12px 20px;
  margin: 0; padding: 12px 2px;
  border-bottom: 1px dashed var(--rule);
}
.embedded .diag-body { flex: 1 1 320px; min-width: 0; }
.embedded h3 { margin: 0; font-size: 15px; }
.embedded .diag-body p { margin: 4px 0 0; color: var(--ink-2); font-size: 13px; }
.embedded .diag-actions { display: flex; flex-wrap: wrap; gap: 10px; }
.embedded .diag-actions .el-button { margin: 0; }
.embedded .diag-error { flex: 1 1 100%; margin: 0; color: var(--ochre-text); }
.compact {
  display: flex; flex-wrap: wrap; align-items: center; gap: 8px 12px;
  margin-bottom: 16px; padding: 8px 2px;
  border-bottom: 1px dashed var(--rule);
}
.compact-icon { font-size: 20px; }
.compact-text { flex: 1 1 260px; margin: 0; color: var(--ink-2); line-height: 1.6; }
.compact-text strong { color: var(--ink); margin-right: 8px; }
.compact .diag-actions { display: flex; gap: 8px; }
.compact .diag-actions .el-button { margin: 0; }
.compact .diag-error { flex: 1 1 100%; margin: 0; color: var(--ochre-text); }
@media (max-width: 640px) {
  .compact { gap: 6px 10px; margin-bottom: 10px; }
  .compact-text { font-size: 13px; line-height: 1.5; }
  .embedded .diag-actions .el-button { min-height: 44px; }
}
</style>
