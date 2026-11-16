<script setup lang="ts">
import { computed, onMounted, ref, watch } from 'vue'
import { KeyRound, Pencil, Plus, ScrollText, ShieldCheck, Trash2, UserCog } from 'lucide-vue-next'
import PageHeader from '@/components/PageHeader.vue'
import DataTable from '@/components/DataTable.vue'
import FormModal from '@/components/FormModal.vue'
import UiButton from '@/components/ui/UiButton.vue'
import UiBadge from '@/components/ui/UiBadge.vue'
import UiModal from '@/components/ui/UiModal.vue'
import { api, type Paged } from '@/lib/api'
import { auth, hasPerm } from '@/lib/auth'
import { campusState } from '@/lib/campus'
import { formatDateTime, relativeTime } from '@/lib/format'
import { reportError, toast } from '@/lib/toast'
import { passwordProblem } from '@shared/validation'
import type { ColumnSpec, FieldSpec } from '@/lib/types'

interface AdminUser {
  id: string
  username: string
  name: string
  phone: string
  email: string
  is_active: boolean
  is_superuser: boolean
  role_id: string | null
  role_name: string
  campus_id: string | null
  last_login_at: string | null
  last_login_ip: string
}

interface RoleItem {
  id: string
  code: string
  name: string
  description: string
  is_builtin: boolean
  permissions: { code: string; name: string; module: string }[]
  user_count: number
}

interface AuditLog {
  id: string
  username: string
  actor_type: string
  action: string
  module: string
  target: string
  ip: string
  success: boolean
  created_at: string
}

const tab = ref<'users' | 'roles' | 'audit'>('users')

const users = ref<AdminUser[]>([])
const userTotal = ref(0)
const userPage = ref(1)
const userLoading = ref(true)
const roles = ref<RoleItem[]>([])
const userModal = ref(false)
const editingUser = ref<AdminUser | null>(null)
const submitting = ref(false)
const resetTarget = ref<AdminUser | null>(null)
const newPassword = ref('')
const resetError = ref('')
const confirmDelete = ref<AdminUser | null>(null)
const deleting = ref(false)
const canWrite = computed(() => hasPerm('system:write'))

const logs = ref<AuditLog[]>([])
const logTotal = ref(0)
const logPage = ref(1)
const logLoading = ref(false)
const logModule = ref('')
const info = ref<Record<string, unknown>>({})

const ACTION_LABEL: Record<string, string> = {
  create: '新建',
  update: '修改',
  delete: '删除',
  upload: '上传文件',
  import: '批量导入',
  move: '移动点位',
  review_node: '审核环节',
  review_material: '审核材料',
  review_grant: '审批绿色通道',
  reset_activation: '重置激活',
  reset_password: '重置密码',
  login: '登录',
  logout: '退出登录',
  calibrate: '底图校准',
  restore: '还原校准',
  publish: '发布',
}

function actionLabel(action: string): string {
  return ACTION_LABEL[action] || '其他操作'
}

interface PermissionItem {
  code: string
  name: string
  module: string
}

const permissionDict = ref<PermissionItem[]>([])
const matrixRole = ref<RoleItem | null>(null)
const matrixDraft = ref<string[]>([])
const savingMatrix = ref(false)

const MODULE_LABEL: Record<string, string> = {
  auth: '登录与账号',
  school: '学校信息',
  campus: '校区',
  org: '组织架构',
  flow: '迎新流程',
  map: '校园地图',
  knowledge: '知识库',
  student: '新生管理',
  checkin: '现场核销',
  dorm: '宿舍床位',
  request: '申请与接站',
  report: '报表',
  message: '消息通知',
  notice: '公告与 FAQ',
  system: '系统与权限',
  file: '文件',
}

