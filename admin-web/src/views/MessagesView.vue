<script setup lang="ts">
/** 消息群发：全校/院系/个人三档受众 + 一键催办。 */
import { computed, onMounted, reactive, ref } from 'vue'
import { BellRing, Send, Users } from 'lucide-vue-next'
import PageHeader from '@/components/PageHeader.vue'
import UiButton from '@/components/ui/UiButton.vue'
import UiConfirm from '@/components/ui/UiConfirm.vue'
import { api } from '@/lib/api'
import { hasPerm } from '@/lib/auth'
import { reportError, toast } from '@/lib/toast'
import { lengthProblem } from '@shared/validation'

interface SentItem {
  id: string
  title: string
  category: string
  audience: string
  is_auto: boolean
  sender_name: string
  created_at: string
}

const list = ref<SentItem[]>([])
const total = ref(0)
const page = ref(1)
const loadingMore = ref(false)
const loadError = ref(false)
const sending = ref(false)
const reminding = ref(false)
const confirmTarget = ref<'send' | 'remind' | null>(null)
const canWrite = computed(() => hasPerm('notice:write'))
const departments = ref<{ id: string; name: string }[]>([])

const form = reactive({
  title: '',
  body: '',
  category: 'notice',
  audience: 'all',
  department_id: '',
})

const errors = reactive({ title: '', body: '', department_id: '' })

function validate(): boolean {
  errors.title = form.title.trim()
    ? lengthProblem(form.title, 4, 60, '消息标题')
    : '请填写消息标题'
  errors.body = form.body.trim() ? lengthProblem(form.body, 4, 2000, '正文') : '请填写正文'
  errors.department_id =
    form.audience === 'dept' && !form.department_id ? '请选择要发送的院系' : ''
  return !errors.title && !errors.body && !errors.department_id
}

const CATEGORY_LABEL: Record<string, string> = {
  notice: '公告',
  todo: '待办',
  approval: '审批',
  system: '系统',
}

async function load(append = false): Promise<void> {
  loadError.value = false
  try {
    const data = await api.get<{ items: SentItem[]; total: number }>('/admin/messages', {
      page: page.value,
      size: 30,
    })
    list.value = append ? [...list.value, ...data.items] : data.items
    total.value = data.total
  } catch (err) {
    reportError(err, '读取消息失败')
    loadError.value = true
  }
}

async function loadMore(): Promise<void> {
  if (loadingMore.value || list.value.length >= total.value) return
  loadingMore.value = true
  const next = page.value + 1
  page.value = next
  try {
    await load(true)
    // 失败时回退页码，避免下次「加载更多」跳过一整页
    if (loadError.value) page.value = next - 1
  } finally {
    loadingMore.value = false
  }
}

async function loadDepartments(): Promise<void> {
  try {
    departments.value = await api.get<{ id: string; name: string }[]>(
      '/admin/school/departments/all',
    )
  } catch (err) {
    console.error('[messages] 读取院系失败', err)
  }
}

function submit(): void {
  if (!validate()) {
    toast.error('请检查填写内容', errors.title || errors.body || errors.department_id)
    return
  }
  confirmTarget.value = 'send'
}

async function doSend(): Promise<void> {
  sending.value = true
  try {
    await api.post('/admin/messages', {
      title: form.title.trim(),
      body: form.body.trim(),
      category: form.category,
      audience: form.audience,
      department_id: form.audience === 'dept' ? form.department_id : null,
    })
    toast.success('消息已发送')
    form.title = ''
    form.body = ''
    await load()
  } catch (err) {
    reportError(err, '发送失败')
  } finally {
    sending.value = false
    confirmTarget.value = null
  }
}

function remind(): void {
  confirmTarget.value = 'remind'
}

async function doRemind(): Promise<void> {
  reminding.value = true
  try {
    const res = await api.post<{ sent: number; message: string }>('/admin/messages/remind')
    toast.success(res.message)
    await load()
  } catch (err) {
    reportError(err, '催办失败')
  } finally {
    reminding.value = false
    confirmTarget.value = null
  }
}

async function runConfirm(): Promise<void> {
  if (confirmTarget.value === 'send') await doSend()
  else if (confirmTarget.value === 'remind') await doRemind()
}

onMounted(() => {
  void load()
  void loadDepartments()
})
</script>

