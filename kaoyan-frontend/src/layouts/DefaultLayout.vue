<template>
  <div class="layout">

    <aside class="sidebar">
      <div class="logo">
        <img class="logo-mark" src="/logo.png" alt="" width="36" height="36" />
        <div>
          <div class="logo-name">考研 Agent</div>
          <div class="logo-slogan">智能备考平台</div>
        </div>
      </div>

      <el-menu :default-active="activeMenu" router class="menu">
        <div class="menu-group">
          <div class="group-label">学习</div>
          <el-menu-item :index="navigationPath('HOME')"><el-icon><HomeFilled /></el-icon><span>首页</span></el-menu-item>
          <el-menu-item :index="navigationPath('PRACTICE')"><el-icon><EditPen /></el-icon><span>刷题</span></el-menu-item>
          <el-menu-item :index="navigationPath('ASSISTANT')"><el-icon><ChatDotRound /></el-icon><span>Agent 助手</span></el-menu-item>
        </div>
        <div class="menu-group">
          <div class="group-label">复习</div>
          <el-menu-item :index="navigationPath('NOTES')"><el-icon><Document /></el-icon><span>个人笔记</span></el-menu-item>
          <el-menu-item :index="navigationPath('WRONG')"><el-icon><Notebook /></el-icon><span>错题本</span></el-menu-item>
          <el-menu-item :index="navigationPath('FAVORITE')"><el-icon><Star /></el-icon><span>我的收藏</span></el-menu-item>
          <el-menu-item :index="navigationPath('STATS')"><el-icon><TrendCharts /></el-icon><span>学习统计</span></el-menu-item>
          <el-menu-item :index="navigationPath('EXAM_ANALYSIS')"><el-icon><DataAnalysis /></el-icon><span>真题分析</span></el-menu-item>
        </div>
        <div class="menu-group">
          <div class="group-label">资源</div>
          <el-menu-item :index="navigationPath('SCHOOLS')"><el-icon><School /></el-icon><span>院校库</span></el-menu-item>
          <el-menu-item index="/school-recommendations"><el-icon><Compass /></el-icon><span>择校推荐</span></el-menu-item>
          <el-menu-item :index="navigationPath('DOCUMENTS')"><el-icon><Folder /></el-icon><span>备考资料</span></el-menu-item>
        </div>
        <div v-if="userStore.isAdmin" class="menu-group">
          <div class="group-label">管理</div>
          <el-menu-item :index="navigationPath('ADMIN_DOCUMENTS')"><el-icon><Setting /></el-icon><span>管理后台</span></el-menu-item>
          <el-menu-item :index="navigationPath('ADMIN_QUESTIONS')"><el-icon><EditPen /></el-icon><span>题目录入与审核</span></el-menu-item>
        </div>
      </el-menu>
    </aside>

    <section class="main">
      <header class="topbar">
        <div class="crumb">{{ crumbName }}</div>
        <span class="spacer" />
        <!-- 助手入口放在顶栏：不再悬浮遮挡页面内容，也不与页面主按钮争抢 -->
        <el-button v-if="assistantEligible && !assistant.open && route.path !== '/tasks'" class="assistant-launch" @click="assistant.open = true">考研助手</el-button>
        <el-dropdown trigger="click">
          <div class="user">
            <el-avatar :size="32" :src="userStore.avatarDisplayUrl" class="avatar">
              {{ userStore.userInfo?.username?.[0]?.toUpperCase() }}
            </el-avatar>
            <span class="uname">{{ userStore.userInfo?.username }}</span>
            <el-tag size="small" :type="userStore.isAdmin ? 'warning' : 'info'" effect="plain">
              {{ userStore.isAdmin ? '管理员' : '考生' }}
            </el-tag>
          </div>
          <template #dropdown>
            <el-dropdown-menu>
              <el-dropdown-item @click="router.push('/profile')">个人中心</el-dropdown-item>
              <el-dropdown-item divided @click="onLogout">退出登录</el-dropdown-item>
            </el-dropdown-menu>
          </template>
        </el-dropdown>
      </header>
      <main class="content">
        <router-view v-if="route.path !== '/tasks'" />
        <ChatAssistant v-if="assistantMounted" v-show="route.path === '/tasks' || assistant.open" :compact="route.path !== '/tasks'" />
      </main>
    </section>
  </div>
</template>

<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import ChatAssistant from '@/views/ChatAssistant.vue'
import { navigationPath } from '@/utils/assistant-navigation'
import { useAssistantStore } from '@/stores/assistant'
import { useRoute, useRouter } from 'vue-router'
import { useUserStore } from '@/stores/user'
import { ElMessage } from 'element-plus'
import {
  HomeFilled, EditPen, Notebook, Star, TrendCharts,
  School, Folder, Setting, Document, ChatDotRound, DataAnalysis, Compass
} from '@element-plus/icons-vue'

const assistant = useAssistantStore()
const assistantEligible = computed(() => ['/wrong', '/favorite', '/stat', '/documents', '/practice', '/notes'].some(path => route.path === path || route.path.startsWith(path + '/')))
const router = useRouter()
const route = useRoute()
const userStore = useUserStore()
const assistantMounted = ref(false)
watch([() => route.path, () => assistant.open], ([path, open]) => { if (path === '/tasks' || open) assistantMounted.value = true }, { immediate: true })