const PERMISSION_HELP: Record<string, string> = {
  'school:write': '修改学校名称、校区与报到时间',
  'campus:write': '新增或修改校区信息',
  'flow:write': '编排迎新环节并启用流程',
  'map:write': '维护地图点位、路线与校准',
  'student:read': '查看新生名单和报到进度',
  'student:write': '导入名单、修改新生信息',
  'student:review': '审核材料与环节',
  'checkin:write': '现场扫码核销',
  'notice:write': '发布公告和常见问题',
  'knowledge:write': '上传和维护问答资料',
  'system:write': '管理账号与角色',
}

const groupedPermissions = computed(() => {
  const groups = new Map<string, PermissionItem[]>()
  for (const item of permissionDict.value) {
    const list = groups.get(item.module) || []
    list.push(item)
    groups.set(item.module, list)
  }
  return Array.from(groups.entries()).map(([module, items]) => ({
    module,
    label: MODULE_LABEL[module] || module,
    items,
  }))
})

const canEditMatrix = computed(
  () => Boolean(auth.user?.is_platform_admin) && matrixRole.value?.code !== 'super_admin',
)

function openMatrix(role: RoleItem): void {
  matrixRole.value = role
  matrixDraft.value = role.permissions.map((p) => p.code)
}

function togglePermission(code: string): void {
  if (!canEditMatrix.value) return
  const set = new Set(matrixDraft.value)
  if (set.has(code)) set.delete(code)
  else set.add(code)
  matrixDraft.value = Array.from(set)
}

async function saveMatrix(): Promise<void> {
  if (!matrixRole.value || !canEditMatrix.value) return
  savingMatrix.value = true
  try {
    const updated = await api.put<RoleItem>(
      `/admin/users/roles/${matrixRole.value.id}`,
      { permissions: matrixDraft.value },
    )
    roles.value = roles.value.map((r) => (r.id === updated.id ? updated : r))
    matrixRole.value = updated
    toast.success('权限已更新', '对应角色的管理员重新登录后生效')
  } catch (err) {
    reportError(err, '保存权限失败')
  } finally {
    savingMatrix.value = false
  }
}

async function loadPermissionDict(): Promise<void> {
  try {
    const res = await api.get<{ items: PermissionItem[] }>('/admin/auth/permissions')
    permissionDict.value = res.items
  } catch (err) {
    console.error('[system] 加载权限字典失败', err)
  }
}

const userFields = computed<FieldSpec[]>(() => {
  const base: FieldSpec[] = [
    {
      key: 'username',
      label: '登录账号',
      required: !editingUser.value,
      disabled: Boolean(editingUser.value),
      span: 6,
      placeholder: '字母数字，3-64 位',
      format: 'username',
      maxLength: 64,
    },
    { key: 'name', label: '姓名', span: 6, maxLength: 40 },
    {
      key: 'role_id',
      label: '角色',
      type: 'select',
      required: true,
      span: 6,
      options: roles.value.map((r) => ({ label: r.name, value: r.id })),
    },
    { key: 'phone', label: '手机号', span: 6, format: 'mobile' },
    { key: 'email', label: '邮箱', span: 6, format: 'email' },
    {
      key: 'campus_id',
      label: '所属校区',
      type: 'select',
      span: 6,
      options: campusState.items.map((c) => ({ label: c.name, value: c.id })),
    },
    { key: 'is_active', label: '启用账号', type: 'switch', span: 6 },
  ]
  if (!editingUser.value) {
    base.splice(1, 0, {
      key: 'password',
      label: '初始密码',
      type: 'password',
      required: true,
      span: 6,
      hint: '至少 8 位且含字母与数字',
      format: 'password',
      maxLength: 64,
    })
  }
  return base
})

const userColumns: ColumnSpec[] = [
  { key: 'username', label: '账号', width: '130px', mono: true },
  { key: 'name', label: '姓名', width: '100px' },
  { key: 'role_name', label: '角色', width: '120px' },
  { key: 'phone', label: '手机号', width: '140px', mono: true },
  { key: 'last_login_at', label: '最近登录', width: '160px', mono: true },
  { key: 'is_active', label: '状态', width: '90px', align: 'center' },
]