<template>
  <div>
    <PageHeader
      eyebrow="MESSAGES"
      title="消息与催办"
      description="给全校、某个院系或单个新生推送站内消息。学生登录后会在消息中心与首页看到未读提醒。"
    >
      <UiButton v-if="canWrite" variant="outline" :loading="reminding" @click="remind">
        <template #icon><BellRing class="h-3.5 w-3.5" /></template>
        一键催办未开始的新生
      </UiButton>
    </PageHeader>

    <div class="grid gap-4 lg:grid-cols-[minmax(0,420px)_1fr]">
      <section class="card p-5">
        <h2 class="text-[14px] font-semibold text-ink-900">发送新消息</h2>
        <div class="mt-4 space-y-3">
          <label class="block">
            <span class="mb-1.5 block text-[12px] font-medium text-ink-800">标题</span>
            <input
              v-model="form.title"
              class="field"
              maxlength="60"
              :class="errors.title ? 'field-error' : ''"
              placeholder="例如：报到当天请携带录取通知书"
              @blur="errors.title = form.title.trim() ? lengthProblem(form.title, 4, 60, '消息标题') : '请填写消息标题'"
            />
            <span v-if="errors.title" class="mt-1 block text-[11px] text-red-500">{{ errors.title }}</span>
          </label>
          <label class="block">
            <span class="mb-1.5 block text-[12px] font-medium text-ink-800">正文</span>
            <textarea
              v-model="form.body"
              rows="4"
              maxlength="2000"
              class="field resize-none"
              :class="errors.body ? 'field-error' : ''"
              placeholder="说明时间、地点与注意事项"
              @blur="errors.body = form.body.trim() ? lengthProblem(form.body, 4, 2000, '正文') : '请填写正文'"
            />
            <span v-if="errors.body" class="mt-1 block text-[11px] text-red-500">{{ errors.body }}</span>
            <span class="mt-1 block text-right text-[10.5px] text-slateish-400">{{ form.body.length }}/2000</span>
          </label>
          <div class="grid grid-cols-2 gap-3">
            <label class="block">
              <span class="mb-1.5 block text-[12px] font-medium text-ink-800">类型</span>
              <select v-model="form.category" class="field">
                <option value="notice">公告</option>
                <option value="todo">待办</option>
                <option value="approval">审批</option>
                <option value="system">系统</option>
              </select>
            </label>
            <label class="block">
              <span class="mb-1.5 block text-[12px] font-medium text-ink-800">受众</span>
              <select v-model="form.audience" class="field">
                <option value="all">全校新生</option>
                <option value="dept">指定院系</option>
              </select>
            </label>
          </div>
          <label v-if="form.audience === 'dept'" class="block">
            <span class="mb-1.5 block text-[12px] font-medium text-ink-800">院系</span>
            <select
              v-model="form.department_id"
              class="field"
              :class="errors.department_id ? 'field-error' : ''"
            >
              <option value="">请选择</option>
              <option v-for="d in departments" :key="d.id" :value="d.id">{{ d.name }}</option>
            </select>
            <span v-if="errors.department_id" class="mt-1 block text-[11px] text-red-500">
              {{ errors.department_id }}
            </span>
          </label>
          <UiButton v-if="canWrite" block :loading="sending" @click="submit">
            <template #icon><Send class="h-3.5 w-3.5" /></template>
            发送
          </UiButton>
        </div>
      </section>

      <section class="card overflow-hidden">
        <div class="flex items-center justify-between border-b border-paper-line/70 px-5 py-3.5">
          <h2 class="text-[14px] font-semibold text-ink-900">已发送</h2>
          <span class="tag bg-paper-soft text-xs text-slateish-500">
            <Users class="mr-1 inline h-3 w-3" />共 {{ total }} 条
          </span>
        </div>
        <div class="max-h-[560px] overflow-y-auto">
          <div v-if="loadError" class="flex flex-col items-center gap-2 px-5 py-12 text-center">
            <p class="text-[12.5px] font-medium text-ink-800">读取消息失败</p>
            <UiButton size="sm" variant="outline" @click="load()">重新加载</UiButton>
          </div>
          <p v-else-if="!list.length" class="px-5 py-14 text-center text-[12px] text-slateish-400">
            还没有发送过消息
          </p>
          <div
            v-for="item in list"
            :key="item.id"
            class="border-b border-paper-line/50 px-5 py-3 last:border-0"
          >
            <div class="flex items-start justify-between gap-3">
              <p class="min-w-0 flex-1 truncate text-[13px] text-ink-900">{{ item.title }}</p>
              <span class="tag shrink-0 bg-paper-soft text-xs text-slateish-500">
                {{ CATEGORY_LABEL[item.category] || item.category }}
              </span>
            </div>
            <p class="mt-1 text-xs text-slateish-500">
              {{ item.audience === 'all' ? '全校' : item.audience === 'dept' ? '指定院系' : '个人' }}
              · {{ item.sender_name }}
              <span v-if="item.is_auto" class="ml-1 text-amber-600">自动</span>
              · {{ item.created_at.slice(5, 16).replace('T', ' ') }}
            </p>
          </div>
          <div v-if="list.length < total" class="px-5 py-3 text-center">
            <UiButton size="sm" variant="outline" :loading="loadingMore" @click="loadMore">
              加载更多（已显示 {{ list.length }}/{{ total }}）
            </UiButton>
          </div>
        </div>
      </section>
    </div>

    <UiConfirm
      :model-value="Boolean(confirmTarget)"
      :title="confirmTarget === 'send' ? '发送消息' : '一键催办'"
      :message="
        confirmTarget === 'send'
          ? `确定向${form.audience === 'all' ? '全校新生' : '指定院系'}发送「${form.title}」？`
          : '将向所有未开始报到的新生发送催办消息。'
      "
      :hint="
        confirmTarget === 'send'
          ? '站内消息发送后无法撤回，请确认标题与正文无误。'
          : '学生会在消息中心与首页收到未读提醒。'
      "
      :confirm-text="confirmTarget === 'send' ? '确认发送' : '确认催办'"
      :loading="sending || reminding"
      @update:model-value="confirmTarget = null"
      @confirm="runConfirm"
    />
  </div>
</template>
