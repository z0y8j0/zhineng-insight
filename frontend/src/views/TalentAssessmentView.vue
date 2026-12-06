<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { useRouter } from 'vue-router'
import {
  AlertCircle, ArrowDownUp, BriefcaseBusiness, CheckCircle2, ChevronRight, CircleDashed,
  EyeOff, FileCheck2, FileText, LoaderCircle, Scale, ShieldCheck, SlidersHorizontal,
  Upload, UsersRound, X,
} from 'lucide-vue-next'
import { insightService } from '@/services/insightService'
import { useWorkspaceStore } from '@/stores/workspace'
import type { JobSummary, MatchResult, ResumeResult } from '@/types/domain'

type AssessmentStatus = 'queued' | 'parsing' | 'matching' | 'completed' | 'failed'
interface CandidateAssessment {
  id: string
  code: string
  file: File
  status: AssessmentStatus
  error?: string
  resume?: ResumeResult
  result?: MatchResult
  score?: number
  skillScore?: number
  experienceScore?: number
  educationScore?: number
  evidenceCoverage?: number
}

const workspace = useWorkspaceStore()
const router = useRouter()
const jobs = ref<JobSummary[]>([])
const roleId = ref(workspace.targetRoleId)
const candidates = ref<CandidateAssessment[]>([])
const loadingJobs = ref(false)
const evaluating = ref(false)
const pageError = ref('')

const settings = computed(() => workspace.hrEvaluationSettings)
const selectedJob = computed(() => jobs.value.find(job => job.id === roleId.value))
const completedCandidates = computed(() => candidates.value
  .filter(candidate => candidate.status === 'completed')
  .sort((a, b) => Number(b.score || 0) - Number(a.score || 0)))
const queuedCount = computed(() => candidates.value.filter(candidate => candidate.status === 'queued').length)
const passCount = computed(() => completedCandidates.value.filter(candidate => Number(candidate.score) >= settings.value.passThreshold).length)
const topSkills = computed(() => [...(selectedJob.value?.skills || [])].sort((a, b) => b.weight - a.weight).slice(0, 8))

onMounted(async () => {
  // 简历评估属于企业 HR 工作流，求职者即使手动输入地址也不能进入。
  if (workspace.audience !== 'hr') {
    await router.replace('/')
    return
  }
  loadingJobs.value = true
  try {
    const page = await insightService.getJobs({ pageSize: 100, location: workspace.location })
    jobs.value = page.items
    if (!roleId.value && jobs.value.length) roleId.value = jobs.value[0].id
  } catch (reason: any) {
    pageError.value = reason.message || '岗位数据读取失败'
  } finally {
    loadingJobs.value = false
  }
})

function selectRole(value: string) {
  roleId.value = value
  const role = jobs.value.find(item => item.id === value)
  workspace.selectTarget(value, role?.name || value)
}

function addFiles(event: Event) {
  const input = event.target as HTMLInputElement
  const selected = [...(input.files || [])]
  const existing = new Set(candidates.value.map(item => `${item.file.name}-${item.file.size}-${item.file.lastModified}`))
  const additions = selected.filter(file => !existing.has(`${file.name}-${file.size}-${file.lastModified}`))
  const offset = candidates.value.length
  candidates.value.push(...additions.map((file, index) => ({
    id: `${Date.now()}-${index}-${file.name}`,
    code: `C${String(offset + index + 1).padStart(3, '0')}`,
    file,
    status: 'queued' as const,
  })))
  input.value = ''
}

function removeCandidate(id: string) {
  if (evaluating.value) return
  candidates.value = candidates.value.filter(candidate => candidate.id !== id)
}

function dimensionScore(result: MatchResult, name: string) {
  return Number(result.dimensions.find(item => item.name === name)?.score || 0)
}

function calculateScore(result: MatchResult) {
  const skill = dimensionScore(result, 'skills')
  const experience = dimensionScore(result, 'experience')
  const education = dimensionScore(result, 'education')
  return Math.round((
    skill * settings.value.skillWeight
    + experience * settings.value.experienceWeight
    + education * settings.value.educationWeight
  ) / 100 * 10) / 10
}

