<script setup lang="ts">
import { computed, ref } from 'vue'
import { useRouter } from 'vue-router'
import { KeyRound, ShieldCheck } from 'lucide-vue-next'
import UiButton from '@/components/ui/UiButton.vue'
import { api, clearTokens } from '@/lib/api'
import { toast } from '@/lib/toast'

const router = useRouter()

const oldPassword = ref('')
const newPassword = ref('')
const confirmPassword = ref('')
const loading = ref(false)
const error = ref('')

const hint = computed(() => {
  if (!newPassword.value) return ''
  if (newPassword.value.length < 8) return '至少 8 位'
  if (!/[a-zA-Z]/.test(newPassword.value) || !/\d/.test(newPassword.value)) {
    return '需同时包含字母与数字'
  }
  if (confirmPassword.value && confirmPassword.value !== newPassword.value) {
    return '两次输入不一致'
  }
  return ''
})

const canSubmit = computed(
  () =>
    Boolean(oldPassword.value && newPassword.value && confirmPassword.value) &&
    !hint.value &&
    !loading.value,
)

async function submit(): Promise<void> {
  if (!canSubmit.value) return
  error.value = ''
  loading.value = true
  try {
    await api.post('/admin/auth/change-password', {
      old_password: oldPassword.value,
      new_password: newPassword.value,
    })
    toast.success('密码已更新', '请使用新密码重新登录')
    clearTokens()
    await router.replace('/login')
  } catch (err) {
    error.value = err instanceof Error ? err.message : '修改失败，请稍后重试'
  } finally {
    loading.value = false
  }
}
</script>

<template>
  <div class="grid min-h-screen place-items-center bg-paper px-5 py-12">
    <div class="w-full max-w-[420px] rounded-2xl border border-paper-line bg-white p-8 shadow-sm">
      <div class="mb-6 flex items-center gap-3">
        <span class="grid h-10 w-10 place-items-center rounded-xl bg-brand-50 text-brand-600">
          <KeyRound class="h-5 w-5" :stroke-width="1.8" />
        </span>
        <div>
          <p class="eyebrow">首次登录</p>
          <h1 class="display text-[22px] text-ink-900">请先修改初始密码</h1>
        </div>
      </div>

      <p class="mb-6 flex items-start gap-2 rounded-lg bg-amber-50 px-3 py-2 text-[12px] leading-relaxed text-amber-700">
        <ShieldCheck class="mt-0.5 h-3.5 w-3.5 shrink-0" />
        初始密码由管理员设置或系统生成，修改后才能进入后台。新密码需同时包含字母与数字，至少 8 位。
      </p>

      <form class="space-y-4" @submit.prevent="submit">
        <label class="block">
          <span class="mb-1.5 block text-[13px] font-medium text-ink-800">当前密码</span>
          <input v-model="oldPassword" type="password" class="field" autocomplete="current-password" />
        </label>
        <label class="block">
          <span class="mb-1.5 block text-[13px] font-medium text-ink-800">新密码</span>
          <input v-model="newPassword" type="password" class="field" autocomplete="new-password" />
        </label>
        <label class="block">
          <span class="mb-1.5 block text-[13px] font-medium text-ink-800">确认新密码</span>
          <input v-model="confirmPassword" type="password" class="field" autocomplete="new-password" />
        </label>

        <p v-if="hint" class="text-[11px] text-amber-600">{{ hint }}</p>
        <p v-if="error" class="text-[12px] text-red-500">{{ error }}</p>

        <UiButton type="submit" block size="lg" :loading="loading" :disabled="!canSubmit">
          保存并重新登录
        </UiButton>
      </form>
    </div>
  </div>
</template>
