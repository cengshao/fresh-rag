<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import {
  Crosshair, Image as ImageIcon, Info, KeyRound, MapPin, Plus, Route, Ruler, Search, Sparkles,
  Trash2, Undo2,
} from 'lucide-vue-next'
import PageHeader from '@/components/PageHeader.vue'
import MapCanvas from '@/components/MapCanvas.vue'
import MapCalibrator from '@/components/MapCalibrator.vue'
import MapGuideModal from '@/components/MapGuideModal.vue'
import FormModal from '@/components/FormModal.vue'
import UiButton from '@/components/ui/UiButton.vue'
import UiBadge from '@/components/ui/UiBadge.vue'
import UiModal from '@/components/ui/UiModal.vue'
import { ApiError, api } from '@/lib/api'
import { hasPerm } from '@/lib/auth'
import { currentCampus, hasCampus, loadCampuses } from '@/lib/campus'
import { POINT_CATEGORY } from '@/lib/format'
import {
  calibrationMeta,
  canRestoreCalibration,
  boundsFromCampus,
} from '@/lib/mapCalibration'
import { reportError, toast } from '@/lib/toast'
import type { FieldSpec, MapPoint, MapRoute } from '@/lib/types'

const tab = ref<'points' | 'routes'>('points')
const canWrite = computed(() => hasPerm('map:write'))
const points = ref<MapPoint[]>([])
const routes = ref<MapRoute[]>([])
const loading = ref(true)
const keyword = ref('')
const selectedId = ref('')
const picking = ref(false)
const amap = ref<{ configured: boolean; js_key: string; security_code: string; web_key_configured: boolean; message: string }>({
  configured: false,
  js_key: '',
  security_code: '',
  web_key_configured: false,
  message: '',
})

const pointModal = ref(false)
const pointDraft = ref<Record<string, unknown>>({})
const pointErrors = ref<Record<string, string>>({})
const routeModal = ref(false)
const routeDraft = ref<Record<string, unknown>>({})
const routeErrors = ref<Record<string, string>>({})
const keyModal = ref(false)
const keyDraft = ref({ js_key: '', security_code: '', web_key: '' })
const submitting = ref(false)
const confirmDelete = ref<{ type: 'point' | 'route'; id: string; name: string } | null>(null)
const calibrating = ref(false)
const guideOpen = ref(false)
const restoreOpen = ref(false)
const restoring = ref(false)
/** 拖拽开始前的坐标，保存失败时回滚 */
const dragOrigins = new Map<string, { longitude: number; latitude: number }>()

const categoryOptions = Object.entries(POINT_CATEGORY).map(([value, label]) => ({ label, value }))

const pointFields: FieldSpec[] = [
  { key: 'name', label: '点位名称', required: true, span: 8, maxLength: 60 },
  { key: 'category', label: '分类', type: 'select', options: categoryOptions, span: 4 },
  { key: 'longitude', label: '经度', type: 'number', step: 0.000001, span: 6, required: true, format: 'longitude' },
  { key: 'latitude', label: '纬度', type: 'number', step: 0.000001, span: 6, required: true, format: 'latitude' },
  { key: 'address', label: '位置描述', span: 12, maxLength: 120 },
  { key: 'open_time', label: '开放时间', span: 6, maxLength: 60 },
  { key: 'phone', label: '联系电话', span: 6, format: 'mobile' },
  { key: 'description', label: '图文说明', type: 'textarea', rows: 3, span: 12, maxLength: 1000 },
  { key: 'is_key_point', label: '重点标注', type: 'switch', span: 6 },
  { key: 'is_public', label: '对新生可见', type: 'switch', span: 6 },
]

