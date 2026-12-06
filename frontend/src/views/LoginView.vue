<script setup lang="ts">
import { computed, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import {
  Activity, ArrowRight, BriefcaseBusiness, Building2, CheckCircle2, Database, Eye, EyeOff,
  GraduationCap, KeyRound, LoaderCircle, LockKeyhole, LogIn, Network, ShieldCheck, Sparkles, UserRound,
} from 'lucide-vue-next'
import { useAuthStore, type PortalRole } from '@/stores/auth'
import { useWorkspaceStore } from '@/stores/workspace'

type EntryType = 'seeker' | 'hr' | 'admin'
type AuthMode = 'login' | 'register'
type RegisterField = 'displayName' | 'username' | 'password' | 'confirmPassword'

const route = useRoute()
const router = useRouter()
const auth = useAuthStore()
const workspace = useWorkspaceStore()
const entry = ref<EntryType>(route.query.portal === 'admin' ? 'admin' : 'seeker')
const mode = ref<AuthMode>('login')
const username = ref('')
const displayName = ref('')
const password = ref('')
const confirmPassword = ref('')
const showPassword = ref(false)
const loading = ref(false)
const error = ref('')
const fieldErrors = ref<Record<RegisterField, string>>({
  displayName: '',
  username: '',
  password: '',
  confirmPassword: '',
})

const portal = computed<PortalRole>(() => entry.value === 'admin' ? 'admin' : 'personal')
const audienceName = computed(() => entry.value === 'hr' ? '企业 HR' : '学生 / 求职者')
const submitText = computed(() => {
  if (loading.value) return mode.value === 'register' ? '正在创建账号' : '正在验证账号'
  if (mode.value === 'register') return '注册并进入工作台'
  return entry.value === 'admin' ? '进入治理控制台' : `进入${entry.value === 'hr' ? '企业洞察' : '职业成长'}`
})

function selectEntry(value: EntryType) {
  entry.value = value
  if (value === 'admin') mode.value = 'login'
  error.value = ''
}
function clearFieldErrors() {
  fieldErrors.value = { displayName: '', username: '', password: '', confirmPassword: '' }
}
function clearFieldError(field: RegisterField) {
  fieldErrors.value[field] = ''
  error.value = ''
}
function setMode(value: AuthMode) {
  if (entry.value === 'admin' && value === 'register') entry.value = 'seeker'
  mode.value = value
  error.value = ''
  clearFieldErrors()
}
function prepareWorkspace(userId: string) {
  workspace.hydrate(userId)
  workspace.selectAudience(entry.value === 'hr' ? 'hr' : 'seeker')
}

async function submit() {
  error.value = ''
  clearFieldErrors()
  if (mode.value === 'register') {
    const account = username.value.trim()
    if (displayName.value.trim().length < 2) fieldErrors.value.displayName = '称呼至少需要 2 个字符'
    if (!account) fieldErrors.value.username = '请输入注册账号'
    else if (!/^[A-Za-z0-9][A-Za-z0-9_.-]{3,31}$/.test(account)) fieldErrors.value.username = '账号需为 4-32 位字母、数字、点、横线或下划线'
    if (!/^[A-Za-z0-9]{4,12}$/.test(password.value)) fieldErrors.value.password = '密码需为 4-12 位，只能使用字母或数字'
    if (!confirmPassword.value) fieldErrors.value.confirmPassword = '请再次输入密码'
    else if (password.value !== confirmPassword.value) fieldErrors.value.confirmPassword = '两次输入的密码不一致'
    if (Object.values(fieldErrors.value).some(Boolean)) return
  } else if (!username.value.trim() || !password.value) {
    return void (error.value = '请输入账号和密码')
  }

  loading.value = true
  try {
    const session = mode.value === 'register'
      ? await auth.register(username.value.trim().toLowerCase(), password.value, displayName.value.trim())
      : await auth.login(username.value.trim(), password.value, portal.value)
    if (session.user.role === 'admin') await router.replace('/admin/data')
    else {
      prepareWorkspace(session.user.id)
      await router.replace('/')
    }
  } catch (reason: any) {
    error.value = reason.message || (mode.value === 'register' ? '注册服务暂时不可用' : '登录失败')
  } finally {
    loading.value = false
  }
}

async function enterPreview() {
  const session = auth.enterPreview(entry.value === 'hr' ? '企业洞察体验' : '职业成长体验')
  prepareWorkspace(session.user.id)
  await router.replace('/')
}
</script>

<template>
  <main class="simple-auth-page">
    <section class="login-identity">
      <div class="login-grid-lines" aria-hidden="true"><i v-for="index in 9" :key="`v-${index}`"></i><span v-for="index in 6" :key="`h-${index}`"></span></div>
      <div class="login-accent-blocks" aria-hidden="true"><i></i><i></i><i></i></div>
      <div class="login-brand"><span class="brand-mark">CI</span><div><strong>职能洞察</strong><small>CAREER INTELLIGENCE</small></div></div>

      <div class="login-signal-map" aria-hidden="true">
        <span class="map-field-label">ROLE / SKILL / TIME</span>
        <i class="map-link link-a"></i><i class="map-link link-b"></i><i class="map-link link-c"></i><i class="map-link link-d"></i><i class="map-link link-e"></i>
        <i class="map-point point-a"></i><i class="map-point point-b"></i><i class="map-point point-c"></i><i class="map-point point-d"></i>
        <span class="signal-anchor"><Network /><small>TARGET ROLE</small><b>目标岗位</b></span>
        <span class="signal-word word-model"><b>大模型</b><small>EMERGING</small></span>
        <span class="signal-word word-graph"><b>知识图谱</b><small>ADVANCED</small></span>
        <span class="signal-word word-python"><b>PYTHON</b><small>核心技能</small></span>
        <span class="signal-word word-data"><b>数据治理</b><small>EVIDENCE</small></span>
      </div>

      <div class="login-hero-copy">
        <span class="login-kicker"><i></i>岗位能力信号观测台</span>
        <h1><span>看见岗位的变化</span><span class="login-title-signal">找到能力生长的方向</span></h1>
        <p>以真实岗位、能力关系与时间证据，校准每一次职业判断。</p>
      </div>

      <div class="login-instruments">
        <section class="signal-widget">
          <header><span><Activity />需求信号</span><em>持续演化</em></header>
          <div class="signal-bars" aria-hidden="true"><i></i><i></i><i></i><i></i><i></i><i></i><i></i><i></i></div>
          <footer><span>核心能力</span><span>进阶能力</span><span>新兴能力</span></footer>
        </section>
        <dl><div><dt>职业洞察</dt><dd>行业 · 岗位 · 技能 · 预测</dd></div><div><dt>双端决策</dt><dd>求职成长 · 企业人才规划</dd></div></dl>
      </div>
    </section>

    <section class="auth-access">
      <div class="auth-card">
        <header>
          <span class="section-code">SECURE WORKSPACE</span>
          <h2>{{ mode === 'login' ? '欢迎使用职能洞察' : '创建个人账号' }}</h2>
          <p>{{ mode === 'login' ? '登录正式账号，或直接进入无需数据库的产品预览。' : '注册后自动进入所选工作视角；管理员账号不能自助注册。' }}</p>
        </header>

        <div class="auth-mode-tabs" role="tablist" aria-label="账号操作">
          <button :class="{ active: mode === 'login' }" @click="setMode('login')">账号登录</button>
          <button :class="{ active: mode === 'register' }" @click="setMode('register')">注册账号</button>
        </div>

        <section v-if="entry !== 'admin'" class="audience-choice">
          <span>{{ mode === 'register' ? '选择默认工作视角' : '进入哪个工作视角' }}</span>
          <div>
            <button :class="{ active: entry === 'seeker' }" @click="selectEntry('seeker')"><GraduationCap /><span><strong>学生 / 求职者</strong><small>职业探索与成长</small></span><CheckCircle2 /></button>
            <button :class="{ active: entry === 'hr' }" @click="selectEntry('hr')"><Building2 /><span><strong>企业 HR</strong><small>岗位与人才洞察</small></span><CheckCircle2 /></button>
          </div>
        </section>
        <section v-else class="admin-entry-note"><Database /><div><strong>数据治理管理员</strong><small>管理员账号由首次部署配置创建，不开放自助注册。</small></div></section>

        <form @submit.prevent="submit">
          <label v-if="mode === 'register'" class="simple-auth-field" :class="{ invalid: fieldErrors.displayName }"><span>你的称呼</span><div><UserRound /><input v-model="displayName" maxlength="120" autocomplete="name" placeholder="例如：小陈" @input="clearFieldError('displayName')" /></div><small v-if="fieldErrors.displayName" class="simple-field-error">{{ fieldErrors.displayName }}</small></label>
          <label class="simple-auth-field" :class="{ invalid: fieldErrors.username }"><span>账号</span><div><BriefcaseBusiness /><input v-model="username" maxlength="80" autocomplete="username" :placeholder="mode === 'register' ? '4-32 位字母、数字、点、横线或下划线' : '请输入账号'" @input="clearFieldError('username')" /></div><small v-if="fieldErrors.username" class="simple-field-error">{{ fieldErrors.username }}</small></label>
          <label class="simple-auth-field" :class="{ invalid: fieldErrors.password }"><span>密码</span><div><KeyRound /><input v-model="password" :maxlength="mode === 'register' ? 12 : 200" :type="showPassword ? 'text' : 'password'" :autocomplete="mode === 'register' ? 'new-password' : 'current-password'" :placeholder="mode === 'register' ? '4-12 位，仅使用字母或数字' : '请输入密码'" @input="clearFieldError('password')" /><button type="button" :title="showPassword ? '隐藏密码' : '显示密码'" @click="showPassword = !showPassword"><EyeOff v-if="showPassword" /><Eye v-else /></button></div><small v-if="fieldErrors.password" class="simple-field-error">{{ fieldErrors.password }}</small></label>
          <label v-if="mode === 'register'" class="simple-auth-field" :class="{ invalid: fieldErrors.confirmPassword }"><span>确认密码</span><div><LockKeyhole /><input v-model="confirmPassword" maxlength="12" :type="showPassword ? 'text' : 'password'" autocomplete="new-password" placeholder="再次输入 4-12 位密码" @input="clearFieldError('confirmPassword')" /></div><small v-if="fieldErrors.confirmPassword" class="simple-field-error">{{ fieldErrors.confirmPassword }}</small></label>
          <p v-if="error" class="simple-auth-error">{{ error }}</p>
          <button class="simple-auth-submit" :disabled="loading"><LoaderCircle v-if="loading" class="spin" /><LogIn v-else />{{ submitText }}<ArrowRight v-if="!loading" /></button>
        </form>

        <button v-if="entry !== 'admin'" class="simple-preview-entry" @click="enterPreview"><Sparkles />无需账号，直接体验{{ audienceName }}预览</button>
        <button v-if="mode === 'login'" class="admin-entry-switch" @click="selectEntry(entry === 'admin' ? 'seeker' : 'admin')">{{ entry === 'admin' ? '返回个人用户登录' : '我是数据治理管理员' }}</button>
        <p class="auth-service-boundary">正式登录与注册需要本地后端和 MySQL；产品预览不需要 Neo4j。</p>
      </div>
    </section>
  </main>
</template>