const logColumns: ColumnSpec[] = [
  { key: 'created_at', label: '时间', width: '170px', mono: true },
  { key: 'username', label: '操作人', width: '120px' },
  { key: 'module', label: '模块', width: '100px' },
  { key: 'action', label: '动作', width: '130px' },
  { key: 'target', label: '对象', max: 26 },
  { key: 'ip', label: 'IP', width: '130px', mono: true },
]

async function loadUsers(): Promise<void> {
  userLoading.value = true
  try {
    const data = await api.get<Paged<AdminUser>>('/admin/users', { page: userPage.value, size: 20 })
    users.value = data.items
    userTotal.value = data.total
  } catch (err) {
    reportError(err, '加载账号列表失败')
  } finally {
    userLoading.value = false
  }
}

async function loadRoles(): Promise<void> {
  try {
    roles.value = await api.get<RoleItem[]>('/admin/users/roles/list')
  } catch (err) {
    console.error('[system] 加载角色失败', err)
  }
}

async function loadLogs(): Promise<void> {
  logLoading.value = true
  try {
    const data = await api.get<Paged<AuditLog>>('/admin/system/audit-logs', {
      page: logPage.value,
      size: 20,
      module: logModule.value || undefined,
    })
    logs.value = data.items
    logTotal.value = data.total
  } catch (err) {
    reportError(err, '加载审计日志失败')
  } finally {
    logLoading.value = false
  }
}

function openCreate(): void {
  editingUser.value = null
  userModal.value = true
}

function openEdit(row: AdminUser): void {
  editingUser.value = row
  userModal.value = true
}

async function submitUser(payload: Record<string, unknown>): Promise<void> {
  submitting.value = true
  try {
    if (editingUser.value) {
      await api.put(`/admin/users/${editingUser.value.id}`, payload)
      toast.success('账号已更新')
    } else {
      await api.post('/admin/users', payload)
      toast.success('账号已创建')
    }
    userModal.value = false
    await loadUsers()
  } catch (err) {
    reportError(err, '保存账号失败')
  } finally {
    submitting.value = false
  }
}

async function resetPassword(): Promise<void> {
  if (!resetTarget.value) return
  const problem = passwordProblem(newPassword.value)
  if (problem) {
    resetError.value = problem
    return
  }
  resetError.value = ''
  submitting.value = true
  try {
    await api.post(`/admin/users/${resetTarget.value.id}/reset-password`, { new_password: newPassword.value })
    toast.success('密码已重置', '该账号首次登录需修改密码')
    resetTarget.value = null
    newPassword.value = ''
  } catch (err) {
    reportError(err, '重置密码失败')
  } finally {
    submitting.value = false
  }
}

async function removeUser(): Promise<void> {
  if (!confirmDelete.value || deleting.value) return
  deleting.value = true
  try {
    await api.del(`/admin/users/${confirmDelete.value.id}`)
    toast.success('账号已删除')
    confirmDelete.value = null
    await loadUsers()
  } catch (err) {
    reportError(err, '删除账号失败')
  } finally {
    deleting.value = false
    confirmDelete.value = null
  }
}

watch([userPage], loadUsers)
watch([logModule], () => {
  if (logPage.value !== 1) {
    logPage.value = 1
    return
  }
  void loadLogs()
})
watch([logPage], loadLogs)
watch(tab, (v) => {
  if (v === 'users') loadUsers()
  if (v === 'roles') loadRoles()
  if (v === 'audit') loadLogs()
})

onMounted(async () => {
  await loadUsers()
  await loadRoles()
  await loadPermissionDict()
  try {
    info.value = await api.get<Record<string, unknown>>('/admin/system/info')
  } catch (err) {
    console.error('[system] 读取系统信息失败', err)
  }
})
</script>

