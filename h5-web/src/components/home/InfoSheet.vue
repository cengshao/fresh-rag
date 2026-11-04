<script setup lang="ts">
/** 首页信息弹层：迎新热线、缴费说明等轻量说明统一走这里，避免跳到无关页面。 */
import { X } from 'lucide-vue-next'

defineProps<{ open: boolean; title: string; subtitle?: string }>()
const emit = defineEmits<{ (e: 'close'): void }>()
</script>

<template>
  <Teleport to="body">
    <Transition
      enter-active-class="transition duration-250 ease-out"
      enter-from-class="opacity-0"
      leave-active-class="transition duration-150 ease-in"
      leave-to-class="opacity-0"
    >
      <div v-if="open" class="fixed inset-0 z-50 flex items-end justify-center">
        <div class="absolute inset-0 bg-ink-950/45 backdrop-blur-[2px]" @click="emit('close')" />
        <section
          class="relative w-full max-w-[480px] animate-fade-up rounded-t-3xl bg-white"
          style="padding-bottom: calc(1.25rem + env(safe-area-inset-bottom))"
          role="dialog"
          aria-modal="true"
        >
          <header class="flex items-start gap-3 px-5 pt-4">
            <div v-if="$slots.icon" class="shrink-0 pt-0.5">
              <slot name="icon" />
            </div>
            <div class="min-w-0 flex-1">
              <h3 class="text-[16px] font-semibold text-ink-900">{{ title }}</h3>
              <p v-if="subtitle" class="mt-0.5 text-[11.5px] leading-relaxed text-muted-500">
                {{ subtitle }}
              </p>
            </div>
            <button class="rounded-lg p-1.5 text-muted-400 active:bg-ink-900/5" @click="emit('close')">
              <X class="h-4 w-4" />
            </button>
          </header>

          <div class="px-5 pt-3">
            <slot />
          </div>

          <div v-if="$slots.footer" class="px-5 pt-4">
            <slot name="footer" />
          </div>
        </section>
      </div>
    </Transition>
  </Teleport>
</template>
