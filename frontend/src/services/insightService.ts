import { apiClient } from '@/api/client'
import { createPreviewForecast, previewDashboard, previewJobs, previewLocations } from '@/demo/productPreview'
import { DEMO_ACCESS_TOKEN, readAuthSession } from '@/stores/auth'
import type { AgentHistoryMessage, AgentSessionSummary, DashboardSummary, DatasetItem, DatasetRevision, EvolutionData, ForecastOverview, ForecastScenario, GraphData, GraphFilterOptions, JobDetail, JobFilterOptions, JobLocationOption, JobSalaryBucket, JobSummary, LearningStage, MatchResult, PageData, ReportContext, ResumeResult, ReviewItem } from '@/types/domain'

const data = <T>(request: Promise<any>): Promise<T> => request.then(response => response.data.data)
const isPreview = () => readAuthSession()?.accessToken === DEMO_ACCESS_TOKEN

function previewJobPage(params: Record<string, string | number> = {}): PageData<JobSummary> {
  const keyword = String(params.keyword || '').trim().toLowerCase()
  const field = String(params.field || '')
  const location = String(params.location || '').trim()
  const page = Math.max(1, Number(params.page || 1))
  const pageSize = Math.max(1, Number(params.pageSize || 20))
  const sort = String(params.sort || 'posting_desc')
  const filtered = previewJobs
    .filter(item => (!keyword || `${item.name} ${item.field} ${item.skills.map(skill => skill.name).join(' ')}`.toLowerCase().includes(keyword)) && (!field || item.field === field))
    .filter(item => !location || item.topCities?.some(city => city.city === location))
    .map(item => {
      if (!location) return { ...item, marketScope: '全国' }
      const city = item.topCities?.find(metric => metric.city === location)
      return {
        ...item, marketScope: location, postingCount: city?.postingCount || 0,
        locationCount: 1, topCities: city ? [city] : [], salaryMedian: city?.salaryMedian,
        salaryRangeMin: city?.salaryRangeMin, salaryRangeMax: city?.salaryRangeMax,
        salarySampleCount: city?.salarySampleCount,
      }
    })
  const sorted = [...filtered].sort((a, b) => {
    if (sort === 'name_asc') return a.name.localeCompare(b.name, 'zh-CN')
    if (sort === 'last_seen_desc') return String(b.lastSeen || '').localeCompare(String(a.lastSeen || ''))
    if (sort === 'trend_change_desc') return Number(b.trendChangePp || 0) - Number(a.trendChangePp || 0)
    return b.postingCount - a.postingCount
  })
  return { items: sorted.slice((page - 1) * pageSize, page * pageSize), page, pageSize, total: sorted.length }
}

function previewSalaryBuckets(job: JobSummary, location = ''): JobSalaryBucket[] {
  const city = location ? job.topCities?.find(item => item.city === location) : undefined
  if (location && !city) return []
  const median = city?.salaryMedian || job.salaryMedian || 18000
  const sampleCount = city?.salarySampleCount || job.salarySampleCount || 0
  const shares = median >= 22000 ? [.04, .11, .24, .38, .23] : median >= 19000 ? [.07, .17, .29, .34, .13] : [.12, .26, .34, .22, .06]
  const labels = ['10K 以下', '10K–15K', '15K–20K', '20K–30K', '30K 以上']
  return labels.map((label, index) => ({ label, count: Math.round(sampleCount * shares[index]), share: shares[index] }))
}

function previewJobDetail(id: string, location = ''): JobDetail {
  const source = previewJobs.find(item => item.id === id) || previewJobs[0]
  const city = location ? source.topCities?.find(item => item.city === location) : undefined
  const scoped = !location ? { ...source, marketScope: '全国' } : {
    ...source, marketScope: location, postingCount: city?.postingCount || 0, locationCount: city ? 1 : 0,
    topCities: city ? [city] : [], salaryMedian: city?.salaryMedian, salaryRangeMin: city?.salaryRangeMin,
    salaryRangeMax: city?.salaryRangeMax, salarySampleCount: city?.salarySampleCount,
  }
  return {
    ...scoped, postings: [], aliases: [], assets: {}, cityMetrics: source.topCities || [],
    salaryBuckets: previewSalaryBuckets(source, location),
  }
}

const previewJobFilters: JobFilterOptions = {
  fields: Array.from(new Set(previewJobs.map(item => item.field))).map(value => ({ value, label: value, count: previewJobs.filter(item => item.field === value).length })),
  skills: Array.from(new Set(previewJobs.flatMap(item => item.skills.map(skill => skill.name)))).map(value => ({ value, label: value, count: previewJobs.filter(item => item.skills.some(skill => skill.name === value)).length })),
  trends: [], postingBuckets: [], sourceCounts: [], lastSeenBuckets: [],
  sorts: [
    { value: 'posting_desc', label: '招聘证据最多', count: previewJobs.length },
    { value: 'last_seen_desc', label: '最近活跃优先', count: previewJobs.length },
    { value: 'trend_change_desc', label: '趋势变化最大', count: previewJobs.length },
    { value: 'name_asc', label: '岗位名称升序', count: previewJobs.length },
  ],
}

