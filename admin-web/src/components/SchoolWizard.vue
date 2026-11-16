<script setup lang="ts">
/** 新建学校向导：基础信息 → 校区 → 初始化方式 → 首任管理员。 */
import { computed, reactive, ref, watch } from 'vue'
import { useRouter } from 'vue-router'
import {
  ArrowLeft, ArrowRight, Check, Copy, CheckCircle2, Layers, Sparkles, Square,
} from 'lucide-vue-next'
import UiButton from '@/components/ui/UiButton.vue'
import { api } from '@/lib/api'
import { schoolState, setSchool } from '@/lib/school'
import { toast } from '@/lib/toast'
import { passwordProblem, usernameProblem } from '@shared/validation'

const props = defineProps<{ open: boolean }>()
const emit = defineEmits<{ (e: 'close'): void; (e: 'created'): void }>()
const router = useRouter()

const STEPS = ['基础信息', '校区', '初始化方式', '管理员']
const step = ref(0)
const submitting = ref(false)
const error = ref('')
const result = ref<{
  school_id?: string
  school_name: string
  stats: Record<string, number>
  admin: Record<string, string>
} | null>(null)

const form = reactive({
  name: '',
  short_name: '',
  code: '',
  theme_color: '#1E5EFF',
  hotline: '',
  report_start: '',
  report_end: '',
  campus_name: '主校区',
  campus_address: '',
  longitude: '' as number | string,
  latitude: '' as number | string,
  init_mode: 'template' as 'template' | 'clone' | 'blank',
  template_key: 'comprehensive',
  clone_from_school_id: '',
  admin_username: '',
  admin_password: '',
  admin_name: '',
})

const MODES = [
  { key: 'template', label: '模板初始化', icon: Sparkles, desc: '自动生成 3 个示例院系、6 个报到环节草稿流程与 6 条常见问题' },
  { key: 'clone', label: '克隆已有学校', icon: Layers, desc: '复制组织架构、流程节点、地图点位与路线、FAQ 与公告' },
  { key: 'blank', label: '空白开始', icon: Square, desc: '仅创建学校与主校区，全部配置由管理员手工录入' },
]

const otherSchools = computed(() => schoolState.items)

const TEMPLATE_OPTIONS = [
  { key: 'comprehensive', name: '综合类院校', desc: '文理工管兼备' },
  { key: 'medical', name: '医药类院校', desc: '含体检与白大衣环节' },
  { key: 'arts', name: '艺术类院校', desc: '含作品集与乐器搬运' },
]

const STAT_LABELS: Record<string, string> = {
  departments: '院系',
  majors: '专业',
  dorms: '宿舍楼',
  checkin_points: '报到点',
  flow_templates: '流程模板',
  flow_nodes: '流程环节',
  map_points: '地图点位',
  map_routes: '推荐路线',
  faqs: '常见问题',
  notices: '公告',
  configs: '系统参数',
}

function validCoord(value: number | string, min: number, max: number): boolean {
  if (value === '' || value === null || value === undefined) return false
  const num = Number(value)
  return Number.isFinite(num) && num >= min && num <= max
}

/** 首任管理员可以留空跳过；一旦填了账号，账号与密码都要合规 */
function adminProblem(): string {
  const username = form.admin_username.trim()
  if (!username && !form.admin_password) return ''
  if (!username) return '请填写管理员账号，或把密码一并留空以跳过创建'
  const usernameErr = usernameProblem(username, '管理员账号')
  if (usernameErr) return usernameErr
  if (!form.admin_password) return '请设置管理员初始密码，或把账号留空以跳过创建'
  return passwordProblem(form.admin_password)
}

/** 报到日期可以留空，但结束不能早于开始 */
function dateProblem(): string {
  if (form.report_start && form.report_end && form.report_end < form.report_start) {
    return '报到结束日期不能早于开始日期'
  }
  return ''
}

const canNext = computed(() => {
  if (step.value === 0) {
    return (
      form.name.trim().length >= 2 &&
      /^[A-Za-z0-9-]{2,}$/.test(form.code.trim()) &&
      !dateProblem()
    )
  }
  if (step.value === 1) {
    return (
      form.campus_name.trim().length > 0 &&
      validCoord(form.longitude, 73, 136) &&
      validCoord(form.latitude, 3, 54)
    )
  }
  if (step.value === 2) return form.init_mode !== 'clone' || Boolean(form.clone_from_school_id)
  return !adminProblem()
})