async function assessCandidates() {
  if (!roleId.value || !queuedCount.value) return
  if (settings.value.skillWeight + settings.value.experienceWeight + settings.value.educationWeight !== 100) {
    pageError.value = '企业评估权重之和不是 100%，请先到“我的”修正评估规则。'
    return
  }
  evaluating.value = true
  pageError.value = ''
  for (const candidate of candidates.value.filter(item => item.status === 'queued')) {
    try {
      candidate.status = 'parsing'
      const parsed = await insightService.uploadResume(candidate.file)
      candidate.resume = { ...parsed, fileName: candidate.file.name, uploadedAt: new Date().toISOString() }
      await insightService.confirmResume(parsed.resumeId, {
        skills: parsed.skills.map(skill => skill.skill_name),
        education: parsed.education,
        experienceYears: parsed.experienceYears,
        certificates: parsed.certificates || [],
      })
      candidate.status = 'matching'
      const result = await insightService.matchSkills({
        targetRoleId: roleId.value,
        skills: parsed.skills.map(skill => skill.skill_name),
        education: parsed.education,
        experienceYears: parsed.experienceYears,
        certificates: parsed.certificates || [],
        resumeId: parsed.resumeId,
      })
      candidate.result = result
      candidate.skillScore = dimensionScore(result, 'skills')
      candidate.experienceScore = dimensionScore(result, 'experience')
      candidate.educationScore = dimensionScore(result, 'education')
      candidate.evidenceCoverage = result.gaps.length
        ? Math.round(result.gaps.filter(gap => gap.status !== 'missing').length / result.gaps.length * 100)
        : 0
      candidate.score = calculateScore(result)
      candidate.status = 'completed'
    } catch (reason: any) {
      candidate.status = 'failed'
      candidate.error = reason.message || '评估失败'
    }
  }
  evaluating.value = false
}

function statusText(status: AssessmentStatus) {
  return { queued: '等待评估', parsing: '解析简历', matching: '匹配岗位', completed: '评估完成', failed: '处理失败' }[status]
}
</script>

