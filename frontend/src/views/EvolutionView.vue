<script setup lang="ts">
import { computed, onMounted, ref, watch } from 'vue'
import { useRoute } from 'vue-router'
import { ArrowDownRight, ArrowUpRight, Download, FileDown, LoaderCircle } from 'lucide-vue-next'
import TrendChart from '@/components/charts/TrendChart.vue'
import { insightService } from '@/services/insightService'
import type { EvolutionData, JobSummary } from '@/types/domain'
import { useWorkspaceStore } from '@/stores/workspace'

const route = useRoute()
const workspace = useWorkspaceStore()
const jobs = ref<JobSummary[]>([])
const roleId = computed({
  get: () => workspace.targetRoleId,
  set: (id) => {
    const job = jobs.value.find(item => item.id === id)
    workspace.selectTarget(id, job?.name || id)
  },
})
const granularity = ref<'year' | 'month'>('year')
const result = ref<EvolutionData>({ series: [], events: [], warning: '' })
const loading = ref(false)
const exportingPdf = ref(false)
const error = ref('')
const exportError = ref('')
const roleName = computed(() => workspace.targetRoleName || jobs.value.find(job => job.id === roleId.value)?.name || '目标岗位')
let ready = false

async function load() {
  if (!roleId.value) return
  loading.value = true
  error.value = ''
  try {
    result.value = await insightService.getTrends(roleId.value, granularity.value)
  } catch (reason: any) {
    error.value = reason.message
    result.value = { series: [], events: [], warning: '' }
  } finally {
    loading.value = false
  }
}

onMounted(async () => {
  const data = await insightService.getJobs({ pageSize: 100 })
  jobs.value = data.items
  const requested = String(route.query.roleId || '')
  if (requested) roleId.value = requested
  else if (!roleId.value) roleId.value = data.items[0]?.id || ''
  ready = true
  await load()
})

watch([roleId, granularity], () => {
  if (ready) load()
})

function safeFileName(value: string) {
  return value.replace(/[\\/:*?"<>|]/g, '-').trim() || '岗位'
}

function downloadBlob(blob: Blob, fileName: string) {
  const href = URL.createObjectURL(blob)
  const anchor = document.createElement('a')
  anchor.href = href
  anchor.download = fileName
  anchor.click()
  window.setTimeout(() => URL.revokeObjectURL(href), 0)
}

function exportCsv() {
  const rows = [
    '技能,周期,渗透率,样本量',
    ...result.value.series.flatMap(series => series.points.map(point => (
      `${series.skill},${point.period},${point.value},${point.sampleSize}`
    ))),
  ]
  downloadBlob(
    new Blob(['\ufeff' + rows.join('\n')], { type: 'text/csv' }),
    `${safeFileName(roleName.value)}-${granularity.value === 'year' ? '年度' : '月度'}趋势.csv`,
  )
}

async function exportPdf() {
  if (!roleId.value || exportingPdf.value) return
  exportingPdf.value = true
  exportError.value = ''
  try {
    const blob = await insightService.downloadEvolutionReport(roleId.value)
    downloadBlob(blob, `${safeFileName(roleName.value)}-岗位能力演化趋势.pdf`)
  } catch (reason: any) {
    exportError.value = reason.message || 'PDF 导出失败，请检查后端服务后重试。'
  } finally {
    exportingPdf.value = false
  }
}
</script>

<template>
  <div class="stack-lg">
    <section class="filter-bar evolution-toolbar">
      <el-select v-model="roleId" filterable aria-label="选择岗位">
        <el-option v-for="job in jobs" :key="job.id" :label="job.name" :value="job.id" />
      </el-select>
      <div class="segmented" role="group" aria-label="趋势时间粒度">
        <button :class="{ active: granularity === 'year' }" @click="granularity = 'year'">年度</button>
        <button :class="{ active: granularity === 'month' }" @click="granularity = 'month'">月度</button>
      </div>
      <div class="evolution-actions">
        <button class="secondary-btn" :disabled="!result.series.length" @click="exportCsv">
          <Download :size="16" />导出 CSV
        </button>
        <button class="primary-btn" :disabled="exportingPdf || !roleId" @click="exportPdf">
          <LoaderCircle v-if="exportingPdf" class="spin" :size="16" />
          <FileDown v-else :size="16" />
          {{ exportingPdf ? '正在生成' : '导出趋势 PDF' }}
        </button>
      </div>
    </section>
    <p v-if="error" class="error-text">{{ error }}</p>
    <p v-if="exportError" class="error-text">{{ exportError }}</p>

    <section class="split-main evolution-main">
      <div class="panel trend-panel">
        <div class="panel-head">
          <div>
            <span class="section-code">DEMAND PENETRATION</span>
            <h2>{{ roleName }}技能需求</h2>
          </div>
          <span v-if="!loading" class="trend-series-count">{{ result.series.length }} 条技能曲线</span>
        </div>
        <div v-if="loading" class="loading-state">正在计算趋势…</div>
        <div v-else-if="!result.series.length" class="empty-state trend-empty">
          <p>当前岗位在该时间粒度下没有可用趋势快照。</p>
        </div>
        <TrendChart v-else :trends="result.series" />
      </div>

      <aside class="panel event-panel">
        <span class="section-code">VERIFIED CHANGES</span>
        <h2>变化事件</h2>
        <div class="event-list">
          <article v-for="event in result.events.slice(0, 8)" :key="`${event.skillId}-${event.period}`">
            <span :class="(event.change || 0) >= 0 ? 'up' : 'down'">
              <ArrowUpRight v-if="(event.change || 0) >= 0" />
              <ArrowDownRight v-else />
            </span>
            <div>
              <strong>{{ event.skill }}</strong>
              <small>{{ event.period }} · 样本 {{ event.sampleSize }}</small>
            </div>
            <b>{{ (event.change || 0) > 0 ? '+' : '' }}{{ Number(event.change || 0).toFixed(1) }}pp</b>
          </article>
          <div v-if="!result.events.length" class="empty-state compact">
            <p>没有达到可比较阈值的变化事件。</p>
          </div>
        </div>
      </aside>
    </section>

  </div>
</template>
