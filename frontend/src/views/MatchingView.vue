<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { storeToRefs } from 'pinia'
import { useRoute, useRouter } from 'vue-router'
import { Brain, Check, CircleCheck, Download, FileText, GitBranch, Info, LoaderCircle, Route, Target, TrendingUp, Upload, X } from 'lucide-vue-next'
import { insightService } from '@/services/insightService'
import type { EvolutionData, GraphData, JobSummary } from '@/types/domain'
import { useWorkspaceStore } from '@/stores/workspace'
import CapabilityRadarChart from '@/components/charts/CapabilityRadarChart.vue'

const route = useRoute(); const router = useRouter(); const workspace = useWorkspaceStore()
const { skills, education, experienceYears: experience, resume, resumeConfirmed, workStyleAssessment, matchResult: result, learningPath: path } = storeToRefs(workspace)
const jobs = ref<JobSummary[]>([])
const roleId = computed({get:()=>workspace.targetRoleId,set:id=>{const job=jobs.value.find(item=>item.id===id);workspace.selectTarget(id,job?.name||id)}})
const input = ref('')
const recommendations = ref<Array<{ roleId: string; roleName: string; score: number; topGaps: string[] }>>([])
const graphPreview = ref<GraphData | null>(null)
const evolutionPreview = ref<EvolutionData | null>(null)
const loading = ref(false)
const contextLoading = ref(false)
const error = ref('')
const useMyResume = ref(Boolean(resume.value))

const matched = computed(() => result.value?.gaps.filter(gap => gap.status === 'matched') || [])
const missing = computed(() => result.value?.gaps.filter(gap => gap.status !== 'matched') || [])
const graphSkills = computed(() => graphPreview.value?.nodes.filter(node=>node.type==='skill').slice(0,8) || [])
const workStyleScore = computed(() => Math.round(Object.values(workStyleAssessment.value).reduce((sum, value) => sum + Number(value), 0) / 4))
const workStyleItems = [
  { key: 'collaboration' as const, label: '沟通协作' },
  { key: 'adaptability' as const, label: '学习适应' },
  { key: 'resilience' as const, label: '抗压执行' },
  { key: 'initiative' as const, label: '主动推进' },
]

onMounted(async () => {
  // 企业工作区只处理岗位研究与候选人评估，避免误用个人简历诊断。
  if (workspace.audience === 'hr') {
    await router.replace('/')
    return
  }
  const data = await insightService.getJobs({ pageSize: 100, location: workspace.location })
  jobs.value = data.items
  const requested = String(route.query.roleId || '')
  if (route.query.resume === 'mine' && resume.value) useMyResume.value = true
  if (requested) roleId.value = requested
  else if (!roleId.value && data.items.length) roleId.value = data.items[0].id
  if (result.value?.reportId && result.value.roleId === roleId.value) await loadContext()
})

function addSkill() {
  const value = input.value.trim()
  if (value && !skills.value.includes(value)) skills.value.push(value)
  input.value = ''
}

async function upload(event: Event) {
  const file = (event.target as HTMLInputElement).files?.[0]
  if (!file) return
  loading.value = true; error.value = ''
  try {
    const parsed = await insightService.uploadResume(file)
    resume.value = { ...parsed, fileName: file.name, uploadedAt: new Date().toISOString() }
    resumeConfirmed.value = false
    useMyResume.value = true
    skills.value = resume.value.skills.map(skill => skill.skill_name)
    education.value = resume.value.education
    experience.value = resume.value.experienceYears
  } catch (reason: any) { error.value = reason.message } finally { loading.value = false }
}

async function confirmResume() {
  if (!resume.value) return
  loading.value = true; error.value = ''
  try {
    await insightService.confirmResume(resume.value.resumeId, { skills: skills.value, education: education.value, experienceYears: experience.value, certificates: resume.value.certificates || [] })
    resumeConfirmed.value = true
  } catch (reason: any) { error.value = reason.message } finally { loading.value = false }
}

async function recommend() {
  if (!skills.value.length) return
  loading.value = true; error.value = ''
  try { recommendations.value = (await insightService.recommendRoles(skills.value)).items }
  catch (reason: any) { error.value = reason.message }
  finally { loading.value = false }
}

function selectRecommendation(item: { roleId: string; roleName: string }) {
  if (!jobs.value.some(job => job.id === item.roleId)) jobs.value.push({id:item.roleId,name:item.roleName,field:'',postingCount:0,sourceCount:0,firstSeen:'',lastSeen:'',skills:[]})
  workspace.selectTarget(item.roleId, item.roleName)
  recommendations.value = []
}

