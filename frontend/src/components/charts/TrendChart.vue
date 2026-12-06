<script setup lang="ts">
import { computed } from 'vue'
import VChart from 'vue-echarts'
import { use } from 'echarts/core'
import { LineChart } from 'echarts/charts'
import { GridComponent, LegendComponent, TooltipComponent } from 'echarts/components'
import { CanvasRenderer } from 'echarts/renderers'
import type { SkillTrend } from '@/types/domain'

use([LineChart, GridComponent, LegendComponent, TooltipComponent, CanvasRenderer])

const props = defineProps<{ trends: SkillTrend[] }>()

const periods = computed(() => Array.from(new Set(
  props.trends.flatMap(trend => trend.points.map(point => point.period)),
)).sort())

const palette = [
  '#00a9a1', '#d68612', '#3976b8', '#c14e5a',
  '#7868a8', '#28845b', '#b54d88', '#526f78',
  '#e36f3d', '#1686a5', '#8b6d3f', '#667085',
]

function escapeHtml(value: unknown) {
  return String(value ?? '').replace(/[&<>"']/g, character => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[character] || character))
}

const option = computed(() => ({
  color: palette,
  animationDuration: 220,
  animationDurationUpdate: 180,
  animationEasing: 'quadraticOut' as const,
  animationEasingUpdate: 'quadraticOut' as const,
  tooltip: {
    trigger: 'axis',
    confine: true,
    backgroundColor: '#15202b',
    borderWidth: 0,
    padding: [10, 12],
    textStyle: { color: '#fff' },
    formatter: (params: any[]) => {
      const period = escapeHtml(params[0]?.axisValue)
      const lines = params
        .filter(item => item.value !== null && item.value !== undefined)
        .map(item => `${item.marker}${escapeHtml(item.seriesName)} <strong>${Number(item.value).toFixed(1)}%</strong>`)
      return [period, ...lines].join('<br/>')
    },
  },
  legend: {
    type: 'scroll',
    top: 2,
    left: 50,
    right: 18,
    itemWidth: 22,
    itemHeight: 9,
    pageIconColor: '#167d78',
    pageIconInactiveColor: '#b8c7c5',
    pageTextStyle: { color: '#61716f' },
    textStyle: { color: '#53606d', fontSize: 11 },
  },
  grid: { top: 62, left: 52, right: 20, bottom: 40 },
  xAxis: {
    type: 'category',
    boundaryGap: false,
    data: periods.value,
    axisLine: { lineStyle: { color: '#d9e0e7' } },
    axisLabel: { color: '#72817f', hideOverlap: true, margin: 12 },
    axisTick: { show: false },
  },
  yAxis: {
    type: 'value',
    min: 0,
    max: 100,
    name: '渗透率 %',
    nameTextStyle: { color: '#61716f', padding: [0, 0, 8, 0] },
    axisLabel: { color: '#72817f' },
    splitLine: { lineStyle: { color: '#e7eeec', type: 'dashed' } },
  },
  series: props.trends.map((trend) => {
    const values = new Map(trend.points.map(point => [point.period, point.value]))
    return {
      name: trend.skill,
      type: 'line',
      smooth: 0.28,
      smoothMonotone: 'x',
      connectNulls: true,
      showSymbol: periods.value.length <= 18,
      symbol: 'circle',
      symbolSize: 5,
      lineStyle: { width: 2.3 },
      emphasis: { focus: 'series', lineStyle: { width: 3.6 } },
      data: periods.value.map(period => {
        const point = trend.points.find(item => item.period === period)
        return point ? point.value : null
      }),
    }
  }),
}))
</script>

<template>
  <VChart class="chart" :option="option" autoresize />
</template>