<template>
  <div class="talent-assessment-page">
    <section class="assessment-principles">
      <div><span><ShieldCheck /></span><strong>统一岗位标准</strong><small>所有候选人使用同一岗位能力基准</small></div>
      <div><span><EyeOff /></span><strong>{{ settings.blindReview ? '匿名排序已开启' : '匿名排序未开启' }}</strong><small>降低姓名、学校光环等非胜任因素干扰</small></div>
      <div><span><FileCheck2 /></span><strong>{{ settings.evidenceOnly ? '仅计算可追溯证据' : '允许人工补充信息' }}</strong><small>保留解析结果、得分维度和技能缺口</small></div>
      <button @click="$router.push('/me')"><SlidersHorizontal />调整评估规则<ChevronRight /></button>
    </section>

    <div class="assessment-setup-grid">
      <section class="panel assessment-target-panel">
        <header class="panel-head"><div><span class="section-code">JOB BENCHMARK</span><h2>第一步：确定招聘岗位</h2><p>评分基准来自岗位图谱与招聘证据，不由本次候选人反向决定。</p></div></header>
        <div class="target-role-select">
          <label><span>招聘岗位</span><el-select :model-value="roleId" filterable :loading="loadingJobs" placeholder="选择需要招聘的岗位" @update:model-value="selectRole"><el-option v-for="job in jobs" :key="job.id" :label="job.name" :value="job.id" /></el-select></label>
          <div v-if="selectedJob"><span><BriefcaseBusiness /></span><div><small>{{ workspace.location || '全国' }}岗位证据</small><strong>{{ selectedJob.postingCount }} 条 JD</strong></div><div><small>能力项</small><strong>{{ selectedJob.skills.length }} 项</strong></div></div>
        </div>
        <div class="benchmark-skills">
          <header><strong>岗位核心能力权重</strong><small>按图谱渗透率排序</small></header>
          <div v-if="topSkills.length"><span v-for="(skill,index) in topSkills" :key="skill.id"><b>{{ index + 1 }}</b><strong>{{ skill.name }}</strong><i><em :style="{ width: `${Math.round(skill.weight * 100)}%` }"></em></i><small>{{ Math.round(skill.weight * 100) }}%</small></span></div>
          <p v-else>选择岗位后显示能力权重基准。</p>
        </div>
      </section>

      <section class="panel assessment-upload-panel">
        <header class="panel-head"><div><span class="section-code">BATCH INPUT</span><h2>第二步：导入投递简历</h2><p>支持一次选择多份文件，系统将逐份解析并使用同一规则评分。</p></div></header>
        <label class="batch-upload-zone"><input type="file" accept=".pdf,.docx,.txt" multiple @change="addFiles" /><span><Upload /></span><strong>批量选择简历</strong><small>PDF、DOCX、TXT；单个文件最大 10 MB</small><b>选择文件</b></label>
        <div class="candidate-queue">
          <header><strong>待处理队列</strong><small>{{ candidates.length }} 份简历</small></header>
          <div v-if="candidates.length">
            <article v-for="candidate in candidates" :key="candidate.id">
              <FileText /><span><strong>{{ candidate.code }} · {{ settings.blindReview ? '候选文件已脱敏' : candidate.file.name }}</strong><small>{{ (candidate.file.size / 1024 / 1024).toFixed(2) }} MB</small></span>
              <em :class="candidate.status"><LoaderCircle v-if="['parsing','matching'].includes(candidate.status)" class="spin" /><CheckCircle2 v-else-if="candidate.status === 'completed'" /><AlertCircle v-else-if="candidate.status === 'failed'" /><CircleDashed v-else />{{ statusText(candidate.status) }}</em>
              <button v-if="candidate.status === 'queued'" title="移除" @click="removeCandidate(candidate.id)"><X /></button>
              <p v-if="candidate.error">{{ candidate.error }}</p>
            </article>
          </div>
          <p v-else>尚未添加简历。</p>
        </div>
        <button class="primary-btn assessment-run" :disabled="evaluating || !roleId || !queuedCount" @click="assessCandidates"><LoaderCircle v-if="evaluating" class="spin" /><Scale v-else />{{ evaluating ? '正在逐份评估' : `按统一规则评估 ${queuedCount} 份简历` }}</button>
        <p v-if="pageError" class="error-text">{{ pageError }}</p>
      </section>
    </div>

    <section class="panel assessment-results">
      <header class="panel-head"><div><span class="section-code">EVIDENCE RANKING</span><h2>候选人客观评估结果</h2><p>总分仅由岗位能力、相关经验和学历三项组成；性格等非结构化判断不进入筛选分。</p></div><div class="result-summary"><span>完成 <strong>{{ completedCandidates.length }}</strong></span><span>达到合格线 <strong>{{ passCount }}</strong></span><span>合格线 <strong>{{ settings.passThreshold }}</strong></span></div></header>
      <div v-if="completedCandidates.length" class="assessment-table">
        <div class="assessment-table-head"><span>排序 / 候选人</span><span>证据覆盖</span><span>能力匹配</span><span>经验</span><span>学历</span><span>综合得分</span><span>建议</span></div>
        <article v-for="(candidate,index) in completedCandidates" :key="candidate.id">
          <span><b>{{ String(index + 1).padStart(2, '0') }}</b><div><strong>{{ candidate.code }}</strong><small>{{ settings.blindReview ? '匿名候选人' : candidate.file.name }}</small></div></span>
          <span><i><em :style="{ width: `${candidate.evidenceCoverage || 0}%` }"></em></i><strong>{{ candidate.evidenceCoverage }}%</strong></span>
          <span>{{ candidate.skillScore?.toFixed(1) || 0 }}</span><span>{{ candidate.experienceScore?.toFixed(1) || 0 }}</span><span>{{ candidate.educationScore?.toFixed(1) || 0 }}</span>
          <span class="candidate-total">{{ candidate.score?.toFixed(1) }}</span>
          <span><em :class="Number(candidate.score) >= settings.passThreshold ? 'pass' : 'review'">{{ Number(candidate.score) >= settings.passThreshold ? '建议复核' : '暂不进入' }}</em></span>
        </article>
      </div>
      <div v-else class="assessment-empty"><UsersRound /><h3>评估结果将在这里统一排序</h3><p>先选择招聘岗位并导入投递简历。</p></div>
      <footer class="assessment-method"><ShieldCheck /><p><strong>结果边界：</strong>系统用于提高初筛一致性，不替代最终录用决策。合格候选人仍需进入结构化面试；任何人工调整都应记录原因和证据。</p><span><ArrowDownUp />按综合得分降序</span></footer>
    </section>
  </div>
