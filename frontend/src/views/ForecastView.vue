<script setup lang="ts">
import { computed, onMounted, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import {
  ArrowRight, BarChart3, BriefcaseBusiness, CalendarRange, CheckCircle2, CircleAlert,
  Database, Layers3, LineChart, LoaderCircle, Radar, Sparkles, Target, Telescope, TrendingUp,
} from 'lucide-vue-next'
import ForecastChart from '@/components/charts/ForecastChart.vue'
import { insightService } from '@/services/insightService'
import type { ForecastOverview, ForecastScenario } from '@/types/domain'
import { useWorkspaceStore } from '@/stores/workspace'

type ForecastTab = 'occupation' | 'skill' | 'emerging'
const route = useRoute()
const router = useRouter()
const workspace = useWorkspaceStore()
const requestedTab = String(route.query.tab || '')
const activeTab = ref<ForecastTab>(requestedTab === 'skill' || requestedTab === 'emerging' ? requestedTab : 'occupation')
const horizon = ref(3)
const scenario = ref<ForecastScenario>('baseline')
const result = ref<ForecastOverview | null>(null)
const selectedOccupationId = ref('')
const selectedSkillId = ref('')
const loading = ref(false)
const error = ref('')

const selectedOccupation = computed(() => result.value?.occupations.find(item => item.roleId === selectedOccupationId.value) || result.value?.occupations[0])
const selectedSkill = computed(() => result.value?.skills.find(item => item.skillId === selectedSkillId.value) || result.value?.skills[0])
const scenarioLabel = computed(() => ({ conservative: '保守情景', baseline: '基准情景', growth: '增长情景' }[scenario.value]))
const isHr = computed(() => workspace.audience === 'hr')

async function load() {
  loading.value = true
  error.value = ''
  try {
    result.value = await insightService.getForecastOverview(horizon.value, scenario.value)
    if (!selectedOccupationId.value) selectedOccupationId.value = result.value.occupations[0]?.roleId || ''
    if (!selectedSkillId.value) selectedSkillId.value = result.value.skills[0]?.skillId || ''
  } catch (reason: any) {
    error.value = reason.message || '预测数据暂时无法读取'
  } finally {
    loading.value = false
  }
}

function setTab(tab: ForecastTab) {
  activeTab.value = tab
  router.replace({ query: { ...route.query, tab: tab === 'occupation' ? undefined : tab } })
}
function chooseOccupation(id: string) {
  selectedOccupationId.value = id
  const role = result.value?.occupations.find(item => item.roleId === id)
  if (role) workspace.selectTarget(role.roleId, role.roleName)
}
function actOnOccupation() {
  const role = selectedOccupation.value
  if (role) workspace.selectTarget(role.roleId, role.roleName)
  router.push(isHr.value ? '/graph' : '/matching')
}
function confidence(value = 0) { return `${Math.round(value * 100)}%` }

onMounted(load)
watch([horizon, scenario], load)
</script>

<template>
  <div class="forecast-workspace">
    <section class="forecast-commandbar">
      <div class="forecast-tabs" role="tablist" aria-label="预测功能">
        <button :class="{ active: activeTab === 'occupation' }" @click="setTab('occupation')"><BriefcaseBusiness />职业热度预测<small>岗位需求走向</small></button>
        <button :class="{ active: activeTab === 'skill' }" @click="setTab('skill')"><LineChart />能力要求预测<small>技能需求变化</small></button>
        <button :class="{ active: activeTab === 'emerging' }" @click="setTab('emerging')"><Telescope />新岗位信号<small>职业机会候选</small></button>
      </div>
      <div class="forecast-parameters">
        <label><span><CalendarRange />预测周期</span><el-select v-model="horizon"><el-option label="未来 1 年" :value="1" /><el-option label="未来 3 年" :value="3" /><el-option label="未来 5 年" :value="5" /></el-select></label>
        <label><span><Layers3 />预测情景</span><el-select v-model="scenario"><el-option label="保守情景" value="conservative" /><el-option label="基准情景" value="baseline" /><el-option label="增长情景" value="growth" /></el-select></label>
      </div>
    </section>

    <div v-if="loading" class="forecast-loading"><LoaderCircle class="spin" />正在计算 {{ scenarioLabel }}…</div>
    <p v-if="error" class="error-text">{{ error }}</p>

    <template v-if="result && !loading">
      <section class="forecast-evidencebar">
        <span :class="result.source"><Database />{{ result.source === 'prototype' ? '产品原型数据' : '已评测模型' }}</span>
        <div><small>训练窗口</small><strong>{{ result.trainingWindow }}</strong></div>
        <div><small>模型版本</small><strong>{{ result.modelVersion }}</strong></div>
        <div><small>生成时间</small><strong>{{ new Date(result.generatedAt).toLocaleString('zh-CN') }}</strong></div>
        <p><CircleAlert />预测用于趋势研判，不替代招聘、学习或职业认定决策。</p>
      </section>

      <section v-if="activeTab === 'occupation'" class="forecast-layout">
        <aside class="forecast-selector">
          <header><span class="section-code">OCCUPATION DEMAND</span><h2>职业热度排行</h2><p>综合招聘规模、增长速度与跨来源覆盖。</p></header>
          <button v-for="(role, index) in result.occupations" :key="role.roleId" :class="{ active: selectedOccupation?.roleId === role.roleId }" @click="chooseOccupation(role.roleId)">
            <b>{{ String(index + 1).padStart(2, '0') }}</b><div><strong>{{ role.roleName }}</strong><small>{{ role.industry }} · {{ role.sampleSize }} 条样本</small></div><em>+{{ role.changeRate.toFixed(1) }}%</em>
          </button>
        </aside>
        <main class="forecast-detail">
          <header class="forecast-detail-head"><div><span class="section-code">HEAT INDEX FORECAST</span><h2>{{ selectedOccupation?.roleName }}</h2><p>{{ selectedOccupation?.industry }} · {{ scenarioLabel }} · 未来 {{ horizon }} 年</p></div><button class="primary-btn" @click="actOnOccupation">{{ isHr ? '查看岗位能力结构' : '以此为目标做诊断' }}<ArrowRight /></button></header>
          <div class="forecast-metrics">
            <article><small>当前热度指数</small><strong>{{ selectedOccupation?.currentIndex }}</strong><span>满分 100</span></article>
            <article><small>历史变化速度</small><strong>+{{ selectedOccupation?.changeRate.toFixed(1) }}%</strong><span>训练窗口内</span></article>
            <article><small>预测置信度</small><strong>{{ confidence(selectedOccupation?.confidence) }}</strong><span>{{ selectedOccupation?.sampleSize }} 条样本支撑</span></article>
          </div>
          <div class="forecast-chart-panel"><header><div><strong>需求热度走势</strong><small>实线为历史观测，虚线与上下界为预测结果</small></div><span>{{ scenarioLabel }}</span></header><ForecastChart v-if="selectedOccupation" :points="selectedOccupation.points" /></div>
          <footer class="forecast-interpretation"><TrendingUp /><div><strong>如何使用这项预测</strong><p>{{ isHr ? '结合岗位能力图谱判断招聘提前量、岗位定义更新和培训资源配置，不以热度单一指标替代人才决策。' : '先确认岗位是否符合个人兴趣与约束，再结合能力差距决定投入顺序，不因短期热度盲目转向。' }}</p></div></footer>
        </main>
      </section>

      <section v-if="activeTab === 'skill'" class="forecast-layout">
        <aside class="forecast-selector skill-selector">
          <header><span class="section-code">SKILL DEMAND</span><h2>能力变化排行</h2><p>观察具体岗位中能力要求的未来变化。</p></header>
          <button v-for="skill in result.skills" :key="skill.skillId" :class="{ active: selectedSkill?.skillId === skill.skillId }" @click="selectedSkillId = skill.skillId">
            <span><Radar /></span><div><strong>{{ skill.skill }}</strong><small>{{ skill.roleName }}</small></div><em>+{{ skill.changePp.toFixed(1) }}pp</em>
          </button>
        </aside>
        <main class="forecast-detail">
          <header class="forecast-detail-head"><div><span class="section-code">CAPABILITY REQUIREMENT FORECAST</span><h2>{{ selectedSkill?.skill }}</h2><p>{{ selectedSkill?.roleName }} · 未来 {{ horizon }} 年需求渗透率</p></div><button class="secondary-btn" @click="router.push('/graph')">查看能力关系<ArrowRight /></button></header>
          <div class="forecast-metrics">
            <article><small>当前需求占比</small><strong>{{ selectedSkill?.currentDemand }}%</strong><span>岗位样本渗透率</span></article>
            <article><small>预测需求占比</small><strong>{{ selectedSkill?.futureDemand }}%</strong><span>第 {{ horizon }} 年中值</span></article>
            <article><small>预测置信度</small><strong>{{ confidence(selectedSkill?.confidence) }}</strong><span>需结合误差区间</span></article>
          </div>
          <div class="forecast-chart-panel"><header><div><strong>能力要求变化</strong><small>历史渗透率与未来预测区间</small></div><span>{{ scenarioLabel }}</span></header><ForecastChart v-if="selectedSkill" :points="selectedSkill.points" unit="%" /></div>
          <section class="forecast-drivers"><header><Sparkles /><div><strong>主要驱动信号</strong><small>来自岗位文本、行业趋势和技能共现结构</small></div></header><div><span v-for="driver in selectedSkill?.drivers" :key="driver">{{ driver }}</span></div></section>
        </main>
      </section>

      <section v-if="activeTab === 'emerging'" class="emerging-lab">
        <header class="emerging-intro"><div><span class="section-code">EMERGING ROLE SIGNALS</span><h2>未来可能形成的新岗位</h2><p>通过岗位名称聚类、技能组合突变与行业趋势信号发现候选，不直接作正式职业认定。</p></div><div><span><i class="stage-accelerating"></i>加速形成</span><span><i class="stage-forming"></i>正在形成</span><span><i class="stage-early"></i>早期信号</span></div></header>
        <div class="emerging-grid">
          <article v-for="role in result.emergingRoles" :key="role.id">
            <header><span :class="`stage-${role.stage}`"></span><div><small>{{ role.industry }}</small><h3>{{ role.name }}</h3></div><strong>{{ role.signalStrength }}<small>信号强度</small></strong></header>
            <p>{{ role.rationale }}</p>
            <dl><div><dt>可能形成窗口</dt><dd>{{ role.expectedWindow }}</dd></div><div><dt>预测置信度</dt><dd>{{ confidence(role.confidence) }}</dd></div><div><dt>证据数量</dt><dd>{{ role.evidenceCount }} 条</dd></div></dl>
            <section><span>核心能力组合</span><div><em v-for="skill in role.coreSkills" :key="skill">{{ skill }}</em></div></section>
            <footer><button @click="workspace.jobSearchKeyword = role.coreSkills[0]; router.push('/jobs')">探索相近岗位<ArrowRight /></button><span><CheckCircle2 />等待专家复核</span></footer>
          </article>
        </div>
      </section>

      <section class="forecast-method">
        <header><BarChart3 /><div><strong>预测可信度边界</strong><small>真实落地必须同时展示模型表现与业务限制</small></div></header>
        <div><span><b>01</b><strong>历史不是承诺</strong><small>突发政策和技术变化可能使预测失效</small></span><span><b>02</b><strong>区间优于单点</strong><small>决策应参考上下界和样本规模</small></span><span><b>03</b><strong>新岗位需复核</strong><small>候选必须经过领域专家审核后发布</small></span><span><b>04</b><strong>定期回测</strong><small>持续记录误差并更新模型版本</small></span></div>
      </section>
      <p class="forecast-notice"><CircleAlert />{{ result.notice }}</p>
    </template>
  </div>
</template>
