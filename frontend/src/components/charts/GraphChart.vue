<script setup lang="ts">
import { computed, ref } from 'vue'
import VChart from 'vue-echarts'
import { use } from 'echarts/core'
import { GraphChart } from 'echarts/charts'
import { LegendComponent, TooltipComponent } from 'echarts/components'
import { CanvasRenderer } from 'echarts/renderers'
import type { GraphData } from '@/types/domain'
use([GraphChart, LegendComponent, TooltipComponent, CanvasRenderer])
const props = defineProps<{ data: GraphData }>()
const emit = defineEmits<{ select: [id: string] }>()
const zoomScale = ref(1)
const labelsVisible = computed(() => zoomScale.value >= 1.15)
const alwaysShowLabel = (node: GraphData['nodes'][number]) => node.type === 'job' || node.level === '核心能力' || ['certificate', 'standard', 'report'].includes(node.type)
const categories = ['岗位', '核心能力', '进阶能力', '加分能力', '招聘记录', '证书', '课程', '专业', '职业标准', '职业要求', '趋势报告', '趋势信号', '趋势主题', '需求快照'].map(name => ({ name }))
const shortLabel = (name: string) => name.length > 12 ? `${name.slice(0, 11)}…` : name
function categoryOf(node: GraphData['nodes'][number]) {
  if (node.type === 'job') return 0
  if (node.type === 'skill') {
    const tier = String(node.properties?.tier || '')
    if (tier === 'core' || node.level === '核心能力') return 1
    if (tier === 'advanced' || node.level === '进阶能力') return 2
    return 3
  }
  return { posting: 4, certificate: 5, course: 6, major: 7, standard: 8, requirement: 9, report: 10, signal: 11, topic: 12, snapshot: 13 }[node.type] ?? 3
}
function symbolOf(type: string) { return ({ job: 'roundRect', posting: 'rect', skill: 'circle', certificate: 'diamond', course: 'roundRect', major: 'triangle', standard: 'diamond', requirement: 'rect', report: 'roundRect', signal: 'pin', topic: 'circle', snapshot: 'triangle' } as Record<string,string>)[type] || 'circle' }
const option = computed(() => ({
  color: ['#123b38','#00a9a1','#3d6f9e','#b98834','#7f9290','#915f9c','#4b769f','#6f8c58','#bd7a2a','#9c6a4f','#496d8f','#c14e5a','#8b6f4e','#607d8b'],
  tooltip: { formatter: (p: any) => p.dataType === 'edge' ? `${p.data.source} · ${p.data.value} · ${p.data.target}` : `${p.data.name}<br/>${p.data.level || categories[p.data.category].name}` },
  legend: [{ type: 'scroll', data: categories.map(c => c.name), top: 10, left: 12, right: 12, pageIconSize: 10, textStyle: { fontSize: 10 } }],
  series: [{ type: 'graph', layout: 'force', roam: true, draggable: true, scaleLimit: { min: 0.35, max: 4 },
    force: { repulsion: props.data.viewMode === 'stack' ? 470 : 390, edgeLength: props.data.viewMode === 'stack' ? [80, 150] : [90, 165], gravity: .08, layoutAnimation: true },
    label: { show: labelsVisible.value, position: 'right', color: '#27313b', fontSize: 12 }, labelLayout: { hideOverlap: true },
    edgeLabel: { show: false },
    lineStyle: { color: 'source', opacity: .42, curveness: .12 }, emphasis: { focus: 'adjacency', label: { show: true }, lineStyle: { width: 3, opacity: .9 } },
    categories,
    data: props.data.nodes.map(n => ({ id: n.id, name: n.name, value: n.value, level: n.level, category: categoryOf(n), symbol: symbolOf(n.type), symbolSize: n.type === 'job' ? Math.min(68, Math.max(46, Number(n.value || 50))) : Math.min(46, 25 + Number(n.value || 0) / 6), label: { show: alwaysShowLabel(n) || labelsVisible.value, formatter: shortLabel(n.name) } })),
    links: props.data.edges.map(e => ({ source: e.source, target: e.target, value: e.relation })),
  }],
}))
function onClick(params: any) { if (params.dataType === 'node') emit('select', params.data.id) }
function onGraphRoam(params: any) {
  if (typeof params?.zoom !== 'number' || !Number.isFinite(params.zoom)) return
  zoomScale.value = Math.min(4, Math.max(0.35, zoomScale.value * params.zoom))
}
</script>
<template><VChart class="graph-chart" :option="option" autoresize @click="onClick" @graphroam="onGraphRoam" /></template>