const activeMenu = computed(() => route.path.startsWith('/admin/')
  ? '/' + route.path.split('/').slice(1, 3).join('/')
  : '/' + (route.path.split('/')[1] || ''))
const crumbMap: Record<string, string> = {
  '': '首页', practice: '刷题', wrong: '错题本', favorite: '收藏',
  stat: '学习统计', 'exam-analysis': '真题分析', schools: '院校库', documents: '备考资料', notes: '个人笔记',
  'school-recommendations': '择校推荐',
  profile: '个人中心', tasks: 'Agent 助手',
  'admin/questions': '题目录入与审核', 'admin/documents': '资料管理'
}
const crumbName = computed(() => crumbMap[activeMenu.value.slice(1)] || '首页')

watch(() => userStore.token, (token, previous) => { if (token !== previous) { assistant.reset(); assistantMounted.value = route.path === '/tasks' } })
const onLogout = async () => {
  try {
    await userStore.logout()
    ElMessage.success('已退出')
  } finally {
    if (!userStore.isLoggedIn) await router.replace({ path: '/login', query: { redirect: route.fullPath } })
  }
}
</script>

<style scoped lang="scss">
/* 答题纸布局：纸色侧栏 + 细线分隔，选中项像一张略高出纸面的卡片 */
.assistant-launch { margin-right: 16px; }
.spacer { flex: 1; }
.layout { display: flex; height: 100vh; overflow: hidden; background: var(--paper); }

.sidebar {
  width: 216px; flex-shrink: 0;
  height: 100vh; overflow-y: auto;
  background: var(--paper);
  border-right: 1px solid var(--rule);
  padding: 0 12px 20px;
  display: flex; flex-direction: column;
}
.logo {
  display: flex; align-items: center; gap: 10px;
  min-height: 56px; margin: 0 -12px 8px; padding: 0 20px;
  border-bottom: 1px solid var(--rule);
}
.logo-mark { width: 34px; height: 34px; border-radius: 8px; flex-shrink: 0; display: block; }
.logo-name { font-family: var(--serif); font-weight: 700; font-size: 16px; }
.logo-slogan { font-size: 11.5px; color: var(--ink-3); margin-top: 2px; }

.menu { background: transparent; flex: 1; padding: 0 2px; }
.menu-group { margin-bottom: 6px; }
.group-label { font-size: 11.5px; color: var(--ink-3); padding: 10px 10px 4px; letter-spacing: .14em; }
:deep(.el-menu-item) {
  border-radius: 7px;
  margin: 1px 0;
  height: 38px; line-height: 38px;
  padding: 0 10px !important;
  color: var(--ink-2);
  font-size: 14px;
  display: flex; align-items: center;
  background: transparent;
  transition: background-color .15s ease, color .15s ease;
}
:deep(.el-menu-item:hover) { background: var(--paper-2); color: var(--ink); }
:deep(.el-menu-item.is-active) {
  background: var(--paper-card) !important;
  box-shadow: 0 0 0 1px var(--rule), 0 1px 0 1px #d8d1c2;
  color: var(--ink) !important;
  font-weight: 600;
}
:deep(.el-menu-item .el-icon) { margin-right: 10px; font-size: 17px; flex-shrink: 0; color: var(--ink-3); }
:deep(.el-menu-item.is-active .el-icon) { color: var(--pen); }
:deep(.el-menu-item span) { line-height: 1; }
:deep(.el-menu-item:focus-visible) { outline: 2px solid var(--pen); outline-offset: 1px; }

.main { flex: 1; display: flex; flex-direction: column; min-width: 0; height: 100vh; overflow: hidden; }
.topbar {
  height: 56px; flex-shrink: 0;
  background: var(--paper);
  border-bottom: 1px solid var(--rule);
  display: flex; align-items: center; justify-content: space-between;
  padding: 0 28px;
}
.crumb { font-family: var(--serif); font-weight: 700; font-size: 16px; }
.user { display: flex; align-items: center; gap: 10px; cursor: pointer; }
.avatar { background: var(--paper-3); color: var(--ink); font-family: var(--serif); font-weight: 700; }
.uname { font-weight: 600; font-size: 14px; }
.content { flex: 1; overflow-y: auto; padding-bottom: 40px; }

@media (prefers-reduced-motion: reduce) {
  :deep(.el-menu-item) { transition: none; }
}
@media (max-width: 640px) {
  .sidebar { width: 64px; padding: 0 6px 12px; }
  .logo { margin: 0 -6px 8px; padding: 0; justify-content: center; }
  .logo > div, .group-label { display: none; }
  :deep(.el-menu-item) { padding: 0 !important; justify-content: center; }
  :deep(.el-menu-item > span) { position: absolute; width: 1px; height: 1px; clip-path: inset(50%); overflow: hidden; }
  :deep(.el-menu-item .el-icon) { margin: 0; }
  .topbar { padding: 0 12px; }
  .user .el-tag { display: none; }
  .uname { max-width: 80px; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
  .assistant-launch { margin-right: 8px; padding: 0 10px; }
}
</style>
