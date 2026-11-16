<script setup lang="ts">
import { computed, onMounted, ref, watch } from 'vue'
import { useRouter } from 'vue-router'
import {
  CheckCircle2, Copy, GitBranch, Layers, PencilLine, Plus, Rocket, Trash2, Users,
} from 'lucide-vue-next'
import PageHeader from '@/components/PageHeader.vue'
import FormModal from '@/components/FormModal.vue'
import UiButton from '@/components/ui/UiButton.vue'
import UiBadge from '@/components/ui/UiBadge.vue'
import UiModal from '@/components/ui/UiModal.vue'
import UiConfirm from '@/components/ui/UiConfirm.vue'
import { api, type Paged } from '@/lib/api'
import { hasPerm } from '@/lib/auth'
import { currentCampus, hasCampus } from '@/lib/campus'
import { FLOW_STATUS, formatDateTime } from '@/lib/format'
import { reportError, toast } from '@/lib/toast'
import type { FieldSpec, FlowTemplate } from '@/lib/types'

const router = useRouter()
const items = ref<FlowTemplate[]>([])
const loading = ref(true)
const createOpen = ref(false)
const creating = ref(false)
const confirmDelete = ref<FlowTemplate | null>(null)
const acting = ref('')

const createFields: FieldSpec[] = [
  { key: 'name', label: '流程名称', required: true, placeholder: '如：2027 级新生报到流程', span: 12, maxLength: 60, minLength: 2 },
  {
    key: 'code',
    label: '流程编码',
    required: true,
    hint: '同一校区内唯一，用于版本管理',
    placeholder: '如：freshman-2027',
    span: 12,
    maxLength: 40,
    pattern: '^[A-Za-z0-9][A-Za-z0-9_-]{1,39}$',
    patternMessage: '流程编码只能用字母、数字、- 和 _，且以字母或数字开头',
  },
  {
    key: 'audience',
    label: '适用对象',
    type: 'select',
    span: 6,
    options: [
      { label: '全部新生', value: 'all' },
      { label: '本科', value: '本科' },
      { label: '专科', value: '专科' },
      { label: '研究生', value: '研究生' },
    ],
  },
  { key: 'description', label: '流程说明', type: 'textarea', rows: 3, span: 12, maxLength: 500 },
]

const published = computed(() => items.value.filter((i) => i.status === 'published'))
const drafts = computed(() => items.value.filter((i) => i.status !== 'published'))

async function load(): Promise<void> {
  if (!currentCampus.value) {
    loading.value = false
    return
  }
  loading.value = true
  try {
    const data = await api.get<Paged<FlowTemplate>>('/admin/flow/templates', {
      campus_id: currentCampus.value.id,
      size: 100,
    })
    items.value = data.items
  } catch (err) {
    reportError(err, '加载流程模板失败')
  } finally {
    loading.value = false
  }
}

async function create(payload: Record<string, unknown>): Promise<void> {
  if (!currentCampus.value) return
  creating.value = true
  try {
    const tpl = await api.post<FlowTemplate>('/admin/flow/templates', {
      ...payload,
      campus_id: currentCampus.value.id,
      nodes: [],
    })
    createOpen.value = false
    toast.success('流程已创建', '接下来为它编排报到环节')
    await router.push(`/flows/${tpl.id}`)
  } catch (err) {
    reportError(err, '创建流程失败')
  } finally {
    creating.value = false
  }
}

const canWrite = computed(() => hasPerm('flow:write'))
const activateTarget = ref<FlowTemplate | null>(null)

function askActivate(tpl: FlowTemplate): void {
  activateTarget.value = tpl
}

async function runActivate(): Promise<void> {
  const tpl = activateTarget.value
  if (!tpl) return
  await act(tpl, 'activate')
  activateTarget.value = null
}

async function act(tpl: FlowTemplate, action: 'publish' | 'activate' | 'duplicate'): Promise<void> {
  acting.value = tpl.id
  try {
    await api.post(`/admin/flow/templates/${tpl.id}/${action}`)
    const labels = { publish: '已发布', activate: '已启用', duplicate: '已复制为新版本' }
    toast.success(`${tpl.name} ${labels[action]}`)
    await load()
  } catch (err) {
    reportError(err, '操作失败')
  } finally {
    acting.value = ''
  }
}

