<script setup lang="ts">
import { computed } from 'vue'
import { TONE_CLASS, type Tone } from '@/lib/format'

const props = withDefaults(
  defineProps<{ tone?: Tone; dot?: boolean; label?: string }>(),
  { tone: 'slate', dot: false },
)

const cls = computed(() => TONE_CLASS[props.tone])
const dotColor = computed(
  () =>
    ({
      slate: 'bg-slateish-400',
      blue: 'bg-brand-500',
      green: 'bg-emerald-500',
      amber: 'bg-amber-500',
      red: 'bg-red-500',
      teal: 'bg-teal-500',
    })[props.tone],
)
</script>

<template>
  <span class="tag" :class="cls">
    <span v-if="dot" class="h-1.5 w-1.5 rounded-full" :class="dotColor" />
    <slot>{{ label }}</slot>
  </span>
</template>
