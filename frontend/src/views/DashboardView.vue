<script setup lang="ts">
import { computed, onMounted, ref, watch } from 'vue'
import { useRouter } from 'vue-router'
import {
  ArrowRight, BarChart3, BriefcaseBusiness, Building2, ChevronRight,
  CircleAlert, ClipboardCheck, Compass, FileSearch, GraduationCap, MapPin, Search,
  Scale, ShieldCheck, Sparkles, Target, Telescope, TrendingUp,
} from 'lucide-vue-next'
import ForecastChart from '@/components/charts/ForecastChart.vue'
import { insightService } from '@/services/insightService'
import type { DashboardSummary, ForecastOverview, JobSummary } from '@/types/domain'
import { useWorkspaceStore } from '@/stores/workspace'

const router = useRouter()
const workspace = useWorkspaceStore()
const summary = ref<DashboardSummary | null>(null)
const forecast = ref<ForecastOverview | null>(null)
const jobs = ref<JobSummary[]>([])
const keyword = ref('')
const selected = computed({
  get: () => workspace.targetRoleId,
  set: (id) => {
    const job = jobs.value.find(item => item.id === id)
    workspace.selectTarget(id, job?.name || id)
  },
})
const isHr = computed(() => workspace.audience === 'hr')
const scopeLabel = computed(() => workspace.location || '全国')
const scopedStats = computed(() => {
  if (!workspace.location) return {
    jobCount: summary.value?.jobCount,
    postingCount: summary.value?.postingCount,
    skillCount: summary.value?.skillCount,
  }
  return {
    jobCount: jobs.value.length,
    postingCount: jobs.value.reduce((total, job) => total + job.postingCount, 0),
    skillCount: new Set(jobs.value.flatMap(job => job.skills.map(skill => skill.id || skill.name))).size,
  }
})
const scopedIndustries = computed(() => {
  if (!workspace.location) return forecast.value?.industries || []
  const groups = new Map<string, { name: string; heat: number; weightedChange: number; samples: number; roleCount: number }>()
  for (const job of jobs.value) {
    const sample = Math.max(job.postingCount, 1)
    const current = groups.get(job.field) || { name: job.field, heat: 0, weightedChange: 0, samples: 0, roleCount: 0 }
    current.heat += job.postingCount
    current.weightedChange += Number(job.trendChangePp || 0) * sample
    current.samples += sample
    current.roleCount += 1
    groups.set(job.field, current)
  }
  return [...groups.values()].map(item => ({
    name: item.name,
    heat: item.heat,
    change: item.samples ? item.weightedChange / item.samples : 0,
    roleCount: item.roleCount,
  })).sort((a, b) => b.heat - a.heat).slice(0, 5)
})
const scopedHotSkills = computed(() => {
  if (!workspace.location) return forecast.value?.hotSkills || []
  const groups = new Map<string, { name: string; heat: number; weightedChange: number; samples: number; roles: Set<string> }>()
  for (const job of jobs.value) {
    for (const skill of job.skills) {
      const sample = Math.max(job.postingCount * skill.weight, 1)
      const current = groups.get(skill.name) || { name: skill.name, heat: 0, weightedChange: 0, samples: 0, roles: new Set<string>() }
      current.heat += sample
      current.weightedChange += Number(job.trendChangePp || 0) * sample
      current.samples += sample
      current.roles.add(job.id)
      groups.set(skill.name, current)
    }
  }
  return [...groups.values()].map(item => ({
    name: item.name,
    heat: Math.round(item.heat),
    change: item.samples ? item.weightedChange / item.samples : 0,
    roleCount: item.roles.size,
  })).sort((a, b) => b.heat - a.heat).slice(0, 8)
})
const leadingOccupation = computed(() => {
  const occupations = forecast.value?.occupations || []
  if (!workspace.location) return occupations[0]
  const demand = new Map(jobs.value.map(job => [job.id, job.postingCount]))
  return [...occupations].sort((a, b) => (demand.get(b.roleId) || 0) - (demand.get(a.roleId) || 0))[0]
})
const maxIndustryHeat = computed(() => Math.max(...scopedIndustries.value.map(item => item.heat), 1))
const maxSkillHeat = computed(() => Math.max(...scopedHotSkills.value.map(item => item.heat), 1))
const error = ref('')

