<script setup lang="ts">
import { computed, onMounted, ref, watch } from 'vue'
import {
  Clock3, Compass, Footprints, MapPin, Navigation, Phone, Route as RouteIcon, X,
} from 'lucide-vue-next'
import { api } from '@/lib/api'
import { CAT_COLOR, POINT_CATEGORY, amapMarkerUrl, amapNavUrl } from '@/lib/format'
import { normalizeMapImage } from '@/lib/mapImage'
import type { MapData, MapPoint, MapRoute } from '@/lib/types'

const data = ref<MapData | null>(null)
const loading = ref(true)
const loadError = ref(false)
const activeCategory = ref('all')
const selected = ref<MapPoint | null>(null)

const W = 460
// 底图与点位共用的 SVG 坐标系；实际比例由容器按图片原始尺寸决定
const H = 274

const categories = computed(() => {
  const set = new Set((data.value?.points || []).map((p) => p.category))
  return ['all', ...Array.from(set)]
})

const points = computed(() => {
  const list = data.value?.points || []
  if (activeCategory.value === 'all') return list
  return list.filter((p) => p.category === activeCategory.value)
})

const bounds = computed(() => {
  const list = data.value?.points || []
  const c = data.value?.campus
  // 已校准的底图优先：点位按图片覆盖的经纬度范围投影
  const mb = c?.map_bounds
  if (mb && mb.max_lng > mb.min_lng && mb.max_lat > mb.min_lat) {
    return { minLng: mb.min_lng, maxLng: mb.max_lng, minLat: mb.min_lat, maxLat: mb.max_lat }
  }
  if (!list.length || !c) {
    return { minLng: 118.946, maxLng: 118.958, minLat: 32.111, maxLat: 32.12 }
  }
  const lngs = list.map((p) => p.longitude).concat(c.longitude)
  const lats = list.map((p) => p.latitude).concat(c.latitude)
  const padLng = Math.max(0.0008, (Math.max(...lngs) - Math.min(...lngs)) * 0.16)
  const padLat = Math.max(0.0006, (Math.max(...lats) - Math.min(...lats)) * 0.16)
  return {
    minLng: Math.min(...lngs) - padLng,
    maxLng: Math.max(...lngs) + padLng,
    minLat: Math.min(...lats) - padLat,
    maxLat: Math.max(...lats) + padLat,
  }
})

function project(p: { longitude: number; latitude: number }): { x: number; y: number } {
  const b = bounds.value
  return {
    x: ((p.longitude - b.minLng) / Math.max(b.maxLng - b.minLng, 1e-9)) * W,
    y: H - ((p.latitude - b.minLat) / Math.max(b.maxLat - b.minLat, 1e-9)) * H,
  }
}

const plotted = computed(() => points.value.map((p) => ({ ...p, ...project(p) })))

const routePaths = computed(() =>
  (data.value?.routes || [])
    .map((r) => {
      const coords = r.polyline
        .split(';')
        .map((pair) => pair.split(',').map(Number))
        .filter((c) => c.length === 2 && !Number.isNaN(c[0]))
      if (coords.length < 2) return null
      return {
        id: r.id,
        recommended: r.is_recommended,
        d: coords
          .map((c, i) => {
            const pt = project({ longitude: c[0], latitude: c[1] })
            return `${i === 0 ? 'M' : 'L'} ${pt.x.toFixed(1)} ${pt.y.toFixed(1)}`
          })
          .join(' '),
      }
    })
    .filter(Boolean) as { id: string; d: string; recommended: boolean }[],
)

const relatedRoutes = computed<MapRoute[]>(() => {
  if (!selected.value) return []
  return (data.value?.routes || [])
    .filter((r) => r.to_point_id === selected.value?.id || r.from_point_id === selected.value?.id)
    .sort((a, b) => Number(b.is_recommended) - Number(a.is_recommended) || a.duration_min - b.duration_min)
})

/** 后端存的是站点根路径（管理端用），H5 部署在 /m/ 下需要补前缀 */
const mapImage = computed(() =>
  normalizeMapImage(data.value?.campus?.base_map_image, import.meta.env.BASE_URL),
)

