<script setup lang="ts">
import { computed, onMounted, ref, watch } from 'vue'
import { Building, DoorOpen, GraduationCap, MapPinned } from 'lucide-vue-next'
import PageHeader from '@/components/PageHeader.vue'
import CrudSection from '@/components/CrudSection.vue'
import UiBadge from '@/components/ui/UiBadge.vue'
import { api, type Paged } from '@/lib/api'
import { hasPerm } from '@/lib/auth'
import { currentCampus, hasCampus } from '@/lib/campus'
import { POINT_CATEGORY } from '@/lib/format'
import type { CheckinPoint, ColumnSpec, Department, FieldSpec } from '@/lib/types'

const tab = ref<'departments' | 'majors' | 'dorms' | 'points'>('departments')
const canWriteOrg = computed(() => hasPerm('org:write'))
const canWriteDorm = computed(() => hasPerm('dorm:write'))
const departments = ref<Department[]>([])
const selectedDept = ref('')
const points = ref<CheckinPoint[]>([])
const summary = ref<Record<string, number>>({})

const tabs = [
  { key: 'departments', label: '院系', icon: Building },
  { key: 'majors', label: '专业', icon: GraduationCap },
  { key: 'dorms', label: '宿舍楼', icon: DoorOpen },
  { key: 'points', label: '报到点', icon: MapPinned },
] as const

const genderOptions = [
  { label: '男生宿舍', value: '男' },
  { label: '女生宿舍', value: '女' },
  { label: '不限', value: '不限' },
]

const levelOptions = [
  { label: '本科', value: '本科' },
  { label: '专科', value: '专科' },
  { label: '研究生', value: '研究生' },
]

const pointTypeOptions = [
  { label: '综合接待点', value: 'general' },
  { label: '院系报到点', value: 'department' },
  { label: '服务点', value: 'service' },
]

const deptFields = computed<FieldSpec[]>(() => [
  { key: 'name', label: '院系名称', required: true, span: 8, maxLength: 60 },
  { key: 'code', label: '院系代码', span: 4, format: 'code', minLength: 2 },
  { key: 'contact', label: '联系人', span: 6, maxLength: 20 },
  { key: 'phone', label: '联系电话', span: 6, format: 'mobile' },
  { key: 'location', label: '办公地点', span: 12, maxLength: 100 },
  { key: 'description', label: '院系简介', type: 'textarea', rows: 3, span: 12, maxLength: 500 },
  { key: 'sort_order', label: '排序', type: 'number', span: 6, min: 0, max: 9999, integer: true },
  { key: 'is_active', label: '启用', type: 'switch', span: 6 },
])

const majorFields = computed<FieldSpec[]>(() => [
  {
    key: 'department_id',
    label: '所属院系',
    type: 'select',
    required: true,
    span: 12,
    options: departments.value.map((d) => ({ label: d.name, value: d.id })),
  },
  { key: 'name', label: '专业名称', required: true, span: 8, maxLength: 60 },
  { key: 'code', label: '专业代码', span: 4, format: 'code', minLength: 2 },
  { key: 'level', label: '培养层次', type: 'select', options: levelOptions, span: 6 },
  { key: 'duration', label: '学制', type: 'number', suffix: '年', span: 6, min: 1, max: 10, integer: true },
  {
    key: 'tuition',
    label: '学费标准',
    placeholder: '如 5800',
    span: 6,
    maxLength: 12,
    pattern: '^\\d{1,8}(\\.\\d{1,2})?$',
    patternMessage: '学费请填写数字，最多两位小数',
  },
  { key: 'sort_order', label: '排序', type: 'number', span: 6, min: 0, max: 9999, integer: true },
  { key: 'description', label: '专业简介', type: 'textarea', rows: 3, span: 12, maxLength: 500 },
  { key: 'is_active', label: '启用', type: 'switch', span: 6 },
])

const dormFields = computed<FieldSpec[]>(() => [
  { key: 'name', label: '宿舍楼名称', required: true, span: 8, maxLength: 60 },
  { key: 'code', label: '楼栋编号', span: 4, format: 'code', minLength: 1 },
  { key: 'gender', label: '入住性别', type: 'select', options: genderOptions, span: 6 },
  { key: 'floors', label: '楼层数', type: 'number', span: 6, min: 1, max: 60, integer: true },
  { key: 'rooms', label: '房间数', type: 'number', span: 6, min: 1, max: 500, integer: true },
  { key: 'capacity', label: '床位数', type: 'number', span: 6, min: 1, max: 20, integer: true },
  {
    key: 'checkin_point_id',
    label: '关联报到点',
    type: 'select',
    options: points.value.map((p) => ({ label: p.name, value: p.id })),
    span: 12,
  },
  { key: 'longitude', label: '经度', type: 'number', step: 0.000001, span: 6, format: 'longitude' },
  { key: 'latitude', label: '纬度', type: 'number', step: 0.000001, span: 6, format: 'latitude' },
  { key: 'description', label: '楼栋说明', type: 'textarea', rows: 3, span: 12, maxLength: 500 },
  { key: 'sort_order', label: '排序', type: 'number', span: 6, min: 0, max: 9999, integer: true },
])

