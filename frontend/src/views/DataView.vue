<script setup lang="ts">
import { computed, onMounted, reactive, ref } from 'vue'
import { Database, FileSpreadsheet, History, Pencil, RefreshCw, ShieldCheck, Upload, X } from 'lucide-vue-next'
import { ElMessage, ElMessageBox } from 'element-plus'
import { insightService } from '@/services/insightService'
import type { DatasetItem, DatasetRevision } from '@/types/domain'

const items = ref<DatasetItem[]>([])
const total = ref(0)
const page = ref(1)
const loading = ref(true)
const saving = ref(false)
const error = ref('')
const editing = ref<DatasetItem | null | 'new'>(null)
const revisions = ref<DatasetRevision[]>([])
const selectedFile = ref<File | null>(null)
const fileInput = ref<HTMLInputElement>()
const form = reactive({ name: '', category: '上传资产', version: '', boundary: 'review', syncGraph: true })
const formalCount = computed(() => items.value.filter(item => item.boundary === 'formal').length)
const reviewCount = computed(() => items.value.filter(item => item.boundary !== 'formal').length)
const pendingSyncCount = computed(() => items.value.filter(item => !['synced', 'not_requested'].includes(item.syncStatus || '')).length)

async function load() {
  loading.value = true
  error.value = ''
  try {
    const data = await insightService.getDatasets(page.value, 20)
    items.value = data.items
    total.value = data.total
  } catch (reason: any) { error.value = reason.message } finally { loading.value = false }
}

function resetForm() {
  Object.assign(form, { name: '', category: '上传资产', version: '', boundary: 'review', syncGraph: true })
  selectedFile.value = null
  revisions.value = []
  if (fileInput.value) fileInput.value.value = ''
}

function openCreate() {
  resetForm()
  editing.value = 'new'
}

async function openEdit(item: DatasetItem) {
  resetForm()
  editing.value = item
  Object.assign(form, { name: item.name, category: item.category, version: item.version, boundary: item.boundary, syncGraph: true })
  revisions.value = await insightService.getDatasetRevisions(item.id)
}

function chooseFile(event: Event) {
  selectedFile.value = (event.target as HTMLInputElement).files?.[0] || null
  if (editing.value === 'new' && selectedFile.value && !form.name) form.name = selectedFile.value.name.replace(/\.[^.]+$/, '')
}

function formData() {
  const body = new FormData()
  if (selectedFile.value) body.append('file', selectedFile.value)
  body.append('name', form.name.trim())
  body.append('category', form.category.trim())
  body.append('version', form.version.trim())
  body.append('boundary', form.boundary)
  body.append('syncGraph', String(form.syncGraph))
  return body
}

async function submit() {
  if (!form.name.trim()) return ElMessage.warning('请填写资产名称')
  if (editing.value === 'new' && !selectedFile.value) return ElMessage.warning('请选择需要上传的数据文件')
  if (form.boundary === 'formal' && selectedFile.value && form.syncGraph) {
    try {
      await ElMessageBox.confirm('正式数据会按业务主键合并到 Neo4j。原始文件不会被覆盖，是否继续？', '同步正式图谱', { confirmButtonText: '确认上传并同步', cancelButtonText: '取消', type: 'warning' })
    } catch { return }
  }
  saving.value = true
  try {
    const result = editing.value === 'new'
      ? await insightService.createDataset(formData())
      : await insightService.updateDataset(editing.value!.id, formData())
    ElMessage.success(result.syncStatus === 'failed' ? '资产已保存，但图谱同步失败，请查看同步结果' : '资产与版本信息已保存')
    editing.value = null
    await load()
  } catch (reason: any) { ElMessage.error(reason.message) } finally { saving.value = false }
}

async function sync(item: DatasetItem) {
  try {
    await ElMessageBox.confirm(`确认将“${item.name}”按当前版本同步到 Neo4j？`, '重新同步图谱', { confirmButtonText: '开始同步', cancelButtonText: '取消', type: 'warning' })
  } catch { return }
  saving.value = true
  try {
    const result = await insightService.syncDataset(item.id)
    if (result.syncStatus === 'failed') ElMessage.error(String(result.syncResult?.message || '图谱同步失败'))
    else ElMessage.success(String(result.syncResult?.message || '图谱同步完成'))
    await load()
  } finally { saving.value = false }
}

function syncLabel(item: DatasetItem) {
  return { synced: '已同步图谱', failed: '同步失败', not_requested: '未请求同步', registered: '已登记' }[item.syncStatus || 'registered'] || '待同步'
}

onMounted(load)
</script>

