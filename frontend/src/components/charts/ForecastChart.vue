<script setup lang="ts">
import { computed } from 'vue'
import VChart from 'vue-echarts'
import { use } from 'echarts/core'
import { LineChart } from 'echarts/charts'
import { GridComponent, MarkAreaComponent, TooltipComponent } from 'echarts/components'
import { CanvasRenderer } from 'echarts/renderers'
import type { ForecastPoint } from '@/types/domain'

use([LineChart, GridComponent, MarkAreaComponent, TooltipComponent, CanvasRenderer])

const props = withDefaults(defineProps<{ points: ForecastPoint[]; compact?: boolean; unit?: string }>(), { compact: false, unit: '' })

const option = computed(() => {
  const periods = props.points.map(point => point.period)
  const lastObserved = props.points.reduce((last, point, index) => point.observed ? index : last, 0)
  const firstForecast = Math.min(lastObserved + 1, props.points.length - 1)
  const actual = props.points.map((point, index) => index <= lastObserved ? point.value : null)
  const forecast = props.points.map((point, index) => index >= lastObserved ? point.value : null)
  const lower = props.points.map((point, index) => index >= firstForecast ? point.lower : null)
  const upper = props.points.map((point, index) => index >= firstForecast ? point.upper : null)
  return {
    animationDuration: 320,
    tooltip: {
      trigger: 'axis', confine: true, backgroundColor: '#102f2d', borderWidth: 0, textStyle: { color: '#fff' },
      formatter: (params: any[]) => {
        const index = params[0]?.dataIndex || 0
        const point = props.points[index]
        if (!point) return ''
        return point.observed
          ? `${point.period}<br/>历史观测 <b>${point.value}${props.unit}</b>`
          : `${point.period}<br/>预测中值 <b>${point.value}${props.unit}</b><br/>区间 ${point.lower}-${point.upper}${props.unit}`
      },
    },
    grid: props.compact ? { top: 16, left: 8, right: 8, bottom: 20, containLabel: true } : { top: 28, left: 22, right: 24, bottom: 28, containLabel: true },
    xAxis: { type: 'category', boundaryGap: false, data: periods, axisTick: { show: false }, axisLine: { lineStyle: { color: '#cbd8d5' } }, axisLabel: { color: '#71817e', fontSize: props.compact ? 10 : 11 } },
    yAxis: { type: 'value', min: (value: { min: number }) => Math.max(0, Math.floor(value.min / 10) * 10 - 5), max: (value: { max: number }) => Math.min(100, Math.ceil(value.max / 10) * 10 + 5), splitNumber: props.compact ? 2 : 4, axisLabel: { show: !props.compact, color: '#71817e' }, splitLine: { lineStyle: { color: '#e5ecea', type: 'dashed' } } },
    series: [
      { name: '历史观测', type: 'line', data: actual, smooth: .25, symbolSize: 5, lineStyle: { width: 3, color: '#176f69' }, itemStyle: { color: '#176f69' } },
      { name: '预测中值', type: 'line', data: forecast, smooth: .25, symbolSize: 5, lineStyle: { width: 3, color: '#df8b1d', type: 'dashed' }, itemStyle: { color: '#df8b1d' }, markArea: { silent: true, itemStyle: { color: 'rgba(223,139,29,.055)' }, data: [[{ xAxis: periods[firstForecast] }, { xAxis: periods.at(-1) }]] } },
      { name: '预测下界', type: 'line', data: lower, symbol: 'none', lineStyle: { width: 1, color: '#d2a35c', opacity: .65, type: 'dotted' }, tooltip: { show: false } },
      { name: '预测上界', type: 'line', data: upper, symbol: 'none', lineStyle: { width: 1, color: '#d2a35c', opacity: .65, type: 'dotted' }, tooltip: { show: false } },
    ],
  }
})
</script>

<template><VChart :class="['forecast-chart', { compact }]" :option="option" autoresize /></template>
