<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { onBeforeRouteLeave } from 'vue-router'
import { Building2, CalendarRange, Save, Smartphone } from 'lucide-vue-next'
import PageHeader from '@/components/PageHeader.vue'
import CrudSection from '@/components/CrudSection.vue'
import UiButton from '@/components/ui/UiButton.vue'
import UiField from '@/components/ui/UiField.vue'
import UiBadge from '@/components/ui/UiBadge.vue'
import { ApiError, api } from '@/lib/api'
import { hasPerm } from '@/lib/auth'
import { loadCampuses } from '@/lib/campus'
import { formatDate } from '@/lib/format'
import { reportError, toast } from '@/lib/toast'
import { validateField, validateFields } from '@/lib/validation'
import type { FieldSpec } from '@/lib/types'

interface SchoolForm {
  [key: string]: unknown
  name: string
  short_name: string
  code: string
  logo_url: string
  cover_url: string
  intro: string
  address: string
  website: string
  phone: string
  email: string
  report_start: string
  report_end: string
  theme_color: string
  welcome_text: string
  service_hours: string
  hotline: string
}

const tab = ref<'basic' | 'campus'>('basic')
const form = ref<SchoolForm | null>(null)
const snapshot = ref('')
const loading = ref(true)
const saving = ref(false)
const loadError = ref(false)
const canWrite = computed(() => hasPerm('school:write'))
const canWriteCampus = computed(() => hasPerm('campus:write'))
const serverErrors = ref<Record<string, string>>({})
const clientErrors = ref<Record<string, string>>({})

function errorOf(key: string): string | undefined {
  return clientErrors.value[key] || serverErrors.value[key]
}

function onFieldBlur(field: FieldSpec): void {
  if (!form.value) return
  const problem = validateField(field, form.value[field.key])
  const next = { ...clientErrors.value }
  if (problem) next[field.key] = problem
  else delete next[field.key]
  clientErrors.value = next
}

/** 基础信息整体校验：字段规则 + 报到起止日期先后 */
function validateBasic(): boolean {
  if (!form.value) return false
  const next = validateFields(basicFields, form.value)
  const start = form.value.report_start
  const end = form.value.report_end
  if (start && end && end < start) next.report_end = '报到结束日期不能早于开始日期'
  clientErrors.value = next
  return Object.keys(next).length === 0
}

const basicFields: FieldSpec[] = [
  { key: 'name', label: '学校全称', required: true, placeholder: '如：启明大学', maxLength: 60, minLength: 2 },
  { key: 'short_name', label: '学校简称', placeholder: '如：启大', maxLength: 20 },
  { key: 'code', label: '学校代码', placeholder: '用于对接教育主管部门', maxLength: 40 },
  { key: 'theme_color', label: '主题色', type: 'color', hint: '影响 H5 端顶部渐变' },
  { key: 'report_start', label: '报到开始日期', type: 'date' },
  { key: 'report_end', label: '报到结束日期', type: 'date' },
  { key: 'phone', label: '学校总机', maxLength: 40 },
  { key: 'hotline', label: '迎新热线', hint: '问答兜底时展示给新生', maxLength: 40 },
  { key: 'service_hours', label: '服务时间', placeholder: '如：8:00-22:00', maxLength: 40 },
  { key: 'email', label: '联系邮箱', format: 'email' },
  { key: 'website', label: '学校官网', format: 'url', placeholder: 'https://www.example.edu.cn' },
  { key: 'address', label: '学校地址', span: 12, maxLength: 120 },
  {
    key: 'logo_url',
    label: '校徽',
    type: 'image',
    uploadKind: 'logo',
    placeholder: '上传图片或填外链，建议正方形',
    span: 6,
  },
  {
    key: 'cover_url',
    label: '首页封面图',
    type: 'image',
    uploadKind: 'cover',
    placeholder: '上传图片或填外链，建议 16:9',
    span: 6,
  },
  { key: 'intro', label: '学校简介', type: 'textarea', rows: 4, span: 12, maxLength: 3000 },
  { key: 'welcome_text', label: '欢迎语', type: 'textarea', rows: 3, span: 12, hint: '显示在 H5 首页欢迎卡', maxLength: 300 },
]