const routeFields = computed<FieldSpec[]>(() => [
  { key: 'name', label: '路线名称', required: true, span: 12, maxLength: 60 },
  {
    key: 'route_type',
    label: '通行方式',
    type: 'select',
    span: 6,
    options: [
      { label: '步行', value: 'walk' },
      { label: '接驳车', value: 'shuttle' },
      { label: '公交', value: 'bus' },
      { label: '驾车', value: 'drive' },
    ],
  },
  { key: 'sort_order', label: '排序', type: 'number', span: 6, min: 0, max: 9999, integer: true },
  {
    key: 'from_point_id',
    label: '起点',
    type: 'select',
    required: true,
    span: 6,
    options: points.value.map((p) => ({ label: p.name, value: p.id })),
  },
  {
    key: 'to_point_id',
    label: '终点',
    type: 'select',
    required: true,
    span: 6,
    options: points.value.map((p) => ({ label: p.name, value: p.id })),
  },
  { key: 'description', label: '路线说明', type: 'textarea', rows: 2, span: 12, maxLength: 500 },
  { key: 'is_recommended', label: '设为推荐路线', type: 'switch', span: 6 },
  { key: 'is_active', label: '启用', type: 'switch', span: 6 },
])

/** 同一条路线的起终点不能相同，否则后端会算出 0 距离 */
function validateRoute(form: Record<string, unknown>): Record<string, string> {
  if (form.from_point_id && form.from_point_id === form.to_point_id) {
    return { to_point_id: '终点不能与起点相同' }
  }
  return {}
}

const filteredPoints = computed(() => {  const k = keyword.value.trim()
  if (!k) return points.value
  return points.value.filter((p) => p.name.includes(k) || (p.address || '').includes(k))
})

const selectedPoint = computed(() => points.value.find((p) => p.id === selectedId.value) || null)

const center = computed(() => ({
  lng: currentCampus.value?.longitude || 118.9502,
  lat: currentCampus.value?.latitude || 32.1156,
}))

/** 底图地理边界：校准后点位按图片坐标精确落位，未校准时退回点位包围盒 */
const mapBounds = computed(() => boundsFromCampus(currentCampus.value))
const calibration = computed(() => calibrationMeta(currentCampus.value))
const calibrationTone = computed(() => {
  if (calibration.value.status === 'calibrated') return 'green' as const
  if (calibration.value.status === 'no-image') return 'blue' as const
  return 'amber' as const
})
const canMovePoints = computed(() => calibration.value.status === 'calibrated')
const restoreState = computed(() => canRestoreCalibration(currentCampus.value))

async function saveBounds(bounds: { minLng: number; minLat: number; maxLng: number; maxLat: number }): Promise<void> {
  const campus = currentCampus.value
  if (!campus) return
  try {
    await api.put(`/admin/school/campuses/${campus.id}/map-bounds`, {
      min_lng: Number(bounds.minLng.toFixed(7)),
      min_lat: Number(bounds.minLat.toFixed(7)),
      max_lng: Number(bounds.maxLng.toFixed(7)),
      max_lat: Number(bounds.maxLat.toFixed(7)),
    })
    await loadCampuses(true)
    toast.success('底图已校准', '点位现在会按图片坐标精确落位')
  } catch (err) {
    reportError(err, '保存底图校准失败')
  }
}

async function restoreBounds(): Promise<void> {
  const campus = currentCampus.value
  if (!campus) return
  restoring.value = true
  try {
    await api.post(`/admin/school/campuses/${campus.id}/map-bounds/restore`)
    await loadCampuses(true)
    restoreOpen.value = false
    toast.success('已还原上一次校准', '点位已按还原后的边界重新落位')
  } catch (err) {
    reportError(err, '还原校准失败')
  } finally {
    restoring.value = false
  }
}

/** 拖动中只改本地坐标，不发请求，避免每帧打后端 */
function onPointMoving(id: string, longitude: number, latitude: number): void {
  if (!canWrite.value) return
  const point = points.value.find((item) => item.id === id)
  if (!point) return
  if (!dragOrigins.has(id)) {
    dragOrigins.set(id, { longitude: point.longitude, latitude: point.latitude })
  }
  point.longitude = longitude
  point.latitude = latitude
}

