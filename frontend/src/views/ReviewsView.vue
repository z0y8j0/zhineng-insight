<script setup lang="ts">
import { computed, onMounted, reactive, ref } from 'vue'
import { Archive, Check, Edit3, RefreshCw, Rocket, Save, X } from 'lucide-vue-next'
import { ElMessage, ElMessageBox } from 'element-plus'
import { insightService } from '@/services/insightService'
import type { ReviewItem } from '@/types/domain'

const items = ref<ReviewItem[]>([])
const versions = ref<Array<Record<string, any>>>([])
const loading = ref(false)
const saving = ref(false)
const error = ref('')
const editing = ref<ReviewItem | null>(null)
const form = reactive({ publicationTitle: '', responsibilities: '', requiredSkills: '', bonusSkills: '', scenarios: '', note: '' })
const editingIsRole = computed(() => ['new_role', 'definition_update'].includes(editing.value?.candidateType || ''))
const roleCandidates = computed(() => items.value.filter(item => ['new_role', 'definition_update'].includes(item.candidateType)).length)
const changeCandidates = computed(() => items.value.filter(item => item.candidateType === 'skill_change').length)
const evidenceTotal = computed(() => items.value.reduce((sum, item) => sum + item.evidence.length, 0))

async function load() {
  loading.value = true
  error.value = ''
  try {
    const [reviewItems, versionData] = await Promise.all([insightService.getReviews('pending'), insightService.getVersions()])
    items.value = reviewItems
    versions.value = versionData.items || []
  } catch (e: any) { error.value = e.message } finally { loading.value = false }
}

function names(values: any[] = []) { return values.map(item => typeof item === 'string' ? item : item.skill_name || item.scenario || '').filter(Boolean).join('\n') }
function openEditor(item: ReviewItem) {
  editing.value = item
  form.publicationTitle = item.definition.publication_title || (item.candidateType === 'new_role' ? '新岗位发现' : item.candidateType === 'definition_update' ? '岗位定义更新' : '岗位能力变化')
  form.responsibilities = names(item.definition.core_responsibilities)
  form.requiredSkills = names(item.definition.required_skills)
  form.bonusSkills = names(item.definition.bonus_skills)
  form.scenarios = names(item.definition.application_scenarios)
  form.note = ''
}
function lines(value: string) { return value.split(/\r?\n|[,，]/).map(item => item.trim()).filter(Boolean) }
function buildDefinition(item: ReviewItem) {
  const originalSkills = [...(item.definition.required_skills || []), ...(item.definition.bonus_skills || [])]
  const skill = (name: string) => originalSkills.find((entry: any) => entry.skill_name === name) || { skill_id: '', skill_name: name, evidence: '人工复核补充', evidence_count: 0, posting_penetration: 0 }
  const originalScenarios = item.definition.application_scenarios || []
  return {
    ...item.definition,
    publication_title: form.publicationTitle.trim(),
    core_responsibilities: lines(form.responsibilities),
    required_skills: lines(form.requiredSkills).map(skill),
    bonus_skills: lines(form.bonusSkills).map(skill),
    application_scenarios: lines(form.scenarios).map(name => originalScenarios.find((entry: any) => entry.scenario === name) || { scenario: name, evidence_count: 0 }),
    definition_status: 'human_reviewed',
  }
}
async function saveDefinition() {
  if (!editing.value) return
  saving.value = true
  try {
    const definition = editingIsRole.value ? buildDefinition(editing.value) : editing.value.definition
    await insightService.review(editing.value.id, { action: 'update', note: form.note || '管理台人工修改岗位定义', definition })
    ElMessage.success('岗位定义已保存，候选仍处于待复核状态')
    editing.value = null
    await load()
  } finally { saving.value = false }
}
async function act(item: ReviewItem, action: 'approve' | 'reject') {
  try {
    await ElMessageBox.confirm(`确认${action === 'approve' ? '批准' : '驳回'}“${item.roleName}”？操作会保留审计记录。`, '人工复核', { confirmButtonText: '确认', cancelButtonText: '取消', type: action === 'approve' ? 'success' : 'warning' })
  } catch { return }
  const definition = editing.value?.id === item.id && editingIsRole.value ? buildDefinition(item) : item.definition
  await insightService.review(item.id, { action, note: form.note || '本地管理台人工复核', definition })
  editing.value = null
  ElMessage.success(action === 'approve' ? '已批准并生成待发布版本' : '已驳回候选')
  await load()
}
async function publish(versionId: string) {
  await insightService.publishVersion(versionId)
  ElMessage.success('岗位定义版本已发布，个人端岗位库与知识图谱已同步可见')
  await load()
}
async function unpublish(version: Record<string, any>) {
  try {
    await ElMessageBox.confirm(`确认下架“${version.roleName}”的当前版本？版本与审计历史会保留，可再次发布或生成更新草稿。`, '下架岗位定义', { confirmButtonText: '确认下架', cancelButtonText: '取消', type: 'warning' })
  } catch { return }
  await insightService.unpublishVersion(version.id)
  ElMessage.success('岗位定义版本已下架，历史记录仍可追溯')
  await load()
}
async function createUpdate(version: Record<string, any>) {
  const result = await insightService.createVersionDraft(version.id)
  await load()
  const draft = items.value.find(item => item.id === result.draftId)
  if (draft) openEditor(draft)
  ElMessage.success(result.created ? '已创建更新草稿，请修改后重新复核发布' : '已打开尚未提交的更新草稿')
}
function versionLabel(status: string) {
  return { published: '已发布', approved: '已批准待发布', withdrawn: '已下架' }[status] || status
}
const labelMap: Record<string, string> = { job_category: '岗位族', first_seen: '首次出现', latest_seen: '最近出现', posting_count: '招聘记录', source_count: '数据来源', candidate_reason: '候选依据', core_responsibilities: '核心职责', required_skills: '必备技能', bonus_skills: '加分技能', application_scenarios: '应用场景', changes: '变化项' }
function preview(value: any) {
  if (Array.isArray(value)) return `${value.length} 项`
  if (value === 'human_review_required') return '待人工确认'
  if (value === 'recent_first_seen_multi_source_minimum_5_postings_plus_emerging_term') return '多来源、近期首现且含新兴技术词'
  return value
}
onMounted(load)
</script>