const pointFields = computed<FieldSpec[]>(() => [
  { key: 'name', label: '报到点名称', required: true, span: 8, maxLength: 60 },
  { key: 'code', label: '编号', span: 4, format: 'code', minLength: 1 },
  { key: 'point_type', label: '点位类型', type: 'select', options: pointTypeOptions, span: 6 },
  { key: 'open_time', label: '开放时间', placeholder: '如 9 月 5-7 日 8:00-18:00', span: 6, maxLength: 60 },
  { key: 'address', label: '详细位置', span: 12, maxLength: 120 },
  { key: 'longitude', label: '经度', type: 'number', step: 0.000001, span: 6, format: 'longitude' },
  { key: 'latitude', label: '纬度', type: 'number', step: 0.000001, span: 6, format: 'latitude' },
  { key: 'contact', label: '现场负责人', span: 6, maxLength: 20 },
  { key: 'phone', label: '联系电话', span: 6, format: 'mobile' },
  { key: 'description', label: '办理说明', type: 'textarea', rows: 3, span: 12, maxLength: 500 },
  { key: 'sort_order', label: '排序', type: 'number', span: 6, min: 0, max: 9999, integer: true },
  { key: 'is_active', label: '启用', type: 'switch', span: 6 },
])

const deptColumns: ColumnSpec[] = [
  { key: 'name', label: '院系名称' },
  { key: 'code', label: '代码', width: '110px', mono: true },
  { key: 'contact', label: '联系人', width: '110px' },
  { key: 'phone', label: '电话', width: '150px', mono: true },
  { key: 'location', label: '办公地点', max: 24 },
  { key: 'major_count', label: '专业数', width: '90px', align: 'right', mono: true },
]

const majorColumns: ColumnSpec[] = [
  { key: 'name', label: '专业名称' },
  { key: 'code', label: '代码', width: '110px', mono: true },
  { key: 'department_name', label: '所属院系', max: 22 },
  { key: 'level', label: '层次', width: '90px' },
  { key: 'duration', label: '学制', width: '80px', align: 'right' },
  { key: 'tuition', label: '学费', width: '100px', align: 'right', mono: true },
]

const dormColumns: ColumnSpec[] = [
  { key: 'name', label: '宿舍楼' },
  { key: 'code', label: '编号', width: '100px', mono: true },
  { key: 'gender', label: '入住性别', width: '110px' },
  { key: 'floors', label: '楼层', width: '80px', align: 'right' },
  { key: 'rooms', label: '房间', width: '80px', align: 'right' },
  { key: 'capacity', label: '床位', width: '80px', align: 'right' },
  { key: 'checkin_point_name', label: '报到点', max: 20 },
]

const pointColumns: ColumnSpec[] = [
  { key: 'name', label: '报到点' },
  { key: 'point_type', label: '类型', width: '120px' },
  { key: 'address', label: '位置', max: 28 },
  { key: 'open_time', label: '开放时间', max: 22 },
  { key: 'contact', label: '负责人', width: '110px' },
  { key: 'phone', label: '电话', width: '140px', mono: true },
]

const deptQuery = computed(() => ({ campus_id: currentCampus.value?.id }))

async function loadRefs(): Promise<void> {
  if (!currentCampus.value) return
  try {
    const [ds, ps, sum] = await Promise.all([
      api.get<Paged<Department>>('/admin/school/departments', { campus_id: currentCampus.value.id, size: 100 }),
      api.get<Paged<CheckinPoint>>('/admin/school/checkin-points', {
        campus_id: currentCampus.value.id,
        size: 100,
      }),
      api.get<Record<string, number>>('/admin/school/overview', { campus_id: currentCampus.value.id }),
    ])
    departments.value = ds.items
    points.value = ps.items
    summary.value = sum
    if (!selectedDept.value && ds.items.length) selectedDept.value = ds.items[0].id
  } catch (err) {
    console.error('[org] 加载关联数据失败', err)
  }
}

watch(() => currentCampus.value?.id, loadRefs)
onMounted(loadRefs)
</script>

