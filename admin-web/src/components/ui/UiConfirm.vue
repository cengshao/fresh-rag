<script setup lang="ts">
/** 统一的二次确认弹窗：危险操作必须走这里，避免单击即执行。 */
import UiButton from './UiButton.vue'
import UiModal from './UiModal.vue'

withDefaults(
  defineProps<{
    modelValue: boolean
    title?: string
    message?: string
    hint?: string
    confirmText?: string
    cancelText?: string
    danger?: boolean
    loading?: boolean
  }>(),
  {
    title: '请确认',
    message: '',
    confirmText: '确认',
    cancelText: '取消',
    danger: false,
    loading: false,
  },
)

const emit = defineEmits<{ 'update:modelValue': [value: boolean]; confirm: [] }>()
</script>

<template>
  <UiModal
    :model-value="modelValue"
    :title="title"
    width="sm"
    :close-on-backdrop="!loading"
    @update:model-value="emit('update:modelValue', $event)"
  >
    <p class="text-sm leading-relaxed text-slateish-600">{{ message }}</p>
    <p
      v-if="hint"
      class="mt-2 rounded-lg border border-amber-100 bg-amber-50 px-3 py-2 text-[12px] leading-relaxed text-amber-700"
    >
      {{ hint }}
    </p>
    <slot />
    <template #footer>
      <UiButton variant="ghost" :disabled="loading" @click="emit('update:modelValue', false)">
        {{ cancelText }}
      </UiButton>
      <UiButton
        :variant="danger ? 'danger' : 'primary'"
        :loading="loading"
        @click="emit('confirm')"
      >
        {{ confirmText }}
      </UiButton>
    </template>
  </UiModal>
</template>