const copy = computed(() => isHr.value ? {
  kicker: '企业人才与岗位决策工作台',
  title: '从市场信号，看清岗位与人才的下一步',
  description: '聚合岗位需求、能力结构与未来信号，支持岗位定义、人才评估和培训优先级判断。',
  placeholder: '搜索岗位、技能或行业，开始一项人才研究',
  primary: '研究目标岗位',
  focusedTitle: '目标明确，直接进入岗位研究',
  focusedText: '选择岗位后，图谱、趋势预测和人才评估共享同一分析上下文。',
} : {
  kicker: '个人职业成长工作台',
  title: '既能奔赴目标，也能发现尚未看见的方向',
  description: '从岗位、技能和行业信号理解市场，再用能力诊断把方向变成可执行的成长路径。',
  placeholder: '搜索想了解的岗位、技能或行业',
  primary: '开始能力诊断',
  focusedTitle: '有目标，集中完成一次诊断',
  focusedText: '选择目标岗位后，直接查看匹配差距、能力优先级与学习路径。',
})

onMounted(async () => {
  try {
    const [dashboard, jobPage, prediction] = await Promise.all([
      insightService.getDashboard(), insightService.getJobs({ pageSize: 100, location: workspace.location }), insightService.getForecastOverview(3, 'baseline'),
    ])
    summary.value = dashboard
    jobs.value = jobPage.items
    forecast.value = prediction
    if (!selected.value && jobPage.items.length) workspace.selectTarget(jobPage.items[0].id, jobPage.items[0].name)
  } catch (reason: any) {
    error.value = reason.message || '职业洞察数据暂时无法读取'
  }
})

watch(() => workspace.location, async location => {
  try {
    const jobPage = await insightService.getJobs({ pageSize: 100, location })
    jobs.value = jobPage.items
    if (jobPage.items.length && !jobPage.items.some(item => item.id === selected.value)) {
      workspace.selectTarget(jobPage.items[0].id, jobPage.items[0].name)
    }
  } catch (reason: any) {
    error.value = reason.message || '地区岗位数据暂时无法读取'
  }
})

function search() {
  workspace.jobSearchKeyword = keyword.value.trim()
  router.push('/jobs')
}
function browseSkill(name: string) {
  workspace.jobSearchKeyword = name
  router.push('/jobs')
}
function focusedAction() {
  router.push(isHr.value ? '/jobs' : '/matching')
}
function salaryK(value?: number) { return value ? `${Math.round(value / 1000)}K` : '--' }
</script>