const previewColor = computed(() => form.theme_color || '#1E5EFF')

watch(
  () => props.open,
  (value) => {
    if (value) {
      step.value = 0
      result.value = null
      error.value = ''
    }
  },
)

function next(): void {
  error.value = ''
  if (!canNext.value) {
    if (step.value === 0) {
      error.value = dateProblem() || '请填写学校全称（至少 2 字）与学校代码（字母、数字或短横线）'
    } else if (step.value === 1) {
      error.value = '请填写校区名称与有效的中心经纬度（中国范围内，可在地图软件查询）'
    } else if (step.value === 3) {
      error.value = adminProblem() || '请先补全当前步骤的必填项'
    } else {
      error.value = '请先补全当前步骤的必填项'
    }
    return
  }
  if (step.value < STEPS.length - 1) step.value += 1
  else void submit()
}

function back(): void {
  if (step.value > 0) step.value -= 1
}

async function submit(): Promise<void> {
  const problem = adminProblem()
  if (problem) {
    error.value = problem
    return
  }
  submitting.value = true
  error.value = ''
  try {
    const payload: Record<string, unknown> = {
      name: form.name.trim(),
      short_name: form.short_name.trim() || form.name.trim().slice(0, 2),
      code: form.code.trim().toUpperCase(),
      theme_color: form.theme_color,
      hotline: form.hotline,
      report_start: form.report_start || null,
      report_end: form.report_end || null,
      campuses: [{
        name: form.campus_name.trim(), address: form.campus_address,
        longitude: Number(form.longitude), latitude: Number(form.latitude),
      }],
      init_mode: form.init_mode,
      template_key: form.template_key,
      clone_from_school_id: form.init_mode === 'clone' ? form.clone_from_school_id : null,
      admin: form.admin_username.trim()
        ? {
            username: form.admin_username.trim(),
            password: form.admin_password,
            name: form.admin_name || `${form.short_name || form.name}管理员`,
          }
        : null,
    }
    result.value = await api.post('/admin/schools', payload)
    toast.success('学校创建成功')
    emit('created')
  } catch (err) {
    error.value = err instanceof Error ? err.message : '创建失败'
  } finally {
    submitting.value = false
  }
}

function enterSchool(): void {
  if (!result.value?.school_id) return
  setSchool(result.value.school_id)
  emit('close')
  router.push('/')
}

async function copyPassword(): Promise<void> {
  const pwd = result.value?.admin?.password
  if (!pwd) return
  try {
    await navigator.clipboard.writeText(pwd)
    toast.success('初始密码已复制')
  } catch (err) {
    console.error('[wizard] 复制失败', err)
    toast.info(`初始密码：${pwd}`)
  }
}
</script>