/** 松手后保存一次；成功则用响应更新点位与关联路线，失败回滚 */
async function onPointMoved(id: string, longitude: number, latitude: number): Promise<void> {
  if (!canWrite.value) return
  const point = points.value.find((item) => item.id === id)
  const origin = dragOrigins.get(id)
  dragOrigins.delete(id)
  if (!point) return

  try {
    const saved = await api.post<{ point: MapPoint; routes: MapRoute[] }>(
      `/admin/map/points/${id}/move`,
      { longitude, latitude },
    )
    Object.assign(point, saved.point)
    for (const route of saved.routes) {
      const index = routes.value.findIndex((item) => item.id === route.id)
      if (index >= 0) routes.value[index] = route
      else routes.value.push(route)
    }
    toast.success('点位已保存', '关联路线的距离与折线已重新计算')
  } catch (err) {
    if (origin) {
      point.longitude = origin.longitude
      point.latitude = origin.latitude
    }
    reportError(err, '点位保存失败，已恢复原来的位置')
    await load()
  }
}

async function load(): Promise<void> {
  if (!currentCampus.value) {
    loading.value = false
    return
  }
  loading.value = true
  try {
    const [ps, rs, cfg] = await Promise.all([
      api.get<MapPoint[]>('/admin/map/points/all', { campus_id: currentCampus.value.id }),
      api.get<MapRoute[]>('/admin/map/routes/all', { campus_id: currentCampus.value.id }),
      api.get<typeof amap.value>('/admin/map/amap-config').catch(() => null),
    ])
    points.value = ps
    routes.value = rs
    if (cfg) amap.value = cfg
    if (!selectedId.value && ps.length) selectedId.value = ps[0].id
  } catch (err) {
    reportError(err, '加载地图配置失败')
  } finally {
    loading.value = false
  }
}

function onPick(lng: number, lat: number): void {
  pointDraft.value = {
    name: '',
    category: 'checkin',
    longitude: lng,
    latitude: lat,
    is_key_point: true,
    is_public: true,
  }
  pointModal.value = true
  picking.value = false
}

function openNewPoint(): void {
  picking.value = false
  pointErrors.value = {}
  pointDraft.value = {
    name: '',
    category: 'other',
    longitude: center.value.lng,
    latitude: center.value.lat,
    is_key_point: false,
    is_public: true,
  }
  pointModal.value = true
}

function editPoint(): void {
  if (!selectedPoint.value) return
  pointErrors.value = {}
  pointDraft.value = { ...selectedPoint.value }
  pointModal.value = true
}

async function savePoint(payload: Record<string, unknown>): Promise<void> {
  if (!currentCampus.value) return
  submitting.value = true
  try {
    const body = { ...payload, campus_id: currentCampus.value.id }
    const isEdit = Boolean(payload.id)
    const saved = isEdit
      ? await api.put<MapPoint>(`/admin/map/points/${payload.id}`, body)
      : await api.post<MapPoint>('/admin/map/points', body)
    toast.success(isEdit ? '点位已更新' : '点位已添加')
    pointModal.value = false
    await load()
    selectedId.value = saved.id
  } catch (err) {
    if (err instanceof ApiError) pointErrors.value = err.fieldErrors
    reportError(err, '保存点位失败（请检查经纬度是否在校区范围内）')
  } finally {
    submitting.value = false
  }
}

function openNewRoute(): void {
  routeErrors.value = {}
  routeDraft.value = {
    name: '',
    route_type: 'walk',
    from_point_id: '',
    to_point_id: '',
    is_recommended: true,
    is_active: true,
    sort_order: routes.value.length,
  }
  routeModal.value = true
}

