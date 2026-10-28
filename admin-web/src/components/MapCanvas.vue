<script setup lang="ts">
/* eslint-disable @typescript-eslint/no-explicit-any -- 高德 JS API 无官方类型声明，运行时对象只能标 any */
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { MapPin, Move } from 'lucide-vue-next'
import { POINT_CATEGORY } from '@/lib/format'

const props = defineProps<{
  center: { lng: number; lat: number }
  zoom: number
  points: { id: string; name: string; category: string; longitude: number; latitude: number }[]
  routes?: { id: string; polyline: string; is_recommended: boolean }[]
  amapKey?: string
  securityCode?: string
  selectedId?: string
  height?: string
  /** 校区底图（手绘平面图）。配置后优先于高德地图 */
  baseMapImage?: string
  /** 底图对应的地理边界，用于把经纬度精确投影到图片上 */
  mapBounds?: { minLng: number; minLat: number; maxLng: number; maxLat: number } | null
  /** 取点模式：只有主动进入时才允许点击空白处新增点位，避免误触 */
  picking?: boolean
  /** 是否允许拖动点位（通常要求底图已校准） */
  movable?: boolean
}>()

const emit = defineEmits<{
  pick: [lng: number, lat: number]
  select: [id: string]
  move: [id: string, lng: number, lat: number]
  'move-end': [id: string, lng: number, lat: number]
}>()

const host = ref<HTMLElement | null>(null)
const mode = ref<'amap' | 'schematic'>('schematic')
const mapReady = ref(false)
const imageFailed = ref(false)
let amap: any = null
let markers: any[] = []
let polylineObjs: any[] = []

const CAT_COLOR: Record<string, string> = {
  gate: '#0E379F',
  checkin: '#1E5EFF',
  dorm: '#00A08B',
  teaching: '#5B86FF',
  canteen: '#F59E0B',
  library: '#8B5CF6',
  medical: '#EF4444',
  service: '#0EA5E9',
  parking: '#64748B',
  sports: '#16A34A',
  other: '#94A3B8',
}

/** 简易示意图：把经纬度投影为 SVG 坐标，无 Key 时也能完成点位校对 */
const bounds = computed(() => {
  const b = props.mapBounds
  if (b && b.maxLng > b.minLng && b.maxLat > b.minLat) {
    return { minLng: b.minLng, maxLng: b.maxLng, minLat: b.minLat, maxLat: b.maxLat }
  }
  const pts = props.points
  if (!pts.length) {
    return {
      minLng: props.center.lng - 0.004,
      maxLng: props.center.lng + 0.004,
      minLat: props.center.lat - 0.003,
      maxLat: props.center.lat + 0.003,
    }
  }
  const lngs = pts.map((p) => p.longitude).concat(props.center.lng)
  const lats = pts.map((p) => p.latitude).concat(props.center.lat)
  const padLng = Math.max(0.001, (Math.max(...lngs) - Math.min(...lngs)) * 0.18)
  const padLat = Math.max(0.001, (Math.max(...lats) - Math.min(...lats)) * 0.18)
  return {
    minLng: Math.min(...lngs) - padLng,
    maxLng: Math.max(...lngs) + padLng,
    minLat: Math.min(...lats) - padLat,
    maxLat: Math.max(...lats) + padLat,
  }
})

const W = 720
// 与常见校园平面图（约 1080×644）保持同比例，避免底图被拉伸
const H = 430

function project(lng: number, lat: number): { x: number; y: number } {
  const b = bounds.value
  const x = ((lng - b.minLng) / Math.max(b.maxLng - b.minLng, 1e-9)) * W
  const y = H - ((lat - b.minLat) / Math.max(b.maxLat - b.minLat, 1e-9)) * H
  return { x, y }
}

function unproject(x: number, y: number): { lng: number; lat: number } {
  const b = bounds.value
  return {
    lng: b.minLng + (x / W) * (b.maxLng - b.minLng),
    lat: b.minLat + ((H - y) / H) * (b.maxLat - b.minLat),
  }
}

const plotted = computed(() =>
  props.points.map((p) => ({ ...p, ...project(p.longitude, p.latitude) })),
)