export const insightService = {
  getDashboard: (): Promise<DashboardSummary> => isPreview() ? Promise.resolve(previewDashboard) : data(apiClient.get('/overview')),
  getJobs: (params: Record<string, string | number> = {}): Promise<PageData<JobSummary>> => isPreview() ? Promise.resolve(previewJobPage(params)) : data(apiClient.get('/jobs', { params })),
  getJobLocations: (): Promise<JobLocationOption[]> => isPreview() ? Promise.resolve(previewLocations) : data(apiClient.get('/jobs/locations')),
  getJobFilters: (): Promise<JobFilterOptions> => isPreview() ? Promise.resolve(previewJobFilters) : data(apiClient.get('/jobs/filters')),
  getJob: (id: string, location = ''): Promise<JobDetail> => isPreview()
    ? Promise.resolve(previewJobDetail(id, location))
    : data(apiClient.get(`/jobs/${id}`, { params: location ? { location } : {} })),
  getGraph: (params: Record<string, string | number> = {}): Promise<GraphData> => data(apiClient.get('/graph', { params })),
  getGraphNode: (id: string): Promise<{id:string;type:string;properties:Record<string,any>}> => data(apiClient.get(`/graph/nodes/${id}`)),
  getGraphFilters: (): Promise<GraphFilterOptions> => data(apiClient.get('/graph/filters')),
  getTrends: (roleId: string, granularity = 'year'): Promise<EvolutionData> => data(apiClient.get('/evolution/trends', { params: { roleId, granularity } })),
  getForecastOverview: (horizon = 3, scenario: ForecastScenario = 'baseline'): Promise<ForecastOverview> => {
    if (isPreview()) return Promise.resolve(createPreviewForecast(horizon, scenario))
    return data<ForecastOverview>(apiClient.get('/forecasts/overview', { params: { horizon, scenario } }))
      .catch(() => createPreviewForecast(horizon, scenario))
  },
  downloadEvolutionReport: async (roleId: string): Promise<Blob> => {
    const response = await apiClient.get('/evolution/report', { params: { roleId, format: 'pdf' }, responseType: 'blob' })
    return response.data
  },
  getAgentSessions: (limit = 50): Promise<{items: AgentSessionSummary[]; total: number}> => data(apiClient.get('/agent/sessions', { params: { limit } })),
  getAgentSession: (id: string): Promise<AgentSessionSummary & {messages: AgentHistoryMessage[]}> => data(apiClient.get(`/agent/sessions/${id}`)),
  deleteAgentSession: (id: string) => data(apiClient.delete(`/agent/sessions/${id}`)),
  uploadResume: async (file: File): Promise<ResumeResult> => {
    const body = new FormData(); body.append('file', file)
    const task = await data<{taskId:string}>(apiClient.post('/resumes', body))
    for (let attempt = 0; attempt < 240; attempt += 1) {
      const state = await data<{status:string;progress:number;result?:Omit<ResumeResult,'taskId'>;error?:string}>(apiClient.get(`/tasks/${task.taskId}`))
      if (state.status === 'completed' && state.result) return { taskId: task.taskId, ...state.result }
      if (state.status === 'failed') throw new Error(state.error || '简历解析失败')
      await new Promise(resolve => window.setTimeout(resolve, 500))
    }
    throw new Error('简历解析超时，请稍后重试')
  },
  confirmResume: (resumeId: string, payload: Record<string, any>) => data(apiClient.put(`/resumes/${resumeId}/confirmation`, payload)),
  matchSkills: (payload: Record<string, any>): Promise<MatchResult> => data(apiClient.post('/matching/manual', payload)),
  recommendRoles: (skills: string[]): Promise<{items:Array<{roleId:string;roleName:string;score:number;topGaps:string[]}>}> => data(apiClient.post('/matching/recommendations', { skills, limit: 8 })),
  getLearningPath: (reportId: string): Promise<{id:string;reportId:string;stages:LearningStage[]}> => data(apiClient.post('/learning-paths', null, { params: { reportId } })),
  getReport: (reportId: string): Promise<MatchResult & ReportContext & {id:string}> => data(apiClient.get(`/reports/${reportId}`, { params: { format: 'json' } })),
  reportUrl: (reportId: string, format: 'pdf' | 'csv' | 'json') => `${apiClient.defaults.baseURL}/reports/${reportId}?format=${format}`,
  getDatasets: (page = 1, pageSize = 20): Promise<PageData<DatasetItem>> => data(apiClient.get('/datasets', { params: { page, pageSize } })),
  createDataset: (body: FormData): Promise<DatasetItem> => data(apiClient.post('/datasets', body)),
  updateDataset: (id: string, body: FormData): Promise<DatasetItem> => data(apiClient.put(`/datasets/${id}`, body)),
  syncDataset: (id: string): Promise<DatasetItem> => data(apiClient.post(`/datasets/${id}/sync`)),
  getDatasetRevisions: (id: string): Promise<DatasetRevision[]> => data(apiClient.get(`/datasets/${id}/revisions`)),
  getReviews: (status = 'pending'): Promise<ReviewItem[]> => data(apiClient.get('/reviews', { params: { status } })),
  review: (id: string, payload: Record<string, any>) => data(apiClient.patch(`/reviews/${id}`, payload)),
  getVersions: (): Promise<{items:Array<Record<string, any>>;total:number}> => data(apiClient.get('/admin/versions')),
  publishVersion: (id: string) => data(apiClient.post(`/admin/versions/${id}/publish`)),
  unpublishVersion: (id: string) => data(apiClient.post(`/admin/versions/${id}/unpublish`)),
  createVersionDraft: (id: string): Promise<{draftId:string;roleId:string;roleName:string;created:boolean}> => data(apiClient.post(`/admin/versions/${id}/draft`)),
  getQuality: (): Promise<any> => data(apiClient.get('/quality/summary')),
  downloadQualityReport: async (format: 'pdf' | 'csv' | 'json'): Promise<Blob> => {
    const response = await apiClient.get('/quality/report', { params: { format }, responseType: 'blob' })
    return response.data
  },
  health: (): Promise<any> => data(apiClient.get('/health')),
}