<template>
  <div v-if="open" class="fixed inset-0 z-[70] flex items-center justify-center bg-ink-950/45 p-4 backdrop-blur-sm">
    <div class="flex max-h-[92vh] w-full max-w-[980px] animate-fade-up overflow-hidden rounded-2xl bg-white shadow-pop">
      <!-- 主区 -->
      <div class="flex min-w-0 flex-1 flex-col">
        <div class="border-b border-paper-line/70 px-6 py-4">
          <div class="flex items-center justify-between">
            <p class="eyebrow">NEW SCHOOL</p>
            <button class="text-[12px] text-slateish-400 hover:text-ink-800" @click="emit('close')">关闭</button>
          </div>
          <h2 class="display mt-1 text-[20px] text-ink-900">
            {{ result ? '创建完成' : '新建学校' }}
          </h2>
          <ol v-if="!result" class="mt-4 flex items-center gap-2">
            <li v-for="(label, i) in STEPS" :key="label" class="flex flex-1 items-center gap-2">
              <span
                class="grid h-6 w-6 shrink-0 place-items-center rounded-full text-[11px] font-semibold transition"
                :class="i < step ? 'bg-teal-500 text-white' : i === step ? 'bg-brand-500 text-white' : 'bg-paper-line text-slateish-400'"
              >
                <Check v-if="i < step" class="h-3 w-3" />
                <template v-else>{{ i + 1 }}</template>
              </span>
              <span class="hidden text-[12px] sm:block" :class="i === step ? 'text-ink-900' : 'text-slateish-400'">
                {{ label }}
              </span>
              <span v-if="i < STEPS.length - 1" class="h-px flex-1 bg-paper-line" />
            </li>
          </ol>
        </div>

        <div class="flex-1 overflow-y-auto px-6 py-5">
          <!-- 结果 -->
          <div v-if="result" class="space-y-4">
            <div class="flex items-center gap-3 rounded-xl border border-teal-100 bg-teal-50/60 px-4 py-3">
              <CheckCircle2 class="h-5 w-5 text-teal-600" />
              <div>
                <p class="text-[13px] font-medium text-teal-800">{{ result.school_name }} 已创建</p>
                <p class="text-[11px] text-teal-700/80">可立即切换进入该校，开始配置迎新流程与地图</p>
              </div>
            </div>
            <dl v-if="Object.keys(result.stats || {}).length" class="grid grid-cols-3 gap-2">
              <div v-for="(v, k) in result.stats" :key="k" class="rounded-lg border border-paper-line bg-paper-soft px-3 py-2">
                <dt class="text-xs text-slateish-500">{{ STAT_LABELS[k] || k }}</dt>
                <dd class="num text-[16px] font-semibold text-ink-900">{{ v }}</dd>
              </div>
            </dl>
            <div v-if="result.admin?.username" class="rounded-xl border border-amber-100 bg-amber-50/70 px-4 py-3">
              <p class="text-[12px] font-medium text-amber-800">首任管理员账号（密码仅显示一次）</p>
              <div class="mt-1.5 flex flex-wrap items-center gap-3">
                <span class="num text-[13px] text-ink-900">{{ result.admin.username }}</span>
                <span class="num text-[13px] text-ink-900">/ {{ result.admin.password }}</span>
                <button class="btn-outline !py-1 text-[11px]" @click="copyPassword">
                  <Copy class="h-3 w-3" />
                  复制密码
                </button>
              </div>
            </div>

            <div class="rounded-xl border border-paper-line bg-paper-soft/60 px-4 py-3">
              <p class="text-[12.5px] font-medium text-ink-900">接下来做什么</p>
              <ol class="mt-1.5 space-y-1 text-[12px] leading-relaxed text-slateish-500">
                <li>1. 进入该校，在「学校信息」补全校区与报到时间。</li>
                <li>2. 在「组织架构」建立院系、专业、宿舍与报到点。</li>
                <li>3. 在「校园地图」上传底图并校准，在「迎新流程」启用流程。</li>
                <li>4. 在「新生管理」导入名单后，把账号交给学校管理员。</li>
              </ol>
              <UiButton v-if="result.school_id" class="mt-3" size="sm" @click="enterSchool">
                进入该校继续配置
                <ArrowRight class="ml-1 h-3.5 w-3.5" />
              </UiButton>
            </div>
          </div>

          <!-- 步骤内容 -->
          <template v-else>
            <div v-if="step === 0" class="grid gap-4 sm:grid-cols-2">
              <label class="block sm:col-span-2">
                <span class="mb-1.5 block text-[12px] font-medium text-ink-800">学校全称 *</span>
                <input v-model="form.name" class="field" maxlength="60" placeholder="例如：临江理工大学" />
              </label>
              <label class="block">
                <span class="mb-1.5 block text-[12px] font-medium text-ink-800">简称</span>
                <input v-model="form.short_name" class="field" maxlength="20" placeholder="例如：临理工" />
              </label>
              <label class="block">
                <span class="mb-1.5 block text-[12px] font-medium text-ink-800">学校代码 *</span>
                <input v-model="form.code" class="field num uppercase" maxlength="40" placeholder="LJUT" />
              </label>
              <label class="block">
                <span class="mb-1.5 block text-[12px] font-medium text-ink-800">主题色</span>
                <div class="flex items-center gap-2">
                  <input v-model="form.theme_color" type="color" class="h-9 w-12 cursor-pointer rounded-lg border border-paper-line bg-white p-1" />
                  <input v-model="form.theme_color" class="field num" maxlength="9" />
                </div>
              </label>
              <label class="block">
                <span class="mb-1.5 block text-[12px] font-medium text-ink-800">迎新热线</span>
                <input v-model="form.hotline" class="field" maxlength="40" placeholder="025-8888 0000" />
              </label>
              <label class="block">
                <span class="mb-1.5 block text-[12px] font-medium text-ink-800">报到开始日期</span>
                <input v-model="form.report_start" type="date" class="field" />
              </label>
              <label class="block">
                <span class="mb-1.5 block text-[12px] font-medium text-ink-800">报到结束日期</span>
                <input v-model="form.report_end" type="date" class="field" />
              </label>
            </div>

            <div v-else-if="step === 1" class="grid gap-4 sm:grid-cols-2">
              <label class="block">
                <span class="mb-1.5 block text-[12px] font-medium text-ink-800">校区名称 *</span>
                <input v-model="form.campus_name" class="field" maxlength="60" />
              </label>
              <label class="block">
                <span class="mb-1.5 block text-[12px] font-medium text-ink-800">校区地址</span>
                <input v-model="form.campus_address" class="field" maxlength="120" placeholder="江苏省南京市江宁区…" />
              </label>
              <label class="block">
                <span class="mb-1.5 block text-[12px] font-medium text-ink-800">校区中心经度 *</span>
                <input v-model.number="form.longitude" type="number" step="0.000001" class="field num" placeholder="如 118.618" />
              </label>
              <label class="block">
                <span class="mb-1.5 block text-[12px] font-medium text-ink-800">校区中心纬度 *</span>
                <input v-model.number="form.latitude" type="number" step="0.000001" class="field num" placeholder="如 24.873" />
              </label>
              <p class="text-[12px] leading-relaxed text-slateish-500 sm:col-span-2">
                用于地图默认位置和导航。可在地图软件里搜索学校，复制坐标；建校后也可以在「校园地图」中把某个点位设为校区中心。
              </p>
            </div>

            <div v-else-if="step === 2" class="space-y-2.5">
              <button
                v-for="m in MODES"
                :key="m.key"
                class="flex w-full items-start gap-3 rounded-xl border p-3.5 text-left transition"
                :class="form.init_mode === m.key ? 'border-brand-400 bg-brand-50/50 ring-4 ring-brand-500/10' : 'border-paper-line hover:border-brand-200'"
                @click="form.init_mode = m.key as typeof form.init_mode"
              >
                <span class="mt-0.5 grid h-8 w-8 shrink-0 place-items-center rounded-lg border border-paper-line bg-white">
                  <component :is="m.icon" class="h-4 w-4 text-brand-500" />
                </span>
                <span class="min-w-0">
                  <span class="block text-[13px] font-medium text-ink-900">{{ m.label }}</span>
                  <span class="mt-0.5 block text-[11px] leading-relaxed text-slateish-500">{{ m.desc }}</span>
                </span>
                <Check v-if="form.init_mode === m.key" class="ml-auto h-4 w-4 shrink-0 text-brand-500" />
              </button>

              <div v-if="form.init_mode === 'template'" class="mt-3 space-y-1.5">
                <span class="block text-[12px] font-medium text-ink-800">模板类型</span>
                <button
                  v-for="t in TEMPLATE_OPTIONS"
                  :key="t.key"
                  class="flex w-full items-center gap-2 rounded-lg border px-3 py-2 text-left text-[12px] transition"
                  :class="form.template_key === t.key ? 'border-brand-300 bg-brand-50/60 text-brand-700' : 'border-paper-line text-slateish-500'"
                  @click="form.template_key = t.key"
                >
                  <span class="font-medium">{{ t.name }}</span>
                  <span class="truncate text-xs text-slateish-500">{{ t.desc }}</span>
                  <Check v-if="form.template_key === t.key" class="ml-auto h-3.5 w-3.5" />
                </button>
              </div>

              <label v-if="form.init_mode === 'clone'" class="mt-3 block">
                <span class="mb-1.5 block text-[12px] font-medium text-ink-800">来源学校 *</span>
                <select v-model="form.clone_from_school_id" class="field">
                  <option value="">请选择已配置好的学校</option>
                  <option v-for="s in otherSchools" :key="s.id" :value="s.id">{{ s.name }}</option>
                </select>
              </label>
            </div>

            <div v-else class="grid gap-4 sm:grid-cols-2">
              <label class="block">
                <span class="mb-1.5 block text-[12px] font-medium text-ink-800">管理员账号</span>
                <input v-model="form.admin_username" class="field num" maxlength="64" placeholder="例如 ljut_admin" />
              </label>
              <label class="block">
                <span class="mb-1.5 block text-[12px] font-medium text-ink-800">初始密码</span>
                <input v-model="form.admin_password" type="password" class="field" maxlength="64" placeholder="至少 8 位字母与数字" />
              </label>
              <label class="block sm:col-span-2">
                <span class="mb-1.5 block text-[12px] font-medium text-ink-800">管理员姓名</span>
                <input v-model="form.admin_name" class="field" maxlength="40" placeholder="例如：临理工迎新管理员" />
              </label>
              <p
                v-if="form.admin_username || form.admin_password"
                class="text-xs leading-relaxed sm:col-span-2"
                :class="adminProblem() ? 'text-red-500' : 'text-teal-600'"
              >
                {{ adminProblem() || '账号与密码校验通过，创建后密码只显示一次' }}
              </p>
              <p class="text-xs text-slateish-500 sm:col-span-2">
                该账号仅能管理本校数据；平台超管后续可在「学校管理」中重置密码或新增账号。
              </p>
            </div>

            <p v-if="error" class="mt-4 rounded-lg border border-red-100 bg-red-50/80 px-3 py-2 text-[12px] text-red-600">
              {{ error }}
            </p>
          </template>
        </div>

        <div class="flex items-center justify-between border-t border-paper-line/70 px-6 py-3.5">
          <button v-if="!result" class="btn-ghost text-[12px]" :disabled="step === 0" @click="back">
            <ArrowLeft class="h-3.5 w-3.5" />
            上一步
          </button>
          <span v-else />
          <div class="flex items-center gap-2">
            <template v-if="!result">
              <UiButton variant="outline" @click="emit('close')">取消</UiButton>
              <UiButton :loading="submitting" @click="next">
                {{ step === STEPS.length - 1 ? '创建学校' : '下一步' }}
                <ArrowRight v-if="step < STEPS.length - 1" class="ml-1 h-3.5 w-3.5" />
              </UiButton>
            </template>
            <UiButton v-else @click="emit('close')">完成</UiButton>
          </div>
        </div>
      </div>

      <!-- 预览 -->
      <aside class="hidden w-[300px] shrink-0 border-l border-paper-line/70 bg-paper-soft p-5 lg:block">
        <p class="eyebrow">实时预览</p>
        <div
          class="mt-3 overflow-hidden rounded-xl p-5 text-white transition-colors duration-300"
          :style="{ background: `linear-gradient(135deg, ${previewColor}, #00C2A8)` }"
        >
          <p class="text-[10px] uppercase tracking-[0.2em] text-white/70">FRESHMAN CHECK-IN</p>
          <p class="mt-3 text-[18px] font-semibold">{{ form.name || '学校名称' }}</p>
          <p class="mt-1 text-[11px] text-white/75">{{ form.hotline || '迎新热线' }}</p>
          <div class="mt-5 rounded-lg bg-white/15 px-3 py-2 text-[11px]">
            新生登录卡片预览
          </div>
        </div>
        <div class="mt-3 rounded-xl border border-paper-line bg-white p-3">
          <div class="flex items-center gap-2">
            <span
              class="grid h-8 w-8 place-items-center rounded-lg text-[12px] font-semibold text-white"
              :style="{ background: previewColor }"
            >
              {{ (form.short_name || form.name || '校').slice(0, 1) }}
            </span>
            <div class="min-w-0">
              <p class="truncate text-[12px] font-medium text-ink-900">{{ form.name || '学校名称' }}</p>
              <p class="num truncate text-xs text-slateish-500">{{ form.code || 'CODE' }}</p>
            </div>
          </div>
          <p class="mt-2 text-xs text-slateish-500">
            {{ form.campus_name || '主校区' }} · {{ form.init_mode === 'template' ? '模板初始化' : form.init_mode === 'clone' ? '克隆配置' : '空白开始' }}
          </p>
        </div>
      </aside>
    </div>
  </div>
</template>
