<script setup lang="ts">
import type { Component } from 'vue'

withDefaults(
  defineProps<{
    label: string
    value: string | number
    unit?: string
    hint?: string
    icon?: Component
    accent?: 'brand' | 'teal' | 'amber' | 'ink'
    progress?: number
  }>(),
  { accent: 'brand' },
)

const accentClass = {
  brand: 'from-brand-500/12 to-brand-500/0 text-brand-600',
  teal: 'from-teal-500/14 to-teal-500/0 text-teal-600',
  amber: 'from-amber-500/14 to-amber-500/0 text-amber-600',
  ink: 'from-ink-900/10 to-ink-900/0 text-ink-700',
}

const barClass = {
  brand: 'bg-brand-500',
  teal: 'bg-teal-500',
  amber: 'bg-amber-500',
  ink: 'bg-ink-700',
}
</script>

<template>
  <div class="card group relative overflow-hidden p-5 transition duration-300 hover:shadow-lift">
    <div
      class="pointer-events-none absolute -right-10 -top-12 h-32 w-32 rounded-full bg-gradient-to-br opacity-70 blur-2xl transition-opacity duration-300 group-hover:opacity-100"
      :class="accentClass[accent]"
    />
    <div class="relative flex items-start justify-between">
      <div>
        <p class="text-[12px] font-medium text-slateish-500">{{ label }}</p>
        <p class="mt-2 flex items-baseline gap-1">
          <span class="num text-[30px] leading-none font-semibold tracking-tight text-ink-900">{{ value }}</span>
          <span v-if="unit" class="text-xs text-slateish-400">{{ unit }}</span>
        </p>
        <p v-if="hint" class="mt-2 text-[11px] text-slateish-400">{{ hint }}</p>
      </div>
      <div v-if="icon" class="grid h-9 w-9 place-items-center rounded-xl border border-paper-line bg-white/80">
        <component :is="icon" class="h-4 w-4" :class="accentClass[accent].split(' ').pop()" />
      </div>
    </div>
    <div v-if="progress !== undefined" class="mt-4 h-1 w-full overflow-hidden rounded-full bg-ink-900/[0.06]">
      <div
        class="h-full rounded-full transition-[width] duration-700"
        :class="barClass[accent]"
        :style="{ width: `${Math.min(100, Math.max(0, progress))}%` }"
      />
    </div>
  </div>
</template>