async function remove(): Promise<void> {
  if (!confirmDelete.value) return
  try {
    await api.del(`/admin/flow/templates/${confirmDelete.value.id}`)
    toast.success('流程已删除')
    confirmDelete.value = null
    await load()
  } catch (err) {
    reportError(err, '删除流程失败')
  }
}

watch(() => currentCampus.value?.id, load)
onMounted(load)
</script>

<template>
  <div>
    <PageHeader
      eyebrow="Check-in Flow"
      title="迎新流程"
      description="用版本化的流程模板管理报到链路。同一校区只能有一个生效版本，修改流程时先复制新版本，验证无误后再启用。"
    >
      <UiButton v-if="canWrite" :disabled="!hasCampus" @click="createOpen = true">
        <template #icon><Plus class="h-4 w-4" /></template>
        新建流程
      </UiButton>
    </PageHeader>

    <div v-if="!hasCampus" class="card px-6 py-10 text-center text-sm text-slateish-500">
      当前账号没有校区查看权限，请联系学校管理员分配 campus:read 权限。
    </div>

    <div v-else-if="loading" class="grid gap-4 md:grid-cols-2">
      <div v-for="i in 4" :key="i" class="card h-44 p-5">
        <div class="skeleton h-4 w-32" />
        <div class="skeleton mt-3 h-3 w-48" />
        <div class="skeleton mt-8 h-8 w-full" />
      </div>
    </div>

    <div v-else-if="!items.length" class="card flex flex-col items-center px-6 py-16 text-center">
      <div class="grid h-12 w-12 place-items-center rounded-2xl bg-brand-50">
        <GitBranch class="h-5 w-5 text-brand-500" />
      </div>
      <p class="mt-3 text-[15px] font-medium text-ink-900">还没有任何流程模板</p>
      <p class="mt-1 max-w-md text-[13px] leading-relaxed text-slateish-500">
        新建一个流程，把「信息确认 → 材料上传 → 宿舍确认 → 费用缴纳 → 现场核验」等环节串起来，新生就能在手机上按步骤办理。
      </p>
      <UiButton class="mt-4" @click="createOpen = true">创建第一个流程</UiButton>
    </div>

    <div v-else class="space-y-6">
      <section v-if="published.length">
        <p class="eyebrow mb-2.5">已发布</p>
        <div class="grid gap-4 md:grid-cols-2">
          <article
            v-for="tpl in published"
            :key="tpl.id"
            class="card group relative overflow-hidden p-5 transition duration-300 hover:shadow-lift"
          >
            <div
              v-if="tpl.is_active"
              class="absolute left-0 top-0 h-full w-[3px] bg-gradient-to-b from-brand-500 to-teal-500"
            />
            <div class="flex items-start justify-between gap-3">
              <div class="min-w-0">
                <div class="flex items-center gap-2">
                  <h3 class="truncate text-[15px] font-semibold text-ink-900">{{ tpl.name }}</h3>
                  <UiBadge v-if="tpl.is_active" tone="green" dot>生效中</UiBadge>
                </div>
                <p class="mt-1 num text-xs text-slateish-500">
                  {{ tpl.code }} · v{{ tpl.version }} · 更新于 {{ formatDateTime(tpl.updated_at) }}
                </p>
              </div>
              <UiBadge :tone="FLOW_STATUS[tpl.status]?.tone || 'slate'">
                {{ FLOW_STATUS[tpl.status]?.label || tpl.status }}
              </UiBadge>
            </div>

            <p class="mt-3 line-clamp-2 min-h-[34px] text-[12px] leading-relaxed text-slateish-500">
              {{ tpl.description || '尚未填写流程说明' }}
            </p>

            <div class="mt-3 flex items-center gap-4 text-xs text-slateish-500">
              <span class="flex items-center gap-1"><Layers class="h-3.5 w-3.5" />{{ tpl.node_count }} 个环节</span>
              <span class="flex items-center gap-1"><Users class="h-3.5 w-3.5" />{{ tpl.student_count }} 名新生</span>
              <span class="flex items-center gap-1"><CheckCircle2 class="h-3.5 w-3.5" />{{ tpl.audience === 'all' ? '全部新生' : tpl.audience }}</span>
            </div>

            <footer class="mt-4 flex flex-wrap items-center gap-1.5 border-t border-paper-line pt-3">
              <UiButton size="sm" variant="soft" @click="router.push(`/flows/${tpl.id}`)">
                <template #icon><PencilLine class="h-3.5 w-3.5" /></template>
                编排
              </UiButton>
              <UiButton
                v-if="!tpl.is_active"
                size="sm"
                variant="outline"
                :loading="acting === tpl.id"
                :disabled="!canWrite"
                @click="askActivate(tpl)"
              >
                <template #icon><Rocket class="h-3.5 w-3.5" /></template>
                启用
              </UiButton>
              <UiButton
                v-if="canWrite"
                size="sm"
                variant="ghost"
                :loading="acting === tpl.id"
                @click="act(tpl, 'duplicate')"
              >
                <template #icon><Copy class="h-3.5 w-3.5" /></template>
                复制新版本
              </UiButton>
              <button
                v-if="!tpl.is_active && canWrite"
                class="ml-auto rounded-md p-1.5 text-slateish-400 transition hover:bg-red-50 hover:text-red-500"
                title="删除"
                @click="confirmDelete = tpl"
              >
                <Trash2 class="h-3.5 w-3.5" />
              </button>
            </footer>
          </article>
        </div>
      </section>

      <section v-if="drafts.length">
        <p class="eyebrow mb-2.5">草稿与归档</p>
        <div class="grid gap-3 md:grid-cols-2 xl:grid-cols-3">
          <article
            v-for="tpl in drafts"
            :key="tpl.id"
            class="card flex flex-col justify-between p-4 transition hover:border-brand-200"
          >
            <div class="flex items-start justify-between gap-2">
              <div class="min-w-0">
                <h3 class="truncate text-[14px] font-medium text-ink-900">{{ tpl.name }}</h3>
                <p class="mt-0.5 num text-xs text-slateish-500">{{ tpl.code }} · v{{ tpl.version }}</p>
              </div>
              <UiBadge :tone="FLOW_STATUS[tpl.status]?.tone || 'slate'">
                {{ FLOW_STATUS[tpl.status]?.label || tpl.status }}
              </UiBadge>
            </div>
            <div class="mt-3 flex items-center justify-between">
              <span class="text-xs text-slateish-500">{{ tpl.node_count }} 个环节</span>
              <div class="flex gap-1">
                <UiButton size="sm" variant="ghost" @click="router.push(`/flows/${tpl.id}`)">编排</UiButton>
                <UiButton
                  v-if="tpl.node_count > 0"
                  size="sm"
                  variant="ghost"
                  :loading="acting === tpl.id"
                  :disabled="!canWrite"
                  @click="act(tpl, 'publish')"
                >
                  发布
                </UiButton>
                <button
                  class="rounded-md p-1.5 text-slateish-400 transition hover:bg-red-50 hover:text-red-500"
                  @click="confirmDelete = tpl"
                >
                  <Trash2 class="h-3.5 w-3.5" />
                </button>
              </div>
            </div>
          </article>
        </div>
      </section>
    </div>

    <FormModal
      v-model="createOpen"
      title="新建迎新流程"
      subtitle="创建后进入可视化编排，添加环节并设置依赖"
      :fields="createFields"
      :initial="{ audience: 'all', name: '', code: '' }"
      :submitting="creating"
      @submit="create"
    />

    <UiModal :model-value="Boolean(confirmDelete)" title="删除流程" width="sm" @update:model-value="confirmDelete = null">
      <p class="text-sm leading-relaxed text-slateish-600">
        确定删除「{{ confirmDelete?.name }}」v{{ confirmDelete?.version }} 吗？建议先确认没有新生正在使用该流程。
      </p>
      <template #footer>
        <UiButton variant="ghost" @click="confirmDelete = null">取消</UiButton>
        <UiButton variant="danger" :loading="acting === confirmDelete?.id" @click="remove">删除</UiButton>
      </template>
    </UiModal>

    <UiConfirm
      :model-value="Boolean(activateTarget)"
      title="启用流程版本"
      :message="`确定启用「${activateTarget?.name}」v${activateTarget?.version}？启用后该校新生将按此版本办理报到。`"
      hint="其它已发布版本会被归档，已产生进度的新生会按新版本重建待办，且没有一键回滚。"
      confirm-text="确认启用"
      :loading="acting === activateTarget?.id"
      @update:model-value="activateTarget = null"
      @confirm="runActivate"
    />
  </div>
</template>
