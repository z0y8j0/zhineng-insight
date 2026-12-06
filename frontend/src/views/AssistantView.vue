<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { storeToRefs } from 'pinia'
import { Bot, BriefcaseBusiness, DatabaseZap, LoaderCircle, Send, SquarePen, User } from 'lucide-vue-next'
import { insightService } from '@/services/insightService'
import { useAuthStore } from '@/stores/auth'
import { useWorkspaceStore } from '@/stores/workspace'
import type { AgentSessionSummary } from '@/types/domain'
import CareerAvatar from '@/components/assistant/CareerAvatar.vue'

const auth = useAuthStore()
const workspace = useWorkspaceStore()
const { assistantDraft: input, assistantMessages: messages } = storeToRefs(workspace)
const sessions = ref<AgentSessionSummary[]>([])
const sessionId = ref('')
const activeSessionId = ref('')
const loading = ref(false)
const historyLoading = ref(false)
const deletingId = ref('')
const modelAvailable = ref<boolean | null>(null)
const error = ref('')
const latestAssistantMessage = computed(() => [...messages.value].reverse().find(message => message.role === 'assistant')?.content || '')
const assistantPrompts = computed(() => workspace.targetRoleId
  ? ['我最该优先补哪三项技能？', '这个岗位最近发生了什么变化？', '为我生成一条学习路径']
  : ['我适合哪些岗位方向？', '现在最值得关注的技能？', '如何开始能力诊断？'])

async function loadSessions(selectLatest = false) {
  historyLoading.value = true
  try {
    const result = await insightService.getAgentSessions()
    sessions.value = result.items
    if (selectLatest && result.items[0]) await selectSession(result.items[0].id)
  } catch (reason: any) {
    error.value = reason.message || '历史对话暂时无法读取'
  } finally {
    historyLoading.value = false
  }
}

async function selectSession(id: string) {
  if (!id || id === activeSessionId.value || loading.value) return
  historyLoading.value = true
  error.value = ''
  try {
    const session = await insightService.getAgentSession(id)
    activeSessionId.value = id
    sessionId.value = id
    messages.value = session.messages.map(message => ({ role: message.role, content: message.content, evidence: message.evidence || [] }))
    input.value = ''
  } catch (reason: any) {
    error.value = reason.message || '对话内容读取失败'
  } finally {
    historyLoading.value = false
  }
}

function newChat() {
  sessionId.value = ''
  activeSessionId.value = ''
  messages.value = []
  input.value = ''
  error.value = ''
}

function askFromAvatar(question: string) {
  input.value = question
  if (workspace.targetRoleId) void send()
}

async function removeSession(session: AgentSessionSummary) {
  if (deletingId.value || !window.confirm(`确定删除“${session.title}”吗？删除后无法恢复。`)) return
  deletingId.value = session.id
  try {
    await insightService.deleteAgentSession(session.id)
    sessions.value = sessions.value.filter(item => item.id !== session.id)
    if (activeSessionId.value === session.id) {
      newChat()
      if (sessions.value[0]) await selectSession(sessions.value[0].id)
    }
  } catch (reason: any) {
    error.value = reason.message || '删除历史对话失败'
  } finally {
    deletingId.value = ''
  }
}

async function send() {
  const text = input.value.trim()
  if (!text || loading.value) return
  messages.value.push({ role: 'user', content: text })
  input.value = ''
  loading.value = true
  error.value = ''
  try {
    const response = await fetch('http://127.0.0.1:8010/api/v1/agent/chat', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json', ...(auth.session?.accessToken ? { Authorization: `Bearer ${auth.session.accessToken}` } : {}) },
      body: JSON.stringify({ message: text, sessionId: sessionId.value, reportId: workspace.matchResult?.reportId || '', roleId: workspace.targetRoleId }),
    })
    if (!response.ok) throw new Error('智能体服务不可用')
    const raw = await response.text()
    const events = raw.split('\n').filter(line => line.startsWith('data: ')).map(line => JSON.parse(line.slice(6)))
    const answer = events.find(event => event.type === 'token')?.content || '未生成回答'
    const evidence = events.find(event => event.type === 'evidence')?.items || []
    const done = events.find(event => event.type === 'done')
    sessionId.value = done?.sessionId || sessionId.value
    activeSessionId.value = sessionId.value
    modelAvailable.value = Boolean(done?.modelAvailable)
    messages.value.push({ role: 'assistant', content: answer, evidence })
    await loadSessions()
  } catch (reason: any) {
    messages.value.push({ role: 'assistant', content: reason.message || '对话请求失败，请稍后重试。' })
  } finally {
    loading.value = false
  }
}

