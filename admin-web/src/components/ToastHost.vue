<script setup lang="ts">
import { CircleAlert, CircleCheck, Info, X } from 'lucide-vue-next'
import { dismiss, toasts } from '@/lib/toast'

const iconMap = { success: CircleCheck, error: CircleAlert, info: Info }
const toneMap = {
  success: 'text-emerald-600',
  error: 'text-red-500',
  info: 'text-brand-500',
}
</script>

<template>
  <div class="pointer-events-none fixed bottom-5 right-5 z-[80] flex w-[min(22rem,calc(100vw-2.5rem))] flex-col gap-2">
    <TransitionGroup
      enter-active-class="transition duration-250 ease-out"
      enter-from-class="translate-y-2 opacity-0"
      leave-active-class="transition duration-150 ease-in absolute"
      leave-to-class="translate-x-3 opacity-0"
    >
      <div
        v-for="item in toasts"
        :key="item.id"
        class="pointer-events-auto flex items-start gap-2.5 rounded-xl border border-paper-line bg-white/95 p-3.5 shadow-lift backdrop-blur"
      >
        <component :is="iconMap[item.tone]" class="mt-0.5 h-4 w-4 shrink-0" :class="toneMap[item.tone]" />
        <div class="min-w-0 flex-1">
          <p class="text-[13px] font-medium text-ink-900">{{ item.title }}</p>
          <p v-if="item.description" class="mt-0.5 break-words text-[12px] leading-relaxed text-slateish-500">
            {{ item.description }}
          </p>
        </div>
        <button
          v-if="item.action"
          class="shrink-0 rounded-md px-2 py-1 text-[12px] font-medium text-brand-600 hover:bg-brand-50"
          @click="item.action.run(); dismiss(item.id)"
        >
          {{ item.action.label }}
        </button>
        <button class="rounded p-0.5 text-slateish-400 hover:text-ink-900" @click="dismiss(item.id)">
          <X class="h-3.5 w-3.5" />
        </button>
      </div>
    </TransitionGroup>
  </div>
</template>
