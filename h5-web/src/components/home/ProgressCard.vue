<script setup lang="ts">
/** 进度横卡：环形进度 + 环节数 + 倒计时，右侧「继续办理」。 */
import { computed } from 'vue'
import { ChevronRight } from 'lucide-vue-next'

const props = defineProps<{
  percent: number
  completed: number
  total: number
  countdownText?: string
  actionLabel?: string
}>()

const emit = defineEmits<{ action: [] }>()

const size = 46
const stroke = 4.5
const radius = computed(() => (size - stroke) / 2)
const circumference = computed(() => 2 * Math.PI * radius.value)
const offset = computed(
  () => circumference.value - (Math.min(100, Math.max(0, props.percent)) / 100) * circumference.value,
)
</script>

<template>
  <section class="px-4">
    <div class="card flex items-center gap-3 px-3.5 py-3">
      <div class="relative shrink-0" :style="{ width: `${size}px`, height: `${size}px` }">
        <svg :width="size" :height="size" class="-rotate-90">
          <circle
            :cx="size / 2" :cy="size / 2" :r="radius" fill="none"
            stroke="rgb(17 17 16 / 0.07)" :stroke-width="stroke"
          />
          <circle
            :cx="size / 2" :cy="size / 2" :r="radius" fill="none"
            stroke="rgb(var(--brand-500))" :stroke-width="stroke" stroke-linecap="round"
            :stroke-dasharray="circumference" :stroke-dashoffset="offset"
            class="transition-[stroke-dashoffset] duration-700 ease-out"
          />
        </svg>
        <span class="absolute inset-0 grid place-items-center text-[12px] font-semibold text-ink-900 tnum">
          {{ percent }}<span class="text-[8px]">%</span>
        </span>
      </div>

      <div class="min-w-0 flex-1">
        <p class="text-[13px] font-medium text-ink-900 pretty">
          已办 <span class="tnum">{{ completed }}/{{ total }}</span> 环节
        </p>
        <p v-if="countdownText" class="mt-0.5 text-[11px] text-muted-500 pretty">{{ countdownText }}</p>
      </div>

      <button
        class="tap flex shrink-0 items-center gap-0.5 rounded-full bg-brand-50 px-3 py-1.5 text-[11.5px] font-medium text-brand-600"
        @click="emit('action')"
      >
        {{ actionLabel || '继续办理' }}
        <ChevronRight class="h-3.5 w-3.5 i-inline" />
      </button>
    </div>
  </section>
</template>
