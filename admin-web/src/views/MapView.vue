<script setup lang="ts">
import { computed, onMounted, ref, watch } from 'vue'
import {
  Crosshair, Image as ImageIcon, KeyRound, MapPin, Plus, Route, Ruler, Search, Sparkles, Trash2,
} from 'lucide-vue-next'
import PageHeader from '@/components/PageHeader.vue'
import MapCanvas from '@/components/MapCanvas.vue'
import MapCalibrator from '@/components/MapCalibrator.vue'
import FormModal from '@/components/FormModal.vue'
import UiButton from '@/components/ui/UiButton.vue'
import UiBadge from '@/components/ui/UiBadge.vue'
import UiModal from '@/components/ui/UiModal.vue'
import { api } from '@/lib/api'
import { currentCampus, hasCampus, loadCampuses } from '@/lib/campus'
import { POINT_CATEGORY } from '@/lib/format'
import { reportError, toast } from '@/lib/toast'
import type { FieldSpec, MapPoint, MapRoute } from '@/lib/types'

const tab = ref<'points' | 'routes'>('points')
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
const routeModal = ref(false)
const routeDraft = ref<Record<string, unknown>>({})
const keyModal = ref(false)
const keyDraft = ref({ js_key: '', security_code: '', web_key: '' })
const submitting = ref(false)
const confirmDelete = ref<{ type: 'point' | 'route'; id: string; name: string } | null>(null)
const calibrating = ref(false)

const categoryOptions = Object.entries(POINT_CATEGORY).map(([value, label]) => ({ label, value }))

const pointFields: FieldSpec[] = [
  { key: 'name', label: '点位名称', required: true, span: 8 },
  { key: 'category', label: '分类', type: 'select', options: categoryOptions, span: 4 },
  { key: 'longitude', label: '经度', type: 'number', step: 0.000001, span: 6, required: true },
  { key: 'latitude', label: '纬度', type: 'number', step: 0.000001, span: 6, required: true },
  { key: 'address', label: '位置描述', span: 12 },
  { key: 'open_time', label: '开放时间', span: 6 },
  { key: 'phone', label: '联系电话', span: 6 },
  { key: 'description', label: '图文说明', type: 'textarea', rows: 3, span: 12 },
  { key: 'is_key_point', label: '重点标注', type: 'switch', span: 6 },
  { key: 'is_public', label: '对新生可见', type: 'switch', span: 6 },
]

const routeFields = computed<FieldSpec[]>(() => [
  { key: 'name', label: '路线名称', required: true, span: 12 },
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
  { key: 'sort_order', label: '排序', type: 'number', span: 6 },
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
  { key: 'description', label: '路线说明', type: 'textarea', rows: 2, span: 12 },
  { key: 'is_recommended', label: '设为推荐路线', type: 'switch', span: 6 },
  { key: 'is_active', label: '启用', type: 'switch', span: 6 },
])

const filteredPoints = computed(() => {
  const k = keyword.value.trim()
  if (!k) return points.value
  return points.value.filter((p) => p.name.includes(k) || (p.address || '').includes(k))
})

const selectedPoint = computed(() => points.value.find((p) => p.id === selectedId.value) || null)

const center = computed(() => ({
  lng: currentCampus.value?.longitude || 118.9502,
  lat: currentCampus.value?.latitude || 32.1156,
}))

/** 底图地理边界：校准后点位按图片坐标精确落位，未校准时退回点位包围盒 */
const mapBounds = computed(() => {
  const c = currentCampus.value
  if (!c) return null
  const { map_min_lng, map_min_lat, map_max_lng, map_max_lat } = c
  if (map_min_lng == null || map_min_lat == null || map_max_lng == null || map_max_lat == null) return null
  return { minLng: map_min_lng, minLat: map_min_lat, maxLng: map_max_lng, maxLat: map_max_lat }
})

async function saveBounds(bounds: { minLng: number; minLat: number; maxLng: number; maxLat: number }): Promise<void> {
  const campus = currentCampus.value
  if (!campus) return
  try {
    await api.put(`/admin/school/campuses/${campus.id}`, {
      map_min_lng: Number(bounds.minLng.toFixed(7)),
      map_min_lat: Number(bounds.minLat.toFixed(7)),
      map_max_lng: Number(bounds.maxLng.toFixed(7)),
      map_max_lat: Number(bounds.maxLat.toFixed(7)),
    })
    await loadCampuses(true)
    toast.success('底图已校准', '点位现在会按图片坐标精确落位')
  } catch (err) {
    reportError(err, '保存底图校准失败')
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
    reportError(err, '保存点位失败（请检查经纬度是否在校区范围内）')
  } finally {
    submitting.value = false
  }
}

function openNewRoute(): void {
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
    reportError(err, '保存路线失败')
  } finally {
    submitting.value = false
  }
}