<template>
  <div>
    <PageHeader
      eyebrow="Organization"
      title="组织架构配置"
      description="院系、专业、宿舍楼与报到点是迎新流程的挂载对象：流程环节可以关联报到点，新生档案可以关联院系与宿舍。"
    >
      <div class="flex gap-2">
        <UiBadge tone="blue">院系 {{ summary.department_count ?? 0 }}</UiBadge>
        <UiBadge tone="teal">专业 {{ summary.major_count ?? 0 }}</UiBadge>
        <UiBadge tone="amber">宿舍 {{ summary.dorm_count ?? 0 }}</UiBadge>
        <UiBadge tone="slate">报到点 {{ summary.checkin_point_count ?? 0 }}</UiBadge>
      </div>
    </PageHeader>

    <div v-if="!hasCampus" class="card px-6 py-10 text-center text-sm text-slateish-500">
      当前账号没有校区查看权限，请联系学校管理员分配 campus:read 权限。
    </div>

    <template v-else>
      <div class="mb-4 flex flex-wrap items-center justify-between gap-3">
        <div class="inline-flex rounded-lg border border-paper-line bg-white p-1">
          <button
            v-for="t in tabs"
            :key="t.key"
            class="flex items-center gap-1.5 rounded-md px-3.5 py-1.5 text-[13px] font-medium transition"
            :class="tab === t.key ? 'bg-brand-50 text-brand-600' : 'text-slateish-500 hover:text-ink-800'"
            @click="tab = t.key"
          >
            <component :is="t.icon" class="h-3.5 w-3.5" />
            {{ t.label }}
          </button>
        </div>

        <select
          v-if="tab === 'majors'"
          v-model="selectedDept"
          class="cursor-pointer rounded-lg border border-paper-line bg-white px-3 py-1.5 text-[13px] text-ink-800 focus:border-brand-300 focus:outline-none"
        >
          <option value="">全部院系</option>
          <option v-for="d in departments" :key="d.id" :value="d.id">{{ d.name }}</option>
        </select>
      </div>

      <CrudSection
        v-if="tab === 'departments'"
        :key="`dept-${currentCampus?.id}`"
        api-path="/admin/school/departments"
        :can-write="canWriteOrg"
        entity-name="院系"
        subtitle="新生报到时按院系分流到对应报到点"
        :columns="deptColumns"
        :fields="deptFields"
        :defaults="{ campus_id: currentCampus?.id, sort_order: 0, is_active: true }"
        :query="deptQuery"
        empty-hint="添加院系后，即可在专业页签下挂载专业，并在流程中关联报到点。"
        @changed="loadRefs"
      />

      <CrudSection
        v-else-if="tab === 'majors'"
        :key="`major-${selectedDept}`"
        api-path="/admin/school/majors"
        :can-write="canWriteOrg"
        entity-name="专业"
        subtitle="专业决定新生的班级与辅导员归属"
        :columns="majorColumns"
        :fields="majorFields"
        :defaults="{ department_id: selectedDept, level: '本科', duration: 4, sort_order: 0, is_active: true }"
        :query="{ parent_id: selectedDept || undefined }"
        empty-hint="先在上方选择院系，再为其添加专业。"
        @changed="loadRefs"
      />

      <CrudSection
        v-else-if="tab === 'dorms'"
        :key="`dorm-${currentCampus?.id}`"
        api-path="/admin/school/dorms"
        :can-write="canWriteDorm"
        entity-name="宿舍楼"
        subtitle="宿舍信息会显示在新生「宿舍确认」环节"
        :columns="dormColumns"
        :fields="dormFields"
        :defaults="{ campus_id: currentCampus?.id, gender: '不限', floors: 6, sort_order: 0 }"
        :query="deptQuery"
        empty-hint="添加宿舍楼后，可在新生管理中为新生分配房间与床位。"
        @changed="loadRefs"
      />

      <CrudSection
        v-else
        :key="`point-${currentCampus?.id}`"
        api-path="/admin/school/checkin-points"
        :can-write="canWriteOrg"
        entity-name="报到点"
        subtitle="报到点可被流程环节与地图点位同时引用"
        :columns="pointColumns"
        :fields="pointFields"
        :defaults="{ campus_id: currentCampus?.id, point_type: 'general', is_active: true, sort_order: 0 }"
        :query="deptQuery"
        :badge-map="{ point_type: { general: { label: '综合', tone: 'blue' }, department: { label: '院系', tone: 'teal' }, service: { label: '服务', tone: 'amber' } } }"
        empty-hint="建议至少配置一个综合接待点，作为现场核验环节的默认地点。"
        @changed="loadRefs"
      />

      <p class="mt-3 flex items-center gap-1.5 text-xs text-slateish-500">
        <MapPinned class="h-3 w-3" />
        已配置 {{ points.length }} 个报到点，地图点位分类：{{ Object.values(POINT_CATEGORY).slice(0, 6).join(' / ') }} 等
      </p>
    </template>
  </div>
</template>
