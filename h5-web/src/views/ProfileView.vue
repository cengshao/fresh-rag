<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { useRouter } from 'vue-router'
import {
  BedDouble, Building2, ChevronRight, GraduationCap, HeartHandshake, IdCard, KeyRound,
  LogOut, Phone, ShieldCheck, Train, X,
} from 'lucide-vue-next'
import { api } from '@/lib/api'
import { loadMe, logoutStudent, pushToast, reportError, session } from '@/lib/store'
import { firstError, hasError, validatePasswordChange, type FormErrors } from '@/lib/validate'

interface ProfileData {
  id: string
  student_no: string
  name: string
  gender: string
  id_card_mask: string
  phone: string
  email: string
  class_name: string
  college: string
  major: string
  dorm: string
  room_no: string
  bed_no: string
  hometown: string
  emergency_contact: string
  emergency_phone: string
  checkin_status: string
  progress_percent: number
  materials: { id: string; label: string; status: string; file_name: string }[]
}

const router = useRouter()
const data = ref<ProfileData | null>(null)
const loading = ref(true)
const loadError = ref(false)
const pwdOpen = ref(false)
const oldPwd = ref('')
const newPwd = ref('')
const confirmPwd = ref('')
const saving = ref(false)
const pwdErrors = ref<FormErrors>({})

function clearPwdError(key: string): void {
  if (!pwdErrors.value[key]) return
  const next = { ...pwdErrors.value }
  delete next[key]
  pwdErrors.value = next
}

const me = computed(() => session.me)

const materialStats = computed(() => {
  const list = data.value?.materials || []
  return {
    total: list.length,
    approved: list.filter((m) => m.status === 'approved').length,
    pending: list.filter((m) => m.status === 'pending').length,
    rejected: list.filter((m) => m.status === 'rejected').length,
  }
})

async function load(): Promise<void> {
  loading.value = true
  try {
    await loadMe(true)
    data.value = await api.get<ProfileData>('/student/profile')
  } catch (err) {
    console.error('[profile] 加载失败', err)
    loadError.value = true
  } finally {
    loading.value = false
  }
}

async function changePassword(): Promise<void> {
  const problems = validatePasswordChange(oldPwd.value, newPwd.value, confirmPwd.value)
  pwdErrors.value = problems
  if (hasError(problems)) {
    pushToast(firstError(problems), undefined, 'error')
    return
  }
  saving.value = true
  try {
    await api.post('/student/auth/change-password', {
      old_password: oldPwd.value,
      new_password: newPwd.value,
    })
    pushToast('密码已修改', '下次登录请使用新密码', 'success')
    pwdOpen.value = false
    oldPwd.value = ''
    newPwd.value = ''
    confirmPwd.value = ''
    pwdErrors.value = {}
  } catch (err) {
    reportError(err, '修改密码失败')
  } finally {
    saving.value = false
  }
}

async function logout(): Promise<void> {
  await logoutStudent()
  pushToast('已退出登录', undefined, 'info')
  router.replace('/login')
}

onMounted(load)
</script>

