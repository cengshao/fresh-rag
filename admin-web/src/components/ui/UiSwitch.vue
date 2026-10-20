<script setup lang="ts">
const props = defineProps<{ modelValue: boolean; disabled?: boolean; label?: string }>()
const emit = defineEmits<{ 'update:modelValue': [value: boolean] }>()

function toggle(): void {
  if (props.disabled) return
  emit('update:modelValue', !props.modelValue)
}
</script>

<template>
  <button
    type="button"
    role="switch"
    :aria-checked="modelValue"
    :disabled="disabled"
    class="group inline-flex items-center gap-2 text-sm disabled:opacity-50"
    @click="toggle"
  >
    <span
      class="relative h-[22px] w-[38px] rounded-full transition-colors duration-200"
      :class="modelValue ? 'bg-brand-500' : 'bg-ink-900/15'"
    >
      <span
        class="absolute top-[3px] h-4 w-4 rounded-full bg-white shadow-sm transition-all duration-200"
        :class="modelValue ? 'left-[19px]' : 'left-[3px]'"
      />
    </span>
    <span v-if="label" class="text-slateish-600">{{ label }}</span>
  </button>
</template>
