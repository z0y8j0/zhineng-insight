<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { storeToRefs } from 'pinia'
import { useRouter } from 'vue-router'
import { ElMessage } from 'element-plus'
import {
  Building2, Check, ChevronRight, CircleCheck, FileText, GraduationCap, LoaderCircle,
  EyeOff, FileCheck2, Mail, MapPin, Phone, Save, Scale, ShieldCheck, SlidersHorizontal,
  Target, Trash2, Upload, UserRound,
} from 'lucide-vue-next'
import { useAuthStore } from '@/stores/auth'
import { useWorkspaceStore, type UserProfile, type WorkspaceAudience } from '@/stores/workspace'
import { insightService } from '@/services/insightService'

const router = useRouter()
const auth = useAuthStore()
const workspace = useWorkspaceStore()
const { resume, resumeConfirmed, skills, education, experienceYears } = storeToRefs(workspace)
const draft = ref<UserProfile>({ ...workspace.profile })
const evaluationDraft = ref({ ...workspace.hrEvaluationSettings })
const loading = ref(false)
const error = ref('')

const isHr = computed(() => workspace.audience === 'hr')
const displayName = computed(() => isHr.value
  ? draft.value.companyName || draft.value.fullName || auth.user?.displayName || '企业账号'
  : draft.value.fullName || auth.user?.displayName || '用户')
const profileFields = computed(() => isHr.value
  ? [draft.value.fullName, draft.value.phone, draft.value.email, draft.value.city, draft.value.companyName, draft.value.jobTitle]
  : [draft.value.fullName, draft.value.phone, draft.value.email, draft.value.city, draft.value.education, draft.value.desiredRole])
const completeness = computed(() => Math.round(profileFields.value.filter(Boolean).length / profileFields.value.length * 100))
const resumeSkillNames = computed(() => resume.value?.skills.map(item => item.skill_name).slice(0, 8) || [])
const evaluationWeightTotal = computed(() => evaluationDraft.value.skillWeight + evaluationDraft.value.experienceWeight + evaluationDraft.value.educationWeight)

onMounted(() => {
  if (!draft.value.fullName) draft.value.fullName = auth.user?.displayName || ''
  if (!draft.value.education && education.value) draft.value.education = education.value
})

function selectAudience(value: WorkspaceAudience) {
  workspace.selectAudience(value)
}

function saveProfile() {
  workspace.updateProfile(draft.value)
  if (draft.value.education) education.value = draft.value.education
  ElMessage.success(isHr.value ? '企业与任职资料已保存' : '个人资料已保存')
}

function saveEvaluationSettings() {
  if (evaluationWeightTotal.value !== 100) {
    ElMessage.warning('技能、经验和学历权重之和必须等于 100%')
    return
  }
  workspace.updateHrEvaluationSettings(evaluationDraft.value)
  ElMessage.success('企业评估规则已保存')
}

async function uploadResume(event: Event) {
  const input = event.target as HTMLInputElement
  const file = input.files?.[0]
  if (!file) return
  loading.value = true
  error.value = ''
  resumeConfirmed.value = false
  try {
    const parsed = await insightService.uploadResume(file)
    resume.value = { ...parsed, fileName: file.name, uploadedAt: new Date().toISOString() }
    skills.value = parsed.skills.map(item => item.skill_name)
    education.value = parsed.education
    experienceYears.value = parsed.experienceYears
    if (parsed.education) draft.value.education = parsed.education
    ElMessage.success('简历解析完成，请确认能力信息')
  } catch (reason: any) {
    error.value = reason.message || '简历上传失败，请确认后端服务已启动'
  } finally {
    loading.value = false
    input.value = ''
  }
}

async function confirmResume() {
  if (!resume.value) return
  loading.value = true
  error.value = ''
  try {
    await insightService.confirmResume(resume.value.resumeId, {
      skills: skills.value,
      education: education.value,
      experienceYears: experienceYears.value,
      certificates: resume.value.certificates || [],
    })
    resumeConfirmed.value = true
    resume.value = { ...resume.value, confirmed: true }
    ElMessage.success('简历档案已确认，可直接用于能力诊断')
  } catch (reason: any) {
    error.value = reason.message || '确认失败'
  } finally {
    loading.value = false
  }
}