async function saveRoute(payload: Record<string, unknown>): Promise<void> {
  if (!currentCampus.value) return
  submitting.value = true
  try {
    const body = { ...payload, campus_id: currentCampus.value.id }
    const saved = payload.id
      ? await api.put<MapRoute>(`/admin/map/routes/${payload.id}`, body)
      : await api.post<MapRoute>('/admin/map/routes', body)
    routeModal.value = false
    toast.success('路线已保存', '正在按点位自动计算距离与折线')
    await api.post(`/admin/map/routes/${saved.id}/estimate`).catch(() => null)
    await load()
  } catch (err) {
    if (err instanceof ApiError) routeErrors.value = err.fieldErrors
    reportError(err, '保存路线失败')
  } finally {
    submitting.value = false
  }
}

async function setCampusCenter(): Promise<void> {
  const campus = currentCampus.value
  const point = selectedPoint.value
  if (!campus || !point) return
  try {
    await api.put(`/admin/school/campuses/${campus.id}`, {
      longitude: point.longitude,
      latitude: point.latitude,
    })
    await loadCampuses(true)
    toast.success('已设为校区中心', '导航和地图默认位置已更新')
  } catch (err) {
    reportError(err, '设置校区中心失败')
  }
}

async function remove(): Promise<void> {
  if (!confirmDelete.value) return
  try {
    const path = confirmDelete.value.type === 'point' ? '/admin/map/points' : '/admin/map/routes'
    const res = await api.del<{ recycle_id?: string }>(`${path}/${confirmDelete.value.id}`)
    confirmDelete.value = null
    const recycleId = res.recycle_id
    toast.success('已移入回收站', '可在回收站或这里撤销', recycleId ? {
      label: '撤销',
      run: async () => {
        try {
          await api.post(`/admin/recycle-bin/${recycleId}/restore`)
          toast.success('已恢复')
          await load()
        } catch (err) {
          reportError(err, '恢复失败，请到回收站重试')
        }
      },
    } : undefined)
    await load()
  } catch (err) {
    reportError(err, '删除失败')
  }
}

function openKeys(): void {
  keyDraft.value = {
    js_key: amap.value.js_key,
    security_code: amap.value.security_code,
    web_key: '',
  }
  keyModal.value = true
}

async function saveKeys(): Promise<void> {
  submitting.value = true
  try {
    amap.value = await api.put<typeof amap.value>('/admin/map/amap-config', keyDraft.value)
    toast.success('地图配置已保存', '刷新页面后生效')
    keyModal.value = false
  } catch (err) {
    reportError(err, '保存地图配置失败')
  } finally {
    submitting.value = false
  }
}

watch(() => currentCampus.value?.id, load)
watch(tab, () => {
  picking.value = false
})

function onKeydown(event: KeyboardEvent): void {
  if (event.key === 'Escape' && picking.value) picking.value = false
}

onMounted(() => {
  window.addEventListener('keydown', onKeydown)
  load()
})
onBeforeUnmount(() => window.removeEventListener('keydown', onKeydown))
</script>