/** 底图按原始比例展示，避免拉伸导致建筑变形 */
const mapRatio = ref('1080 / 644')

watch(
  mapImage,
  (src) => {
    if (!src) return
    const probe = new Image()
    probe.onload = () => {
      if (probe.naturalWidth && probe.naturalHeight) {
        mapRatio.value = `${probe.naturalWidth} / ${probe.naturalHeight}`
      }
    }
    probe.src = src
  },
  { immediate: true },
)

const campusNavTarget = computed(() => {
  const c = data.value?.campus
  return {
    longitude: c?.longitude ?? 118.9502,
    latitude: c?.latitude ?? 32.1156,
    name: c?.name || '校区',
  }
})

function routeTarget(route: MapRoute): { longitude: number; latitude: number; name: string } {
  const point = (data.value?.points || []).find((p) => p.id === route.to_point_id)
  if (point) return { longitude: point.longitude, latitude: point.latitude, name: point.name }
  return campusNavTarget.value
}

async function load(): Promise<void> {
  loading.value = true
  try {
    const me = await api.get<{ campus_id: string }>('/student/auth/me')
    data.value = await api.get<MapData>('/student/map', { campus_id: me.campus_id })
  } catch (err) {
    console.error('[h5-map] 加载失败', err)
    loadError.value = true
  } finally {
    loading.value = false
  }
}

function open(url: string): void {
  window.open(url, '_blank')
}

onMounted(load)
</script>

