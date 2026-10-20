<script setup lang="ts">
import { onMounted, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { ArrowRight, Eye, EyeOff, IdCard, LockKeyhole, ShieldCheck } from 'lucide-vue-next'
import { api } from '@/lib/api'
import { loginStudent, reportError } from '@/lib/store'

const router = useRouter()
const route = useRoute()

const studentNo = ref('2026010101')
const password = ref('010101Qm')
const consent = ref(true)
const showPwd = ref(false)
const loading = ref(false)
const error = ref('')
const school = ref<{
  name: string
  welcome_text: string
  theme_color: string
  report_start: string
  hotline: string
} | null>(null)

onMounted(async () => {
  try {
    school.value = await api.get('/public/school')
  } catch (err) {
    console.error('[h5-login] 读取学校信息失败', err)
  }
})

async function submit(): Promise<void> {
  error.value = ''
  if (!studentNo.value.trim() || !password.value) {
    error.value = '请输入学号与密码'
    return
  }
  if (!consent.value) {
    error.value = '请先阅读并同意个人信息处理告知'
    return
  }
  loading.value = true
  try {
    await loginStudent(studentNo.value.trim(), password.value, true)
    await router.replace((route.query.redirect as string) || '/')
  } catch (err) {
    error.value = err instanceof Error ? err.message : '登录失败'
    reportError(err, '登录失败')
  } finally {
    loading.value = false
  }
}
</script>

<template>
  <div class="relative min-h-screen overflow-hidden bg-ink-900">
    <!-- 顶部渐变 + 校园剪影 -->
    <div
      class="absolute inset-x-0 top-0 h-[62vh]"
      :style="{
        background: `linear-gradient(160deg, ${school?.theme_color || '#1E5EFF'} 0%, #0B2A76 62%, #070C16 100%)`,
      }"
    >
      <div class="grain absolute inset-0 opacity-[0.35]" />
      <div class="absolute -right-16 top-10 h-52 w-52 rounded-full bg-teal-500/25 blur-3xl" />
      <svg class="absolute bottom-0 left-0 w-full" viewBox="0 0 480 160" fill="none" preserveAspectRatio="none">
        <path
          d="M0 120 L48 96 L84 106 L120 74 L150 88 L188 58 L226 82 L262 66 L300 92 L340 70 L378 96 L420 78 L456 100 L480 92 L480 160 L0 160 Z"
          fill="rgba(7,12,22,0.45)"
        />
        <path
          d="M0 138 L56 120 L96 128 L140 104 L178 118 L214 96 L250 112 L292 94 L330 116 L372 100 L412 122 L452 108 L480 118 L480 160 L0 160 Z"
          fill="rgba(7,12,22,0.75)"
        />
      </svg>
    </div>

    <div class="relative px-6 pt-14 text-white">
      <p class="text-[11px] uppercase tracking-[0.3em] text-white/50">Freshman Check-in</p>
      <h1 class="display mt-3 text-[30px] leading-tight">{{ school?.name || '新生报到服务' }}</h1>
      <p class="mt-2 max-w-[17rem] text-[13px] leading-relaxed text-white/60">
        {{ school?.welcome_text || '欢迎你，新同学。登录后可办理报到、查看校园地图并向 AI 助手提问。' }}
      </p>
      <div class="mt-4 flex items-center gap-2">
        <span class="chip bg-white/12 text-white/80">报到 {{ school?.report_start || '9 月 5 日' }} 起</span>
        <span class="chip bg-white/12 text-white/80">线上办理免排队</span>
      </div>
    </div>

    <!-- 表单卡片 -->
    <div class="relative mt-[9vh] px-4 pb-10">
      <div class="card animate-fade-up p-5">
        <h2 class="text-[16px] font-semibold text-ink-900">新生登录</h2>
        <p class="mt-1 text-[12px] text-muted-500">使用学号与初始密码登录，初始密码为学号后 6 位加 Qm</p>

        <form class="mt-5 space-y-3.5" @submit.prevent="submit">
          <label class="block">
            <span class="mb-1.5 block text-[12px] font-medium text-ink-800">学号</span>
            <div class="relative">
              <IdCard class="pointer-events-none absolute left-3.5 top-1/2 h-[18px] w-[18px] -translate-y-1/2 text-muted-400" />
              <input
                v-model="studentNo"
                type="text"
                inputmode="numeric"
                class="field pl-11"
                placeholder="请输入 10 位学号"
                autocomplete="username"
              />
            </div>
          </label>

          <label class="block">
            <span class="mb-1.5 block text-[12px] font-medium text-ink-800">密码</span>
            <div class="relative">
              <LockKeyhole class="pointer-events-none absolute left-3.5 top-1/2 h-[18px] w-[18px] -translate-y-1/2 text-muted-400" />
              <input
                v-model="password"
                :type="showPwd ? 'text' : 'password'"
                class="field pl-11 pr-11"
                placeholder="请输入登录密码"
                autocomplete="current-password"
              />
              <button
                type="button"
                class="absolute right-2 top-1/2 -translate-y-1/2 rounded-lg p-2 text-muted-400"
                @click="showPwd = !showPwd"
              >
                <component :is="showPwd ? EyeOff : Eye" class="h-[18px] w-[18px]" />
              </button>
            </div>
          </label>

          <label class="flex items-start gap-2 pt-0.5">
            <input v-model="consent" type="checkbox" class="mt-0.5 h-4 w-4 shrink-0 rounded border-paper-line text-brand-500" />
            <span class="text-[11px] leading-relaxed text-muted-500">
              我已阅读并同意
              <button type="button" class="text-brand-600 underline" @click="consent = !consent">
                《个人信息处理告知》
              </button>
              ，同意学校为办理报到采集身份证号、联系方式等必要信息。
            </span>
          </label>

          <p v-if="error" class="rounded-lg bg-red-50 px-3 py-2 text-[12px] text-red-600">{{ error }}</p>

          <button type="submit" class="btn-primary" :disabled="loading">
            <template v-if="loading">登录中…</template>
            <template v-else>
              进入报到系统
              <ArrowRight class="h-4 w-4" />
            </template>
          </button>
        </form>

        <div class="mt-4 flex items-center justify-center gap-1.5 text-[11px] text-muted-400">
          <ShieldCheck class="h-3.5 w-3.5" />
          信息仅用于迎新业务，全程加密存储
        </div>
      </div>

      <div class="mt-4 rounded-2xl bg-white/70 px-4 py-3 backdrop-blur">
        <p class="text-[11px] font-medium text-ink-800">遇到问题？</p>
        <p class="mt-0.5 text-[11px] leading-relaxed text-muted-500">
          拨打迎新热线 <span class="num text-brand-600">{{ school?.hotline || '025-8888 0123' }}</span>，
          或到南门新生接待总站现场咨询。
        </p>
      </div>

      <p class="mt-6 text-center text-[10px] text-muted-400">
        登录即代表你已了解报到流程与材料要求
      </p>
    </div>
  </div>
</template>
