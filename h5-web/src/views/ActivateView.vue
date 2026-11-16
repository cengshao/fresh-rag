<script setup lang="ts">
/** 新生账号激活：用学号 + 姓名 + 身份证后 6 位认领名单里的账号。 */
import { computed, onMounted, ref } from 'vue'
import { useRouter } from 'vue-router'
import {
  ArrowLeft, ArrowRight, ChevronRight, IdCard, LockKeyhole, School as SchoolIcon, ShieldCheck,
} from 'lucide-vue-next'
import SchoolPicker from '@/components/SchoolPicker.vue'
import { ApiError } from '@/lib/api'
import { activationHint, normalizeIdCardLast6 } from '@/lib/activate'
import {
  activateStudent, fetchConsent, fetchSchools, lastSchoolId, rememberSchool,
  type ConsentDoc, type SchoolBrief,
} from '@/lib/store'
import { hasError, validateActivate, type FormErrors } from '@/lib/validate'

const router = useRouter()

const schools = ref<SchoolBrief[]>([])
const selected = ref<SchoolBrief | null>(null)
const pickerOpen = ref(false)
const consentDoc = ref<ConsentDoc | null>(null)
const consentOpen = ref(false)

const studentNo = ref('')
const name = ref('')
const idCard = ref('')
const password = ref('')
const confirm = ref('')
const consent = ref(false)
const loading = ref(false)
const error = ref('')
const fieldErrors = ref<FormErrors>({})

function clearError(key: string): void {
  if (!fieldErrors.value[key]) return
  const next = { ...fieldErrors.value }
  delete next[key]
  fieldErrors.value = next
}

const themeColor = computed(() => selected.value?.theme_color || '#1E5EFF')
const consentTitle = computed(() => consentDoc.value?.title || '个人信息处理告知')

async function selectSchool(school: SchoolBrief): Promise<void> {
  selected.value = school
  rememberSchool(school.id)
  try {
    consentDoc.value = await fetchConsent(school.id)
  } catch (err) {
    console.error('[h5-activate] 读取告知失败', err)
  }
}

onMounted(async () => {
  try {
    schools.value = await fetchSchools()
  } catch (err) {
    console.error('[h5-activate] 读取学校列表失败', err)
  }
  const hit = schools.value.find((s) => s.id === lastSchoolId())
  if (hit) {
    await selectSchool(hit)
  } else if (schools.value.length === 1) {
    await selectSchool(schools.value[0])
  }
})

async function submit(): Promise<void> {
  error.value = ''
  const problems = validateActivate({
    schoolId: selected.value?.id || '',
    studentNo: studentNo.value,
    name: name.value,
    idCardLast6: idCard.value,
    password: password.value,
    confirm: confirm.value,
    consent: consent.value,
  })
  fieldErrors.value = problems
  if (problems.schoolId) pickerOpen.value = true
  if (hasError(problems)) return

  loading.value = true
  try {
    await activateStudent({
      schoolId: selected.value!.id,
      studentNo: studentNo.value.trim(),
      name: name.value.trim(),
      idCardLast6: normalizeIdCardLast6(idCard.value),
      password: password.value,
      consentVersion: consentDoc.value?.version || '',
    })
    await router.replace('/')
  } catch (err) {
    const code = err instanceof ApiError ? err.code : ''
    const message = err instanceof Error ? err.message : ''
    error.value = activationHint(code, message)
  } finally {
    loading.value = false
  }
}
</script>

