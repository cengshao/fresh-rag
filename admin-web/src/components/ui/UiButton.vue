<script setup lang="ts">
import { Loader2 } from 'lucide-vue-next'

withDefaults(
  defineProps<{
    variant?: 'primary' | 'outline' | 'ghost' | 'danger' | 'soft'
    size?: 'sm' | 'md' | 'lg'
    loading?: boolean
    disabled?: boolean
    block?: boolean
    type?: 'button' | 'submit'
  }>(),
  { variant: 'primary', size: 'md', loading: false, disabled: false, block: false, type: 'button' },
)

const sizeClass = {
  sm: 'px-2.5 py-1.5 text-[13px] rounded-md gap-1',
  md: 'px-3.5 py-2 text-sm rounded-lg',
  lg: 'px-5 py-2.5 text-[15px] rounded-xl',
}

const variantClass = {
  primary: 'bg-brand-500 text-white shadow-[0_8px_20px_-10px_rgba(30,94,255,0.95)] hover:bg-brand-600',
  outline: 'border border-paper-line bg-white text-ink-800 hover:border-brand-200 hover:text-brand-600',
  ghost: 'text-slateish-600 hover:bg-ink-900/[0.04] hover:text-ink-900',
  danger: 'bg-red-500 text-white hover:bg-red-600 shadow-[0_8px_18px_-10px_rgba(239,68,68,0.9)]',
  soft: 'bg-brand-50 text-brand-600 hover:bg-brand-100',
}
</script>

<template>
  <button
    :type="type"
    :disabled="disabled || loading"
    class="inline-flex select-none items-center justify-center font-medium transition duration-150 active:scale-[0.985] disabled:pointer-events-none disabled:opacity-55 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-brand-400 focus-visible:ring-offset-2"
    :class="[sizeClass[size], variantClass[variant], block ? 'w-full' : '']"
  >
    <Loader2 v-if="loading" class="h-3.5 w-3.5 animate-spin" />
    <slot v-else name="icon" />
    <slot />
  </button>
</template>