<template>
  <div class="min-h-screen">
    <div
      v-if="loadError"
      class="mx-4 mt-3 flex items-center justify-between gap-2 rounded-xl border border-red-100 bg-red-50 px-3.5 py-2.5 text-[11.5px] text-red-600"
    >
      <span>加载失败，可能是网络中断，请重试</span>
      <button class="shrink-0 underline" @click="load">重新加载</button>
    </div>

    <header class="sticky top-0 z-20 border-b border-paper-line bg-white/92 px-5 py-3 backdrop-blur">
      <h1 class="text-[16px] font-semibold text-ink-900">校园地图</h1>
      <p class="mt-0.5 truncate text-xs text-muted-500">
        {{ data?.campus?.name || '主校区' }} · {{ data?.points?.length || 0 }} 个点位
      </p>
    </header>

    <!-- 分类筛选 -->
    <div class="flex gap-2 overflow-x-auto px-4 py-3 no-scrollbar">
      <button
        v-for="c in categories"
        :key="c"
        class="tap shrink-0 rounded-full px-3 py-1.5 text-[11.5px] font-medium transition"
        :class="activeCategory === c ? 'bg-brand-500 text-white shadow-float' : 'bg-white text-muted-500'"
        @click="activeCategory = c"
      >
        {{ c === 'all' ? '全部' : POINT_CATEGORY[c] || c }}
      </button>
    </div>

    <!-- 地图 -->
    <section class="px-4">
      <div class="card overflow-hidden">
        <div class="relative" :style="mapImage ? { aspectRatio: mapRatio } : { height: '274px' }">
          <svg :viewBox="`0 0 ${W} ${H}`" class="h-full w-full bg-[#F8FAFD]" preserveAspectRatio="none">
            <defs>
              <pattern id="h5-grid" width="30" height="30" patternUnits="userSpaceOnUse">
                <path d="M 30 0 L 0 0 0 30" fill="none" stroke="#E8EDF6" stroke-width="1" />
              </pattern>
            </defs>
            <!-- 校园底图：与点位共用同一经纬度投影 -->
            <image
              v-if="mapImage"
              :href="mapImage"
              x="0"
              y="0"
              :width="W"
              :height="H"
              preserveAspectRatio="none"
            />
            <template v-else>
              <rect :width="W" :height="H" fill="url(#h5-grid)" />
              <path d="M0 182 Q 120 168 240 178 T 460 170" fill="none" stroke="#DDE5F2" stroke-width="12" stroke-linecap="round" />
              <path d="M196 0 L 208 274" fill="none" stroke="#DDE5F2" stroke-width="9" stroke-linecap="round" />
            </template>

            <path
              v-for="r in routePaths"
              :key="r.id"
              :d="r.d"
              fill="none"
              :stroke="r.recommended ? '#1E5EFF' : '#B9C6DA'"
              :stroke-width="r.recommended ? 3 : 2"
              stroke-linecap="round"
            />

            <g v-for="p in plotted" :key="p.id" class="cursor-pointer" @click="selected = p as unknown as MapPoint">
              <circle
                v-if="selected?.id === p.id"
                :cx="p.x"
                :cy="p.y"
                r="14"
                fill="none"
                :stroke="CAT_COLOR[p.category] || '#1E5EFF'"
                stroke-opacity="0.35"
                stroke-width="2"
              />
              <circle
                :cx="p.x"
                :cy="p.y"
                :r="selected?.id === p.id ? 7.5 : 5.5"
                :fill="CAT_COLOR[p.category] || '#1E5EFF'"
                stroke="#fff"
                stroke-width="2"
              />
              <text
                :x="p.x + 9"
                :y="p.y + 4"
                font-size="11"
                :fill="selected?.id === p.id ? '#0B1220' : '#5B6B84'"
                :font-weight="selected?.id === p.id ? 600 : 400"
                stroke="#F8FAFD"
                stroke-width="3"
                paint-order="stroke"
              >
                {{ p.name }}
              </text>
            </g>
          </svg>

          <div class="absolute left-3 top-3 rounded-lg bg-white/90 px-2.5 py-1.5 text-xs text-muted-500 shadow-sm backdrop-blur">
            {{ data?.campus?.guide_text || '点击点位查看详情与导航' }}
          </div>
        </div>

        <div class="flex items-center justify-between border-t border-paper-line px-4 py-2.5 text-xs text-muted-500">
          <span class="flex items-center gap-1">
            <Compass class="h-3 w-3" />
            {{ data?.campus?.base_map_image ? '校园平面图 · 点位可点击' : '示意图仅供位置参考' }}
          </span>
          <button
            v-if="!data?.campus?.base_map_image"
            class="flex items-center gap-1 text-brand-600"
            @click="open(amapMarkerUrl(campusNavTarget))"
          >
            在高德中打开校区
          </button>
          <span v-else class="flex items-center gap-1 text-muted-400">
            <MapPin class="h-3 w-3" /> 校园平面图
          </span>
        </div>
      </div>
    </section>

    <!-- 推荐路线 -->
    <section class="mt-4 px-4">
      <h2 class="mb-2 flex items-center gap-1.5 text-[13px] font-semibold text-ink-900">
        <RouteIcon class="h-4 w-4 text-brand-500" /> 推荐路线
      </h2>
      <div class="space-y-2">
        <div v-for="r in (data?.routes || []).filter((x) => x.is_recommended)" :key="r.id" class="card p-3.5">
          <div class="flex items-start justify-between gap-2">
            <div class="min-w-0">
              <p class="truncate text-[13px] font-medium text-ink-900">{{ r.name }}</p>
              <p class="mt-0.5 truncate text-[11.5px] text-muted-500">{{ r.description }}</p>
            </div>
            <span class="chip shrink-0 bg-brand-50 text-brand-600">
              {{ r.route_type === 'walk' ? '步行' : '接驳' }}
            </span>
          </div>
          <div class="mt-2 flex items-center gap-3 text-[10.5px] text-muted-500">
            <span class="flex items-center gap-1"><Footprints class="h-3 w-3" />{{ r.distance_m }} 米</span>
            <span class="flex items-center gap-1"><Clock3 class="h-3 w-3" />约 {{ r.duration_min }} 分钟</span>
            <button
              class="ml-auto flex items-center gap-1 rounded-lg bg-brand-50 px-2 py-1 text-[10.5px] font-medium text-brand-600"
              @click="open(amapNavUrl(routeTarget(r)))"
            >
              导航
            </button>
          </div>
        </div>
        <p v-if="!(data?.routes || []).filter((x) => x.is_recommended).length" class="py-6 text-center text-xs text-muted-500">
          学校还没有配置推荐路线
        </p>
      </div>
    </section>

    <!-- 点位列表 -->
    <section class="mt-4 px-4 pb-6">
      <h2 class="mb-2 flex items-center gap-1.5 text-[13px] font-semibold text-ink-900">
        <MapPin class="h-4 w-4 text-brand-500" /> 全部点位
      </h2>
      <div class="card divide-y divide-paper-line/70 overflow-hidden">
        <button
          v-for="p in points"
          :key="p.id"
          class="flex w-full items-center gap-3 px-4 py-3 text-left transition active:bg-paper-soft"
          @click="selected = p"
        >
          <span class="h-2 w-2 shrink-0 rounded-full" :style="{ background: CAT_COLOR[p.category] }" />
          <div class="min-w-0 flex-1">
            <p class="truncate text-[13px] font-medium text-ink-900">{{ p.name }}</p>
            <p class="truncate text-[11.5px] text-muted-500">{{ p.description }}</p>
          </div>
          <span class="chip shrink-0 bg-ink-900/[0.05] text-muted-500">{{ POINT_CATEGORY[p.category] }}</span>
        </button>
      </div>
    </section>

    <!-- 点位详情 -->
    <Teleport to="body">
      <Transition
        enter-active-class="transition duration-250 ease-out"
        enter-from-class="opacity-0"
        leave-active-class="transition duration-150 ease-in"
        leave-to-class="opacity-0"
      >
        <div v-if="selected" class="fixed inset-0 z-40 flex items-end justify-center" @click.self="selected = null">
          <div class="absolute inset-0 bg-ink-950/40 backdrop-blur-[2px]" @click="selected = null" />
          <div class="relative w-full max-w-[480px] animate-fade-up rounded-t-3xl bg-white p-5 pb-7">
            <div class="mb-3 flex items-start justify-between">
              <div>
                <div class="flex items-center gap-2">
                  <h3 class="text-[17px] font-semibold text-ink-900">{{ selected.name }}</h3>
                  <span class="chip bg-brand-50 text-brand-600">{{ POINT_CATEGORY[selected.category] }}</span>
                </div>
                <p class="mt-1 text-xs text-muted-500">{{ selected.address }}</p>
              </div>
              <button class="rounded-lg p-1.5 text-muted-400" @click="selected = null">
                <X class="h-4 w-4" />
              </button>
            </div>

            <p class="text-[12px] leading-relaxed text-muted-600">{{ selected.description }}</p>

            <div class="mt-2 flex flex-wrap gap-3 text-xs text-muted-500">
              <span v-if="selected.open_time" class="flex items-center gap-1">
                <Clock3 class="h-3 w-3" />{{ selected.open_time }}
              </span>
              <span v-if="selected.phone" class="flex items-center gap-1">
                <Phone class="h-3 w-3" />{{ selected.phone }}
              </span>
            </div>

            <div v-if="relatedRoutes.length" class="mt-3 rounded-xl bg-paper-soft p-3">
              <p class="text-[11px] font-medium text-ink-800">到这里去</p>
              <div v-for="r in relatedRoutes.slice(0, 2)" :key="r.id" class="mt-1.5 flex items-center gap-2 text-xs text-muted-500">
                <Footprints class="h-3 w-3 text-brand-500" />
                <span class="min-w-0 flex-1 truncate">{{ r.name }}</span>
                <span class="num shrink-0">{{ r.distance_m }}m / {{ r.duration_min }}分钟</span>
              </div>
            </div>

            <div class="mt-4 flex gap-2">
              <button class="btn-ghost flex-1" @click="open(amapMarkerUrl(selected!))">
                <MapPin class="h-4 w-4" /> 查看位置
              </button>
              <button class="btn-primary flex-1" @click="open(amapNavUrl(selected!, 'walk'))">
                <Navigation class="h-4 w-4" /> 步行导航
              </button>
            </div>
          </div>
        </div>
      </Transition>
    </Teleport>

    <p v-if="loading" class="pb-4 text-center text-xs text-muted-500">正在加载校园地图…</p>
  </div>
</template>