function removeResume() {
  workspace.clearResume()
  ElMessage.success('已从“我的”移除当前简历')
}

function formatDate(value?: string) {
  if (!value) return '本次会话'
  return new Intl.DateTimeFormat('zh-CN', { month: '2-digit', day: '2-digit', hour: '2-digit', minute: '2-digit' }).format(new Date(value))
}
</script>

<template>
  <div class="profile-hub">
    <section class="profile-identity-band">
      <div class="profile-avatar"><UserRound /></div>
      <div class="profile-identity-copy">
        <span class="section-code">ACCOUNT & CAREER PROFILE</span>
        <h1>{{ displayName }}</h1>
        <p>{{ isHr ? '企业人才洞察工作区' : '个人职业成长工作区' }} · 当前地区 {{ workspace.location || '全国' }}</p>
      </div>
      <div class="profile-completeness">
        <span>资料完整度</span><strong>{{ completeness }}%</strong>
        <i><b :style="{ width: `${completeness}%` }"></b></i>
      </div>
    </section>

    <section class="workspace-role-section">
      <header><div><span class="section-code">WORKSPACE MODE</span><h2>当前使用视角</h2><p>切换后，首页导航、内容重点和决策工具会同步调整。</p></div></header>
      <div class="workspace-role-switch" role="group" aria-label="切换使用视角">
        <button :class="{ active: !isHr }" @click="selectAudience('seeker')">
          <GraduationCap /><span><strong>学生 / 求职者</strong><small>关注岗位探索、能力差距与成长路径</small></span><CircleCheck />
        </button>
        <button :class="{ active: isHr }" @click="selectAudience('hr')">
          <Building2 /><span><strong>企业 HR</strong><small>关注岗位研究、人才评估与能力规划</small></span><CircleCheck />
        </button>
      </div>
    </section>

    <div class="profile-content-grid">
      <section class="panel profile-edit-panel">
        <header class="panel-head"><div><span class="section-code">BASIC INFORMATION</span><h2>{{ isHr ? '账号与任职信息' : '个人基本信息' }}</h2><p>用于完善职业画像与结果解释，不影响原始市场数据。</p></div></header>
        <form class="profile-form" @submit.prevent="saveProfile">
          <div class="profile-form-grid">
            <label><span>姓名 / 称呼</span><div><UserRound /><input v-model.trim="draft.fullName" maxlength="30" placeholder="请输入姓名" /></div></label>
            <label><span>所在城市</span><div><MapPin /><input v-model.trim="draft.city" maxlength="30" placeholder="例如：杭州" /></div></label>
            <label><span>手机号码</span><div><Phone /><input v-model.trim="draft.phone" maxlength="20" placeholder="用于账号联系" /></div></label>
            <label><span>电子邮箱</span><div><Mail /><input v-model.trim="draft.email" maxlength="80" placeholder="name@example.com" /></div></label>
          </div>

          <template v-if="!isHr">
            <div class="profile-form-grid">
              <label><span>当前状态</span><select v-model="draft.careerStatus"><option value="">请选择</option><option>在校学生</option><option>应届求职</option><option>在职看机会</option><option>转岗准备中</option></select></label>
              <label><span>最高学历</span><select v-model="draft.education"><option value="">请选择</option><option>大专</option><option>本科</option><option>硕士</option><option>博士</option></select></label>
              <label><span>学校</span><input v-model.trim="draft.school" maxlength="50" placeholder="请输入学校名称" /></label>
              <label><span>专业</span><input v-model.trim="draft.major" maxlength="50" placeholder="请输入专业名称" /></label>
              <label><span>毕业年份</span><input v-model.trim="draft.graduationYear" maxlength="4" inputmode="numeric" placeholder="例如：2027" /></label>
              <label><span>意向岗位</span><input v-model.trim="draft.desiredRole" maxlength="50" placeholder="例如：前端开发工程师" /></label>
            </div>
          </template>
          <template v-else>
            <div class="profile-form-grid">
              <label><span>企业名称</span><input v-model.trim="draft.companyName" maxlength="60" placeholder="请输入企业名称" /></label>
              <label><span>当前职务</span><input v-model.trim="draft.jobTitle" maxlength="40" placeholder="例如：招聘经理" /></label>
              <label><span>所属行业</span><input v-model.trim="draft.industry" maxlength="40" placeholder="例如：智能制造" /></label>
              <label><span>企业规模</span><select v-model="draft.companySize"><option value="">请选择</option><option>1-49 人</option><option>50-199 人</option><option>200-999 人</option><option>1000 人以上</option></select></label>
            </div>
          </template>

          <footer><span><ShieldCheck />资料按当前账号保存在本机，7 天无操作后自动清理。</span><button class="primary-btn" type="submit"><Save :size="16" />保存资料</button></footer>
        </form>
      </section>

      <section v-if="!isHr" class="panel resume-vault-panel">
        <header class="panel-head"><div><span class="section-code">MY RESUME</span><h2>我的简历</h2><p>上传一次，可在能力诊断中直接选用。</p></div></header>
        <template v-if="resume">
          <div class="resume-file-head">
            <span><FileText /></span>
            <div><strong>{{ resume.fileName || '已解析简历' }}</strong><small>{{ formatDate(resume.uploadedAt) }} 上传 · {{ resume.skills.length }} 项能力</small></div>
            <em :class="{ confirmed: resumeConfirmed }"><CircleCheck />{{ resumeConfirmed ? '已确认' : '待确认' }}</em>
          </div>
          <dl class="resume-facts">
            <div><dt>学历</dt><dd>{{ education || '未识别' }}</dd></div>
            <div><dt>经验</dt><dd>{{ experienceYears === undefined ? '未识别' : `${experienceYears} 年` }}</dd></div>
            <div><dt>证书</dt><dd>{{ resume.certificates?.length || 0 }} 项</dd></div>
          </dl>
          <div class="resume-skill-preview"><span v-for="skill in resumeSkillNames" :key="skill">{{ skill }}</span><small v-if="resume.skills.length > 8">+{{ resume.skills.length - 8 }}</small></div>
          <p v-if="resume.warnings?.length" class="resume-warning">{{ resume.warnings.join(' ') }}</p>
          <div class="resume-actions">
            <button v-if="!resumeConfirmed" class="primary-btn" :disabled="loading" @click="confirmResume"><LoaderCircle v-if="loading" class="spin" /><Check v-else />确认解析结果</button>
            <button class="secondary-btn" @click="router.push('/matching?resume=mine')"><Target />用于能力诊断<ChevronRight /></button>
            <label class="secondary-btn resume-replace"><input type="file" accept=".pdf,.docx,.txt" @change="uploadResume" /><Upload />替换简历</label>
            <button class="icon-btn resume-remove" title="移除简历" aria-label="移除简历" @click="removeResume"><Trash2 /></button>
          </div>
        </template>
        <label v-else class="profile-resume-upload">
          <input type="file" accept=".pdf,.docx,.txt" @change="uploadResume" />
          <span><Upload v-if="!loading" /><LoaderCircle v-else class="spin" /></span>
          <strong>{{ loading ? '正在解析简历' : '上传你的常用简历' }}</strong>
          <p>支持 PDF、DOCX、TXT，最大 10 MB</p>
          <b>选择文件</b>
        </label>
        <p v-if="error" class="error-text profile-resume-error">{{ error }}</p>
      </section>

      <section v-else class="panel evaluation-policy-panel">
        <header class="panel-head"><div><span class="section-code">ASSESSMENT POLICY</span><h2>人才评估规则</h2><p>统一评分口径，减少不同招聘人员的主观差异。</p></div></header>
        <div class="policy-score-preview"><span><Scale /></span><div><small>当前合格线</small><strong>{{ evaluationDraft.passThreshold }} 分</strong><p>候选人按同一岗位基准排序，原始证据可回查。</p></div></div>
        <div class="policy-sliders">
          <label><span>岗位能力匹配 <b>{{ evaluationDraft.skillWeight }}%</b></span><input v-model.number="evaluationDraft.skillWeight" type="range" min="40" max="90" step="5" /></label>
          <label><span>相关经验 <b>{{ evaluationDraft.experienceWeight }}%</b></span><input v-model.number="evaluationDraft.experienceWeight" type="range" min="0" max="40" step="5" /></label>
          <label><span>学历门槛 <b>{{ evaluationDraft.educationWeight }}%</b></span><input v-model.number="evaluationDraft.educationWeight" type="range" min="0" max="30" step="5" /></label>
          <label><span>进入人工复核的合格线 <b>{{ evaluationDraft.passThreshold }} 分</b></span><input v-model.number="evaluationDraft.passThreshold" type="range" min="50" max="90" step="5" /></label>
        </div>
        <div class="policy-weight-total" :class="{ invalid: evaluationWeightTotal !== 100 }"><span><SlidersHorizontal />评分权重合计</span><strong>{{ evaluationWeightTotal }}%</strong><small>{{ evaluationWeightTotal === 100 ? '权重配置有效' : '请调整至 100%' }}</small></div>
        <div class="policy-toggles">
          <label><input v-model="evaluationDraft.blindReview" type="checkbox" /><span><EyeOff /><strong>匿名评审</strong><small>排名阶段隐藏姓名与联系方式，仅显示候选编号。</small></span></label>
          <label><input v-model="evaluationDraft.evidenceOnly" type="checkbox" /><span><FileCheck2 /><strong>仅采用可追溯证据</strong><small>无法从简历和岗位数据验证的信息不进入总分。</small></span></label>
        </div>
        <p class="policy-boundary"><ShieldCheck />性格、性别、年龄等非岗位胜任证据默认不进入企业筛选分，避免以主观印象替代岗位标准。</p>
        <footer class="policy-actions"><button class="secondary-btn" @click="router.push('/talent-assessment')"><Target />进入简历评估</button><button class="primary-btn" :disabled="evaluationWeightTotal !== 100" @click="saveEvaluationSettings"><Save />保存评估规则</button></footer>
      </section>
    </div>
  </div>
