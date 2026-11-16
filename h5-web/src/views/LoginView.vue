<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import {
  ArrowRight, ChevronRight, Eye, EyeOff, IdCard, LockKeyhole, School as SchoolIcon, ShieldCheck, X,
} from 'lucide-vue-next'
import SchoolPicker from '@/components/SchoolPicker.vue'
import { api } from '@/lib/api'
import {
  fetchConsent, fetchSchools, lastSchoolId, loginStudent, rememberSchool, reportError,
  type ConsentDoc, type SchoolBrief,
} from '@/lib/store'
import { validateStudentLogin, type FormErrors } from '@/lib/validate'

const router = useRouter()
const route = useRoute()

const schools = ref<SchoolBrief[]>([])
const selected = ref<SchoolBrief | null>(null)
const pickerOpen = ref(false)
const studentNo = ref('')
const password = ref('')
const consent = ref(false)
const showPwd = ref(false)
const loading = ref(false)
const error = ref('')
const fieldErrors = ref<FormErrors>({})
// 改密成功后会带 ?changed=1 回到登录页，给一句明确反馈，避免继续试旧密码
const changedNotice = ref(route.query.changed === '1')

function clearError(key: string): void {
  if (!fieldErrors.value[key]) return
  const next = { ...fieldErrors.value }
  delete next[key]
  fieldErrors.value = next
}

const themeColor = computed(() => selected.value?.theme_color || '#1E5EFF')
const profile = ref<{ welcome_text: string; report_start: string; hotline: string } | null>(null)
const consentDoc = ref<ConsentDoc | null>(null)
const consentOpen = ref(false)

/** 把纯文本告知按标题拆块，避免在小屏上是一整坨文字。 */
const consentBlocks = computed(() => {
  const raw = consentDoc.value?.content || ''
  return raw
    .split('\n')
    .map((line) => line.trim())
    .map((line) => {
      if (!line) return { kind: 'gap', text: '' }
      if (line.startsWith('### ')) return { kind: 'h3', text: line.slice(4) }
      if (line.startsWith('## ')) return { kind: 'h2', text: line.slice(3) }
      if (line.startsWith('# ')) return { kind: 'h1', text: line.slice(2) }
      return { kind: 'p', text: line }
    })
})

async function selectSchool(school: SchoolBrief): Promise<void> {
  selected.value = school
  rememberSchool(school.id)
  profile.value = null
  try {
    profile.value = await api.get('/public/school', { school_id: school.id })
  } catch (err) {
    console.error('[h5-login] 读取学校详情失败', err)
  }
  try {
    consentDoc.value = await fetchConsent(school.id)
  } catch (err) {
    console.error('[h5-login] 读取个人信息处理告知失败', err)
  }
}

onMounted(async () => {
  try {
    schools.value = await fetchSchools()
  } catch (err) {
    console.error('[h5-login] 读取学校列表失败', err)
  }
  const last = lastSchoolId()
  const hit = schools.value.find((s) => s.id === last)
  if (hit) await selectSchool(hit)
  else if (schools.value.length === 1) await selectSchool(schools.value[0])

  if (!consentDoc.value) {
    try {
      consentDoc.value = await fetchConsent()
    } catch (err) {
      console.error('[h5-login] 读取个人信息处理告知失败', err)
    }
  }
})

/** 只接受站内相对路径，避免 redirect 参数把新生带到站外 */
function safeRedirect(raw: unknown): string {
  const value = typeof raw === 'string' ? raw : ''
  if (!value.startsWith('/') || value.startsWith('//')) return ''
  return value
}

