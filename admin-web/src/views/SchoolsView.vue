<script setup lang="ts">
/** 学校管理（平台超管）：卡片网格、状态流转、克隆配置、管理员分配。 */
import { computed, onMounted, reactive, ref } from 'vue'
import { useRouter } from 'vue-router'
import {
  ArrowRight, KeyRound, Layers, Lock, MoreHorizontal, Plus, Upload, UserPlus,
} from 'lucide-vue-next'
import PageHeader from '@/components/PageHeader.vue'
import ImportPackDialog from '@/components/ImportPackDialog.vue'
import SchoolWizard from '@/components/SchoolWizard.vue'
import UiButton from '@/components/ui/UiButton.vue'
import UiConfirm from '@/components/ui/UiConfirm.vue'
import { api } from '@/lib/api'
import {
  loadSchools, schoolState, schoolStatusLabel, schoolStatusTone, setSchool,
  type SchoolOption,
} from '@/lib/school'
import { reportError, toast } from '@/lib/toast'
import { passwordProblem, usernameProblem } from '@shared/validation'

const router = useRouter()
const wizardOpen = ref(false)
const importOpen = ref(false)
const loading = ref(false)
const menuFor = ref<string>('')
const acting = ref(false)
const confirmAction = ref<{ kind: 'suspend' | 'delete'; school: SchoolOption } | null>(null)

const dialog = reactive({
  type: '' as '' | 'clone' | 'admin' | 'reset',
  school: null as SchoolOption | null,
  sourceId: '',
  username: '',
  password: '',
  name: '',
})

const schools = computed(() => schoolState.items)
const sourceOptions = computed(() => schools.value)

async function load(): Promise<void> {
  loading.value = true
  try {
    await loadSchools(true)
  } finally {
    loading.value = false
  }
}

function openDialog(type: 'clone' | 'admin', school: SchoolOption): void {
  menuFor.value = ''
  dialog.type = type
  dialog.school = school
  dialog.sourceId = ''
  dialog.username = ''
  dialog.password = ''
  dialog.name = ''
}

function closeDialog(): void {
  dialog.type = ''
  dialog.school = null
}

async function changeStatus(school: SchoolOption, status: string): Promise<void> {
  acting.value = true
  try {
    await api.post(`/admin/schools/${school.id}/status`, undefined, { status })
    toast.success(`${school.name} 状态已更新`)
    await load()
  } catch (err) {
    reportError(err, '状态更新失败')
  } finally {
    acting.value = false
    menuFor.value = ''
  }
}

async function confirmDialog(): Promise<void> {
  if (!dialog.school) return
  if (dialog.type === 'admin') {
    const problem = usernameProblem(dialog.username, '管理员账号') || passwordProblem(dialog.password)
    if (problem) {
      toast.error('请检查填写内容', problem)
      return
    }
  }
  acting.value = true
  try {
    if (dialog.type === 'clone') {
      if (!dialog.sourceId) throw new Error('请选择来源学校')
      const res = await api.post<{ stats: Record<string, number> }>(
        `/admin/schools/${dialog.school.id}/clone-config`,
        undefined,
        { source_school_id: dialog.sourceId },
      )
      const total = Object.values(res.stats || {}).reduce((a, b) => a + b, 0)
      toast.success('配置克隆完成', `共复制 ${total} 条配置记录`)
    } else if (dialog.type === 'admin') {
      await api.post(`/admin/schools/${dialog.school.id}/admins`, {
        username: dialog.username.trim(),
        password: dialog.password,
        name: dialog.name.trim() || `${dialog.school.short_name}管理员`,
      })
      toast.success('管理员已创建', '初始密码仅显示一次，请及时转交')
    }
    closeDialog()
    await load()
  } catch (err) {
    reportError(err, '操作失败')
  } finally {
    acting.value = false
  }
}

function askDelete(school: SchoolOption): void {
  menuFor.value = ''
  confirmAction.value = { kind: 'delete', school }
}

function askSuspend(school: SchoolOption): void {
  menuFor.value = ''
  confirmAction.value = { kind: 'suspend', school }
}

async function removeSchool(school: SchoolOption): Promise<void> {
  acting.value = true
  try {
    await api.del(`/admin/schools/${school.id}`)
    toast.success(`${school.name} 已删除`)
    await load()
  } catch (err) {
    reportError(err, '删除失败')
  } finally {
    acting.value = false
  }
}

/** 停用与删除都需要二次确认：一个让全校立即只读，一个是硬删除。 */
async function runConfirm(): Promise<void> {
  const action = confirmAction.value
  if (!action || acting.value) return
  if (action.kind === 'suspend') await changeStatus(action.school, 'suspended')
  else await removeSchool(action.school)
  confirmAction.value = null
}

function enter(school: SchoolOption): void {
  if (school.status === 'suspended' || school.status === 'archived') {
    toast.error('该校已停用，请先启用后再进入')
    return
  }
  setSchool(school.id)
  toast.info(`已进入 ${school.name}`)
  router.push('/')
}

onMounted(load)
</script>