<template>
  <div class="stack-lg">
    <section class="review-summary"><div><span class="section-code">HUMAN IN THE LOOP</span><h2>候选复核工作台</h2><p>人工确认后才可形成版本并发布到正式图谱。</p></div><div class="review-summary-actions"><span class="pending-total">{{ items.length }} <small>待处理</small></span><button class="secondary-btn" @click="load"><RefreshCw :size="16" />刷新</button></div></section>
    <section class="admin-kpi-strip review-kpis" aria-label="候选复核概览">
      <article><span>待复核候选</span><strong>{{ items.length }}</strong><small>全部候选</small></article>
      <article><span>岗位定义类</span><strong>{{ roleCandidates }}</strong><small>新岗位 / 定义更新</small></article>
      <article><span>能力变化类</span><strong>{{ changeCandidates }}</strong><small>技能需求变化</small></article>
      <article><span>证据记录</span><strong>{{ evidenceTotal }}</strong><small>可供人工核验</small></article>
    </section>
    <p v-if="error" class="error-text">{{ error }}</p>
    <section v-if="versions.length" class="panel version-strip">
      <div><span class="section-code">VERSION GATE</span><h2>岗位定义版本</h2></div>
      <div class="version-list"><article v-for="version in versions.slice(0, 6)" :key="version.id"><div><span class="release-kind">{{ version.displayTitle || '岗位定义发布' }}</span><strong>{{ version.roleName }}</strong><small>{{ version.id }}</small></div><em :class="['status-chip', version.status]">{{ versionLabel(version.status) }}</em><div class="version-actions"><button v-if="version.status !== 'approved'" class="secondary-btn" title="基于此版本创建更新草稿" @click="createUpdate(version)"><Edit3 :size="15" />更新</button><button v-if="version.status === 'published'" class="reject-btn" title="下架并保留历史" @click="unpublish(version)"><Archive :size="15" />下架</button><button v-if="version.status === 'approved' || version.status === 'withdrawn'" class="primary-btn" @click="publish(version.id)"><Rocket :size="15" />{{ version.status === 'withdrawn' ? '重新发布' : '发布' }}</button></div></article></div>
    </section>
    <section class="review-grid">
      <article v-for="item in items" :key="item.id" class="panel review-card"><div class="review-card-head"><em :class="['status-chip', item.candidateType]">{{ item.candidateType === 'new_role' ? '新岗位候选' : item.candidateType === 'definition_update' ? '岗位定义更新' : '能力变化' }}</em><small>{{ item.id.slice(-8) }}</small></div><h2>{{ item.roleName }}</h2><dl><div v-for="(value, key) in item.definition" v-show="labelMap[String(key)]" :key="key"><dt>{{ labelMap[String(key)] }}</dt><dd>{{ preview(value) }}</dd></div></dl><div class="review-actions"><button class="secondary-btn" @click="openEditor(item)"><Edit3 :size="16" />{{ ['new_role', 'definition_update'].includes(item.candidateType) ? '编辑定义' : '查看证据' }}</button><button class="reject-btn" @click="act(item, 'reject')"><X :size="16" />驳回</button><button class="primary-btn" @click="act(item, 'approve')"><Check :size="16" />批准</button></div></article>
      <div v-if="!loading && !items.length" class="empty-state panel"><Check /><h2>没有待复核候选</h2><p>新的候选会在这里出现。</p></div>
    </section>
    <el-drawer :model-value="Boolean(editing)" size="min(620px, 92vw)" :with-header="false" @close="editing = null">
      <div v-if="editing" class="definition-editor">
        <header><div><span class="section-code">EVIDENCE REVIEW</span><h2>{{ editing.roleName }}</h2><p>{{ editingIsRole ? '逐项核对岗位定义，保存不会自动发布。' : '核对变化信号与统计限制后再作决定。' }}</p></div><button class="icon-btn" title="关闭" @click="editing = null"><X :size="18" /></button></header>
        <template v-if="editingIsRole"><label><span>个人端发布标题</span><input v-model="form.publicationTitle" maxlength="24" placeholder="例如：新岗位发现" /></label><label><span>核心职责</span><textarea v-model="form.responsibilities" rows="6" placeholder="每行一项核心职责" /></label><div class="editor-columns"><label><span>必备技能</span><textarea v-model="form.requiredSkills" rows="7" placeholder="每行一项技能" /></label><label><span>加分技能</span><textarea v-model="form.bonusSkills" rows="7" placeholder="每行一项技能" /></label></div><label><span>典型行业应用场景</span><textarea v-model="form.scenarios" rows="5" placeholder="每行一个场景" /></label></template>
        <section v-else class="change-evidence"><article v-for="change in editing.definition.changes" :key="change.skill_id"><strong>{{ change.skill_name }}</strong><b>{{ change.change_pp > 0 ? '+' : '' }}{{ change.change_pp }} pp</b><small>{{ change.analysis_note }}</small></article></section>
        <label><span>复核备注</span><textarea v-model="form.note" rows="3" placeholder="记录修改依据或判断理由" /></label>
        <section class="evidence-records"><div><span class="section-code">SOURCE RECORDS</span><b>{{ editing.evidence.length }} 条</b></div><article v-for="record in editing.evidence.slice(0, 6)" :key="record.recordId || record.period"><strong>{{ record.source || record.type }}</strong><small>{{ record.period }} · {{ record.recordId || '聚合证据' }}</small><p>{{ record.excerpt }}</p></article></section>
        <footer><button class="reject-btn" @click="act(editing, 'reject')"><X :size="16" />驳回</button><button v-if="editingIsRole" class="secondary-btn" :disabled="saving" @click="saveDefinition"><Save :size="16" />保存草稿</button><button class="primary-btn" :disabled="saving" @click="act(editing, 'approve')"><Check :size="16" />批准并生成版本</button></footer>
      </div>
    </el-drawer>
  </div>
</template>
