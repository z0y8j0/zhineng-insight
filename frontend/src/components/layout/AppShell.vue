<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import {
  Bot, BriefcaseBusiness, ChevronDown, ClipboardCheck, GitBranch,
  Home, LocateFixed, LogOut, MapPin, ScanSearch, Sparkles, Target, Telescope, UserRound,
} from 'lucide-vue-next'
import { useAuthStore } from '@/stores/auth'
import { useWorkspaceStore } from '@/stores/workspace'
import { insightService } from '@/services/insightService'
import type { JobLocationOption } from '@/types/domain'

const route = useRoute()
const router = useRouter()
const auth = useAuthStore()
const workspace = useWorkspaceStore()
const locations = ref<JobLocationOption[]>([])
const pageTitle = computed(() => String(route.meta.title || '职能洞察'))
const pageSubtitle = computed(() => String(route.meta.subtitle || ''))
const audienceLabel = computed(() => workspace.audience === 'hr' ? '企业洞察' : '求职成长')
const pageCode = computed(() => workspace.audience === 'hr' ? 'TALENT INTELLIGENCE WORKSPACE' : 'CAREER GROWTH WORKSPACE')
const items = computed(() => workspace.audience === 'hr' ? [
  { path: '/', label: '决策首页', icon: Home },
  { path: '/jobs', label: '岗位研究', icon: BriefcaseBusiness },
  { path: '/graph', label: '能力图谱', icon: GitBranch },
  { path: '/forecast', label: '趋势预测', icon: Telescope },
  { path: '/talent-assessment', label: '简历评估', icon: ClipboardCheck },
  { path: '/assistant', label: '洞察助手', icon: Bot },
  { path: '/me', label: '我的', icon: UserRound },
] : [
  { path: '/', label: '职业首页', icon: Home },
  { path: '/jobs', label: '探索岗位', icon: ScanSearch },
  { path: '/graph', label: '能力图谱', icon: GitBranch },
  { path: '/forecast', label: '趋势预测', icon: Telescope },
  { path: '/matching', label: '能力诊断', icon: Target },
  { path: '/assistant', label: '职业助手', icon: Bot },
  { path: '/me', label: '我的', icon: UserRound },
])
const contextItems = computed(() => items.value.filter(item => ['/graph', '/forecast', '/matching', '/assistant'].includes(item.path)))
const locationLabel = computed(() => workspace.location || '全国')

onMounted(async () => {
  try { locations.value = await insightService.getJobLocations() }
  catch { locations.value = [] }
})

function navigate(path: string) { router.push(path) }
function isActive(path: string) { return path === '/' ? route.path === '/' : route.path.startsWith(path) }
function selectLocation(value: string) {
  workspace.selectLocation(value)
}
function logout() {
  auth.logout()
  router.replace({ path: '/login', query: { portal: 'personal' } })
}
</script>

<template>
  <div class="app-shell">
    <header class="topbar">
      <div class="topbar-inner">
        <button class="brand" aria-label="返回首页" @click="navigate('/')">
          <span class="brand-mark"><Sparkles :size="18" /></span>
          <span><strong>职能洞察</strong><small>CAREER INTELLIGENCE</small></span>
        </button>
        <el-dropdown class="location-menu" trigger="click" max-height="420">
          <button class="location-trigger" :title="`当前地区：${locationLabel}`"><MapPin :size="16" /><span>{{ locationLabel }}</span><ChevronDown :size="13" /></button>
          <template #dropdown>
            <el-dropdown-menu>
              <el-dropdown-item :class="{ 'location-selected': !workspace.location }" @click="selectLocation('')"><LocateFixed :size="15" /><span>全国</span><small>全部地区</small></el-dropdown-item>
              <el-dropdown-item v-for="item in locations" :key="item.value" :class="{ 'location-selected': workspace.location === item.value }" @click="selectLocation(item.value)"><MapPin :size="14" /><span>{{ item.label }}</span><small>{{ item.postingCount }} 条 JD</small></el-dropdown-item>
            </el-dropdown-menu>
          </template>
        </el-dropdown>
        <nav class="top-nav" :aria-label="`${audienceLabel}主导航`">
          <button v-for="item in items" :key="item.path" :class="{ active: isActive(item.path) }" @click="navigate(item.path)">
            <component :is="item.icon" :size="16" />{{ item.label }}
          </button>
        </nav>
        <el-dropdown class="user-menu" trigger="click">
          <button class="user-trigger"><UserRound :size="17" /><span>{{ auth.user?.displayName }}</span><ChevronDown :size="14" /></button>
          <template #dropdown><el-dropdown-menu><el-dropdown-item disabled>{{ auth.user?.username }} · {{ audienceLabel }}</el-dropdown-item><el-dropdown-item @click="navigate('/me')"><UserRound :size="15" />账号与资料</el-dropdown-item><el-dropdown-item divided @click="logout"><LogOut :size="15" />退出登录</el-dropdown-item></el-dropdown-menu></template>
        </el-dropdown>
      </div>
    </header>
    <main>
      <section v-if="route.path !== '/' && !route.meta.hidePageHeading" class="page-heading">
        <div><span>{{ pageCode }}</span><h1>{{ pageTitle }}</h1><p>{{ pageSubtitle }}</p></div>
        <span v-if="workspace.location" class="page-location-scope"><MapPin :size="14" />当前地区：{{ workspace.location }}</span>
        <aside v-if="workspace.targetRoleId && route.meta.showRoleContext !== false" class="active-role-context">
          <div><small>当前分析岗位</small><strong>{{ workspace.targetRoleName || workspace.targetRoleId }}</strong></div>
          <nav><button v-for="item in contextItems" :key="item.path" :class="{ active: route.path === item.path }" :title="item.label" @click="navigate(item.path)"><component :is="item.icon" :size="15" />{{ item.label }}</button></nav>
        </aside>
      </section>
      <div class="page-content"><router-view /></div>
    </main>
  </div>
</template>