<template>
  <div class="stack-lg">
    <section class="data-boundary">
      <Database />
      <div><span class="section-code">DATA REGISTRY</span><h2>数据资产登记</h2><p>统一管理来源、版本和图谱同步边界。</p></div>
      <button class="data-upload-btn" type="button" @click="openCreate"><Upload :size="17" />上传资产</button>
      <ShieldCheck />
    </section>
    <section class="admin-kpi-strip" aria-label="数据资产概览">
      <article><span>已登记资产</span><strong>{{ total }}</strong><small>全部版本</small></article>
      <article><span>正式使用</span><strong>{{ formalCount }}</strong><small>当前页 · 可进入正式图谱</small></article>
      <article><span>仅供复核</span><strong>{{ reviewCount }}</strong><small>当前页 · 与正式层隔离</small></article>
      <article :class="{ attention: pendingSyncCount > 0 }"><span>同步待处理</span><strong>{{ pendingSyncCount }}</strong><small>{{ pendingSyncCount ? '当前页需要关注' : '当前页已清零' }}</small></article>
    </section>
    <p v-if="error" class="error-text">{{ error }}</p>
    <section class="panel">
      <div class="data-table">
        <div class="table-row table-header"><span>数据集</span><span>层级</span><span>记录数</span><span>使用边界</span><span>版本 / 同步</span><span>操作</span></div>
        <div v-if="loading" class="loading-state">正在读取数据清单…</div>
        <div v-for="item in items" :key="item.id" class="table-row dataset-row">
          <div class="dataset-identity"><FileSpreadsheet /><span><strong>{{ item.name }}</strong><small>{{ item.path }}</small></span></div>
          <div class="dataset-field"><small>层级</small><span>{{ item.category }}</span></div>
          <div class="dataset-field"><small>记录数</small><b>{{ item.records.toLocaleString() }}</b></div>
          <div class="dataset-field"><small>使用边界</small><em :class="['status-chip', item.boundary]">{{ item.boundary === 'formal' ? '正式使用' : '仅供复核' }}</em></div>
          <div class="dataset-field dataset-version"><small>版本 / 同步</small><span>{{ item.version }}</span><em :class="['sync-state', item.syncStatus]">{{ syncLabel(item) }}</em></div>
          <div class="dataset-actions"><button class="icon-btn" title="修改资产信息" @click="openEdit(item)"><Pencil :size="16" /></button><button class="icon-btn" title="同步到 Neo4j" :disabled="saving" @click="sync(item)"><RefreshCw :size="16" /></button></div>
        </div>
      </div>
      <el-pagination v-model:current-page="page" :page-size="20" :total="total" layout="prev, pager, next" @current-change="load" />
    </section>

    <el-drawer :model-value="Boolean(editing)" size="min(640px, 94vw)" :with-header="false" @close="editing = null">
      <div v-if="editing" class="dataset-editor">
        <header><div><span class="section-code">ASSET REVISION</span><h2>{{ editing === 'new' ? '上传数据资产' : '修改数据资产' }}</h2><p>新文件不会覆盖原文件，每次保存都会生成可追溯版本。</p></div><button class="icon-btn" title="关闭" @click="editing = null"><X :size="18" /></button></header>
        <label><span>资产名称</span><input v-model="form.name" placeholder="例如：证书技能关系_增量" /></label>
        <div class="editor-columns"><label><span>数据层级</span><input v-model="form.category" placeholder="例如：02_关系" /></label><label><span>版本</span><input v-model="form.version" placeholder="留空自动生成" /></label></div>
        <label><span>使用边界</span><el-radio-group v-model="form.boundary"><el-radio-button value="review">仅供复核</el-radio-button><el-radio-button value="formal">正式使用</el-radio-button></el-radio-group></label>
        <label class="dataset-file-drop"><input ref="fileInput" type="file" accept=".csv,.json,.xlsx,.xls,.txt" @change="chooseFile" /><Upload :size="22" /><strong>{{ selectedFile?.name || (editing === 'new' ? '选择数据文件' : '选择新文件以创建修订版本') }}</strong><small>支持 CSV、JSON、Excel、TXT，最大 250 MB</small></label>
        <label class="sync-switch"><span><b>同步知识图谱</b><small>{{ form.boundary === 'formal' ? '识别受支持的节点/关系 CSV 并按业务主键合并' : '复核数据只登记资产元数据' }}</small></span><el-switch v-model="form.syncGraph" /></label>
        <section v-if="revisions.length" class="revision-history"><div><History :size="16" /><b>版本记录</b></div><article v-for="revision in revisions.slice(0, 5)" :key="revision.id"><span><strong>{{ revision.version }}</strong><small>{{ revision.fileName }} · {{ new Date(revision.createdAt).toLocaleString() }}</small></span><em :class="['sync-state', revision.syncStatus]">{{ revision.syncStatus === 'synced' ? '已同步' : revision.syncStatus === 'failed' ? '失败' : '已保存' }}</em></article></section>
        <footer><button class="secondary-btn" @click="editing = null">取消</button><button class="primary-btn" :disabled="saving" @click="submit"><Upload :size="16" />{{ saving ? '正在保存…' : editing === 'new' ? '上传并登记' : '保存修订' }}</button></footer>
      </div>
    </el-drawer>
  </div>
</template>