const routePaths = computed(() =>
  (props.routes || [])
    .map((r) => {
      const coords = r.polyline
        .split(';')
        .map((pair) => pair.split(',').map(Number))
        .filter((c) => c.length === 2 && !Number.isNaN(c[0]))
      if (coords.length < 2) return null
      return {
        id: r.id,
        d: coords
          .map((c, i) => {
            const pt = project(c[0], c[1])
            return `${i === 0 ? 'M' : 'L'} ${pt.x.toFixed(1)} ${pt.y.toFixed(1)}`
          })
          .join(' '),
        recommended: r.is_recommended,
      }
    })
    .filter(Boolean) as { id: string; d: string; recommended: boolean }[],
)

interface PointDragState {
  id: string
  pointerId: number
  svg: SVGSVGElement | null
  startClientX: number
  startClientY: number
  originX: number
  originY: number
  moved: boolean
  lng: number
  lat: number
  frame: number | null
}

const draggingId = ref('')
let pointDrag: PointDragState | null = null
// 拖拽结束后浏览器仍会补发一次 click，用它把这次点击吞掉，避免误触取点/重复选中
let suppressClickUntil = 0

function onCanvasClick(e: MouseEvent): void {
  if (!props.picking || Date.now() < suppressClickUntil) return
  const svg = e.currentTarget as SVGSVGElement
  const rect = svg.getBoundingClientRect()
  const x = ((e.clientX - rect.left) / rect.width) * W
  const y = ((e.clientY - rect.top) / rect.height) * H
  const { lng, lat } = unproject(x, y)
  emit('pick', Number(lng.toFixed(6)), Number(lat.toFixed(6)))
}

function onPointClick(id: string): void {
  if (Date.now() < suppressClickUntil) return
  emit('select', id)
}

function onPointPointerDown(
  event: PointerEvent,
  point: { id: string; longitude: number; latitude: number; x: number; y: number },
): void {
  if (!props.movable) return
  event.stopPropagation()
  const target = event.currentTarget as SVGGElement | null
  try {
    target?.setPointerCapture(event.pointerId)
  } catch {
    // 某些浏览器在非活动指针上会抛错，忽略即可
  }
  pointDrag = {
    id: point.id,
    pointerId: event.pointerId,
    svg: target?.ownerSVGElement ?? null,
    startClientX: event.clientX,
    startClientY: event.clientY,
    originX: point.x,
    originY: point.y,
    moved: false,
    lng: point.longitude,
    lat: point.latitude,
    frame: null,
  }
  draggingId.value = point.id
}

function onPointPointerMove(event: PointerEvent): void {
  const drag = pointDrag
  if (!drag || event.pointerId !== drag.pointerId) return
  const dx = event.clientX - drag.startClientX
  const dy = event.clientY - drag.startClientY
  if (!drag.moved && Math.hypot(dx, dy) < 4) return

  drag.moved = true
  event.preventDefault()
  const rect = drag.svg?.getBoundingClientRect()
  if (!rect?.width || !rect?.height) return

  const x = Math.min(W, Math.max(0, drag.originX + (dx / rect.width) * W))
  const y = Math.min(H, Math.max(0, drag.originY + (dy / rect.height) * H))
  const { lng, lat } = unproject(x, y)
  drag.lng = Number(lng.toFixed(6))
  drag.lat = Number(lat.toFixed(6))

  // 每帧最多上抛一次坐标，拖动过程不发网络请求
  if (drag.frame !== null) return
  drag.frame = requestAnimationFrame(() => {
    if (!pointDrag) return
    pointDrag.frame = null
    emit('move', pointDrag.id, pointDrag.lng, pointDrag.lat)
  })
}

function onPointPointerUp(event: PointerEvent): void {
  const drag = pointDrag
  if (!drag || event.pointerId !== drag.pointerId) return
  pointDrag = null
  draggingId.value = ''
  if (drag.frame !== null) cancelAnimationFrame(drag.frame)
  const target = event.currentTarget as SVGGElement | null
  try {
    if (target?.hasPointerCapture(event.pointerId)) {
      target.releasePointerCapture(event.pointerId)
    }
  } catch {
    // 指针已释放时忽略
  }
  if (!drag.moved) return

  suppressClickUntil = Date.now() + 400
  emit('move-end', drag.id, drag.lng, drag.lat)
  emit('select', drag.id)
}

function loadScript(src: string, key: string): Promise<void> {
  return new Promise((resolve, reject) => {
    if (document.querySelector(`script[data-amap="${key}"]`)) {
      resolve()
      return
    }
    const s = document.createElement('script')
    s.src = src
    s.async = true
    s.dataset.amap = key
    s.onload = () => resolve()
    s.onerror = () => reject(new Error('高德 JS API 加载失败'))
    document.head.appendChild(s)
  })
}