<template>
  <div class="min-h-screen bg-paper pb-6">
    <div
      v-if="loadError"
      class="mx-4 mt-3 flex items-center justify-between gap-2 rounded-xl border border-red-100 bg-red-50 px-3.5 py-2.5 text-[11.5px] text-red-600"
    >
      <span>加载失败，可能是网络中断，请重试</span>
      <button class="shrink-0 underline" @click="load">重新加载</button>
    </div>

    <!-- 头部 -->
    <section class="relative overflow-hidden rounded-b-[26px] bg-gradient-to-br from-ink-800 to-ink-950 px-5 pb-14 pt-10 text-white">
      <div class="grain absolute inset-0 opacity-25" />
      <div class="relative flex items-center gap-4">
        <div class="grid h-16 w-16 place-items-center rounded-2xl bg-gradient-to-br from-brand-400 to-teal-500 font-display text-[22px] font-semibold">
          {{ data?.name?.slice(-1) || me?.name?.slice(-1) || '新' }}
        </div>
        <div class="min-w-0 flex-1">
          <p class="display truncate text-[22px] leading-tight">{{ data?.name || me?.name || '同学' }}</p>
          <p class="num mt-1 text-[11px] text-white/55">{{ data?.student_no || me?.student_no }}</p>
          <div class="mt-1.5 flex flex-wrap gap-1.5">
            <span class="chip bg-white/12 text-white/80">{{ data?.college }}</span>
            <span class="chip bg-white/12 text-white/80">{{ data?.class_name }}</span>
          </div>
        </div>
      </div>
    </section>

    <!-- 报到状态 -->
    <section class="relative -mt-9 px-4">
      <div class="card grid grid-cols-3 divide-x divide-paper-line p-0">
        <div class="px-3 py-3.5 text-center">
          <p class="num text-[19px] font-semibold text-brand-600">{{ data?.progress_percent ?? 0 }}%</p>
          <p class="mt-0.5 text-xs text-muted-500">报到完成度</p>
        </div>
        <div class="px-3 py-3.5 text-center">
          <p class="num text-[19px] font-semibold text-emerald-600">{{ materialStats.approved }}</p>
          <p class="mt-0.5 text-xs text-muted-500">材料已通过</p>
        </div>
        <div class="px-3 py-3.5 text-center">
          <p class="num text-[19px] font-semibold text-amber-600">{{ materialStats.pending }}</p>
          <p class="mt-0.5 text-xs text-muted-500">待审核</p>
        </div>
      </div>
    </section>

    <!-- 学籍信息 -->
    <section class="mt-4 px-4">
      <h2 class="mb-2 text-[13px] font-semibold text-ink-900">学籍与住宿</h2>
      <div class="card divide-y divide-paper-line/70">
        <div class="flex items-center gap-3 px-4 py-3">
          <GraduationCap class="h-4 w-4 shrink-0 text-muted-400" />
          <span class="w-16 shrink-0 text-[11.5px] text-muted-400">专业</span>
          <span class="min-w-0 flex-1 truncate text-[12.5px] text-ink-800">{{ data?.major || '—' }}</span>
        </div>
        <div class="flex items-center gap-3 px-4 py-3">
          <Building2 class="h-4 w-4 shrink-0 text-muted-400" />
          <span class="w-16 shrink-0 text-[11.5px] text-muted-400">宿舍</span>
          <span class="min-w-0 flex-1 truncate text-[12.5px] text-ink-800">
            {{ data?.dorm || '—' }} {{ data?.room_no }} 室
          </span>
        </div>
        <div class="flex items-center gap-3 px-4 py-3">
          <BedDouble class="h-4 w-4 shrink-0 text-muted-400" />
          <span class="w-16 shrink-0 text-[11.5px] text-muted-400">床位</span>
          <span class="min-w-0 flex-1 truncate text-[12.5px] text-ink-800">{{ data?.bed_no || '—' }} 号床</span>
        </div>
        <div class="flex items-center gap-3 px-4 py-3">
          <IdCard class="h-4 w-4 shrink-0 text-muted-400" />
          <span class="w-16 shrink-0 text-[11.5px] text-muted-400">身份证</span>
          <span class="num min-w-0 flex-1 truncate text-[12.5px] text-ink-800">{{ data?.id_card_mask || '—' }}</span>
        </div>
        <div class="flex items-center gap-3 px-4 py-3">
          <Phone class="h-4 w-4 shrink-0 text-muted-400" />
          <span class="w-16 shrink-0 text-[11.5px] text-muted-400">手机号</span>
          <span class="num min-w-0 flex-1 truncate text-[12.5px] text-ink-800">{{ data?.phone || '—' }}</span>
        </div>
      </div>
    </section>

    <!-- 材料 -->
    <section v-if="data?.materials?.length" class="mt-4 px-4">
      <h2 class="mb-2 text-[13px] font-semibold text-ink-900">已提交材料</h2>
      <div class="card divide-y divide-paper-line/70">
        <div v-for="m in data.materials" :key="m.id" class="flex items-center gap-2 px-4 py-2.5">
          <span class="min-w-0 flex-1 truncate text-[12px] text-ink-800">{{ m.label }}</span>
          <span
            class="chip shrink-0"
            :class="
              m.status === 'approved'
                ? 'bg-emerald-50 text-emerald-600'
                : m.status === 'rejected'
                  ? 'bg-red-50 text-red-500'
                  : 'bg-amber-50 text-amber-600'
            "
          >
            {{ m.status === 'approved' ? '已通过' : m.status === 'rejected' ? '已驳回' : '待审核' }}
          </span>
        </div>
      </div>
    </section>

    <!-- 操作 -->
    <section class="mt-4 px-4">
      <div class="card divide-y divide-paper-line/70">
        <button class="flex w-full items-center gap-3 px-4 py-3.5" @click="pwdOpen = true; pwdErrors = {}">
          <KeyRound class="h-4 w-4 text-muted-400" />
          <span class="flex-1 text-left text-[12.5px] text-ink-800">修改登录密码</span>
          <ChevronRight class="h-4 w-4 text-muted-300" />
        </button>
        <button class="flex w-full items-center gap-3 px-4 py-3.5" @click="router.push('/dorm')">
          <BedDouble class="h-4 w-4 text-muted-400" />
          <span class="flex-1 text-left text-[12.5px] text-ink-800">我的床位</span>
          <ChevronRight class="h-4 w-4 text-muted-300" />
        </button>
        <button class="flex w-full items-center gap-3 px-4 py-3.5" @click="router.push('/arrival')">
          <Train class="h-4 w-4 text-muted-400" />
          <span class="flex-1 text-left text-[12.5px] text-ink-800">到站登记</span>
          <ChevronRight class="h-4 w-4 text-muted-300" />
        </button>
        <button class="flex w-full items-center gap-3 px-4 py-3.5" @click="router.push('/request')">
          <HeartHandshake class="h-4 w-4 text-muted-400" />
          <span class="flex-1 text-left text-[12.5px] text-ink-800">绿色通道申请</span>
          <ChevronRight class="h-4 w-4 text-muted-300" />
        </button>

        <button class="flex w-full items-center gap-3 px-4 py-3.5" @click="router.push('/chat')">
          <ShieldCheck class="h-4 w-4 text-muted-400" />
          <span class="flex-1 text-left text-[12.5px] text-ink-800">智能问答助手</span>
          <ChevronRight class="h-4 w-4 text-muted-300" />
        </button>
        <button class="flex w-full items-center gap-3 px-4 py-3.5" @click="logout">
          <LogOut class="h-4 w-4 text-red-400" />
          <span class="flex-1 text-left text-[12.5px] text-red-500">退出登录</span>
        </button>
      </div>
    </section>

    <p class="mt-6 px-6 text-center text-[10px] leading-relaxed text-muted-400">
      你的身份证号、联系方式等个人信息仅用于迎新业务办理，全程加密存储。<br />
      如需更正信息，请联系所在学院辅导员。
    </p>

    <!-- 改密 -->
    <Teleport to="body">
      <Transition
        enter-active-class="transition duration-250 ease-out"
        enter-from-class="opacity-0"
        leave-active-class="transition duration-150 ease-in"
        leave-to-class="opacity-0"
      >
        <div v-if="pwdOpen" class="fixed inset-0 z-40 flex items-end justify-center">
          <div class="absolute inset-0 bg-ink-950/40 backdrop-blur-[2px]" @click="pwdOpen = false" />
          <div class="relative w-full max-w-[480px] animate-fade-up rounded-t-3xl bg-white p-5 pb-7">
            <div class="mb-3 flex items-center justify-between">
              <h3 class="text-[16px] font-semibold text-ink-900">修改密码</h3>
              <button class="rounded-lg p-1.5 text-muted-400" @click="pwdOpen = false">
                <X class="h-4 w-4" />
              </button>
            </div>
            <div class="space-y-3">
              <div>
                <input
                  v-model="oldPwd"
                  type="password"
                  maxlength="64"
                  class="field"
                  :class="pwdErrors.oldPassword ? 'field-error' : ''"
                  placeholder="当前密码"
                  autocomplete="current-password"
                  @input="clearPwdError('oldPassword')"
                />
                <span v-if="pwdErrors.oldPassword" class="mt-1 block text-[11px] text-red-500">{{ pwdErrors.oldPassword }}</span>
              </div>
              <div>
                <input
                  v-model="newPwd"
                  type="password"
                  maxlength="64"
                  class="field"
                  :class="pwdErrors.newPassword ? 'field-error' : ''"
                  placeholder="新密码（至少 8 位，含字母与数字）"
                  autocomplete="new-password"
                  @input="clearPwdError('newPassword')"
                />
                <span v-if="pwdErrors.newPassword" class="mt-1 block text-[11px] text-red-500">{{ pwdErrors.newPassword }}</span>
              </div>
              <div>
                <input
                  v-model="confirmPwd"
                  type="password"
                  maxlength="64"
                  class="field"
                  :class="pwdErrors.confirm ? 'field-error' : ''"
                  placeholder="再次输入新密码"
                  autocomplete="new-password"
                  @input="clearPwdError('confirm')"
                />
                <span v-if="pwdErrors.confirm" class="mt-1 block text-[11px] text-red-500">{{ pwdErrors.confirm }}</span>
              </div>
            </div>
            <button class="btn-primary mt-4" :disabled="saving" @click="changePassword">
              {{ saving ? '提交中…' : '确认修改' }}
            </button>
          </div>
        </div>
      </Transition>
    </Teleport>
  </div>
</template>