async function loadContext() {
  if (!roleId.value) return
  contextLoading.value = true
  try {
    ;[graphPreview.value, evolutionPreview.value] = await Promise.all([
      insightService.getGraph({roleId:roleId.value,limit:40}),
      insightService.getTrends(roleId.value,'year'),
    ])
  } finally { contextLoading.value = false }
}

async function run() {
  if (useMyResume.value && resume.value && !resumeConfirmed.value) { error.value = '请先确认“我的简历”解析结果'; return }
  loading.value = true; error.value = ''
  try {
    const matchedResult = await insightService.matchSkills({targetRoleId:roleId.value,skills:skills.value,education:education.value,experienceYears:experience.value,resumeId:useMyResume.value?resume.value?.resumeId||'':''})
    workspace.setMatch(matchedResult)
    await loadContext()
  } catch (reason: any) { error.value = reason.message }
  finally { loading.value = false }
}

async function buildPath() {
  if (!result.value) return
  path.value = (await insightService.getLearningPath(result.value.reportId)).stages
}
function dimensionLabel(value: string) { return ({ skills: '岗位能力', education: '学历', experience: '经验', certificates: '证书' } as Record<string,string>)[value] || value }
</script>

<template>
  <div class="diagnosis-layout">
    <section class="panel profile-input">
      <div class="panel-head"><div><span class="section-code">YOUR EVIDENCE</span><h2>个人能力档案</h2><p>优先使用“我的简历”，也可以临时补充或重新上传</p></div></div>
      <button v-if="resume" type="button" class="saved-resume-choice" :class="{ active: useMyResume }" @click="useMyResume = !useMyResume">
        <span class="resume-choice-icon"><FileText /></span>
        <span><small>我的简历</small><strong>{{ resume.fileName || '已解析简历' }}</strong><em>{{ resume.skills.length }} 项能力 · {{ resumeConfirmed ? '解析已确认' : '等待确认' }}</em></span>
        <b><CircleCheck />{{ useMyResume ? '已选用' : '选择此简历' }}</b>
      </button>
      <label class="upload-zone compact" :class="{ 'has-saved-resume': resume }"><input type="file" accept=".pdf,.docx,.txt" @change="upload"/><Upload :size="22"/><strong>{{loading?'正在解析…':resume?'重新上传并替换':'上传 PDF 或 Word 简历'}}</strong><span>最大 10 MB；扫描 PDF 将调用本地 OCR</span><b><FileText :size="15"/>选择文件</b></label>
      <div v-if="resume?.ocr?.engine&&resume.ocr.engine!=='digital-text'" class="ocr-status"><span></span><strong>本地 OCR 已完成</strong><small>{{resume.ocr.engine}} · {{resume.ocr.pages}} 页 · {{resume.ocr.language}}</small></div>
      <div v-if="resume?.warnings?.length" class="warning-inline">{{resume.warnings.join(' ')}}</div>
      <div class="divider"><span>{{ resume ? '补充或修正能力信息' : '或手动填写' }}</span></div>
      <label class="field-label">已掌握技能</label>
      <div class="skill-editor"><span v-for="skill in skills" :key="skill">{{skill}}<button aria-label="删除技能" @click="skills=skills.filter(item=>item!==skill)"><X :size="12"/></button></span><input v-model="input" placeholder="输入技能后回车" @keyup.enter="addSkill"/></div>
      <div class="two-fields"><label><span>学历</span><el-select v-model="education" clearable placeholder="未提供"><el-option v-for="item in ['大专','本科','硕士','博士']" :key="item" :label="item" :value="item"/></el-select></label><label><span>经验年限</span><el-input-number v-model="experience" :min="0" :max="30"/></label></div>
      <section class="workstyle-self-assessment">
        <header><span><Brain /></span><div><strong>工作方式自评</strong><small>用于雷达图补充观察，不进入匹配总分</small></div><em>{{ workStyleScore }}</em></header>
        <div><label v-for="item in workStyleItems" :key="item.key"><span>{{ item.label }} <b>{{ workStyleAssessment[item.key] }}</b></span><input v-model.number="workStyleAssessment[item.key]" type="range" min="0" max="100" step="5" /></label></div>
        <p><Info />请按真实经历自评；性格标签不能替代岗位能力证据。</p>
      </section>
      <button v-if="resume&&!resumeConfirmed" class="confirm-btn full" :disabled="loading" @click="confirmResume"><Check :size="16"/>确认解析结果</button>
      <button class="secondary-btn full" :disabled="loading||!skills.length" @click="recommend"><Target :size="16"/>根据能力推荐岗位</button>
      <div v-if="recommendations.length" class="recommend-list"><button v-for="item in recommendations" :key="item.roleId" @click="selectRecommendation(item)"><strong>{{item.roleName}}</strong><span>{{item.score}}%</span><small>{{item.topGaps.join('、')}}</small></button></div>
      <label class="field-label">当前目标岗位</label>
      <el-select v-model="roleId" filterable><el-option v-for="job in jobs" :key="job.id" :label="job.name" :value="job.id"/></el-select>
      <button class="primary-btn full large" :disabled="loading||!roleId||!skills.length||(useMyResume&&!!resume&&!resumeConfirmed)" @click="run"><LoaderCircle v-if="loading" class="spin" :size="17"/><Target v-else :size="17"/>{{loading?'正在分析':'运行能力诊断'}}</button>
      <p v-if="error" class="error-text">{{error}}</p>
    </section>

    <section class="panel match-result">
      <div v-if="!result" class="empty-state"><Target/><h2>诊断结果将在这里出现</h2><p>选择岗位，并上传简历或至少添加一项技能。</p></div>
      <template v-else>
        <div class="score-head"><div class="score-ring" :style="{'--score':result.score}"><strong>{{result.score}}</strong><span>综合匹配度</span></div><div><span class="section-code">MATCH REPORT</span><h2>{{result.roleName}}</h2><p>技能得分 {{result.skillScore}}% · {{matched.length}} 项命中 · {{missing.length}} 项待提升</p></div></div>
        <div class="dimension-row"><div v-for="item in result.dimensions" :key="item.name"><span>{{dimensionLabel(item.name)}}</span><b>{{item.score}}%</b><small>当前权重 {{item.weight}}%</small></div></div>
        <section class="capability-radar-section"><header><div><span class="section-code">GAP RADAR</span><h3>岗位需求基准与我的当前能力</h3><p>展示重要度最高的 6 项技能，并纳入经验、学历和工作方式自评。</p></div><em>统一换算为 0-100</em></header><CapabilityRadarChart :result="result" :work-style="workStyleAssessment" /></section>
        <div class="gap-columns"><div><h3>已匹配 <span>{{matched.length}}</span></h3><article v-for="gap in matched" :key="gap.skillId"><Check :size="15"/><div><strong>{{gap.skill}}</strong><small>{{gap.level}} · 重要度 {{gap.importance}}</small></div></article></div><div><h3>待提升 <span>{{missing.length}}</span></h3><article v-for="gap in missing.slice(0,10)" :key="gap.skillId" class="missing"><span></span><div><strong>{{gap.skill}}</strong><small>{{gap.level}} · 重要度 {{gap.importance}}</small></div></article></div></div>
        <div class="result-context-grid" :class="{loading:contextLoading}">
          <article><header><GitBranch/><div><span>岗位能力图谱</span><strong>{{graphPreview?.totalNodes||0}} 节点 · {{graphPreview?.totalEdges||0}} 关系</strong></div><button @click="router.push('/graph')">展开</button></header><div class="context-skills"><span v-for="node in graphSkills" :key="node.id">{{node.name}}<small>{{node.level}}</small></span></div></article>
          <article><header><TrendingUp/><div><span>岗位能力演化</span><strong>{{evolutionPreview?.series.length||0}} 条技能趋势</strong></div><button @click="router.push('/evolution')">展开</button></header><div class="context-events"><span v-for="event in evolutionPreview?.events.slice(0,4)" :key="`${event.skillId}-${event.period}`"><b>{{event.skill}}</b><small>{{event.period}} · {{Number(event.change||0)>0?'+':''}}{{Number(event.change||0).toFixed(1)}}pp</small></span><p v-if="!evolutionPreview?.events.length">暂无达到比较阈值的显著变化</p></div></article>
        </div>
        <div class="report-actions"><button class="primary-btn" @click="buildPath"><Route :size="16"/>生成学习路径</button><a class="secondary-btn" :href="insightService.reportUrl(result.reportId,'pdf')" target="_blank"><Download :size="16"/>完整 PDF</a><a class="secondary-btn" :href="insightService.reportUrl(result.reportId,'csv')"><Download :size="16"/>完整 CSV</a></div>
        <div v-if="path.length" class="learning-track"><article v-for="stage in path" :key="stage.stage"><span>{{stage.stage}}</span><div><strong>{{stage.name}} · {{stage.duration}}</strong><p>{{stage.skills.join('、')}}</p><small v-if="stage.prerequisites?.length">前置：{{stage.prerequisites.join('、')}}</small><small v-if="stage.courses?.length">课程：{{stage.courses.join('、')}}</small><small v-if="stage.certificates?.length">认证：{{stage.certificates.join('、')}}</small><small>{{stage.outcome}}</small></div></article></div>
        <p class="result-notice">{{result.notice}}</p>
      </template>
    </section>
  </div>
</template>