async function remove(): Promise<void> {
  if (!confirmDelete.value) return
  try {
    const path = confirmDelete.value.type === 'point' ? '/admin/map/points' : '/admin/map/routes'
    await api.del(`${path}/${confirmDelete.value.id}`)
    toast.success('已删除')
    confirmDelete.value = null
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
onMounted(load)
</script>

<template>
  <div>
    <PageHeader
      eyebrow="Campus Map"
      title="校园地图与路线"
      description="标注建筑与报到点、绘制推荐路线。新生在 H5 端可查看点位、沿路线步行，或一键唤起高德导航。"
    >
      <UiButton v-if="currentCampus?.base_map_image" variant="outline" size="sm" @click="calibrating = true">
        <template #icon><ImageIcon class="h-3.5 w-3.5" /></template>
        底图校准
      </UiButton>
      <UiButton variant="outline" size="sm" @click="openKeys">
        <template #icon><KeyRound class="h-3.5 w-3.5" /></template>
        地图 Key
      </UiButton>
      <UiButton v-if="tab === 'points'" size="sm" :disabled="!hasCampus" @click="openNewPoint">
        <template #icon><Plus class="h-3.5 w-3.5" /></template>
        新增点位
      </UiButton>
      <UiButton v-else size="sm" :disabled="!hasCampus || points.length < 2" @click="openNewRoute">
        <template #icon><Plus class="h-3.5 w-3.5" /></template>
        新增路线
      </UiButton>
    </PageHeader>

    <div class="mb-3 flex flex-wrap items-center gap-2">
      <UiBadge :tone="currentCampus?.base_map_image ? 'blue' : amap.configured ? 'green' : 'amber'" dot>
        {{
          currentCampus?.base_map_image
            ? mapBounds
              ? '校园底图已校准'
              : '校园底图（未校准）'
            : amap.configured
              ? '高德地图已配置'
              : '示意图模式（未配置 Key）'
        }}
      </UiBadge>
      <span v-if="currentCampus?.base_map_image && !mapBounds" class="text-[11px] text-amber-600">
        点位为近似位置，点击右上角「底图校准」可让点位与建筑严格对齐
      </span>
      <span v-else-if="currentCampus?.base_map_image" class="text-[11px] text-slateish-400">
        点位已按底图边界对齐，点击图上任意位置可继续取点
      </span>
      <span v-else class="text-[11px] text-slateish-400">{{ amap.message }}</span>
    </div>

    <div v-if="!hasCampus" class="card px-6 py-10 text-center text-sm text-slateish-500">
      请先在「学校信息」中创建校区。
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
                  <span class="tag shrink-0 bg-ink-900/[0.05] text-[10px] text-slateish-500">
                    {{ POINT_CATEGORY[p.category] || p.category }}
                  </span>
                </span>
                <span class="num mt-0.5 block text-[10px] text-slateish-400">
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
                <p class="mt-0.5 truncate text-[11px] text-slateish-400">
                  {{ r.from_point_name || '起点' }} → {{ r.to_point_name || '终点' }}
                </p>
              </div>
              <UiBadge v-if="r.is_recommended" tone="blue">推荐</UiBadge>
            </div>
            <div class="mt-1.5 flex items-center gap-3 text-[10px] text-slateish-500">
              <span class="flex items-center gap-1"><Ruler class="h-3 w-3" />{{ r.distance_m }} m</span>
              <span class="num">{{ r.duration_min }} 分钟</span>
              <span class="tag bg-ink-900/[0.04]">{{ r.route_type === 'walk' ? '步行' : '接驳' }}</span>
            </div>
            <div class="mt-2 flex justify-end gap-1">
              <button
                class="rounded px-1.5 py-0.5 text-[11px] text-slateish-500 hover:bg-brand-50 hover:text-brand-600"
                @click="routeDraft = { ...r }; routeModal = true"
              >
                编辑
              </button>
              <button
                class="rounded px-1.5 py-0.5 text-[11px] text-slateish-400 hover:bg-red-50 hover:text-red-500"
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
            {{ picking ? '请在地图上点击位置' : '在地图上取点新增' }}
          </button>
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
          height="430px"
          @pick="onPick"
          @select="selectedId = $event"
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
              <div class="mt-2 flex flex-wrap gap-3 text-[11px] text-slateish-400">
                <span class="num">{{ selectedPoint.longitude }}, {{ selectedPoint.latitude }}</span>
                <span v-if="selectedPoint.address">{{ selectedPoint.address }}</span>
                <span v-if="selectedPoint.open_time">开放 {{ selectedPoint.open_time }}</span>
              </div>
            </div>
            <div class="flex gap-1.5">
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

        <div class="card flex flex-wrap items-center gap-4 px-5 py-3.5 text-[11px] text-slateish-500">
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
      @submit="saveRoute"
    />

    <UiModal v-model="keyModal" title="高德地图配置" subtitle="配置后可在真实地图上标注点位与路线" width="md">
      <div class="space-y-4">
        <label class="block">
          <span class="mb-1.5 block text-[13px] font-medium text-ink-800">JS API Key</span>
          <input v-model="keyDraft.js_key" class="field font-mono text-[12px]" placeholder="在高德开放平台创建 Web 端(JS API) Key" />
        </label>
        <label class="block">
          <span class="mb-1.5 block text-[13px] font-medium text-ink-800">安全密钥 jscode</span>
          <input v-model="keyDraft.security_code" class="field font-mono text-[12px]" placeholder="2021 年后申请的 Key 需要配套安全密钥" />
        </label>
        <label class="block">
          <span class="mb-1.5 block text-[13px] font-medium text-ink-800">Web 服务 Key（可选）</span>
          <input v-model="keyDraft.web_key" class="field font-mono text-[12px]" placeholder="用于服务端算路，留空则使用本地估算" />
        </label>
        <p class="rounded-lg bg-paper-soft px-3 py-2 text-[11px] leading-relaxed text-slateish-500">
          未配置 Key 时系统使用等比投影示意图，仍可完成点位录入与路线校对；配置后自动切换为高德真实地图。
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