<template>
  <div>
    <PageHeader
      eyebrow="Access & Audit"
      title="账号权限与审计"
      description="按角色分配权限：校级管理员可配置全校内容，院系管理员与辅导员只能查看与审核本院系新生。所有写操作均记录审计日志。"
    >
      <UiButton v-if="tab === 'users' && canWrite" size="sm" @click="openCreate">
        <template #icon><Plus class="h-3.5 w-3.5" /></template>
        新增账号
      </UiButton>
    </PageHeader>

    <div class="mb-4 flex flex-wrap items-center gap-2">
      <div class="inline-flex rounded-lg border border-paper-line bg-white p-1">
        <button
          v-for="t in [
            { key: 'users', label: '管理员账号', icon: UserCog },
            { key: 'roles', label: '角色权限', icon: ShieldCheck },
            { key: 'audit', label: '审计日志', icon: ScrollText },
          ]"
          :key="t.key"
          class="flex items-center gap-1.5 rounded-md px-3.5 py-1.5 text-[13px] font-medium transition"
          :class="tab === t.key ? 'bg-brand-50 text-brand-600' : 'text-slateish-500 hover:text-ink-800'"
          @click="tab = t.key as 'users' | 'roles' | 'audit'"
        >
          <component :is="t.icon" class="h-3.5 w-3.5" />
          {{ t.label }}
        </button>
      </div>
      <span class="ml-auto text-xs text-slateish-500">
        当前登录 <span class="text-ink-800">{{ auth.user?.username }}</span>
      </span>
    </div>

    <!-- 账号 -->
    <section v-if="tab === 'users'" class="card overflow-hidden">
      <DataTable
        :columns="userColumns"
        :rows="users as unknown as Record<string, unknown>[]"
        :loading="userLoading"
        :page="userPage"
        :total="userTotal"
        empty-text="还没有管理员账号"
        @update:page="userPage = $event"
      >
        <template #cell-last_login_at="{ row }">
          <span class="num text-[12px] text-slateish-500">
            {{ (row as unknown as AdminUser).last_login_at ? formatDateTime((row as unknown as AdminUser).last_login_at) : '从未登录' }}
          </span>
        </template>
        <template #cell-is_active="{ row }">
          <UiBadge :tone="(row as unknown as AdminUser).is_active ? 'green' : 'slate'" dot>
            {{ (row as unknown as AdminUser).is_active ? '启用' : '停用' }}
          </UiBadge>
        </template>
        <template #actions="{ row }">
          <div class="flex items-center justify-end gap-0.5">
            <button
              class="rounded p-1.5 text-slateish-400 hover:bg-brand-50 hover:text-brand-600"
              title="编辑"
              v-if="canWrite"
              @click="openEdit(row as unknown as AdminUser)"
            >
              <Pencil class="h-3.5 w-3.5" />
            </button>
            <button
              class="rounded p-1.5 text-slateish-400 hover:bg-amber-50 hover:text-amber-600"
              v-if="canWrite"
              title="重置密码"
              @click="resetTarget = row as unknown as AdminUser; newPassword = ''; resetError = ''"
            >
              <KeyRound class="h-3.5 w-3.5" />
            </button>
            <button
              class="rounded p-1.5 text-slateish-400 hover:bg-red-50 hover:text-red-500"
              v-if="canWrite"
              title="删除"
              @click="confirmDelete = row as unknown as AdminUser"
            >
              <Trash2 class="h-3.5 w-3.5" />
            </button>
          </div>
        </template>
      </DataTable>
    </section>

    <!-- 角色 -->
    <div v-else-if="tab === 'roles'" class="grid gap-4 md:grid-cols-2">
      <article v-for="role in roles" :key="role.id" class="card p-5">
        <div class="flex items-start justify-between">
          <div>
            <div class="flex items-center gap-2">
              <h3 class="text-[15px] font-semibold text-ink-900">{{ role.name }}</h3>
              <UiBadge v-if="role.is_builtin" tone="slate">内置</UiBadge>
            </div>
            <p class="num mt-0.5 text-xs text-slateish-500">{{ role.code }} · {{ role.user_count }} 个账号</p>
          </div>
          <UiBadge tone="blue">{{ role.permissions.length }} 项权限</UiBadge>
        </div>
        <p class="mt-2 text-[12px] leading-relaxed text-slateish-500">{{ role.description || '未填写角色说明' }}</p>
        <div class="mt-3 flex flex-wrap gap-1">
          <span
            v-for="p in role.permissions.slice(0, 8)"
            :key="p.code"
            class="tag bg-ink-900/[0.04] text-xs text-slateish-500"
          >
            {{ p.name }}
          </span>
          <span v-if="role.permissions.length > 8" class="tag bg-ink-900/[0.04] text-xs text-slateish-500">
            +{{ role.permissions.length - 8 }}
          </span>
        </div>
        <UiButton class="mt-3" size="sm" variant="outline" @click="openMatrix(role)">
          查看权限
        </UiButton>
      </article>
      <div class="card px-5 py-4 text-[11px] leading-relaxed text-slateish-500 md:col-span-2">
        权限决定菜单和操作范围。学校管理员只能查看；平台运营可以调整非超级管理员角色，调整后对应账号重新登录生效。
      </div>
    </div>

    <!-- 审计 -->
    <section v-else class="card overflow-hidden">
      <header class="flex items-center gap-2 border-b border-paper-line px-4 py-3">
        <select v-model="logModule" class="field w-40 cursor-pointer py-1.5 text-[13px]">
          <option value="">全部模块</option>
          <option value="auth">登录认证</option>
          <option value="school">学校信息</option>
          <option value="org">组织架构</option>
          <option value="flow">迎新流程</option>
          <option value="map">校园地图</option>
          <option value="knowledge">知识库</option>
          <option value="student">新生管理</option>
          <option value="notice">公告</option>
          <option value="system">系统设置</option>
        </select>
        <span class="ml-auto text-xs text-slateish-500">共 {{ logTotal }} 条记录</span>
      </header>
      <DataTable
        :columns="logColumns"
        :rows="logs as unknown as Record<string, unknown>[]"
        :loading="logLoading"
        :page="logPage"
        :total="logTotal"
        empty-text="暂无审计记录"
        @update:page="logPage = $event"
      >
        <template #cell-created_at="{ row }">
          <span class="num text-xs text-slateish-500" :title="formatDateTime((row as unknown as AuditLog).created_at)">
            {{ relativeTime((row as unknown as AuditLog).created_at) }}
          </span>
        </template>
        <template #cell-action="{ row }">
          <UiBadge
            :tone="(row as unknown as AuditLog).success ? 'blue' : 'red'"
            :title="(row as unknown as AuditLog).action"
          >
            {{ actionLabel((row as unknown as AuditLog).action) }}
          </UiBadge>
        </template>
      </DataTable>
    </section>

    <!-- 系统信息（技术参数，默认折叠） -->
    <details class="card mt-4 px-5 py-3.5">
      <summary class="cursor-pointer text-[12.5px] text-slateish-500">
        系统运行信息（高级，供信息中心排查问题）
      </summary>
      <div class="mt-2.5 flex flex-wrap items-center gap-x-6 gap-y-2 text-[11.5px] text-slateish-500">
        <span>版本 <b class="text-ink-800">{{ info.version || '—' }}</b></span>
        <span>环境 <b class="text-ink-800">{{ info.env || '—' }}</b></span>
        <span>检索服务 <b class="text-ink-800">{{ info.vector_backend || '—' }}</b></span>
        <span>问答模型 <b class="text-ink-800">{{ info.llm_provider || 'mock' }}</b></span>
        <span>文档分段 <b class="text-ink-800">{{ info.chunk_size || '—' }}</b> / 重叠 {{ info.chunk_overlap || '—' }}</span>
        <span>接口限流 <b class="text-ink-800">{{ info.rate_limit || '—' }}</b> 次/分</span>
      </div>
    </details>

    <FormModal
      v-model="userModal"
      :title="editingUser ? '编辑管理员账号' : '新增管理员账号'"
      subtitle="账号权限由角色决定，请按最小权限原则分配"
      :fields="userFields"
      :initial="editingUser || { is_active: true }"
      :submitting="submitting"
      @submit="submitUser"
    />

    <UiModal
      :model-value="Boolean(resetTarget)"
      title="重置密码"
      :subtitle="`为 ${resetTarget?.username || ''} 设置新的登录密码`"
      width="sm"
      @update:model-value="resetTarget = null"
    >
      <input
        v-model="newPassword"
        type="password"
        maxlength="64"
        class="field"
        :class="resetError ? 'field-error' : ''"
        placeholder="至少 8 位，含字母与数字"
        autocomplete="new-password"
        @input="resetError = ''"
        @blur="resetError = newPassword ? passwordProblem(newPassword) : ''"
      />
      <p v-if="resetError" class="mt-1 text-[11px] text-red-500">{{ resetError }}</p>
      <p class="mt-2 text-xs text-slateish-500">重置后该账号首次登录会被要求修改密码。</p>
      <template #footer>
        <UiButton variant="ghost" @click="resetTarget = null">取消</UiButton>
        <UiButton :loading="submitting" @click="resetPassword">确认重置</UiButton>
      </template>
    </UiModal>

    <UiModal :model-value="Boolean(confirmDelete)" title="删除账号" width="sm" @update:model-value="confirmDelete = null">
      <p class="text-sm leading-relaxed text-slateish-600">
        确定删除账号「{{ confirmDelete?.username }}」吗？其历史操作记录仍会保留在审计日志中。
      </p>
      <template #footer>
        <UiButton variant="ghost" @click="confirmDelete = null">取消</UiButton>
        <UiButton variant="danger" :loading="deleting" @click="removeUser">删除</UiButton>
      </template>
    </UiModal>

    <UiModal
      :model-value="Boolean(matrixRole)"
      :title="`权限设置 · ${matrixRole?.name || ''}`"
      :subtitle="canEditMatrix ? '勾选允许该角色使用的功能，保存后对应账号重新登录生效' : '当前账号只能查看权限；需要调整请联系平台运营'"
      width="lg"
      @update:model-value="matrixRole = null"
    >
      <div class="grid grid-cols-1 gap-3 sm:grid-cols-2">
        <section v-for="group in groupedPermissions" :key="group.module" class="rounded-xl border border-paper-line p-3">
          <p class="mb-1.5 text-[12px] font-medium text-ink-900">{{ group.label }}</p>
          <label
            v-for="item in group.items"
            :key="item.code"
            class="flex cursor-pointer items-start gap-2 rounded-md px-1 py-1 text-[12px] hover:bg-paper-soft"
            :class="canEditMatrix ? '' : 'cursor-default'"
          >
            <input
              type="checkbox"
              class="mt-0.5 h-3.5 w-3.5 rounded border-paper-line text-brand-500"
              :checked="matrixDraft.includes(item.code)"
              :disabled="!canEditMatrix"
              @change="togglePermission(item.code)"
            />
            <span class="min-w-0">
              <span class="text-ink-800">{{ item.name }}</span>
              <span v-if="PERMISSION_HELP[item.code]" class="mt-0.5 block text-[11px] leading-relaxed text-slateish-500">
                {{ PERMISSION_HELP[item.code] }}
              </span>
            </span>
          </label>
        </section>
      </div>
      <template #footer>
        <UiButton variant="ghost" @click="matrixRole = null">关闭</UiButton>
        <UiButton v-if="canEditMatrix" :loading="savingMatrix" @click="saveMatrix">保存权限</UiButton>
      </template>
    </UiModal>
  </div>
</template>