</template>

<style scoped>
.profile-hub{display:grid;gap:20px}.profile-identity-band{min-height:152px;padding:28px 32px;display:flex;align-items:center;gap:20px;background:#153f3b;color:#fff;box-shadow:0 10px 30px rgba(18,58,54,.12)}
.profile-avatar{width:68px;height:68px;display:grid;place-items:center;border:1px solid rgba(255,255,255,.24);background:#23605a}.profile-avatar svg{width:30px;height:30px;color:#70d8cf}.profile-identity-copy{min-width:0;flex:1}.profile-identity-copy .section-code{color:#70cfc7}.profile-identity-copy h1{margin:6px 0 5px;font-size:28px}.profile-identity-copy p{margin:0;color:#bed3cf;font-size:14px}.profile-completeness{width:210px;display:grid;grid-template-columns:1fr auto;align-items:end;gap:6px 12px}.profile-completeness span{color:#b5ceca;font-size:12px}.profile-completeness strong{font:700 24px Bahnschrift,Arial,sans-serif}.profile-completeness i{grid-column:1/-1;height:5px;background:rgba(255,255,255,.14);overflow:hidden}.profile-completeness b{display:block;height:100%;background:#52c9bf}
.workspace-role-section{padding:22px 26px;background:#eef5f3}.workspace-role-section>header h2{margin:4px 0;font-size:20px}.workspace-role-section>header p{margin:0;color:#657b77;font-size:13px}.workspace-role-switch{margin-top:18px;display:grid;grid-template-columns:1fr 1fr;gap:12px}.workspace-role-switch button{min-height:76px;padding:14px 16px;display:grid;grid-template-columns:32px 1fr 18px;align-items:center;gap:12px;text-align:left;border:1px solid #cbdad7;background:#f9fbfa;color:#31514e}.workspace-role-switch button>svg:first-child{color:#5d7b77}.workspace-role-switch button>svg:last-child{color:#a9bbb8}.workspace-role-switch button span,.workspace-role-switch button strong,.workspace-role-switch button small{display:block}.workspace-role-switch button strong{font-size:15px}.workspace-role-switch button small{margin-top:5px;color:#738985;font-size:12px}.workspace-role-switch button.active{border-color:#42aaa2;background:#fff;box-shadow:0 8px 24px rgba(25,83,78,.09),inset 3px 0 0 #20a69e}.workspace-role-switch button.active>svg{color:#168d86}
.profile-content-grid{display:grid;grid-template-columns:minmax(0,1.55fr) minmax(340px,.85fr);gap:20px;align-items:start}.profile-edit-panel,.resume-vault-panel{background:#fff}.profile-form{padding:24px}.profile-form-grid{display:grid;grid-template-columns:1fr 1fr;gap:17px 18px;margin-bottom:20px;padding-bottom:20px;border-bottom:1px solid #e5ecea}.profile-form-grid:last-of-type{margin-bottom:0;border-bottom:0}.profile-form label{display:grid;gap:7px;color:#405a56;font-size:12px;font-weight:700}.profile-form label>div{height:43px;display:flex;align-items:center;gap:8px;padding:0 11px;border:1px solid #cad8d5;background:#fff}.profile-form label>div:focus-within{border-color:#299e96;box-shadow:0 0 0 3px rgba(41,158,150,.08)}.profile-form label svg{width:16px;color:#78918d}.profile-form input,.profile-form select{width:100%;height:43px;padding:0 11px;border:1px solid #cad8d5;outline:0;background:#fff;color:#233d3a;font-size:14px}.profile-form label>div input{height:100%;padding:0;border:0}.profile-form input:focus,.profile-form select:focus{border-color:#299e96;box-shadow:0 0 0 3px rgba(41,158,150,.08)}.profile-form footer{padding-top:18px;display:flex;align-items:center;justify-content:space-between;gap:16px;border-top:1px solid #e5ecea}.profile-form footer span{display:flex;align-items:center;gap:6px;color:#718682;font-size:11px}.profile-form footer svg{color:#43837d}
.resume-vault-panel{min-height:490px}.resume-file-head{padding:24px 22px 18px;display:grid;grid-template-columns:44px 1fr auto;align-items:center;gap:12px}.resume-file-head>span{width:44px;height:48px;display:grid;place-items:center;background:#e7f4f1;color:#198b84}.resume-file-head strong,.resume-file-head small{display:block}.resume-file-head strong{max-width:190px;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;font-size:14px}.resume-file-head small{margin-top:4px;color:#788a87;font-size:10px}.resume-file-head em{display:flex;align-items:center;gap:4px;padding:5px 7px;background:#fff3df;color:#98661e;font-size:10px;font-style:normal}.resume-file-head em.confirmed{background:#e7f5ed;color:#277a59}.resume-file-head em svg{width:13px;height:13px}.resume-facts{margin:0 22px;padding:14px 0;display:grid;grid-template-columns:repeat(3,1fr);border-top:1px solid #e4ecea;border-bottom:1px solid #e4ecea}.resume-facts div{padding:0 10px;border-right:1px solid #e4ecea}.resume-facts div:last-child{border-right:0}.resume-facts dt{color:#7a8e8a;font-size:10px}.resume-facts dd{margin:5px 0 0;color:#294d49;font-weight:700}.resume-skill-preview{padding:18px 22px 8px;display:flex;flex-wrap:wrap;gap:6px}.resume-skill-preview span,.resume-skill-preview small{padding:5px 7px;background:#edf5f3;color:#356c67;font-size:11px}.resume-warning{margin:10px 22px 0;padding:9px 10px;background:#fff6e8;color:#8b6426;font-size:11px;line-height:1.6}.resume-actions{padding:20px 22px;display:flex;align-items:center;flex-wrap:wrap;gap:8px}.resume-actions .primary-btn,.resume-actions .secondary-btn{height:38px}.resume-actions svg{width:15px;height:15px}.resume-actions .secondary-btn svg:last-child{width:13px}.resume-replace{position:relative;cursor:pointer}.resume-replace input,.profile-resume-upload input{position:absolute;inset:0;opacity:0;cursor:pointer}.resume-remove{margin-left:auto;color:#9d4d55}.profile-resume-upload{position:relative;min-height:350px;margin:22px;display:flex;flex-direction:column;align-items:center;justify-content:center;border:1px dashed #94b5b0;background:#f6faf9;text-align:center;cursor:pointer}.profile-resume-upload:hover{border-color:#279f97;background:#eef8f6}.profile-resume-upload>span{width:52px;height:52px;display:grid;place-items:center;background:#dff1ee;color:#148b84}.profile-resume-upload svg{width:24px;height:24px}.profile-resume-upload strong{margin-top:16px;font-size:16px}.profile-resume-upload p{margin:7px 0 14px;color:#718581;font-size:12px}.profile-resume-upload b{padding:8px 14px;background:#176b65;color:#fff;font-size:12px}.profile-resume-error{margin:0 22px 22px}
.evaluation-policy-panel{min-height:560px}.policy-score-preview{margin:22px 22px 0;padding:16px;display:flex;align-items:center;gap:13px;background:#eaf5f2}.policy-score-preview>span{width:46px;height:46px;display:grid;place-items:center;background:#176d67;color:#fff}.policy-score-preview svg{width:23px}.policy-score-preview small,.policy-score-preview strong{display:block}.policy-score-preview small{color:#55736f;font-size:10px}.policy-score-preview strong{margin-top:3px;font-size:22px}.policy-score-preview p{margin:4px 0 0;color:#718580;font-size:10px}.policy-sliders{padding:20px 22px 10px;display:grid;gap:15px}.policy-sliders label{display:grid;gap:7px}.policy-sliders label span{display:flex;justify-content:space-between;color:#425b58;font-size:11px;font-weight:700}.policy-sliders label b{color:#126f69}.policy-sliders input{width:100%;accent-color:#16958d}.policy-weight-total{margin:4px 22px 14px;padding:10px 12px;display:grid;grid-template-columns:1fr auto;align-items:center;gap:2px 8px;background:#edf6f3;color:#2f615c}.policy-weight-total span{display:flex;align-items:center;gap:6px;font-size:11px}.policy-weight-total svg{width:14px}.policy-weight-total strong{font-size:16px}.policy-weight-total small{grid-column:1/-1;color:#67817d;font-size:9px}.policy-weight-total.invalid{background:#fff2e4;color:#975f12}.policy-toggles{padding:0 22px;display:grid;gap:8px}.policy-toggles>label{padding:11px 12px;display:flex;align-items:flex-start;gap:9px;background:#f6f9f8;cursor:pointer}.policy-toggles input{margin-top:4px;accent-color:#168f87}.policy-toggles label span,.policy-toggles strong,.policy-toggles small{display:block}.policy-toggles span{position:relative;padding-left:24px}.policy-toggles svg{position:absolute;left:0;top:0;width:16px;color:#397973}.policy-toggles strong{font-size:11px}.policy-toggles small{margin-top:3px;color:#788985;font-size:9px;line-height:1.5}.policy-boundary{margin:14px 22px 0;padding:10px 11px;display:flex;gap:7px;background:#fff6e9;color:#835f29;font-size:10px;line-height:1.55}.policy-boundary svg{width:15px;flex:none}.policy-actions{padding:18px 22px;display:flex;justify-content:flex-end;gap:8px}.policy-actions svg{width:15px}.policy-actions .primary-btn,.policy-actions .secondary-btn{height:38px}
@media(max-width:1100px){.profile-content-grid{grid-template-columns:1fr}.resume-vault-panel{min-height:0}}@media(max-width:760px){.profile-identity-band{align-items:flex-start;flex-wrap:wrap;padding:22px}.profile-completeness{width:100%}.workspace-role-switch,.profile-form-grid{grid-template-columns:1fr}.profile-form footer{align-items:flex-start;flex-direction:column}.profile-form footer .primary-btn{width:100%}}
</style>