<template>
  <div class="relative min-h-screen overflow-hidden bg-ink-900">
    <div
      class="absolute inset-x-0 top-0 h-[46vh] transition-[background] duration-500"
      :style="{ background: `linear-gradient(160deg, ${themeColor} 0%, #0B2A76 62%, #070C16 100%)` }"
    >
      <div class="grain absolute inset-0 opacity-[0.35]" />
    </div>

    <div class="relative px-6 pt-10 text-white">
      <button class="mb-6 inline-flex items-center gap-1.5 text-[12px] text-white/70" @click="router.replace('/login')">
        <ArrowLeft class="h-4 w-4" />
        返回登录
      </button>
      <p class="text-[11px] uppercase tracking-[0.3em] text-white/50">First Activation</p>
      <h1 class="display mt-3 text-[26px] leading-tight">激活你的报到账号</h1>
      <p class="mt-2 max-w-[18rem] text-[12.5px] leading-relaxed text-white/60">
        学校已导入你的录取名单。用「学号 + 姓名 + 身份证后 6 位」认领账号，并设置只有你知道的密码。
      </p>
    </div>

    <div class="relative mt-[4vh] px-4 pb-10">
      <div class="card animate-fade-up p-5">
        <!-- 学校 -->
        <button
          class="flex w-full items-center gap-3 rounded-xl2 border px-3.5 py-3 text-left"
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
              {{ selected?.name || '请选择你就读的学校' }}
            </span>
            <span class="mt-0.5 block truncate text-xs text-muted-500">
              {{ selected ? '点击更换学校' : '先选学校，才能匹配到你的录取名单' }}
            </span>
          </span>
          <ChevronRight class="h-4 w-4 shrink-0 text-muted-400" />
        </button>

        <form class="mt-4 space-y-3.5" @submit.prevent="submit">
          <label class="block">
            <span class="mb-1.5 block text-[12px] font-medium text-ink-800">学号</span>
            <div class="relative">
              <IdCard class="pointer-events-none absolute left-3.5 top-1/2 h-[18px] w-[18px] -translate-y-1/2 text-muted-400" />
              <input
                v-model="studentNo"
                class="field pl-11"
                maxlength="40"
                placeholder="录取通知书上的学号"
                autocomplete="username"
                :aria-invalid="Boolean(fieldErrors.studentNo)"
                :class="fieldErrors.studentNo ? 'field-error' : ''"
                @input="clearError('studentNo')"
              />
            </div>
            <span v-if="fieldErrors.studentNo" class="mt-1 block text-[11px] text-red-500">
              {{ fieldErrors.studentNo }}
            </span>
          </label>

          <label class="block">
            <span class="mb-1.5 block text-[12px] font-medium text-ink-800">姓名</span>
            <input
              v-model="name"
              class="field"
              maxlength="40"
              placeholder="与录取名单一致"
              autocomplete="name"
              :aria-invalid="Boolean(fieldErrors.name)"
              :class="fieldErrors.name ? 'field-error' : ''"
              @input="clearError('name')"
            />
            <span v-if="fieldErrors.name" class="mt-1 block text-[11px] text-red-500">{{ fieldErrors.name }}</span>
          </label>

          <label class="block">
            <span class="mb-1.5 block text-[12px] font-medium text-ink-800">身份证后 6 位</span>
            <input
              v-model="idCard"
              class="field num tracking-[0.2em]"
              :class="fieldErrors.idCardLast6 ? 'field-error' : ''"
              placeholder="可粘贴完整身份证号，末位可能是 X"
              maxlength="18"
              inputmode="numeric"
              autocomplete="off"
              :aria-invalid="Boolean(fieldErrors.idCardLast6)"
              @input="
                idCard = String(($event.target as HTMLInputElement).value)
                  .toUpperCase()
                  .replace(/[^0-9X]/g, '');
                clearError('idCardLast6')
              "
            />
            <span v-if="fieldErrors.idCardLast6" class="mt-1 block text-[11px] text-red-500">
              {{ fieldErrors.idCardLast6 }}
            </span>
            <span v-else class="mt-1 block text-[11.5px] text-muted-500">
              只用于核对身份，不保存你输入的片段
            </span>
          </label>

          <label class="block">
            <span class="mb-1.5 block text-[12px] font-medium text-ink-800">设置密码</span>
            <div class="relative">
              <LockKeyhole class="pointer-events-none absolute left-3.5 top-1/2 h-[18px] w-[18px] -translate-y-1/2 text-muted-400" />
              <input
                v-model="password"
                type="password"
                class="field pl-11"
                maxlength="64"
                placeholder="至少 8 位，含字母与数字"
                autocomplete="new-password"
                :aria-invalid="Boolean(fieldErrors.password)"
                :class="fieldErrors.password ? 'field-error' : ''"
                @input="clearError('password')"
              />
            </div>
            <span v-if="fieldErrors.password" class="mt-1 block text-[11px] text-red-500">
              {{ fieldErrors.password }}
            </span>
          </label>

          <label class="block">
            <span class="mb-1.5 block text-[12px] font-medium text-ink-800">确认密码</span>
            <input
              v-model="confirm"
              type="password"
              class="field"
              maxlength="64"
              placeholder="再输入一次"
              autocomplete="new-password"
              :aria-invalid="Boolean(fieldErrors.confirm)"
              :class="fieldErrors.confirm ? 'field-error' : ''"
              @input="clearError('confirm')"
            />
            <span v-if="fieldErrors.confirm" class="mt-1 block text-[11px] text-red-500">{{ fieldErrors.confirm }}</span>
          </label>

          <label class="flex items-start gap-2 pt-0.5">
            <input v-model="consent" type="checkbox" class="mt-0.5 h-4 w-4 shrink-0 rounded border-paper-line text-brand-500" @change="clearError('consent')" />
            <span class="text-[11px] leading-relaxed text-muted-500">
              我已阅读并同意
              <button type="button" class="text-brand-600 underline" @click="consentOpen = true">《{{ consentTitle }}》</button>
              <span v-if="consentDoc" class="num ml-1 text-xs text-muted-500">v{{ consentDoc.version }}</span>
            </span>
          </label>

          <p v-if="fieldErrors.consent" class="text-[11px] text-red-500">{{ fieldErrors.consent }}</p>

          <div v-if="error" class="rounded-lg bg-red-50 px-3 py-2">
            <p class="text-[12px] leading-relaxed text-red-600">{{ error }}</p>
          </div>

          <button type="submit" class="btn-primary" :disabled="loading">
            <template v-if="loading">正在激活…</template>
            <template v-else>
              激活并进入
              <ArrowRight class="h-4 w-4" />
            </template>
          </button>
        </form>

        <div class="mt-4 flex items-center justify-center gap-1.5 text-xs text-muted-500">
          <ShieldCheck class="h-3.5 w-3.5" />
          名单由学校导入，未在名单中的学号无法激活
        </div>
      </div>

      <p class="mt-5 text-center text-[11.5px] text-white/70">
        已经设置过密码？
        <button class="font-medium text-white underline" @click="router.replace('/login')">直接登录</button>
      </p>
    </div>

    <SchoolPicker
      :open="pickerOpen"
      :selected-id="selected?.id || ''"
      @close="pickerOpen = false"
      @pick="selectSchool"
    />

    <Teleport to="body">
      <div
        v-if="consentOpen"
        class="fixed inset-0 z-[70] flex items-end bg-ink-950/45 backdrop-blur-[2px]"
        @click.self="consentOpen = false"
      >
        <section class="flex max-h-[80vh] w-full flex-col rounded-t-[24px] bg-white">
          <header class="border-b border-paper-line/70 px-5 py-4">
            <h2 class="text-[15px] font-semibold text-ink-900">{{ consentTitle }}</h2>
            <p class="num mt-0.5 text-[11.5px] text-muted-500">
              版本 {{ consentDoc?.version || '—' }} · 更新于 {{ consentDoc?.updated_at || '—' }}
            </p>
          </header>
          <div class="min-h-0 flex-1 overflow-y-auto whitespace-pre-wrap px-5 py-4 text-[12px] leading-relaxed text-muted-600">
            {{ consentDoc?.content || '告知内容加载中，请稍后重试' }}
          </div>
          <footer class="border-t border-paper-line/70 px-5 py-3">
            <button class="btn-primary" @click="consent = true; consentOpen = false">我已阅读并同意</button>
          </footer>
        </section>
      </div>
    </Teleport>
  </div>
</template>