onMounted(async () => {
  try {
    modelAvailable.value = Boolean((await insightService.health()).agentConfigured)
  } catch {
    modelAvailable.value = false
  }
  await loadSessions(true)
})
</script>

<template>
  <div class="assistant-layout">
    <section class="assistant-context">
      <CareerAvatar :role-name="workspace.targetRoleName" :model-available="modelAvailable" :loading="loading" :draft="input" :error="error" :last-answer="latestAssistantMessage" :suggestions="assistantPrompts" @ask="askFromAvatar" />
      <section class="assistant-history" aria-label="历史对话">
        <button class="history-new" type="button" @click="newChat"><SquarePen :size="17" /><span>新对话</span><kbd>Ctrl Shift K</kbd></button>
        <div class="history-heading"><span>历史对话</span><LoaderCircle v-if="historyLoading" class="spin" :size="13" /></div>
        <div v-if="!sessions.length && !historyLoading" class="history-empty">暂无历史对话</div>
        <div class="history-list">
          <article v-for="session in sessions" :key="session.id" :class="['history-row', { active: activeSessionId === session.id }]">
            <button class="history-select" type="button" :title="session.title" @click="selectSession(session.id)"><span class="history-dot"><Bot :size="12" /></span><span class="history-copy"><strong>{{ session.title }}</strong><small>{{ session.messageCount }} 条消息 · {{ session.lastMessage || '尚未发送内容' }}</small></span></button>
            <button class="history-more" type="button" :aria-label="`删除 ${session.title}`" :disabled="deletingId === session.id" @click.stop="removeSession(session)"><LoaderCircle v-if="deletingId === session.id" class="spin" :size="14" /><span v-else>×</span></button>
          </article>
        </div>
      </section>
    </section>

    <section class="chat-panel">
      <div class="chat-head">
        <Bot :size="20" />
        <div><strong>{{ sessions.find(item => item.id === activeSessionId)?.title || '岗位能力助理' }}</strong><small>{{ workspace.targetRoleName || '尚未选择岗位' }} · 本地证据受控</small></div>
        <button class="chat-new" type="button" title="新对话" aria-label="新对话" @click="newChat"><SquarePen :size="17" /></button>
        <div v-if="workspace.targetRoleId" class="chat-role-context"><BriefcaseBusiness :size="16" /><span><small>当前岗位</small><strong>{{ workspace.targetRoleName }}</strong></span><em>{{ workspace.matchResult ? '已关联诊断报告' : '岗位证据模式' }}</em></div>
      </div>
      <div class="messages">
        <div v-if="!messages.length" class="empty-chat"><DatabaseZap /><h2>从一个具体问题开始</h2><p>当前岗位和最近诊断会自动带入本次对话。</p></div>
        <article v-for="(message, index) in messages" :key="index" :class="['message', message.role]">
          <span><User v-if="message.role === 'user'" /><Bot v-else /></span>
          <div><p>{{ message.content }}</p><details v-if="message.evidence?.length"><summary>{{ message.evidence.length }} 条引用证据</summary><div v-for="(e, i) in message.evidence" :key="i"><b>{{ e.sourceRecord || '证据记录' }}</b><small v-if="e.period">周期 {{ e.period }}</small><small>{{ e.snippet || '已通过本地图谱核验' }}</small><a v-if="e.url" :href="e.url" target="_blank" rel="noreferrer">查看来源</a></div></details></div>
        </article>
        <div v-if="loading" class="typing"><LoaderCircle class="spin" :size="15" />正在查询本地图谱…</div>
      </div>
      <p v-if="error" class="assistant-error">{{ error }}</p>
      <form class="chat-input" @submit.prevent="send"><textarea v-model="input" rows="2" placeholder="询问岗位、趋势、差距或学习路径"></textarea><button class="primary-btn" :disabled="loading || !workspace.targetRoleId"><Send :size="17" />发送</button></form>
    </section>
  </div>
</template>
