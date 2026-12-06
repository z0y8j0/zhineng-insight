<script setup lang="ts">
import { RefreshCw } from 'lucide-vue-next'
defineProps<{ updated?: string }>()
defineEmits<{ refresh: [] }>()
</script>
<template><div class="section-toolbar"><span v-if="updated" class="muted">更新于 {{ updated }}</span><button class="text-btn" @click="$emit('refresh')"><RefreshCw :size="15"/>刷新</button></div></template>

