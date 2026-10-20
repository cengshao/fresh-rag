<script setup lang="ts">
import { computed } from 'vue'

const props = withDefaults(
  defineProps<{ points: { date: string; count: number }[]; height?: number; unit?: string }>(),
  { height: 132, unit: '人' },
)

const W = 560

const max = computed(() => Math.max(1, ...props.points.map((p) => p.count)))
const stepX = computed(() => (props.points.length > 1 ? W / (props.points.length - 1) : W))

const coords = computed(() =>
  props.points.map((p, i) => ({
    x: i * stepX.value,
    y: props.height - (p.count / max.value) * (props.height - 22) - 6,
    ...p,
  })),
)

const linePath = computed(() => {
  if (!coords.value.length) return ''
  return coords.value
    .map((c, i) => {
      if (i === 0) return `M ${c.x} ${c.y}`
      const prev = coords.value[i - 1]
      const cx = (prev.x + c.x) / 2
      return `C ${cx} ${prev.y}, ${cx} ${c.y}, ${c.x} ${c.y}`
    })
    .join(' ')
})

const areaPath = computed(() => {
  if (!coords.value.length) return ''
  const last = coords.value[coords.value.length - 1]
  return `${linePath.value} L ${last.x} ${props.height} L 0 ${props.height} Z`
})

const total = computed(() => props.points.reduce((sum, p) => sum + p.count, 0))
</script>

<template>
  <div class="relative w-full" :style="{ height: `${height + 26}px` }">
    <svg :viewBox="`0 0 ${W} ${height}`" class="h-full w-full overflow-visible" preserveAspectRatio="none">
      <defs>
        <linearGradient id="area-fill" x1="0" y1="0" x2="0" y2="1">
          <stop offset="0%" stop-color="#1E5EFF" stop-opacity="0.24" />
          <stop offset="100%" stop-color="#1E5EFF" stop-opacity="0" />
        </linearGradient>
      </defs>
      <g v-for="i in 3" :key="i">
        <line
          :x1="0"
          :x2="W"
          :y1="(height / 4) * i"
          :y2="(height / 4) * i"
          stroke="#E4E9F2"
          stroke-dasharray="3 5"
        />
      </g>
      <path :d="areaPath" fill="url(#area-fill)" />
      <path :d="linePath" fill="none" stroke="#1E5EFF" stroke-width="2.2" stroke-linecap="round" />
      <g v-for="c in coords" :key="c.date">
        <circle :cx="c.x" :cy="c.y" r="3.4" fill="#fff" stroke="#1E5EFF" stroke-width="2" />
      </g>
    </svg>

    <div class="mt-1.5 flex justify-between">
      <span v-for="c in coords" :key="c.date" class="num text-[10px] text-slateish-400">
        {{ c.date }}
        <span v-if="c.count" class="ml-0.5 font-semibold text-brand-500">{{ c.count }}</span>
      </span>
    </div>

    <p v-if="total === 0" class="absolute inset-0 grid place-items-center text-xs text-slateish-400">
      最近 7 天还没有报到记录
    </p>
  </div>
</template>
