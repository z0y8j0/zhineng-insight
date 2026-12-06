<script setup lang="ts">
import { computed, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { Database, LogOut, Menu, ShieldCheck, UserCheck, X } from 'lucide-vue-next'
import { useAuthStore } from '@/stores/auth'

const route = useRoute(); const router = useRouter(); const auth = useAuthStore(); const mobileOpen = ref(false)
const title = computed(() => String(route.meta.title || '治理控制台'))
const subtitle = computed(() => String(route.meta.subtitle || ''))
const items = [
  { path:'/admin/data', label:'数据资产', icon:Database },
  { path:'/admin/reviews', label:'候选复核', icon:UserCheck },
  { path:'/admin/quality', label:'质量与发布', icon:ShieldCheck },
]
function navigate(path:string){router.push(path);mobileOpen.value=false}
function logout(){auth.logout();router.replace({path:'/login',query:{portal:'admin'}})}
</script>

<template><div class="admin-shell" :class="{'mobile-open':mobileOpen}">
  <button class="admin-backdrop" aria-label="关闭管理导航" @click="mobileOpen=false"></button>
  <aside class="admin-sidebar"><div class="admin-brand"><span class="brand-mark">CI</span><div><strong>治理控制台</strong><small>Governance Console</small></div><button class="icon-btn admin-close" @click="mobileOpen=false"><X/></button></div><div class="admin-scope"><ShieldCheck/><span><strong>管理端</strong><small>正式数据发布边界</small></span><i>SAFE</i></div><nav><span class="admin-nav-label">治理工作台</span><button v-for="item in items" :key="item.path" :class="{active:route.path===item.path}" @click="navigate(item.path)"><component :is="item.icon"/>{{item.label}}<span v-if="item.path==='/admin/reviews'" class="admin-nav-count">待处理</span></button></nav><footer><div><span>{{auth.user?.displayName}}</span><small>{{auth.user?.username}}</small></div><span class="admin-user-state"><i></i>已连接</span><button title="退出登录" @click="logout"><LogOut/></button></footer></aside>
  <main class="admin-main"><header class="admin-topbar"><button class="icon-btn admin-menu" @click="mobileOpen=true"><Menu/></button><div><span>CAREER DATA GOVERNANCE</span><h1>{{title}}</h1><p>{{subtitle}}</p></div><div class="admin-topbar-status"><i></i><span><strong>本地治理环境</strong><small>数据隔离已启用</small></span></div></header><div class="admin-content"><router-view/></div></main>
</div></template>
