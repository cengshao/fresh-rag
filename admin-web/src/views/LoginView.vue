<script setup lang="ts">
import { onMounted, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { ArrowRight, Eye, EyeOff, KeyRound, MapPin, ShieldCheck, Sparkles, User } from 'lucide-vue-next'
import UiButton from '@/components/ui/UiButton.vue'
import { api } from '@/lib/api'
import { login } from '@/lib/auth'

const router = useRouter()
const route = useRoute()

const username = ref('admin')
const password = ref('Admin@12345')
const remember = ref(true)
const showPassword = ref(false)
const loading = ref(false)
const error = ref('')
interface SchoolBrief {
  id: string
  name: string
  short_name: string
  code: string
  status: string
  campus_count: number
}
const schools = ref<SchoolBrief[]>([])

const features = [
  { icon: MapPin, title: '校园地图配置', desc: '建筑点位、报到路线与接驳车时刻，一处维护、多端生效。' },
  { icon: Sparkles, title: '知识库即问即答', desc: '上传文件自动切块建索引，新生在手机上获得带引用的答案。' },
  { icon: ShieldCheck, title: '流程可编排', desc: '环节顺序、材料要求与核验角色全部可视化配置，无需改代码。' },
]

onMounted(async () => {
  try {
    schools.value = await api.get<SchoolBrief[]>('/public/schools')
  } catch (err) {
    console.error('[login] 读取学校列表失败', err)
  }
})

async function submit(): Promise<void> {
  error.value = ''
  if (!username.value.trim() || !password.value) {
    error.value = '请输入账号与密码'
    return
  }
  loading.value = true
  try {
    const res = await login(username.value.trim(), password.value, remember.value)
    const redirect = (route.query.redirect as string) || ''
    // 平台超管先进入平台总览选择学校；学校管理员直接进本校
    const target = redirect || (res.is_platform_admin ? '/platform' : '/')
    await router.replace(target)
  } catch (err) {
    error.value = err instanceof Error ? err.message : '登录失败，请稍后重试'
  } finally {
    loading.value = false
  }
}
</script>

<template>
  <div class="grid min-h-screen lg:grid-cols-[1.05fr_1fr]">
    <!-- 品牌侧 -->
    <section class="relative hidden overflow-hidden bg-ink-900 lg:flex lg:flex-col lg:justify-between">
      <div class="grid-paper absolute inset-0 opacity-50" />
      <div class="absolute -left-24 top-1/4 h-[420px] w-[420px] rounded-full bg-brand-500/25 blur-[110px]" />
      <div class="absolute -bottom-28 right-0 h-[360px] w-[360px] rounded-full bg-teal-500/20 blur-[100px]" />

      <div class="relative px-12 pt-12">
        <div class="flex items-center gap-3">
          <div class="relative grid h-10 w-10 place-items-center rounded-xl bg-gradient-to-br from-brand-400 to-brand-600 shadow-glow">
            <span class="font-display text-base text-white">迎</span>
            <span class="absolute inset-0 animate-pulse-ring rounded-xl ring-1 ring-brand-300/60" />
          </div>
          <div>
            <p class="display text-base text-white">迎新中枢</p>
            <p class="text-[10px] uppercase tracking-[0.28em] text-white/35">Freshman Operation Suite</p>
          </div>
        </div>
      </div>

      <div class="relative px-12">
        <p class="eyebrow !text-white/35">2026 Fall Admission</p>
        <h1 class="display mt-4 max-w-lg text-[40px] leading-[1.15] text-white">
          把迎新季，<br />
          交给一套会自己讲清楚的系统。
        </h1>
        <p class="mt-5 max-w-md text-[13px] leading-relaxed text-white/55">
          学校信息、报到流程、校园地图与知识库全部在后台配置完成；新生打开手机，就能按步骤办完报到，并随时提问。
        </p>

        <ul class="mt-9 space-y-4">
          <li v-for="f in features" :key="f.title" class="flex gap-3">
            <span class="mt-0.5 grid h-8 w-8 shrink-0 place-items-center rounded-lg border border-white/10 bg-white/[0.06]">
              <component :is="f.icon" class="h-3.5 w-3.5 text-brand-300" :stroke-width="1.8" />
            </span>
            <div>
              <p class="text-[13px] font-medium text-white/90">{{ f.title }}</p>
              <p class="mt-0.5 max-w-sm text-[12px] leading-relaxed text-white/45">{{ f.desc }}</p>
            </div>
          </li>
        </ul>
      </div>

      <div class="relative flex items-end justify-between px-12 pb-10">
        <div class="flex gap-8 text-white/35">
          <div>
            <p class="num text-lg text-white/70">12</p>
            <p class="text-[10px] tracking-widest">MAP POINTS</p>
          </div>
          <div>
            <p class="num text-lg text-white/70">7</p>
            <p class="text-[10px] tracking-widest">FLOW NODES</p>
          </div>
          <div>
            <p class="num text-lg text-white/70">RAG</p>
            <p class="text-[10px] tracking-widest">KNOWLEDGE</p>
          </div>
        </div>
        <p class="num text-[10px] tracking-[0.2em] text-white/25">118.9502°E · 32.1156°N</p>
      </div>
    </section>

    <!-- 表单侧 -->
    <section class="relative flex items-center justify-center px-5 py-12 sm:px-10">
      <div class="w-full max-w-[400px]">
        <div class="mb-8 flex items-center gap-2 lg:hidden">
          <div class="grid h-9 w-9 place-items-center rounded-xl bg-gradient-to-br from-brand-400 to-brand-600">
            <span class="font-display text-sm text-white">迎</span>
          </div>
          <p class="display text-[15px] text-ink-900">迎新中枢</p>
        </div>

        <p class="eyebrow mb-2">管理员登录</p>
        <h2 class="display text-[28px] leading-tight text-ink-900">高校迎新多校平台</h2>
        <p class="mt-2 text-[13px] leading-relaxed text-slateish-500">
          平台管理员可创建并管理多所学校；学校管理员登录后直接进入本校迎新后台。
        </p>
        <p v-if="schools.length" class="mt-3 flex flex-wrap gap-1.5">
          <span
            v-for="s in schools.slice(0, 4)"
            :key="s.id"
            class="tag border border-paper-line bg-white text-[11px] text-slateish-500"
          >
            {{ s.short_name || s.name }}
          </span>
          <span v-if="schools.length > 4" class="tag text-[11px] text-slateish-400">
            +{{ schools.length - 4 }}
          </span>
        </p>

        <form class="mt-8 space-y-4" @submit.prevent="submit">
          <label class="block">
            <span class="mb-1.5 block text-[13px] font-medium text-ink-800">账号</span>
            <div class="relative">
              <User class="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-slateish-400" />
              <input
                v-model="username"
                class="field py-2.5 pl-9"
                placeholder="请输入管理员账号"
                autocomplete="username"
              />
            </div>
          </label>

          <label class="block">
            <span class="mb-1.5 block text-[13px] font-medium text-ink-800">密码</span>
            <div class="relative">
              <KeyRound class="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-slateish-400" />
              <input
                v-model="password"
                :type="showPassword ? 'text' : 'password'"
                class="field py-2.5 pl-9 pr-10"
                placeholder="请输入登录密码"
                autocomplete="current-password"
              />
              <button
                type="button"
                class="absolute right-2.5 top-1/2 -translate-y-1/2 rounded p-1 text-slateish-400 hover:text-ink-800"
                :aria-label="showPassword ? '隐藏密码' : '显示密码'"
                @click="showPassword = !showPassword"
              >
                <component :is="showPassword ? EyeOff : Eye" class="h-4 w-4" />
              </button>
            </div>
          </label>

          <div class="flex items-center justify-between">
            <label class="flex cursor-pointer items-center gap-2 text-[12px] text-slateish-500">
              <input v-model="remember" type="checkbox" class="h-3.5 w-3.5 rounded border-paper-line text-brand-500" />
              保持登录状态
            </label>
            <span class="text-[12px] text-slateish-400">忘记密码请联系信息中心</span>
          </div>

          <p
            v-if="error"
            class="animate-fade-in rounded-lg border border-red-100 bg-red-50/80 px-3 py-2 text-[12px] text-red-600"
          >
            {{ error }}
          </p>

          <UiButton type="submit" size="lg" block :loading="loading">
            登录管理后台
            <ArrowRight class="ml-1 h-4 w-4" />
          </UiButton>
        </form>

        <div class="mt-7 rounded-xl border border-dashed border-paper-line bg-white/60 px-4 py-3">
          <p class="text-[11px] font-medium text-slateish-600">演示账号</p>
          <p class="mt-1 text-[11px] leading-relaxed text-slateish-400">
            平台超管 <span class="num text-ink-800">admin / Admin@12345</span><br />
            学校管理员 <span class="num text-ink-800">qmu_admin / School@12345</span><br />
            辅导员 <span class="num text-ink-800">counselor01 / Counselor@123</span>
          </p>
        </div>

        <p class="mt-6 text-center text-[11px] text-slateish-400">
          {{ schools.length ? `已接入 ${schools.length} 所学校 · 迎新季统一入口` : '迎新季 · 多校迎新服务' }}
        </p>
      </div>
    </section>
  </div>
</template>