<template>
  <div class="career-home">
    <section class="career-command">
      <div class="command-inner">
        <div class="command-copy">
          <span class="command-kicker"><Building2 v-if="isHr" :size="16" /><GraduationCap v-else :size="17" />{{ copy.kicker }}</span>
          <h1>{{ copy.title }}</h1>
          <p>{{ copy.description }}</p>
        </div>
        <form class="career-search" @submit.prevent="search">
          <Search :size="21" />
          <input v-model="keyword" :placeholder="copy.placeholder" aria-label="搜索岗位、技能或行业" />
          <button type="submit">搜索洞察<ArrowRight :size="17" /></button>
        </form>
        <div class="discovery-shortcuts">
          <span>正在升温</span>
          <button v-for="skill in scopedHotSkills.slice(0, 5)" :key="skill.name" @click="browseSkill(skill.name)">{{ skill.name }} <small>{{ skill.change >= 0 ? '+' : '' }}{{ skill.change.toFixed(1) }}%</small></button>
        </div>
      </div>
    </section>

    <section v-if="isHr" class="home-surface hr-decision-zone">
      <header class="surface-heading"><div><span class="section-code">HR DECISION WORKBENCH</span><h2>从市场需求到候选人评定</h2></div><span class="hr-objective-tag"><ShieldCheck :size="15" />统一岗位标准</span></header>
      <div class="hr-decision-grid">
        <article><span><TrendingUp /></span><small>01 / MARKET DEMAND</small><h3>人才需求洞察</h3><p>查看 {{ scopeLabel }} 岗位规模、行业热度和招聘需求变化，确定招聘提前量。</p><strong>{{ scopedStats.postingCount?.toLocaleString() || 0 }} <em>条 JD 证据</em></strong><button @click="router.push('/jobs')">进入岗位研究<ArrowRight /></button></article>
        <article><span><Scale /></span><small>02 / CAPABILITY WEIGHT</small><h3>能力权重变化</h3><p>追踪岗位核心技能渗透率和时间变化，及时修订岗位说明与培养重点。</p><strong>{{ scopedHotSkills[0]?.name || '能力数据待补充' }} <em>{{ scopedHotSkills[0] ? `${scopedHotSkills[0].change >= 0 ? '+' : ''}${scopedHotSkills[0].change.toFixed(1)}%` : '' }}</em></strong><button @click="router.push('/evolution')">查看权重演化<ArrowRight /></button></article>
        <article><span><ClipboardCheck /></span><small>03 / RESUME ASSESSMENT</small><h3>批量简历客观评估</h3><p>按技能、经验和学历统一加权，匿名排序并保留每项得分与缺口证据。</p><strong>{{ workspace.hrEvaluationSettings.passThreshold }} <em>分合格线</em></strong><button class="primary" @click="router.push('/talent-assessment')">开始简历评估<ArrowRight /></button></article>
      </div>
    </section>

    <section class="home-surface insight-overview">
      <header class="surface-heading">
        <div><span class="section-code">CAREER SIGNAL OVERVIEW</span><h2>{{ scopeLabel }}职业洞察总览</h2></div>
        <div class="overview-heading-meta"><span class="overview-scope"><MapPin :size="14" />{{ scopeLabel }}</span><div class="evidence-status"><span :class="forecast?.source === 'prototype' ? 'prototype' : 'verified'"></span><div><strong>{{ forecast?.source === 'prototype' ? '产品预览数据' : '模型预测结果' }}</strong><small>训练窗口 {{ forecast?.trainingWindow || '--' }}</small></div></div></div>
      </header>

      <div class="signal-kpis">
        <article><span><BriefcaseBusiness /></span><div><small>{{ scopeLabel }}标准岗位</small><strong>{{ scopedStats.jobCount ?? '--' }}</strong><em>个岗位档案</em></div></article>
        <article><span><FileSearch /></span><div><small>{{ scopeLabel }}招聘证据</small><strong>{{ scopedStats.postingCount?.toLocaleString() ?? '--' }}</strong><em>条地区 JD</em></div></article>
        <article><span><Sparkles /></span><div><small>{{ scopeLabel }}技能需求</small><strong>{{ scopedStats.skillCount?.toLocaleString() ?? '--' }}</strong><em>项岗位关联能力</em></div></article>
        <article><span><Telescope /></span><div><small>{{ workspace.location ? '全国新岗位信号' : '新岗位信号' }}</small><strong>{{ forecast?.emergingRoles.length || '--' }}</strong><em>项待验证候选</em></div></article>
      </div>

      <div class="insight-matrix">
        <section class="market-pulse">
          <header><div><span>行业热度</span><h3>需求活跃度与变化速度</h3></div><button @click="router.push('/forecast')">查看完整预测<ArrowRight :size="15" /></button></header>
          <div class="industry-ranking">
            <article v-for="(industry, index) in scopedIndustries" :key="industry.name">
              <b>{{ String(index + 1).padStart(2, '0') }}</b><strong>{{ industry.name }}</strong>
              <div><i :style="{ width: `${industry.heat / maxIndustryHeat * 100}%` }"></i></div>
              <em>{{ industry.heat }}</em><small>{{ industry.change >= 0 ? '+' : '' }}{{ industry.change.toFixed(1) }}%</small>
            </article>
          </div>
        </section>

        <section class="occupation-watch">
          <header><div><span>职业热度预测 · {{ scopeLabel }}</span><h3>{{ leadingOccupation?.roleName || '加载中' }}</h3></div><em>未来 {{ forecast?.horizon || 3 }} 年</em></header>
          <ForecastChart v-if="leadingOccupation" :points="leadingOccupation.points" compact />
          <footer><span><i class="observed"></i>历史观测</span><span><i class="projected"></i>预测区间</span><strong>{{ workspace.location ? `${scopeLabel}需求优先 · ` : '' }}置信度 {{ Math.round((leadingOccupation?.confidence || 0) * 100) }}%</strong></footer>
        </section>

        <aside class="emerging-watch">
          <header><div><span>{{ workspace.location ? '全国新岗位雷达' : '新岗位雷达' }}</span><h3>正在形成的职业信号</h3></div><Telescope /></header>
          <button v-for="role in forecast?.emergingRoles" :key="role.id" @click="router.push('/forecast?tab=emerging')">
            <span :class="`stage-${role.stage}`"></span>
            <div><strong>{{ role.name }}</strong><small>{{ role.industry }} · 预计窗口 {{ role.expectedWindow }}</small></div>
            <em>{{ role.signalStrength }}</em><ChevronRight :size="16" />
          </button>
          <p><CircleAlert :size="14" />候选信号需经领域专家审核，不等同于正式职业认定。</p>
        </aside>
      </div>

      <section class="skill-radar-strip">
        <header><div><span>热门技能</span><h3>跨岗位能力需求雷达</h3></div><button @click="router.push('/forecast?tab=skill')">查看能力预测<ArrowRight :size="15" /></button></header>
        <div><button v-for="skill in scopedHotSkills" :key="skill.name" @click="browseSkill(skill.name)"><span><strong>{{ skill.name }}</strong><small>覆盖 {{ skill.roleCount }} 个岗位</small></span><i><b :style="{ width: `${skill.heat / maxSkillHeat * 100}%` }"></b></i><em>{{ skill.heat }} <small>{{ skill.change >= 0 ? '+' : '' }}{{ skill.change.toFixed(1) }}%</small></em></button></div>
      </section>
    </section>

    <section v-if="!isHr" class="home-surface decision-zone">
      <header class="surface-heading"><div><span class="section-code">TWO WAYS TO START</span><h2>目标诊断与自由探索</h2></div></header>
      <div class="decision-grid">
        <article class="focused-path">
          <span class="path-icon"><Target /></span><div class="path-copy"><small>FOCUSED MODE</small><h3>{{ copy.focusedTitle }}</h3><p>{{ copy.focusedText }}</p></div>
          <div class="role-picker"><el-select v-model="selected" filterable placeholder="选择一个目标岗位"><el-option v-for="job in jobs" :key="job.id" :label="job.name" :value="job.id" /></el-select><button class="primary-btn" :disabled="!selected" @click="focusedAction">{{ copy.primary }}<ArrowRight :size="16" /></button></div>
        </article>
        <article class="open-path">
          <span class="path-icon"><Compass /></span><div class="path-copy"><small>DISCOVERY MODE</small><h3>还没想清楚，就从机会地图开始</h3><p>{{ isHr ? '浏览行业变化、新岗位信号和技能组合，为人才规划寻找提前量。' : '浏览热门行业、未来岗位和技能变化，逐步收敛到适合自己的方向。' }}</p></div>
          <div class="open-actions"><button @click="router.push('/forecast')"><Telescope />未来机会</button><button @click="router.push('/jobs')"><BriefcaseBusiness />岗位地图</button><button @click="router.push('/graph')"><BarChart3 />能力关系</button></div>
        </article>
      </div>
    </section>

    <section class="home-surface role-board">
      <header class="surface-heading"><div><span class="section-code">ROLE OPPORTUNITIES</span><h2>{{ isHr ? '重点岗位观察池' : '值得继续了解的岗位' }}</h2></div><button class="text-btn" @click="router.push('/jobs')">查看全部岗位<ArrowRight :size="15" /></button></header>
      <div class="role-opportunity-list">
        <button v-for="job in jobs.slice(0, 6)" :key="job.id" :class="{ active: selected === job.id }" @click="router.push(`/jobs/${job.id}`)">
          <div class="role-card-heading"><div><span class="role-field">{{ job.field }}</span><strong>{{ job.name }}</strong></div><span class="role-card-salary"><strong>{{ salaryK(job.salaryMedian) }}</strong><small>月薪中位数</small></span></div>
          <div class="role-market-summary">
            <span><MapPin :size="15" /><small>{{ workspace.location ? '当前地区' : '热门城市' }}</small><strong>{{ workspace.location || job.topCities?.slice(0,3).map(item => item.city).join(' · ') || '地区待补充' }}</strong><em v-if="!workspace.location && job.locationCount">覆盖 {{ job.locationCount }} 城</em></span>
            <span><BriefcaseBusiness :size="15" /><small>市场证据</small><strong>{{ job.postingCount }} 条 JD</strong><em>{{ job.sourceCount }} 个来源</em></span>
          </div>
          <div class="role-card-skills">
            <span v-for="(skill, index) in [...job.skills].sort((a,b) => b.weight-a.weight).slice(0,3)" :key="skill.id"><b><i>{{ index + 1 }}</i>{{ skill.name }}</b><em><i :style="{ width: `${Math.round(skill.weight * 100)}%` }"></i></em><small>{{ Math.round(skill.weight * 100) }}%</small></span>
          </div>
          <footer><span>{{ job.marketScope || '全国' }} · 薪资样本 {{ job.salarySampleCount || 0 }}</span><em :class="job.trendDirection">查看职业名片<ChevronRight :size="13" /></em></footer>
        </button>
      </div>
    </section>

    <p v-if="forecast?.notice" class="forecast-notice"><CircleAlert :size="15" />{{ forecast.notice }}</p>
    <p v-if="error" class="error-text">{{ error }}</p>
  </div>
</template>