const campusFields: FieldSpec[] = [
  { key: 'name', label: '校区名称', required: true, span: 6, maxLength: 60 },
  { key: 'code', label: '校区代码', span: 6, format: 'code', minLength: 1 },
  { key: 'address', label: '详细地址', span: 12, maxLength: 120 },
  {
    key: 'longitude', label: '校区中心经度', type: 'number', step: 0.000001, format: 'longitude',
    hint: '可稍后在「校园地图」把某个点位设为校区中心', span: 6, advanced: true,
  },
  { key: 'latitude', label: '校区中心纬度', type: 'number', step: 0.000001, format: 'latitude', span: 6, advanced: true },
  { key: 'zoom', label: '默认缩放级别', type: 'number', min: 3, max: 20, span: 6, advanced: true, integer: true },
  { key: 'sort_order', label: '排序', type: 'number', span: 6, min: 0, max: 9999, integer: true },
  {
    key: 'map_provider', label: '地图供应商', type: 'select',
    options: [{ label: '高德（仅无底图时兜底）', value: 'amap' }], span: 6, advanced: true,
  },
  { key: 'map_key', label: '校区专属 Key', hint: '留空使用全局配置', span: 6, advanced: true, maxLength: 200 },
  {
    key: 'base_map_image',
    label: '底图图片',
    type: 'image',
    uploadKind: 'base_map',
    placeholder: '上传校园平面图，或填外链',
    hint: '换图后必须到「校园地图」重新校准，否则点位会偏移',
    span: 12,
  },
  {
    key: 'map_min_lng', label: '底图左边界经度', type: 'number', step: 0.000001, format: 'longitude',
    span: 6, advanced: true, hint: '无需手填，在地图页校准后自动生成',
  },
  { key: 'map_max_lng', label: '底图右边界经度', type: 'number', step: 0.000001, format: 'longitude', span: 6, advanced: true },
  { key: 'map_min_lat', label: '底图下边界纬度', type: 'number', step: 0.000001, format: 'latitude', span: 6, advanced: true },
  { key: 'map_max_lat', label: '底图上边界纬度', type: 'number', step: 0.000001, format: 'latitude', span: 6, advanced: true },
  { key: 'guide_text', label: '到校指引', type: 'textarea', rows: 3, span: 12, maxLength: 1000 },
  { key: 'is_main', label: '设为主校区', type: 'switch', span: 6 },
  { key: 'is_active', label: '启用', type: 'switch', span: 6 },
]

const campusColumns = [
  { key: 'name', label: '校区' },
  { key: 'code', label: '代码', width: '110px' },
  { key: 'address', label: '地址', max: 40 },
  { key: 'longitude', label: '经度', width: '110px', mono: true },
  { key: 'latitude', label: '纬度', width: '110px', mono: true },
]

const dirty = computed(() => form.value && JSON.stringify(form.value) !== snapshot.value)

async function load(): Promise<void> {
  loading.value = true
  try {
    const data = await api.get<Record<string, unknown>>('/admin/school')
    form.value = {
      name: (data.name as string) || '',
      short_name: (data.short_name as string) || '',
      code: (data.code as string) || '',
      logo_url: (data.logo_url as string) || '',
      cover_url: (data.cover_url as string) || '',
      intro: (data.intro as string) || '',
      address: (data.address as string) || '',
      website: (data.website as string) || '',
      phone: (data.phone as string) || '',
      email: (data.email as string) || '',
      report_start: (data.report_start as string) || '',
      report_end: (data.report_end as string) || '',
      theme_color: (data.theme_color as string) || '#1E5EFF',
      welcome_text: (data.welcome_text as string) || '',
      service_hours: (data.service_hours as string) || '',
      hotline: (data.hotline as string) || '',
    }
    snapshot.value = JSON.stringify(form.value)
  } catch (err) {
    reportError(err, '加载学校信息失败')
    loadError.value = true
  } finally {
    loading.value = false
  }
}

async function save(): Promise<void> {
  if (!form.value) return
  if (!form.value.name.trim()) {
    toast.error('请填写学校全称')
    return
  }
  if (!validateBasic()) {
    const first = Object.values(clientErrors.value)[0]
    toast.error('还有信息需要检查', first)
    return
  }
  saving.value = true
  serverErrors.value = {}
  try {
    const payload = { ...form.value }
    const keys = ['report_start', 'report_end'] as const
    keys.forEach((k) => {
      if (!payload[k]) delete (payload as Record<string, unknown>)[k]
    })
    await api.put('/admin/school', payload)
    snapshot.value = JSON.stringify(form.value)
    serverErrors.value = {}
    toast.success('学校信息已保存', 'H5 端将在下次刷新后生效')
    await loadCampuses(true)
  } catch (err) {
    if (err instanceof ApiError) serverErrors.value = err.fieldErrors
    reportError(err, '保存学校信息失败')
  } finally {
    saving.value = false
  }
}

onBeforeRouteLeave(() => {
  if (!dirty.value) return true
  return window.confirm('学校信息还有未保存的修改，确定离开吗？')
})

onMounted(load)
</script>