<template>
  <div>
    <PageHeader
      eyebrow="TENANTS"
      title="学校管理"
      description="每所学校的数据完全隔离。新建后可随时克隆其他学校的配置，或为该学校分配管理员。"
    >
      <UiButton variant="outline" :loading="loading" @click="load">刷新</UiButton>
      <UiButton variant="outline" @click="importOpen = true">
        <template #icon><Upload class="h-4 w-4" /></template>
        导入数据包
      </UiButton>
      <UiButton @click="wizardOpen = true">
        <template #icon><Plus class="h-4 w-4" /></template>
        新建学校
      </UiButton>
    </PageHeader>

    <div v-if="!schools.length && !loading" class="card px-6 py-16 text-center">
      <p class="text-[13px] text-slateish-500">系统内还没有学校</p>
      <p class="mx-auto mt-1.5 max-w-md text-[12px] text-slateish-400">
        新建第一所学校时，建议选择「模板初始化」，系统会自动生成示例院系、报到流程与常见问题，再进入校内调整。
      </p>
      <UiButton class="mt-5" @click="wizardOpen = true">
        <template #icon><Plus class="h-4 w-4" /></template>
        新建第一所学校
      </UiButton>
    </div>

    <div class="grid gap-4 md:grid-cols-2 xl:grid-cols-3">
      <article
        v-for="s in schools"
        :key="s.id"
        class="card group relative overflow-hidden pl-1.5 transition duration-300 hover:shadow-lift"
        :class="s.status === 'suspended' || s.status === 'archived' ? 'opacity-60 saturate-50' : ''"
      >
        <span
          class="absolute left-0 top-0 h-full w-[4px]"
          :class="s.status === 'active' ? 'bg-teal-500' : s.status === 'trial' ? 'bg-amber-400' : 'bg-slate-300'"
        />
        <div class="p-4 pl-4">
          <div class="flex items-start gap-3">
            <span
              class="grid h-11 w-11 shrink-0 place-items-center rounded-xl bg-gradient-to-br from-brand-500 to-teal-500 text-[15px] font-semibold text-white"
            >
              {{ s.short_name?.slice(0, 1) || s.name.slice(0, 1) }}
            </span>
            <div class="min-w-0 flex-1">
              <div class="flex items-center gap-1.5">
                <p class="truncate text-[14px] font-semibold text-ink-900">{{ s.name }}</p>
                <Lock v-if="s.status === 'suspended' || s.status === 'archived'" class="h-3 w-3 shrink-0 text-slate-400" />
              </div>
              <p class="num mt-0.5 truncate text-xs text-slateish-500">
                {{ s.code }} · {{ s.short_name || s.name }}
              </p>
            </div>
            <div class="relative">
              <button
                class="rounded-md p-1 text-slateish-400 transition hover:bg-ink-900/5 hover:text-ink-800"
                @click="menuFor = menuFor === s.id ? '' : s.id"
              >
                <MoreHorizontal class="h-4 w-4" />
              </button>
              <div
                v-if="menuFor === s.id"
                class="absolute right-0 top-full z-30 mt-1 w-44 animate-fade-in overflow-hidden rounded-lg border border-paper-line bg-white py-1 shadow-pop"
              >
                <button class="flex w-full items-center gap-2 px-3 py-1.5 text-left text-[12px] text-ink-800 hover:bg-brand-50" @click="enter(s)">
                  <ArrowRight class="h-3.5 w-3.5" /> 进入该校
                </button>
                <button class="flex w-full items-center gap-2 px-3 py-1.5 text-left text-[12px] text-ink-800 hover:bg-brand-50" @click="openDialog('clone', s)">
                  <Layers class="h-3.5 w-3.5" /> 克隆配置
                </button>
                <button class="flex w-full items-center gap-2 px-3 py-1.5 text-left text-[12px] text-ink-800 hover:bg-brand-50" @click="openDialog('admin', s)">
                  <UserPlus class="h-3.5 w-3.5" /> 分配管理员
                </button>
                <div class="my-1 h-px bg-paper-line/70" />
                <button
                  v-if="s.status !== 'active'"
                  class="flex w-full items-center gap-2 px-3 py-1.5 text-left text-[12px] text-teal-700 hover:bg-teal-50"
                  @click="changeStatus(s, 'active')"
                >
                  <KeyRound class="h-3.5 w-3.5" /> 启用学校
                </button>
                <button
                  v-else
                  class="flex w-full items-center gap-2 px-3 py-1.5 text-left text-[12px] text-amber-700 hover:bg-amber-50"
                  @click="askSuspend(s)"
                >
                  <Lock class="h-3.5 w-3.5" /> 停用学校
                </button>
                <button
                  class="flex w-full items-center gap-2 px-3 py-1.5 text-left text-[12px] text-red-600 hover:bg-red-50"
                  @click="askDelete(s)"
                >
                  删除学校
                </button>
              </div>
            </div>
          </div>

          <div class="mt-3.5 flex items-center gap-2">
            <span class="tag border" :class="schoolStatusTone(s.status)">{{ schoolStatusLabel(s.status) }}</span>
            <span class="tag bg-paper-soft text-slateish-500">{{ s.flow_status === 'active' ? '流程已启用' : '流程未启用' }}</span>
          </div>

          <dl class="mt-3.5 grid grid-cols-4 gap-1 border-t border-paper-line/60 pt-3">
            <div>
              <dt class="text-xs text-slateish-500">校区</dt>
              <dd class="num text-[15px] font-semibold text-ink-900">{{ s.campus_count ?? 0 }}</dd>
            </div>
            <div>
              <dt class="text-xs text-slateish-500">院系</dt>
              <dd class="num text-[15px] font-semibold text-ink-900">{{ s.department_count ?? 0 }}</dd>
            </div>
            <div>
              <dt class="text-xs text-slateish-500">新生</dt>
              <dd class="num text-[15px] font-semibold text-ink-900">{{ s.student_count ?? 0 }}</dd>
            </div>
            <div>
              <dt class="text-xs text-slateish-500">文档</dt>
              <dd class="num text-[15px] font-semibold text-ink-900">{{ s.document_count ?? 0 }}</dd>
            </div>
          </dl>

          <button
            class="mt-3 flex w-full items-center justify-center gap-1 rounded-lg border border-paper-line py-1.5 text-[12px] font-medium text-ink-800 transition hover:border-brand-200 hover:text-brand-600"
            @click="enter(s)"
          >
            进入该校后台
            <ArrowRight class="h-3.5 w-3.5" />
          </button>
        </div>
      </article>
    </div>

    <SchoolWizard :open="wizardOpen" @close="wizardOpen = false" @created="load" />

    <ImportPackDialog v-model="importOpen" @imported="load" />

    <!-- 克隆 / 管理员 弹窗 -->
    <div
      v-if="dialog.type"
      class="fixed inset-0 z-[80] grid place-items-center bg-ink-950/40 p-4 backdrop-blur-sm"
      @click.self="closeDialog"
    >
      <div class="w-full max-w-[420px] animate-fade-up rounded-xl2 bg-white p-5 shadow-pop">
        <h3 class="text-[15px] font-semibold text-ink-900">
          {{ dialog.type === 'clone' ? '克隆配置' : '分配管理员' }}
          <span class="text-slateish-400">· {{ dialog.school?.name }}</span>
        </h3>

        <div v-if="dialog.type === 'clone'" class="mt-4 space-y-3">
          <label class="block">
            <span class="mb-1.5 block text-[12px] font-medium text-ink-800">来源学校</span>
            <select v-model="dialog.sourceId" class="field">
              <option value="">请选择</option>
              <option v-for="o in sourceOptions.filter((x) => x.id !== dialog.school?.id)" :key="o.id" :value="o.id">
                {{ o.name }}
              </option>
            </select>
          </label>
          <p class="text-[11px] leading-relaxed text-slateish-400">
            将复制院系专业、宿舍与报到点、流程模板（草稿）、地图点位与路线、FAQ 与公告；密钥类配置不会复制。
          </p>
        </div>

        <div v-else class="mt-4 space-y-3">
          <label class="block">
            <span class="mb-1.5 block text-[12px] font-medium text-ink-800">账号</span>
            <input v-model="dialog.username" class="field num" maxlength="64" placeholder="例如 ljut_admin" />
          </label>
          <label class="block">
            <span class="mb-1.5 block text-[12px] font-medium text-ink-800">初始密码</span>
            <input v-model="dialog.password" type="password" class="field" maxlength="64" autocomplete="new-password" placeholder="至少 8 位字母与数字" />
          </label>
          <label class="block">
            <span class="mb-1.5 block text-[12px] font-medium text-ink-800">姓名</span>
            <input v-model="dialog.name" class="field" maxlength="40" placeholder="留空则自动生成" />
          </label>
        </div>

        <div class="mt-5 flex justify-end gap-2">
          <UiButton variant="outline" @click="closeDialog">取消</UiButton>
          <UiButton :loading="acting" @click="confirmDialog">确定</UiButton>
        </div>
      </div>
    </div>

    <UiConfirm
      :model-value="Boolean(confirmAction)"
      :title="confirmAction?.kind === 'delete' ? '删除学校' : '停用学校'"
      :message="
        confirmAction?.kind === 'delete'
          ? `确定删除「${confirmAction?.school.name}」？该校的校区、院系、流程、地图与知识库配置将一并删除。`
          : `确定停用「${confirmAction?.school.name}」？停用后该校管理端与新生端都将进入只读，无法提交任何数据。`
      "
      :hint="
        confirmAction?.kind === 'delete'
          ? '该操作为硬删除，不可恢复，也没有回收站。仅当校内没有新生时才允许执行。'
          : '可随时在列表中重新启用，数据不会丢失。'
      "
      :confirm-text="confirmAction?.kind === 'delete' ? '确认删除' : '确认停用'"
      :danger="confirmAction?.kind === 'delete'"
      :loading="acting"
      @update:model-value="confirmAction = null"
      @confirm="runConfirm"
    />
  </div>
</template>
