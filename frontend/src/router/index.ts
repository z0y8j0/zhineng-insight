import { createRouter, createWebHistory } from 'vue-router'
import { readAuthSession } from '@/stores/auth'

const router = createRouter({
  history: createWebHistory(),
  routes: [
    { path: '/login', name: 'login', component: () => import('@/views/LoginView.vue'), meta: { title: '登录', layout: 'auth' } },
    { path: '/', name: 'workspace', component: () => import('@/views/DashboardView.vue'), meta: { title: '职业洞察首页', subtitle: '从市场信号发现方向，从目标岗位开始行动', requiresAuth: true, portal: 'personal' } },
    { path: '/jobs', name: 'jobs', component: () => import('@/views/JobsView.vue'), meta: { title: '岗位库', subtitle: '', requiresAuth: true, portal: 'personal', showRoleContext: false } },
    { path: '/jobs/:id', name: 'job-detail', component: () => import('@/views/JobDetailView.vue'), meta: { title: '岗位档案', subtitle: '岗位定义、技能与来源', requiresAuth: true, portal: 'personal', showRoleContext: false } },
    { path: '/graph', name: 'graph', component: () => import('@/views/GraphView.vue'), meta: { title: '能力图谱', subtitle: '探索岗位与技能的局部网络', requiresAuth: true, portal: 'personal' } },
    { path: '/forecast', name: 'forecast', component: () => import('@/views/ForecastView.vue'), meta: { title: '趋势预测', subtitle: '职业热度、能力要求与新岗位信号', requiresAuth: true, portal: 'personal' } },
    { path: '/evolution', name: 'evolution', component: () => import('@/views/EvolutionView.vue'), meta: { title: '演化趋势', subtitle: '按时间比较技能需求变化', requiresAuth: true, portal: 'personal' } },
    { path: '/matching', name: 'matching', component: () => import('@/views/MatchingView.vue'), meta: { title: '能力诊断', subtitle: '简历解析、人岗匹配与学习路径', requiresAuth: true, portal: 'personal' } },
    { path: '/talent-assessment', name: 'talent-assessment', component: () => import('@/views/TalentAssessmentView.vue'), meta: { title: '简历评估', subtitle: '按岗位统一标准批量评定候选人', requiresAuth: true, portal: 'personal', showRoleContext: false } },
    { path: '/assistant', name: 'assistant', component: () => import('@/views/AssistantView.vue'), meta: { title: '智能助理', subtitle: '基于本地图谱证据回答', requiresAuth: true, portal: 'personal' } },
    { path: '/me', name: 'me', component: () => import('@/views/ProfileView.vue'), meta: { title: '我的', subtitle: '管理个人资料、使用视角与简历资产', requiresAuth: true, portal: 'personal', showRoleContext: false, hidePageHeading: true } },
    { path: '/admin', redirect: '/admin/data' },
    { path: '/admin/data', name: 'data', component: () => import('@/views/DataView.vue'), meta: { title: '数据资产', subtitle: '正式数据、复核数据与使用边界', requiresAuth: true, portal: 'admin' } },
    { path: '/admin/reviews', name: 'reviews', component: () => import('@/views/ReviewsView.vue'), meta: { title: '候选复核', subtitle: '人工确认新岗位和能力变化', requiresAuth: true, portal: 'admin' } },
    { path: '/admin/quality', name: 'quality', component: () => import('@/views/QualityView.vue'), meta: { title: '质量与发布', subtitle: '图谱质量、验收指标和版本边界', requiresAuth: true, portal: 'admin' } },
    { path: '/:pathMatch(.*)*', redirect: '/' },
  ],
})

router.beforeEach(to => {
  const session = readAuthSession()
  if (to.meta.requiresAuth && !session) return { path: '/login', query: { portal: String(to.meta.portal || 'personal'), redirect: to.fullPath } }
  if (session && to.meta.portal && session.user.role !== to.meta.portal) {
    return session.user.role === 'admin' ? '/admin/data' : '/'
  }
  if (to.path === '/login' && session) return session.user.role === 'admin' ? '/admin/data' : '/'
})
router.afterEach(to => { document.title = `${String(to.meta.title)} - 职能洞察` })
export default router
