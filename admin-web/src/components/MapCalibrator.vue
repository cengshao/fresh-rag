<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { Crosshair, RotateCcw } from 'lucide-vue-next'
import UiButton from '@/components/ui/UiButton.vue'
import UiModal from '@/components/ui/UiModal.vue'
import { boundsFromAnchors, projectToPixels, type MapBounds } from '@/lib/geo'
import { latitudeProblem, longitudeProblem } from '@shared/validation'

interface Anchor {
  x: number
  y: number
  lng: string
  lat: string
}

const props = defineProps<{
  modelValue: boolean
  image: string
  points: { id: string; name: string; longitude: number; latitude: number }[]
}>()

const emit = defineEmits<{
  (e: 'update:modelValue', value: boolean): void
  (e: 'apply', bounds: MapBounds): void
}>()

/** 与 MapCanvas 保持一致的坐标系，点击换算才是线性的 */
const W = 720
const H = 430

const anchorA = ref<Anchor | null>(null)
const anchorB = ref<Anchor | null>(null)
const error = ref('')
/** 按底图原始比例展示，手绘图不再被横向拉伸；坐标系仍固定 720×430 */
const ratio = ref('720 / 430')

watch(
  () => props.image,
  (src) => {
    if (!src) return
    const probe = new Image()
    probe.onload = () => {
      if (probe.naturalWidth && probe.naturalHeight) {
        ratio.value = `${probe.naturalWidth} / ${probe.naturalHeight}`
      }
    }
    probe.src = src
  },
  { immediate: true },
)

const visible = computed({
  get: () => props.modelValue,
  set: (value: boolean) => emit('update:modelValue', value),
})

function reset(): void {
  anchorA.value = null
  anchorB.value = null
  error.value = ''
}

watch(
  () => props.modelValue,
  (open) => {
    if (open) reset()
  },
)

function onPick(e: MouseEvent): void {
  const svg = e.currentTarget as SVGSVGElement
  const rect = svg.getBoundingClientRect()
  const x = ((e.clientX - rect.left) / rect.width) * W
  const y = ((e.clientY - rect.top) / rect.height) * H
  const next: Anchor = { x, y, lng: '', lat: '' }
  if (!anchorA.value) anchorA.value = next
  else if (!anchorB.value) anchorB.value = next
  else {
    anchorA.value = next
    anchorB.value = null
  }
  error.value = ''
}

const bounds = computed<MapBounds | null>(() => {
  const a = anchorA.value
  const b = anchorB.value
  if (!a || !b) return null
  return boundsFromAnchors(a, b, W, H)
})

const preview = computed(() => {
  const bb = bounds.value
  if (!bb) return []
  return props.points.map((p) => ({
    ...p,
    ...projectToPixels(p.longitude, p.latitude, bb, W, H),
  }))
})

function apply(): void {
  if (!anchorA.value || !anchorB.value) {
    error.value = '请先在底图上点击两个已知位置'
    return
  }
  const anchors: [string, Anchor][] = [['A', anchorA.value], ['B', anchorB.value]]
  for (const [label, anchor] of anchors) {
    const lngErr = longitudeProblem(anchor.lng, true)
    const latErr = latitudeProblem(anchor.lat, true)
    if (lngErr || latErr) {
      error.value = `参考点 ${label}：${lngErr || latErr}`
      return
    }
  }
  if (!bounds.value) {
    error.value = '两个参考点的经纬度或位置无效：请填写经纬度，并让两点在图上分开一些'
    return
  }
  emit('apply', bounds.value)
  visible.value = false
}
</script>