async function submit(): Promise<void> {
  error.value = ''
  const problems = validateStudentLogin({
    schoolId: selected.value?.id || '',
    studentNo: studentNo.value,
    password: password.value,
    consent: consent.value,
  })
  fieldErrors.value = problems
  if (problems.schoolId) {
    error.value = problems.schoolId
    pickerOpen.value = true
    return
  }
  if (problems.studentNo || problems.password || problems.consent) return
  loading.value = true
  try {
    const { mustChangePassword } = await loginStudent(
      selected.value!.id,
      studentNo.value.trim(),
      password.value,
      consentDoc.value?.version || '',
    )
    if (mustChangePassword) {
      await router.replace({ path: '/password', query: { first: '1' } })
      return
    }
    await router.replace(safeRedirect(route.query.redirect) || '/')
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
      class="absolute inset-x-0 top-0 h-[58vh] transition-[background] duration-500"
      :style="{ background: `linear-gradient(160deg, ${themeColor} 0%, #0B2A76 62%, #070C16 100%)` }"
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

    <div class="relative px-6 pt-12 text-white">
      <p class="text-[11px] uppercase tracking-[0.3em] text-white/50">Freshman Check-in</p>
      <h1 class="display mt-3 text-[28px] leading-tight transition-all duration-300">
        {{ selected?.name || '迎新多校平台' }}
      </h1>
      <p class="mt-2 max-w-[17rem] text-[13px] leading-relaxed text-white/60">
        {{ profile?.welcome_text || '欢迎你，新同学。选择学校后登录，即可办理报到、查看校园地图并向 AI 助手提问。' }}
      </p>
      <div class="mt-4 flex items-center gap-2">
        <span class="chip bg-white/12 text-white/80">报到 {{ profile?.report_start || '以学校通知为准' }} 起</span>
        <span class="chip bg-white/12 text-white/80">线上办理免排队</span>
      </div>
    </div>

    <!-- 表单卡片 -->
    <div class="relative mt-[7vh] px-4 pb-10">
      <div class="card animate-fade-up p-5">
        <h2 class="text-[16px] font-semibold text-ink-900">新生登录</h2>
        <p class="mt-1 text-[12px] text-muted-500">先选择学校，再输入学号与初始密码（学号后 6 位 + Qm）</p>

        <!-- 学校选择 -->
        <button
          class="mt-4 flex w-full items-center gap-3 rounded-xl2 border px-3.5 py-3 text-left transition active:scale-[0.995]"
          :class="selected ? 'border-paper-line bg-white' : 'border-dashed border-brand-200 bg-brand-50/40'"
          @click="pickerOpen = true"
        >
          <span
            v-if="selected"
            class="grid h-9 w-9 shrink-0 place-items-center rounded-xl text-[12px] font-semibold text-white"
            :style="{ background: themeColor }"
          >
            {{ selected.short_name?.slice(0, 1) || selected.name.slice(0, 1) }}
          </span>
          <span v-else class="grid h-9 w-9 shrink-0 place-items-center rounded-xl bg-brand-100 text-brand-600">
            <SchoolIcon class="h-4 w-4" />
          </span>
          <span class="min-w-0 flex-1">
            <span class="block truncate text-[13.5px] font-medium" :class="selected ? 'text-ink-900' : 'text-brand-600'">
              {{ selected?.name || '请选择学校' }}
            </span>
            <span class="mt-0.5 block truncate text-xs text-muted-500">
              {{ selected ? `${selected.short_name || selected.code} · 点击更换` : '搜索校名后选择，可记住选择结果' }}
            </span>
          </span>
          <ChevronRight class="h-4 w-4 shrink-0 text-muted-400" />
        </button>

        <p
          v-if="changedNotice"
          class="mt-4 rounded-xl border border-teal-100 bg-teal-50 px-3.5 py-2.5 text-[12px] text-teal-700"
        >
          密码已修改，请使用新密码登录。
        </p>

        <form class="mt-4 space-y-3.5" @submit.prevent="submit">
          <label class="block">
            <span class="mb-1.5 block text-[12px] font-medium text-ink-800">学号</span>
            <div class="relative">
              <IdCard class="pointer-events-none absolute left-3.5 top-1/2 h-[18px] w-[18px] -translate-y-1/2 text-muted-400" />
              <input
                v-model="studentNo"
                type="text"
                maxlength="40"
                class="field pl-11"
                :class="fieldErrors.studentNo ? 'field-error' : ''"
                placeholder="请输入录取通知书上的学号"
                autocomplete="username"
                :aria-invalid="Boolean(fieldErrors.studentNo)"
                @input="clearError('studentNo')"
              />
            </div>
            <span v-if="fieldErrors.studentNo" class="mt-1 block text-[11px] text-red-500">
              {{ fieldErrors.studentNo }}
            </span>
          </label>

          <label class="block">
            <span class="mb-1.5 block text-[12px] font-medium text-ink-800">密码</span>
            <div class="relative">
              <LockKeyhole class="pointer-events-none absolute left-3.5 top-1/2 h-[18px] w-[18px] -translate-y-1/2 text-muted-400" />
              <input
                v-model="password"
                :type="showPwd ? 'text' : 'password'"
                maxlength="64"
                class="field pl-11 pr-11"
                :class="fieldErrors.password ? 'field-error' : ''"
                placeholder="请输入登录密码"
                autocomplete="current-password"
                :aria-invalid="Boolean(fieldErrors.password)"
                @input="clearError('password')"
              />
              <button
                type="button"
                class="absolute right-2 top-1/2 -translate-y-1/2 rounded-lg p-2 text-muted-400"
                @click="showPwd = !showPwd"
              >
                <component :is="showPwd ? EyeOff : Eye" class="h-[18px] w-[18px]" />
              </button>
            </div>
            <span v-if="fieldErrors.password" class="mt-1 block text-[11px] text-red-500">
              {{ fieldErrors.password }}
            </span>
          </label>

          <label class="flex items-start gap-2 pt-0.5">
            <input v-model="consent" type="checkbox" class="mt-0.5 h-4 w-4 shrink-0 rounded border-paper-line text-brand-500" @change="clearError('consent')" />
            <span class="text-[11px] leading-relaxed text-muted-500">
              我已阅读并同意
              <button type="button" class="text-brand-600 underline" @click="consentOpen = true">
                《个人信息处理告知》
              </button>
              <span v-if="consentDoc" class="num ml-1 text-xs text-muted-500">v{{ consentDoc.version }}</span>
              ，同意学校为办理报到采集身份证号、联系方式等必要信息。
            </span>
          </label>
          <p v-if="fieldErrors.consent" class="-mt-1 text-[11px] text-red-500">{{ fieldErrors.consent }}</p>

          <div v-if="error" class="rounded-lg bg-red-50 px-3 py-2">
            <p class="text-[12px] leading-relaxed text-red-600">{{ error }}</p>
            <button
              v-if="error.includes('学校')"
              type="button"
              class="mt-1 text-[11.5px] font-medium text-brand-600 underline"
              @click="pickerOpen = true"
            >
              重新选择学校
            </button>
          </div>

          <button type="submit" class="btn-primary" :disabled="loading">
            <template v-if="loading">登录中…</template>
            <template v-else>
              进入报到系统
              <ArrowRight class="h-4 w-4" />
            </template>
          </button>
        </form>

        <div class="mt-4 flex items-center justify-center gap-1.5 text-xs text-muted-500">
          <ShieldCheck class="h-3.5 w-3.5" />
          信息仅用于迎新业务，全程加密存储
        </div>

        <p class="mt-3 text-center text-[11.5px] text-muted-500">
          第一次使用？
          <RouterLink class="font-medium text-brand-600 underline" to="/activate">用学号激活账号</RouterLink>
        </p>
      </div>

      <div class="mt-4 rounded-2xl bg-white/70 px-4 py-3 backdrop-blur">
        <p class="text-[11px] font-medium text-ink-800">遇到问题？</p>
        <p class="mt-0.5 text-[11px] leading-relaxed text-muted-500">
          拨打迎新热线
          <span class="num text-brand-600">{{ profile?.hotline || '学校总机' }}</span>，
          或到校内新生接待点现场咨询。
        </p>
      </div>

      <p class="mt-6 text-center text-xs text-muted-500">
        共 {{ schools.length }} 所学校接入 · 登录即代表你已了解报到流程与材料要求
      </p>
    </div>

    <SchoolPicker
      :open="pickerOpen"
      :selected-id="selected?.id || ''"
      @close="pickerOpen = false"
      @pick="selectSchool"
    />

    <!-- 个人信息处理告知全文 -->
    <Teleport to="body">
      <div
        v-if="consentOpen"
        class="fixed inset-0 z-[70] flex items-end bg-ink-950/45 backdrop-blur-[2px]"
        @click.self="consentOpen = false"
      >
        <section class="flex max-h-[86vh] w-full flex-col rounded-t-[24px] bg-white">
          <header class="flex items-start justify-between border-b border-paper-line/70 px-5 py-4">
            <div>
              <h2 class="text-[15px] font-semibold text-ink-900">
                {{ consentDoc?.title || '个人信息处理告知' }}
              </h2>
              <p class="num mt-0.5 text-[11.5px] text-muted-500">
                版本 {{ consentDoc?.version || '—' }} · 更新于 {{ consentDoc?.updated_at || '—' }}
              </p>
            </div>
            <button class="rounded-full p-1.5 text-muted-500 active:bg-ink-900/5" @click="consentOpen = false">
              <X class="h-4 w-4" />
            </button>
          </header>

          <div class="min-h-0 flex-1 overflow-y-auto px-5 py-4">
            <template v-for="(block, i) in consentBlocks" :key="i">
              <p v-if="block.kind === 'gap'" class="h-2" />
              <h3 v-else-if="block.kind === 'h1'" class="mb-2 text-[15px] font-semibold text-ink-900">
                {{ block.text }}
              </h3>
              <h4 v-else-if="block.kind === 'h2'" class="mb-1.5 mt-3 text-[13px] font-semibold text-ink-900">
                {{ block.text }}
              </h4>
              <p v-else class="mb-1.5 text-[12px] leading-relaxed text-muted-600">{{ block.text }}</p>
            </template>
            <p v-if="!consentBlocks.length" class="py-10 text-center text-[12px] text-muted-400">
              告知内容加载中，请稍后重试
            </p>
          </div>

          <footer class="border-t border-paper-line/70 px-5 py-3">
            <button
              class="btn-primary"
              @click="consent = true; consentOpen = false"
            >
              我已阅读并同意
            </button>
          </footer>
        </section>
      </div>
    </Teleport>
  </div>
</template>