<template>
  <div>
    <PageHeader
      eyebrow="School Profile"
      title="学校信息配置"
      description="这里填写的内容会出现在新生 H5 首页、登录页与 AI 助手的话术中，是整套迎新系统的基础信息。"
    >
      <UiBadge v-if="dirty" tone="amber" dot>有未保存修改</UiBadge>
      <UiButton v-if="tab === 'basic' && canWrite" :loading="saving" @click="save">
        <template #icon><Save class="h-3.5 w-3.5" /></template>
        保存配置
      </UiButton>
    </PageHeader>

    <div class="mb-4 inline-flex rounded-lg border border-paper-line bg-white p-1">
      <button
        v-for="t in [
          { key: 'basic', label: '基础信息', icon: Building2 },
          { key: 'campus', label: '校区管理', icon: CalendarRange },
        ]"
        :key="t.key"
        class="flex items-center gap-1.5 rounded-md px-3.5 py-1.5 text-[13px] font-medium transition"
        :class="tab === t.key ? 'bg-brand-50 text-brand-600' : 'text-slateish-500 hover:text-ink-800'"
        @click="tab = t.key as 'basic' | 'campus'"
      >
        <component :is="t.icon" class="h-3.5 w-3.5" />
        {{ t.label }}
      </button>
    </div>

    <div v-if="tab === 'basic'" class="grid grid-cols-1 gap-4 xl:grid-cols-[1fr_340px]">
      <section class="card p-6">
        <div v-if="loading" class="space-y-4">
          <div v-for="i in 6" :key="i" class="skeleton h-10 w-full" />
        </div>
        <div v-else-if="loadError" class="flex flex-col items-center gap-2 py-10 text-center">
          <p class="text-sm font-medium text-ink-800">加载学校信息失败</p>
          <p class="text-xs text-slateish-400">可能是网络中断或当前账号没有学校读取权限</p>
          <UiButton size="sm" variant="outline" @click="load">重新加载</UiButton>
        </div>
        <div v-else-if="form" class="grid grid-cols-12 gap-4">
          <div
            v-for="field in basicFields"
            :key="field.key"
            :class="field.span === 12 ? 'col-span-12' : 'col-span-12 sm:col-span-6'"
          >
            <UiField
              v-model="form[field.key]"
              :field="field"
              :error="errorOf(field.key)"
              @blur="onFieldBlur(field)"
            />
          </div>
        </div>
      </section>

      <aside class="space-y-4">
        <div class="card overflow-hidden">
          <div class="flex items-center gap-1.5 border-b border-paper-line px-4 py-2.5 text-[12px] text-slateish-500">
            <Smartphone class="h-3.5 w-3.5" />
            H5 首页效果预览
          </div>
          <div class="p-4">
            <div
              class="relative overflow-hidden rounded-2xl p-4 text-white"
              :style="{
                background: `linear-gradient(135deg, ${form?.theme_color || '#1E5EFF'} 0%, #0B2A76 100%)`,
              }"
            >
              <div class="absolute -right-6 -top-6 h-20 w-20 rounded-full bg-white/15 blur-xl" />
              <p class="text-[10px] uppercase tracking-[0.2em] text-white/60">{{ form?.short_name || '启大' }} · 迎新</p>
              <p class="display mt-1 text-[17px] leading-snug">
                {{ form?.welcome_text?.slice(0, 26) || '欢迎你，新同学！' }}
              </p>
              <div class="mt-3 flex items-center justify-between text-[10px] text-white/70">
                <span>{{ formatDate(form?.report_start) }} 起报到</span>
                <span class="rounded-full bg-white/15 px-2 py-0.5">倒计时 12 天</span>
              </div>
            </div>
            <p class="mt-3 text-[11px] leading-relaxed text-slateish-400">
              欢迎语、主题色与报到日期会直接决定新生第一屏的观感，建议控制在 30 字以内。
            </p>
          </div>
        </div>

        <div class="card p-4">
          <p class="text-[12px] font-medium text-ink-800">配置提示</p>
          <ul class="mt-2 space-y-1.5 text-[11px] leading-relaxed text-slateish-500">
            <li>· 迎新热线会作为 AI 回答无法命中时的兜底联系方式。</li>
            <li>· 报到日期用于首页倒计时，跨日期会自动重新计算。</li>
            <li>· 校徽与封面建议使用正方形与 16:9 图片，可直接点「上传图片」。</li>
          </ul>
        </div>
      </aside>
    </div>

    <CrudSection
      v-else
      api-path="/admin/school/campuses"
      entity-name="校区"
      subtitle="一个校区对应一套独立的报到流程、地图与新生名单"
      :columns="campusColumns"
      :fields="campusFields"
      :defaults="{ is_main: false, is_active: true, map_provider: 'amap', zoom: 16 }"
      empty-hint="添加校区后即可配置院系、宿舍、报到点与校园地图。"
      :can-write="canWriteCampus"
      :badge-map="{ is_main: { true: { label: '主校区', tone: 'blue' } } }"
      @changed="loadCampuses(true)"
    />
  </div>
</template>