function renderAmapMarkers(): void {
  if (!amap) return
  markers.forEach((m) => amap.remove(m))
  markers = []
  polylineObjs.forEach((p) => amap.remove(p))
  polylineObjs = []

  props.points.forEach((p) => {
    const color = CAT_COLOR[p.category] || '#1E5EFF'
    const marker = new (window as any).AMap.CircleMarker({
      center: [p.longitude, p.latitude],
      radius: p.id === props.selectedId ? 9 : 6,
      fillColor: color,
      fillOpacity: 1,
      strokeColor: '#fff',
      strokeWeight: 2,
      zIndex: 100,
      cursor: 'pointer',
    })
    marker.on('click', () => emit('select', p.id))
    marker.setMap(amap)
    markers.push(marker)
  })

  ;(props.routes || []).forEach((r) => {
    const coords = r.polyline
      .split(';')
      .map((pair) => pair.split(',').map(Number))
      .filter((c) => c.length === 2 && !Number.isNaN(c[0]))
    if (coords.length < 2) return
    const line = new (window as any).AMap.Polyline({
      path: coords,
      strokeColor: r.is_recommended ? '#1E5EFF' : '#94A3B8',
      strokeWeight: 4,
      strokeOpacity: 0.85,
      lineJoin: 'round',
      showDir: true,
    })
    line.setMap(amap)
    polylineObjs.push(line)
  })
}

async function initAmap(): Promise<void> {
  // 配置了校园底图时以底图为准，不再加载高德
  if (props.baseMapImage) {
    mode.value = 'schematic'
    return
  }
  if (!props.amapKey || !host.value) return
  try {
    if (props.securityCode) {
      ;(window as any)._AMapSecurityConfig = { securityJsCode: props.securityCode }
    }
    await loadScript(
      `https://webapi.amap.com/maps?v=2.0&key=${props.amapKey}&plugin=AMap.Scale,AMap.ToolBar`,
      props.amapKey,
    )
    const AMap = (window as any).AMap
    amap = new AMap.Map(host.value, {
      center: [props.center.lng, props.center.lat],
      zoom: props.zoom,
      viewMode: '2D',
      mapStyle: 'amap://styles/whitesmoke',
    })
    amap.addControl(new AMap.Scale())
    amap.on('click', (e: any) => {
      if (!props.picking) return
      emit('pick', Number(e.lnglat.getLng().toFixed(6)), Number(e.lnglat.getLat().toFixed(6)))
    })
    mode.value = 'amap'
    mapReady.value = true
    renderAmapMarkers()
  } catch (err) {
    console.error('[map] 高德地图初始化失败，回退示意图', err)
    mode.value = 'schematic'
  }
}

watch(() => [props.points, props.selectedId, props.routes], renderAmapMarkers, { deep: true })

// 配置/取消底图后即时切换渲染方式，无需刷新页面
watch(
  () => props.baseMapImage,
  (img) => {
    imageFailed.value = false
    if (img) {
      mode.value = 'schematic'
      if (amap) {
        amap.destroy()
        amap = null
      }
    } else {
      initAmap()
    }
  },
)

/** 底图按原始比例渲染，避免拉伸后建筑变形 */
const imgRatio = ref('720 / 430')
watch(
  () => props.baseMapImage,
  (src) => {
    if (!src) return
    const probe = new Image()
    probe.onload = () => {
      if (probe.naturalWidth && probe.naturalHeight) {
        imgRatio.value = `${probe.naturalWidth} / ${probe.naturalHeight}`
      }
    }
    probe.src = src
  },
  { immediate: true },
)

onMounted(initAmap)

onBeforeUnmount(() => {
  if (amap) {
    amap.destroy()
    amap = null
  }
})
</script>

