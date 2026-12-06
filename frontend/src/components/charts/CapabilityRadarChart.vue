<script setup lang="ts">
import { computed } from 'vue'
import VChart from 'vue-echarts'
import { use } from 'echarts/core'
import { RadarChart } from 'echarts/charts'
import { LegendComponent, RadarComponent, TooltipComponent } from 'echarts/components'
import { CanvasRenderer } from 'echarts/renderers'
import type { MatchResult } from '@/types/domain'
import type { WorkStyleAssessment } from '@/stores/workspace'

use([RadarChart, RadarComponent, LegendComponent, TooltipComponent, CanvasRenderer])

const props = defineProps<{ result: MatchResult; workStyle: WorkStyleAssessment }>()

const importantSkills = computed(() => [...props.result.gaps].sort((a, b) => b.importance - a.importance).slice(0, 6))
const dimensionMap = computed(() => new Map(props.result.dimensions.map(item => [item.name, item.score])))
const workStyleScore = computed(() => Math.round(Object.values(props.workStyle).reduce((sum, value) => sum + Number(value), 0) / 4))
const softSkillEvidence = computed(() => props.result.gaps.filter(gap => /沟通|协作|团队|责任|抗压|适应|主动|创新/.test(gap.skill)))
const workStyleTarget = computed(() => softSkillEvidence.value.length
  ? Math.round(softSkillEvidence.value.reduce((sum, gap) => sum + gap.importance, 0) / softSkillEvidence.value.length)
  : 0)

function shortLabel(value: string) {
  return value.length > 8 ? `${value.slice(0, 7)}…` : value
}

const axes = computed(() => [
  ...importantSkills.value.map(gap => ({
    name: shortLabel(gap.skill),
    target: Math.round(gap.importance),
    current: gap.status === 'matched' ? 100 : gap.status === 'partial' ? Math.round(gap.importance * .6) : 0,
  })),
  { name: '经验', target: 100, current: Math.round(dimensionMap.value.get('experience') || 0) },
  { name: '学历', target: 100, current: Math.round(dimensionMap.value.get('education') || 0) },
  { name: '工作方式*', target: workStyleTarget.value, current: workStyleScore.value },
])

const option = computed(() => ({
  animationDuration: 360,
  color: ['#d58a24', '#168f87'],
  tooltip: { trigger: 'item', confine: true, backgroundColor: '#143f3b', borderWidth: 0, textStyle: { color: '#fff' } },
  legend: { top: 4, left: 'center', itemWidth: 20, itemHeight: 9, textStyle: { color: '#526c68', fontSize: 11 } },
  radar: {
    center: ['50%', '56%'], radius: '67%', startAngle: 90,
    indicator: axes.value.map(item => ({ name: item.name, max: 100 })),
    name: { color: '#45635f', fontSize: 11 },
    splitNumber: 5,
    axisLine: { lineStyle: { color: '#cbdad7' } },
    splitLine: { lineStyle: { color: '#dce6e4' } },
    splitArea: { areaStyle: { color: ['#fbfdfd', '#f4f8f7'] } },
  },
  series: [{
    type: 'radar', symbolSize: 5,
    data: [
      { name: '岗位需求基准', value: axes.value.map(item => item.target), lineStyle: { width: 2 }, areaStyle: { opacity: .08 } },
      { name: '我的当前能力', value: axes.value.map(item => item.current), lineStyle: { width: 2.5 }, areaStyle: { opacity: .18 } },
    ],
  }],
}))
</script>

<template>
  <div class="capability-radar-chart">
    <VChart class="radar-canvas" :option="option" autoresize />
    <p><strong>* 工作方式：</strong>{{ workStyleTarget ? `岗位证据中识别到 ${softSkillEvidence.length} 项协作类能力，橙线为其平均重要度。` : '岗位数据暂无结构化人格要求，橙线记为 0；青线仅为个人自评。' }} 自评不进入匹配总分。</p>
  </div>
</template>

<style scoped>
.capability-radar-chart{min-width:0}.radar-canvas{width:100%;height:380px}.capability-radar-chart p{margin:0;padding:10px 14px;background:#f6f9f8;color:#70837f;font-size:10px;line-height:1.6}.capability-radar-chart p strong{color:#466a66}
</style>
