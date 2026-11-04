<script setup lang="ts">
/** 首次登录强制改密：初始密码为学号后 6 位 + Qm，必须先修改。 */
import { computed, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { Check, Eye, EyeOff, KeyRound, ShieldCheck } from 'lucide-vue-next'
import { api } from '@/lib/api'
import { clearStudentSession, session } from '@/lib/store'

const router = useRouter()
const route = useRoute()

const oldPassword = ref('')
const newPassword = ref('')
const confirm = ref('')
const show = ref(false)
const loading = ref(false)
const error = ref('')

const isFirst = computed(() => route.query.first === '1' || session.me?.must_change_password)

const rules = computed(() => [
  { label: '已填写当前密码', ok: Boolean(oldPassword.value) },
  { label: '至少 8 位字符', ok: newPassword.value.length >= 8 },
  { label: '同时包含字母与数字', ok: /[A-Za-z]/.test(newPassword.value) && /\d/.test(newPassword.value) },
  { label: '与原密码不同', ok: Boolean(newPassword.value) && newPassword.value !== oldPassword.value },
  { label: '两次输入一致', ok: Boolean(confirm.value) && confirm.value === newPassword.value },
])

const canSubmit = computed(() => rules.value.every((r) => r.ok))

async function submit(): Promise<void> {
  error.value = ''
  if (!canSubmit.value) {
    error.value = '请按提示完成密码设置'
    return
  }
  loading.value = true
  try {
    await api.post('/student/auth/change-password', {
      old_password: oldPassword.value,
      new_password: newPassword.value,
    })
    // 改密成功后后端 pv 已变化，旧 access/refresh 都失效；这里只清本地
    clearStudentSession()
    await router.replace({ path: '/login', query: { changed: '1' } })
  } catch (err) {
    error.value = err instanceof Error ? err.message : '修改失败，请重试'
  } finally {
    loading.value = false
  }
}
</script>

<template>
  <div class="min-h-screen bg-paper-soft px-4 py-8">
    <div class="mx-auto max-w-md">
      <div class="mb-5 flex items-center gap-2">
        <span class="grid h-9 w-9 place-items-center rounded-xl bg-brand-500 text-white">
          <KeyRound class="h-4 w-4" />
        </span>
        <div>
          <p class="text-[11px] uppercase tracking-[0.2em] text-muted-400">Security</p>
          <h1 class="text-[17px] font-semibold text-ink-900">设置新密码</h1>
        </div>
      </div>

      <div class="card p-5">
        <p v-if="isFirst" class="mb-4 rounded-lg bg-amber-50 px-3 py-2 text-[11.5px] leading-relaxed text-amber-700">
          你的账号仍在使用初始密码（学号后 6 位 + Qm）。为保护个人信息，请先设置新密码后再办理报到。
        </p>

        <form class="space-y-3.5" @submit.prevent="submit">
          <label class="block">
            <span class="mb-1.5 block text-[12px] font-medium text-ink-800">当前密码</span>
            <div class="relative">
              <input
                v-model="oldPassword"
                :type="show ? 'text' : 'password'"
                maxlength="64"
                class="field pr-11"
                placeholder="请输入当前密码"
                autocomplete="current-password"
              />
              <button
                type="button"
                class="absolute right-2 top-1/2 -translate-y-1/2 rounded-lg p-2 text-muted-400"
                @click="show = !show"
              >
                <component :is="show ? EyeOff : Eye" class="h-[18px] w-[18px]" />
              </button>
            </div>
          </label>

          <label class="block">
            <span class="mb-1.5 block text-[12px] font-medium text-ink-800">新密码</span>
            <input
              v-model="newPassword"
              :type="show ? 'text' : 'password'"
              maxlength="64"
              class="field"
              placeholder="8 位以上，含字母与数字"
              autocomplete="new-password"
            />
          </label>

          <label class="block">
            <span class="mb-1.5 block text-[12px] font-medium text-ink-800">确认新密码</span>
            <input
              v-model="confirm"
              :type="show ? 'text' : 'password'"
              maxlength="64"
              class="field"
              placeholder="再次输入新密码"
              autocomplete="new-password"
            />
          </label>

          <ul class="space-y-1 rounded-lg bg-paper-soft px-3 py-2.5">
            <li
              v-for="r in rules"
              :key="r.label"
              class="flex items-center gap-1.5 text-[11.5px]"
              :class="r.ok ? 'text-teal-700' : 'text-muted-400'"
            >
              <Check class="h-3 w-3" :class="r.ok ? 'opacity-100' : 'opacity-30'" />
              {{ r.label }}
            </li>
          </ul>

          <p v-if="error" class="rounded-lg bg-red-50 px-3 py-2 text-[12px] text-red-600">{{ error }}</p>

          <button type="submit" class="btn-primary" :disabled="loading || !canSubmit">
            {{ loading ? '提交中…' : '保存并重新登录' }}
          </button>
        </form>

        <div class="mt-4 flex items-center justify-center gap-1.5 text-xs text-muted-500">
          <ShieldCheck class="h-3.5 w-3.5" />
          修改后旧登录凭证立即失效
        </div>
      </div>
    </div>
  </div>
</template>
