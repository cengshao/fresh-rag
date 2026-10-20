<script setup lang="ts">
import { CircleAlert, CircleCheck, Info } from 'lucide-vue-next'
import { toasts } from '@/lib/store'

const icons = { success: CircleCheck, error: CircleAlert, info: Info }
const colors = { success: 'text-emerald-600', error: 'text-red-500', info: 'text-brand-500' }
</script>

<template>
  <div class="pointer-events-none fixed left-1/2 top-4 z-[90] flex w-[min(88vw,26rem)] -translate-x-1/2 flex-col gap-2">
    <TransitionGroup
      enter-active-class="transition duration-250 ease-out"
      enter-from-class="-translate-y-2 opacity-0"
      leave-active-class="transition duration-150 ease-in"
      leave-to-class="opacity-0"
    >
      <div
        v-for="t in toasts"
        :key="t.id"
        class="flex items-start gap-2 rounded-xl bg-ink-900/92 px-3.5 py-2.5 text-white shadow-lg backdrop-blur"
      >
        <component :is="icons[t.tone]" class="mt-0.5 h-4 w-4 shrink-0" :class="colors[t.tone]" />
        <div class="min-w-0">
          <p class="text-[13px] font-medium leading-snug">{{ t.title }}</p>
          <p v-if="t.desc" class="mt-0.5 break-words text-[11px] leading-snug text-white/65">{{ t.desc }}</p>
        </div>
      </div>
    </TransitionGroup>
  </div>
</template>
