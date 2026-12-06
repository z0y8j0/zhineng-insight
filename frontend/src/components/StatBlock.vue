<script setup lang="ts">
import type { Component } from 'vue'
defineProps<{ label: string; value: string | number; delta?: string; tone?: 'blue' | 'green' | 'amber' | 'red'; icon?: Component; index?: string }>()
</script>
<template><div class="stat-block" :class="tone"><div class="stat-top"><span>{{ label }}</span><component :is="icon" v-if="icon" :size="18"/><i v-else>{{ index }}</i></div><strong>{{ value }}</strong><small v-if="delta" :class="tone"><b></b>{{ delta }}</small></div></template>