<template>
  <UiModal v-model="visible" title="底图校准" subtitle="让点位精准落在底图的建筑上" width="md">
    <div class="space-y-3">
      <p class="rounded-lg bg-paper-soft px-3 py-2 text-[11px] leading-relaxed text-slateish-500">
        在底图上依次点击 <b>两个你确定经纬度的位置</b>（如正大门、学生公寓），再填入它们的真实经纬度。
        系统据此反算整张图片覆盖的经纬度范围，之后新增或拖动点位都会与底图严格对齐。
        <br />
        两点要尽量靠近图片的两端，横向、纵向都拉开；离得太近会无法反算或误差很大。
        经纬度可以在地图软件里搜索该建筑，复制坐标（与系统导航同为高德坐标）。
      </p>

      <div class="relative mx-auto w-full max-w-[560px] overflow-hidden rounded-xl border border-paper-line">
        <svg
          :viewBox="`0 0 ${W} ${H}`"
          class="w-full cursor-crosshair"
          preserveAspectRatio="none"
          :style="{ aspectRatio: ratio }"
          @click="onPick"
        >
          <image :href="image" x="0" y="0" :width="W" :height="H" preserveAspectRatio="none" />

          <g v-for="p in preview" :key="p.id">
            <circle :cx="p.x" :cy="p.y" r="4.5" fill="#1E5EFF" stroke="#fff" stroke-width="1.5" />
            <text :x="p.x + 7" :y="p.y + 3" font-size="9" fill="#1E293B" stroke="#fff" stroke-width="2.5" paint-order="stroke">
              {{ p.name }}
            </text>
          </g>

          <g v-if="anchorA">
            <circle :cx="anchorA.x" :cy="anchorA.y" r="7" fill="#F59E0B" stroke="#fff" stroke-width="2" />
            <text :x="anchorA.x + 10" :y="anchorA.y + 4" font-size="11" font-weight="700" fill="#B45309">A</text>
          </g>
          <g v-if="anchorB">
            <circle :cx="anchorB.x" :cy="anchorB.y" r="7" fill="#16A34A" stroke="#fff" stroke-width="2" />
            <text :x="anchorB.x + 10" :y="anchorB.y + 4" font-size="11" font-weight="700" fill="#15803D">B</text>
          </g>
        </svg>
        <div class="pointer-events-none absolute left-2 top-2 flex items-center gap-1 rounded bg-white/90 px-1.5 py-0.5 text-xs text-slateish-500">
          <Crosshair class="h-3 w-3" />
          {{ !anchorA ? '点击参考点 A' : !anchorB ? '点击参考点 B' : '已取两点，可重新点击 A' }}
        </div>
      </div>

      <div class="grid grid-cols-1 gap-2 sm:grid-cols-2">
        <div class="rounded-lg border border-paper-line p-2.5">
          <p class="mb-1.5 text-[12px] font-medium text-ink-800">参考点 A</p>
          <div v-if="anchorA" class="flex gap-2">
            <input v-model="anchorA.lng" class="field py-1 text-[12px]" maxlength="12" inputmode="decimal" placeholder="经度" />
            <input v-model="anchorA.lat" class="field py-1 text-[12px]" maxlength="12" inputmode="decimal" placeholder="纬度" />
          </div>
          <p v-else class="text-xs text-slateish-500">先在底图上点击取点</p>
        </div>
        <div class="rounded-lg border border-paper-line p-2.5">
          <p class="mb-1.5 text-[12px] font-medium text-ink-800">参考点 B</p>
          <div v-if="anchorB" class="flex gap-2">
            <input v-model="anchorB.lng" class="field py-1 text-[12px]" maxlength="12" inputmode="decimal" placeholder="经度" />
            <input v-model="anchorB.lat" class="field py-1 text-[12px]" maxlength="12" inputmode="decimal" placeholder="纬度" />
          </div>
          <p v-else class="text-xs text-slateish-500">再点击第二个位置</p>
        </div>
      </div>

      <p v-if="bounds" class="num rounded-lg bg-brand-50/60 px-3 py-2 text-[11px] leading-relaxed text-brand-700">
        图片覆盖范围：经度 {{ bounds.minLng.toFixed(6) }} ~ {{ bounds.maxLng.toFixed(6) }}，纬度
        {{ bounds.minLat.toFixed(6) }} ~ {{ bounds.maxLat.toFixed(6) }}
      </p>
      <p v-if="error" class="text-[11px] text-red-500">{{ error }}</p>
    </div>

    <template #footer>
      <UiButton variant="ghost" @click="reset">
        <template #icon><RotateCcw class="h-3.5 w-3.5" /></template>
        重新取点
      </UiButton>
      <UiButton variant="outline" @click="visible = false">取消</UiButton>
      <UiButton :disabled="!bounds" @click="apply">应用校准</UiButton>
    </template>
  </UiModal>
</template>
