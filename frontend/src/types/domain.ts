export interface ApiEnvelope<T> { code: number; message: string; data: T; requestId?: string }

export type EntityType = 'job' | 'posting' | 'skill' | 'certificate' | 'course' | 'major' | 'standard' | 'requirement' | 'report' | 'signal' | 'topic' | 'snapshot'
export interface GraphNode { id: string; name: string; type: EntityType; level?: string; value?: number; properties?: Record<string, unknown> }
export interface GraphEdge { id: string; source: string; target: string; relation: string; weight?: number; tier?: string }
export interface GraphFilterOption { value: string; label: string; count?: number }
export interface GraphFilterOptions {
  viewModes: GraphFilterOption[]
  techStacks: GraphFilterOption[]
  skillTiers: GraphFilterOption[]
  seniorityLevels: GraphFilterOption[]
  entityTypes: GraphFilterOption[]
  method: { techStack: string; skillTier: string; seniority: string }
}
export interface GraphData {
  viewMode?: 'role' | 'stack' | 'entity'
  nodes: GraphNode[]
  edges: GraphEdge[]
  totalNodes: number
  totalEdges: number
  truncated: boolean
  appliedFilters?: Record<string, string>
  statistics?: { roleCount: number; skillCount: number; relationCount: number; typeCounts?: Record<string, number> }
}

export interface DashboardSummary {
  jobCount: number; postingCount: number; skillCount: number; relationCount: number; nodeCount: number
  datasetCount: number; pendingReviewCount: number; reportCount: number; updatedAt: string; governanceVersion: string
}

export interface JobSkill { id: string; name: string; weight: number; confidence?: string; sourceCount?: number; evidenceCount?: number; evidence?: string; urls?: string }
export interface JobCityMetric {
  city: string; postingCount: number; share: number; salaryMedian?: number
  salaryRangeMin?: number; salaryRangeMax?: number; salarySampleCount?: number
}
export interface JobSalaryBucket { label: string; count: number; share: number }
export interface JobSummary {
  id: string; name: string; field: string; postingCount: number; sourceCount: number; firstSeen: string; lastSeen: string; skills: JobSkill[]
  trendLabel?: string; trendDirection?: 'up'|'down'|'stable'|'new'|'insufficient'; trendChangePp?: number; trendSamples?: number
  discoveryType?: string; discoveryTitle?: string; publishedAt?: string
  marketScope?: string; topCities?: JobCityMetric[]; locationCount?: number
  salaryMedian?: number; salaryRangeMin?: number; salaryRangeMax?: number; salarySampleCount?: number
}
export interface JobDetail extends JobSummary {
  categories?: string; industries?: string; aliases?: string[]; postings: Array<Record<string, string>>
  cityMetrics?: JobCityMetric[]; salaryBuckets?: JobSalaryBucket[]
  assets?: Record<string,Array<{id:string;name:string}>>
}
export interface JobLocationOption { value: string; label: string; postingCount: number; roleCount: number }
export interface PageData<T> { items: T[]; page: number; pageSize: number; total: number }
export interface JobFilterOption { value: string; label: string; count: number }
export interface JobFilterOptions {
  fields: JobFilterOption[]; skills: JobFilterOption[]; trends: JobFilterOption[]
  postingBuckets: JobFilterOption[]; sourceCounts: JobFilterOption[]
  lastSeenBuckets: JobFilterOption[]; sorts: JobFilterOption[]
}

export interface TrendPoint { period: string; value: number; sampleSize: number; estimated?: boolean }
export interface SkillTrend { skill: string; points: TrendPoint[] }
export interface EvolutionData { series: SkillTrend[]; events: Array<Record<string, any>>; warning: string; continuityNote?: string; estimatedPointCount?: number; seriesLimit?: number; availableSeries?: number; availablePeriods?: number }

export type ForecastScenario = 'conservative' | 'baseline' | 'growth'
export interface ForecastPoint { period: string; value: number; lower: number; upper: number; observed?: boolean }
export interface OccupationForecast {
  roleId: string; roleName: string; industry: string; currentIndex: number; changeRate: number
  confidence: number; sampleSize: number; points: ForecastPoint[]
}
export interface SkillForecast {
  skillId: string; skill: string; roleId: string; roleName: string; currentDemand: number
  futureDemand: number; changePp: number; confidence: number; drivers: string[]; points: ForecastPoint[]
}
export interface EmergingRoleSignal {
  id: string; name: string; industry: string; signalStrength: number; confidence: number
  expectedWindow: string; stage: 'early' | 'forming' | 'accelerating'; coreSkills: string[]; evidenceCount: number; rationale: string
}
export interface IndustryPulse { name: string; heat: number; change: number; roleCount: number }
export interface SkillPulse { name: string; heat: number; change: number; roleCount: number }
export interface ForecastOverview {
  generatedAt: string; horizon: number; scenario: ForecastScenario; source: 'model' | 'prototype'
  modelVersion: string; trainingWindow: string; occupations: OccupationForecast[]; skills: SkillForecast[]
  emergingRoles: EmergingRoleSignal[]; industries: IndustryPulse[]; hotSkills: SkillPulse[]; notice: string
}

export interface AgentSessionSummary { id: string; title: string; createdAt: string; updatedAt: string; messageCount: number; lastMessage: string }
export interface AgentHistoryMessage { id: string; role: 'user' | 'assistant'; content: string; evidence?: Array<Record<string, any>>; createdAt: string }

export interface SkillGap { skillId: string; skill: string; status: 'matched' | 'partial' | 'missing'; level: string; importance: number; jobEvidence?: string; sourceUrls?: string[] }
export interface MatchResult { reportId: string; roleId: string; roleName: string; score: number; skillScore: number; dimensions: Array<{name:string;weight:number;score:number}>; gaps: SkillGap[]; notice: string }
export interface ReportContext {
  graphSummary: { roleId:string; roleName:string; nodeCount:number; relationCount:number; skills:Array<{id:string;name:string;level:string;weight:number}> }
  evolutionSummary: { granularity:string; seriesCount:number; events:Array<{skillId:string;skill:string;period:string;changePp:number;sampleSize:number}>; warning:string }
}
export interface LearningStage { stage: number; name: string; duration: string; skills: string[]; prerequisites?: string[]; courses?: string[]; certificates?: string[]; outcome: string }
export interface ResumeResult { taskId: string; resumeId: string; skills: Array<{skill_id:string;skill_name:string;evidence:string;confidence:number}>; education: string; experienceYears?: number; certificates: string[]; warnings: string[]; ocr?: {engine:string;language:string;pages:number}; confirmed?: boolean; fileName?: string; uploadedAt?: string }

export interface DatasetItem { id: string; name: string; category: string; records: number; version: string; boundary: string; path: string; sha256?: string; syncStatus?: string; syncResult?: Record<string,any>; updatedAt?: string }
export interface DatasetRevision { id:string; fileName:string; path:string; records:number; version:string; sha256:string; syncStatus:string; syncResult:Record<string,any>; createdAt:string }
export interface ReviewItem { id: string; roleId: string; roleName: string; candidateType: string; status: string; definition: Record<string, any>; evidence: Array<Record<string, any>> }
