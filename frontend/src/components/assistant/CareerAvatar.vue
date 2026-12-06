<script setup lang="ts">
import { computed } from 'vue'

const props = withDefaults(defineProps<{
  roleName?: string
  modelAvailable?: boolean | null
  loading?: boolean
  draft?: string
  error?: string
  lastAnswer?: string
  suggestions?: string[]
}>(), { roleName: '', modelAvailable: null })

const emit = defineEmits<{ ask: [question: string] }>()
const fallbackSuggestions = ['我最该优先补哪三项技能？', '这个岗位最近发生了什么变化？', '为我生成一条学习路径']
const prompts = computed(() => (props.suggestions?.length ? props.suggestions : fallbackSuggestions).slice(0, 3))
const mood = computed(() => props.loading ? 'thinking' : props.error ? 'alert' : props.draft ? 'listening' : props.roleName ? 'watching' : props.modelAvailable === false ? 'degraded' : 'idle')
const message = computed(() => {
  if (props.loading) return '我正在查找岗位证据…'
  if (props.error) return '这次没有连上，我可以继续用本地规则分析'
  if (props.draft) return '我在听，把问题发给我吧'
  if (props.lastAnswer) return '回答已生成，可以继续追问'
  if (props.roleName) return `已接入「${props.roleName}」`
  return props.modelAvailable === false ? '本地规则模式已就绪' : '选一个岗位，开始聊聊职业'
})
</script>

<template>
  <section class="career-avatar" :class="`career-avatar--${mood}`" aria-label="职业助手数字人">
    <div class="career-avatar__bubble" aria-live="polite">{{ message }}</div>
    <div class="career-avatar__antenna" aria-hidden="true"><i></i><b></b></div>
    <div class="career-avatar__head" aria-hidden="true">
      <span class="career-avatar__ear career-avatar__ear--left"></span><span class="career-avatar__ear career-avatar__ear--right"></span>
      <div class="career-avatar__face"><div class="career-avatar__visor"><div class="career-avatar__eyes"><i></i><i></i></div><span class="career-avatar__cheek career-avatar__cheek--left"></span><span class="career-avatar__cheek career-avatar__cheek--right"></span><b class="career-avatar__mouth"></b></div></div>
    </div>
    <div class="career-avatar__base" aria-hidden="true"><i></i><i></i><i></i><span>CAREER AI</span></div>
    <div class="career-avatar__prompts" aria-label="推荐问题">
      <button v-for="prompt in prompts" :key="prompt" type="button" :disabled="loading" @click="emit('ask', prompt)">{{ prompt }}</button>
    </div>
  </section>
</template>