<template>
  <div>
    <PageHeader
      eyebrow="Campus Map"
      title="校园地图与路线"
      description="标注建筑与报到点、绘制推荐路线。新生在 H5 端可查看点位、沿路线步行，或一键唤起高德导航。"
    >
      <UiButton variant="ghost" size="sm" @click="guideOpen = true">
        <template #icon><Info class="h-3.5 w-3.5" /></template>
        使用说明
      </UiButton>
      <UiButton
        v-if="calibration.status !== 'no-image'"
        variant="outline"
        size="sm"
        :disabled="!canWrite"
        @click="calibrating = true"
      >
        <template #icon><ImageIcon class="h-3.5 w-3.5" /></template>
        底图校准
      </UiButton>
      <UiButton
        v-if="currentCampus?.map_prev_bounds"
        variant="ghost"
        size="sm"
        :disabled="!restoreState.ok || restoring"
        :title="restoreState.ok ? '切回上一次校准的边界' : restoreState.reason"
        @click="restoreOpen = true"
      >
        <template #icon><Undo2 class="h-3.5 w-3.5" /></template>
        还原上次校准
      </UiButton>
      <UiButton
        v-if="calibration.status === 'no-image'"
        variant="outline"
        size="sm"
        :disabled="!canWrite"
        @click="openKeys"
      >
        <template #icon><KeyRound class="h-3.5 w-3.5" /></template>
        地图服务（高级）
      </UiButton>
      <UiButton v-if="tab === 'points'" size="sm" :disabled="!hasCampus || !canWrite" @click="openNewPoint">
        <template #icon><Plus class="h-3.5 w-3.5" /></template>
        新增点位
      </UiButton>
      <UiButton v-else size="sm" :disabled="!hasCampus || !canWrite || points.length < 2" @click="openNewRoute">
        <template #icon><Plus class="h-3.5 w-3.5" /></template>
        新增路线
      </UiButton>
    </PageHeader>

    <div class="mb-3 flex flex-wrap items-center gap-2">
      <UiBadge :tone="calibrationTone" dot>{{ calibration.label }}</UiBadge>
      <span
        v-if="calibration.status === 'calibrated'"
        class="text-xs text-slateish-500"
      >
        {{ calibration.hint }}
      </span>
      <span v-else-if="calibration.status === 'no-image'" class="text-xs text-slateish-500">
        {{ amap.configured ? '高德地图已配置' : amap.message }}
      </span>
      <span
        v-if="currentCampus?.map_prev_bounds && !restoreState.ok"
        class="text-xs text-slateish-500"
      >
        上一次校准属于旧底图，不能还原
      </span>
    </div>

    <div
      v-if="calibration.status === 'stale' || calibration.status === 'uncalibrated'"
      class="mb-3 flex flex-wrap items-center gap-3 rounded-xl border border-amber-200 bg-amber-50/80 px-4 py-3"
    >
      <div class="min-w-0 flex-1">
        <p class="text-[12.5px] font-medium text-amber-800">{{ calibration.label }}</p>
        <p class="mt-0.5 text-[11px] leading-relaxed text-amber-700">{{ calibration.hint }}</p>
      </div>
      <UiButton size="sm" :disabled="!canWrite" @click="calibrating = true">立即校准</UiButton>
    </div>

    <div v-if="!hasCampus" class="card px-6 py-10 text-center text-sm text-slateish-500">
      当前账号没有校区查看权限，请联系学校管理员分配 campus:read 权限。
    </div>

    <div v-else class="grid grid-cols-1 gap-4 xl:grid-cols-[340px_1fr]">
      <!-- 左侧列表 -->
      <section class="card flex max-h-[640px] flex-col overflow-hidden">
        <div class="flex items-center gap-1 border-b border-paper-line p-2">
          <button
            class="flex-1 rounded-md px-3 py-1.5 text-[13px] font-medium transition"
            :class="tab === 'points' ? 'bg-brand-50 text-brand-600' : 'text-slateish-500'"
            @click="tab = 'points'"
          >
            点位 {{ points.length }}
          </button>
          <button
            class="flex-1 rounded-md px-3 py-1.5 text-[13px] font-medium transition"
            :class="tab === 'routes' ? 'bg-brand-50 text-brand-600' : 'text-slateish-500'"
            @click="tab = 'routes'"
          >
            路线 {{ routes.length }}
          </button>
        </div>

        <div v-if="tab === 'points'" class="flex min-h-0 flex-1 flex-col">
          <div class="relative px-2.5 py-2">
            <Search class="pointer-events-none absolute left-4 top-1/2 h-3.5 w-3.5 -translate-y-1/2 text-slateish-400" />
            <input v-model="keyword" class="field py-1.5 pl-8 text-[12px]" placeholder="搜索点位名称" />
          </div>
          <ul class="min-h-0 flex-1 overflow-y-auto px-2 pb-2">
            <li v-for="p in filteredPoints" :key="p.id">
              <button
                class="mb-1 w-full rounded-lg border px-2.5 py-2 text-left transition"
                :class="
                  selectedId === p.id
                    ? 'border-brand-200 bg-brand-50/70'
                    : 'border-transparent hover:border-paper-line hover:bg-paper-soft'
                "
                @click="selectedId = p.id"
              >
                <span class="flex items-center justify-between gap-2">
                  <span class="truncate text-[13px] font-medium text-ink-900">{{ p.name }}</span>
                  <span class="tag shrink-0 bg-ink-900/[0.05] text-xs text-slateish-500">
                    {{ POINT_CATEGORY[p.category] || p.category }}
                  </span>
                </span>
                <span class="num mt-0.5 block text-xs text-slateish-500">
                  {{ p.longitude.toFixed(5) }}, {{ p.latitude.toFixed(5) }}
                </span>
              </button>
            </li>
            <li v-if="!filteredPoints.length" class="px-2 py-8 text-center text-[12px] text-slateish-400">
              还没有点位，点击右上角「新增点位」
            </li>
          </ul>
        </div>

        <div v-else class="min-h-0 flex-1 overflow-y-auto px-2 py-2">
          <div
            v-for="r in routes"
            :key="r.id"
            class="mb-1.5 rounded-lg border border-paper-line p-2.5 transition hover:border-brand-200"
          >
            <div class="flex items-start justify-between gap-2">
              <div class="min-w-0">
                <p class="truncate text-[13px] font-medium text-ink-900">{{ r.name }}</p>
                <p class="mt-0.5 truncate text-xs text-slateish-500">
                  {{ r.from_point_name || '起点' }} → {{ r.to_point_name || '终点' }}
                </p>
              </div>
              <UiBadge v-if="r.is_recommended" tone="blue">推荐</UiBadge>
            </div>
            <div class="mt-1.5 flex items-center gap-3 text-xs text-slateish-500">
              <span class="flex items-center gap-1"><Ruler class="h-3 w-3" />{{ r.distance_m }} m</span>
              <span class="num">{{ r.duration_min }} 分钟</span>
              <span class="tag bg-ink-900/[0.04]">{{ r.route_type === 'walk' ? '步行' : '接驳' }}</span>
            </div>
            <div class="mt-2 flex justify-end gap-1">
              <button
                class="rounded px-1.5 py-0.5 text-xs text-slateish-500 hover:bg-brand-50 hover:text-brand-600"
                @click="routeDraft = { ...r }; routeModal = true"
              >
                编辑
              </button>
              <button
                class="rounded px-1.5 py-0.5 text-xs text-slateish-500 hover:bg-red-50 hover:text-red-500"
                @click="confirmDelete = { type: 'route', id: r.id, name: r.name }"
              >
                删除
              </button>
            </div>
          </div>
          <div v-if="!routes.length" class="px-2 py-8 text-center text-[12px] leading-relaxed text-slateish-400">
            还没有推荐路线<br />建议至少绘制「南门 → 报到点」和「报到点 → 宿舍」两条
          </div>
        </div>

        <div v-if="tab === 'points'" class="border-t border-paper-line p-2">
          <button
            class="flex w-full items-center justify-center gap-1.5 rounded-lg border border-dashed border-brand-200 bg-brand-50/40 px-3 py-2 text-[12px] text-brand-600 transition hover:bg-brand-50"
            @click="picking = !picking"
          >
            <Crosshair class="h-3.5 w-3.5" />
            {{ picking ? '请在地图上点击位置（Esc 取消）' : '在地图上取点新增' }}
          </button>
          <p class="mt-1.5 text-center text-[10px] leading-relaxed text-slateish-400">
            {{
              canMovePoints
                ? '已校准：可直接拖动地图上的圆点微调位置'
                : '校准后即可拖动圆点微调位置'
            }}
          </p>
        </div>
      </section>

      <!-- 地图与详情 -->
      <section class="space-y-4">
        <MapCanvas
          :center="center"
          :zoom="currentCampus?.zoom || 16"
          :points="points"
          :routes="routes.map((r) => ({ id: r.id, polyline: r.polyline, is_recommended: r.is_recommended }))"
          :amap-key="amap.js_key"
          :security-code="amap.security_code"
          :base-map-image="currentCampus?.base_map_image || ''"
          :map-bounds="mapBounds"
          :selected-id="selectedId"
          :picking="picking"
          :movable="canMovePoints"
          height="430px"
          @pick="onPick"
          @select="selectedId = $event"
          @move="onPointMoving"
          @move-end="onPointMoved"
        />

        <div v-if="selectedPoint" class="card p-5">
          <div class="flex flex-wrap items-start justify-between gap-3">
            <div>
              <div class="flex items-center gap-2">
                <MapPin class="h-4 w-4 text-brand-500" />
                <h3 class="text-[15px] font-semibold text-ink-900">{{ selectedPoint.name }}</h3>
                <UiBadge tone="blue">{{ POINT_CATEGORY[selectedPoint.category] || selectedPoint.category }}</UiBadge>
                <UiBadge v-if="selectedPoint.is_key_point" tone="teal">重点</UiBadge>
              </div>
              <p class="mt-1.5 max-w-2xl text-[12px] leading-relaxed text-slateish-500">
                {{ selectedPoint.description || '暂无描述，建议补充图文说明，便于新生理解该地点的用途。' }}
              </p>
              <div class="mt-2 flex flex-wrap gap-3 text-xs text-slateish-500">
                <span class="num">{{ selectedPoint.longitude }}, {{ selectedPoint.latitude }}</span>
                <span v-if="selectedPoint.address">{{ selectedPoint.address }}</span>
                <span v-if="selectedPoint.open_time">开放 {{ selectedPoint.open_time }}</span>
              </div>
            </div>
            <div class="flex gap-1.5">
              <UiButton v-if="canWrite" size="sm" variant="ghost" @click="setCampusCenter">设为校区中心</UiButton>
              <UiButton size="sm" variant="outline" @click="editPoint">编辑点位</UiButton>
              <button
                class="rounded-md p-1.5 text-slateish-400 transition hover:bg-red-50 hover:text-red-500"
                @click="confirmDelete = { type: 'point', id: selectedPoint.id, name: selectedPoint.name }"
              >
                <Trash2 class="h-3.5 w-3.5" />
              </button>
            </div>
          </div>
        </div>

        <div class="card flex flex-wrap items-center gap-4 px-5 py-3.5 text-xs text-slateish-500">
          <span class="flex items-center gap-1"><MapPin class="h-3.5 w-3.5" />点位 {{ points.length }}</span>
          <span class="flex items-center gap-1"><Route class="h-3.5 w-3.5" />路线 {{ routes.length }}</span>
          <span class="flex items-center gap-1"><Sparkles class="h-3.5 w-3.5" />推荐路线 {{ routes.filter((r) => r.is_recommended).length }}</span>
          <span class="ml-auto num">校区中心 {{ center.lng }}, {{ center.lat }}</span>
        </div>
      </section>
    </div>

    <FormModal
      v-model="pointModal"
      :title="pointDraft.id ? '编辑地图点位' : '新增地图点位'"
      subtitle="经纬度可直接在地图上点击获取，系统会校验是否在校区范围内"
      :fields="pointFields"
      :initial="pointDraft"
      :submitting="submitting"
      :server-errors="pointErrors"
      width="lg"
      @submit="savePoint"
    />

    <FormModal
      v-model="routeModal"
      :title="routeDraft.id ? '编辑推荐路线' : '新增推荐路线'"
      subtitle="保存后系统按点位自动计算距离、耗时与折线"
      :fields="routeFields"
      :initial="routeDraft"
      :submitting="submitting"
      :server-errors="routeErrors"
      :cross-validate="validateRoute"
      @submit="saveRoute"
    />

    <UiModal v-model="keyModal" title="地图服务配置（高级）" subtitle="由学校信息中心或平台运营提供，不清楚请保持留空" width="md">
      <div class="space-y-4">
        <p class="rounded-lg bg-amber-50 px-3 py-2 text-[12px] leading-relaxed text-amber-700">
          使用校园平面图时不需要填这里。只有接入高德真实地图才需要 Key；填错会导致地图加载失败。
        </p>
        <label class="block">
          <span class="mb-1.5 block text-[13px] font-medium text-ink-800">地图服务 Key（JS API）</span>
          <input v-model="keyDraft.js_key" class="field font-mono text-[12px]" maxlength="120" placeholder="由信息中心提供" />
        </label>
        <label class="block">
          <span class="mb-1.5 block text-[13px] font-medium text-ink-800">安全密钥</span>
          <input v-model="keyDraft.security_code" class="field font-mono text-[12px]" maxlength="120" placeholder="与 Key 配套，由信息中心提供" />
        </label>
        <label class="block">
          <span class="mb-1.5 block text-[13px] font-medium text-ink-800">路线计算 Key（可选）</span>
          <input v-model="keyDraft.web_key" class="field font-mono text-[12px]" maxlength="120" placeholder="留空则由系统本地估算距离" />
        </label>
        <p class="rounded-lg bg-paper-soft px-3 py-2 text-[12px] leading-relaxed text-slateish-500">
          未配置时系统使用等比投影示意图，仍可完成点位录入与路线校对；配置后自动切换为高德真实地图。
        </p>
      </div>
      <template #footer>
        <UiButton variant="ghost" @click="keyModal = false">取消</UiButton>
        <UiButton :loading="submitting" @click="saveKeys">保存配置</UiButton>
      </template>
    </UiModal>

    <MapCalibrator
      v-model="calibrating"
      :image="currentCampus?.base_map_image || ''"
      :points="points"
      @apply="saveBounds"
    />

    <MapGuideModal v-model="guideOpen" />

    <UiModal v-model="restoreOpen" title="还原上一次校准" width="sm">
      <p class="text-sm leading-relaxed text-slateish-600">
        将把底图范围切回上一次校准的结果，点位会立即按旧边界重新落位。
        当前边界会保存为新的“上一次校准”，所以还原后还可以再撤销。
      </p>
      <p
        v-if="currentCampus?.map_prev_bounds"
        class="num mt-3 rounded-lg bg-paper-soft px-3 py-2 text-[11px] leading-relaxed text-slateish-500"
      >
        上一次范围：经度 {{ currentCampus.map_prev_bounds.min_lng.toFixed(6) }} ~
        {{ currentCampus.map_prev_bounds.max_lng.toFixed(6) }}，纬度
        {{ currentCampus.map_prev_bounds.min_lat.toFixed(6) }} ~
        {{ currentCampus.map_prev_bounds.max_lat.toFixed(6) }}
      </p>
      <template #footer>
        <UiButton variant="ghost" @click="restoreOpen = false">取消</UiButton>
        <UiButton :loading="restoring" @click="restoreBounds">确认还原</UiButton>
      </template>
    </UiModal>

    <UiModal :model-value="Boolean(confirmDelete)" title="确认删除" width="sm" @update:model-value="confirmDelete = null">
      <p class="text-sm leading-relaxed text-slateish-600">
        删除「{{ confirmDelete?.name }}」后，关联的路线可能失效。确定继续吗？
      </p>
      <template #footer>
        <UiButton variant="ghost" @click="confirmDelete = null">取消</UiButton>
        <UiButton variant="danger" @click="remove">删除</UiButton>
      </template>
    </UiModal>
  </div>
</template>