<template>
  <div
    class="relative overflow-hidden rounded-xl border border-paper-line bg-white"
    :style="baseMapImage && !imageFailed ? { aspectRatio: imgRatio } : { height: height || '460px' }"
  >
    <!-- 高德地图 -->
    <div v-show="mode === 'amap'" ref="host" class="h-full w-full" />

    <!-- 示意图（无 Key 时） -->
    <div v-if="mode === 'schematic'" class="h-full w-full bg-[#F8FAFD]">
      <svg
        :viewBox="`0 0 ${W} ${H}`"
        class="h-full w-full"
        :class="picking ? 'cursor-crosshair' : 'cursor-default'"
        preserveAspectRatio="none"
        @click="onCanvasClick"
      >
        <defs>
          <pattern id="map-grid" width="36" height="36" patternUnits="userSpaceOnUse">
            <path d="M 36 0 L 0 0 0 36" fill="none" stroke="#E4E9F2" stroke-width="1" />
          </pattern>
        </defs>
        <!-- 校园底图：按地理边界铺满坐标系，点位与图片共用同一投影 -->
        <image
          v-if="baseMapImage && !imageFailed"
          :href="baseMapImage"
          x="0"
          y="0"
          :width="W"
          :height="H"
          preserveAspectRatio="none"
          @error="imageFailed = true"
        />

        <rect v-if="!baseMapImage || imageFailed" :width="W" :height="H" fill="url(#map-grid)" />

        <!-- 主干道示意（仅无底图时） -->
        <template v-if="!baseMapImage || imageFailed">
          <path d="M0 300 Q 180 282 360 296 T 720 288" fill="none" stroke="#DBE4F2" stroke-width="14" stroke-linecap="round" />
          <path d="M320 0 L 336 460" fill="none" stroke="#DBE4F2" stroke-width="10" stroke-linecap="round" />
        </template>

        <path
          v-for="r in routePaths"
          :key="r.id"
          :d="r.d"
          fill="none"
          :stroke="r.recommended ? '#1E5EFF' : '#B8C5DA'"
          stroke-width="3.5"
          stroke-linecap="round"
          stroke-dasharray="0"
        />

        <g
          v-for="p in plotted"
          :key="p.id"
          :class="
            movable
              ? draggingId === p.id
                ? 'cursor-grabbing'
                : 'cursor-grab'
              : 'cursor-pointer'
          "
          :style="movable ? { touchAction: 'none' } : undefined"
          @pointerdown="onPointPointerDown($event, p)"
          @pointermove="onPointPointerMove"
          @pointerup="onPointPointerUp"
          @pointercancel="onPointPointerUp"
          @click.stop="onPointClick(p.id)"
        >
          <circle
            v-if="p.id === selectedId"
            :cx="p.x"
            :cy="p.y"
            r="13"
            fill="none"
            :stroke="CAT_COLOR[p.category] || '#1E5EFF'"
            stroke-opacity="0.3"
            stroke-width="2"
          />
          <circle
            :cx="p.x"
            :cy="p.y"
            :r="p.id === selectedId ? 7 : 5"
            :fill="CAT_COLOR[p.category] || '#1E5EFF'"
            stroke="#fff"
            stroke-width="2"
          />
          <text
            :x="p.x + 10"
            :y="p.y + 4"
            class="select-none"
            font-size="11"
            :fill="p.id === selectedId ? '#0B1220' : '#475569'"
            :font-weight="p.id === selectedId ? 600 : 400"
            stroke="#F8FAFD"
            stroke-width="3"
            paint-order="stroke"
          >
            {{ p.name }}
          </text>
        </g>
      </svg>

      <div class="absolute bottom-3 left-3 flex items-center gap-2 rounded-lg bg-white/90 px-2.5 py-1.5 text-xs text-slateish-500 shadow-sm backdrop-blur">
        <Move class="h-3 w-3" />
        {{
          picking
            ? '取点模式 · 点击地图新增点位'
            : movable
              ? '校园底图 · 拖动圆点微调，点击查看'
              : baseMapImage && !imageFailed
                ? '校园底图 · 点击圆点查看'
                : '示意图模式 · 点击圆点查看'
        }}
      </div>
    </div>

    <div
      v-if="mode === 'amap'"
      class="absolute right-3 top-3 flex items-center gap-1.5 rounded-lg bg-white/90 px-2.5 py-1.5 text-xs text-slateish-500 shadow-sm backdrop-blur"
    >
      <MapPin class="h-3 w-3 text-brand-500" />
      {{ picking ? '取点模式 · 点击地图获取坐标' : '高德地图' }}
    </div>

    <!-- 图例：底图自带图例，避免叠加遮挡 -->
    <div
      v-if="!baseMapImage || imageFailed"
      class="absolute bottom-3 right-3 flex max-w-[45%] flex-wrap justify-end gap-1.5"
    >
      <span
        v-for="(label, key) in POINT_CATEGORY"
        :key="key"
        class="flex items-center gap-1 rounded-md bg-white/85 px-1.5 py-0.5 text-xs text-slateish-500 shadow-sm backdrop-blur"
      >
        <span class="h-1.5 w-1.5 rounded-full" :style="{ background: CAT_COLOR[key] }" />
        {{ label }}
      </span>
    </div>
  </div>
</template>