</template>

<style scoped>
.talent-assessment-page{display:grid;gap:20px}.assessment-principles{min-height:88px;padding:15px 20px;display:grid;grid-template-columns:repeat(3,minmax(0,1fr)) auto;align-items:center;gap:18px;background:#173f3c;color:#fff}.assessment-principles>div{display:grid;grid-template-columns:36px 1fr;grid-template-rows:auto auto;column-gap:10px}.assessment-principles>div>span{grid-row:1/3;width:36px;height:36px;display:grid;place-items:center;background:#245b56;color:#60cec4}.assessment-principles svg{width:18px}.assessment-principles strong{font-size:13px}.assessment-principles small{margin-top:3px;color:#a9c3bf;font-size:9px;line-height:1.4}.assessment-principles>button{height:38px;padding:0 11px;display:flex;align-items:center;gap:6px;border:1px solid #47736e;background:#234e4a;color:#fff;font-size:11px}.assessment-principles>button svg:last-child{width:13px}.assessment-setup-grid{display:grid;grid-template-columns:1fr 1fr;gap:20px;align-items:start}.assessment-target-panel,.assessment-upload-panel{min-height:560px;background:#fff}.target-role-select{padding:20px 22px 16px}.target-role-select label{display:grid;gap:7px;color:#405b57;font-size:11px;font-weight:700}.target-role-select .el-select{width:100%}.target-role-select>div{margin-top:14px;padding:13px;display:grid;grid-template-columns:38px 1fr 1fr;align-items:center;gap:12px;background:#eef6f4}.target-role-select>div>span{width:38px;height:38px;display:grid;place-items:center;background:#dcefeb;color:#157d76}.target-role-select>div small,.target-role-select>div strong{display:block}.target-role-select>div small{color:#718783;font-size:9px}.target-role-select>div strong{margin-top:3px;font-size:13px}.benchmark-skills{margin:0 22px 22px;border-top:1px solid #e2eae8}.benchmark-skills>header{padding:15px 0 10px;display:flex;justify-content:space-between}.benchmark-skills>header strong{font-size:12px}.benchmark-skills>header small{color:#788b87;font-size:9px}.benchmark-skills>div{display:grid}.benchmark-skills>div>span{min-height:38px;display:grid;grid-template-columns:22px minmax(120px,.7fr) minmax(100px,1fr) 40px;align-items:center;gap:8px;border-bottom:1px solid #edf2f1}.benchmark-skills b{color:#8b9b98;font:10px Consolas,monospace}.benchmark-skills strong{font-size:11px}.benchmark-skills i{height:5px;background:#edf2f1}.benchmark-skills i em{display:block;height:100%;background:#1b9c93}.benchmark-skills small{text-align:right;color:#486f6b;font-size:10px}.benchmark-skills>p{padding:40px 0;text-align:center;color:#7d8e8b;font-size:11px}.batch-upload-zone{position:relative;height:138px;margin:20px 22px 12px;display:grid;grid-template-columns:45px 1fr auto;grid-template-rows:auto auto;align-content:center;gap:4px 12px;padding:18px;border:1px dashed #83aaa5;background:#f4f9f8;cursor:pointer}.batch-upload-zone:hover{border-color:#168f87;background:#ecf7f5}.batch-upload-zone input{position:absolute;inset:0;opacity:0;cursor:pointer}.batch-upload-zone>span{grid-row:1/3;width:45px;height:45px;display:grid;place-items:center;background:#dcefeb;color:#17877f}.batch-upload-zone svg{width:21px}.batch-upload-zone strong{font-size:14px}.batch-upload-zone small{color:#738783;font-size:10px}.batch-upload-zone b{grid-column:3;grid-row:1/3;align-self:center;padding:8px 11px;background:#176d67;color:#fff;font-size:10px}.candidate-queue{margin:0 22px}.candidate-queue>header{padding:10px 0;display:flex;justify-content:space-between;border-bottom:1px solid #dfe8e6}.candidate-queue>header strong{font-size:11px}.candidate-queue>header small{color:#788b87;font-size:9px}.candidate-queue>div{max-height:205px;overflow:auto}.candidate-queue article{position:relative;min-height:55px;padding:9px 4px;display:grid;grid-template-columns:25px minmax(0,1fr) auto 24px;align-items:center;gap:8px;border-bottom:1px solid #edf2f1}.candidate-queue article>svg{width:17px;color:#4c817c}.candidate-queue article span strong,.candidate-queue article span small{display:block}.candidate-queue article span strong{overflow:hidden;text-overflow:ellipsis;white-space:nowrap;font-size:10px}.candidate-queue article span small{margin-top:3px;color:#849490;font-size:9px}.candidate-queue article>em{display:flex;align-items:center;gap:4px;color:#647b77;font-size:9px;font-style:normal}.candidate-queue article>em svg{width:13px}.candidate-queue article>em.completed{color:#227956}.candidate-queue article>em.failed{color:#b14954}.candidate-queue article>button{display:grid;place-items:center;background:none;color:#8da09d}.candidate-queue article>button svg{width:14px}.candidate-queue article>p{grid-column:2/-1;margin:3px 0 0;color:#b14954;font-size:9px}.candidate-queue>p{padding:26px 0;text-align:center;color:#83938f;font-size:10px}.assessment-run{width:calc(100% - 44px);height:43px;margin:15px 22px 20px}.assessment-results{background:#fff}.result-summary{display:flex;align-items:center;gap:18px}.result-summary span{color:#71847f;font-size:10px}.result-summary strong{margin-left:3px;color:#1b615b;font-size:15px}.assessment-table{overflow-x:auto}.assessment-table-head,.assessment-table>article{min-width:930px;display:grid;grid-template-columns:minmax(190px,1.25fr) 130px 95px 80px 80px 100px 110px;align-items:center}.assessment-table-head{min-height:42px;padding:0 20px;background:#f0f5f4;color:#617773;font-size:9px;font-weight:700}.assessment-table>article{min-height:68px;padding:0 20px;border-bottom:1px solid #e7edec}.assessment-table>article>span:first-child{display:flex;align-items:center;gap:12px}.assessment-table>article>span:first-child>b{color:#8ba09c;font:11px Consolas,monospace}.assessment-table>article strong,.assessment-table>article small{display:block}.assessment-table>article strong{font-size:11px}.assessment-table>article small{margin-top:3px;color:#83938f;font-size:9px}.assessment-table>article>span:nth-child(2){display:grid;grid-template-columns:1fr 34px;align-items:center;gap:6px}.assessment-table>article>span:nth-child(2)>i{height:5px;background:#e8efed}.assessment-table>article>span:nth-child(2)>i em{display:block;height:100%;background:#249c92}.assessment-table>article>span:nth-child(2)>strong{font-size:9px}.assessment-table>article>span:nth-child(n+3){font:600 11px Bahnschrift,Arial,sans-serif}.candidate-total{color:#116e68!important;font-size:19px!important}.assessment-table>article>span:last-child em{padding:5px 7px;font-size:9px;font-style:normal}.assessment-table>article>span:last-child em.pass{background:#e5f4eb;color:#247a57}.assessment-table>article>span:last-child em.review{background:#f0f2f2;color:#697b78}.assessment-empty{min-height:260px;display:flex;flex-direction:column;align-items:center;justify-content:center;color:#93a5a2}.assessment-empty svg{width:34px;height:34px}.assessment-empty h3{margin:12px 0 5px;color:#334f4b;font-size:16px}.assessment-empty p{margin:0;font-size:11px}.assessment-method{min-height:60px;padding:12px 20px;display:flex;align-items:center;gap:10px;background:#f7faf9;color:#657a76}.assessment-method>svg{width:19px;color:#307a74}.assessment-method p{flex:1;margin:0;font-size:10px;line-height:1.6}.assessment-method span{display:flex;align-items:center;gap:5px;font-size:9px}.assessment-method span svg{width:14px}
@media(max-width:1100px){.assessment-principles{grid-template-columns:1fr 1fr}.assessment-setup-grid{grid-template-columns:1fr}.assessment-target-panel,.assessment-upload-panel{min-height:0}}@media(max-width:760px){.assessment-principles{grid-template-columns:1fr}.assessment-principles>button{width:100%;justify-content:center}.batch-upload-zone{grid-template-columns:40px 1fr}.batch-upload-zone b{grid-column:1/-1;grid-row:3;margin-top:8px;text-align:center}.result-summary{width:100%;justify-content:space-between}}
</style>
