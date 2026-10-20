<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import UiModal from '@/components/ui/UiModal.vue'
import UiButton from '@/components/ui/UiButton.vue'
import UiField from '@/components/ui/UiField.vue'
import type { FieldSpec } from '@/lib/types'

const props = withDefaults(
  defineProps<{
    modelValue: boolean
    title: string
    subtitle?: string
    fields: FieldSpec[]
    initial?: Record<string, unknown> | null
    submitting?: boolean
    submitText?: string
    width?: 'sm' | 'md' | 'lg' | 'xl'
  }>(),
  { submitText: '保存', width: 'md', submitting: false },
)

const emit = defineEmits<{
  'update:modelValue': [value: boolean]
  submit: [payload: Record<string, unknown>]
}>()

const form = ref<Record<string, unknown>>({})
const errors = ref<Record<string, string>>({})

watch(
  () => [props.modelValue, props.initial] as const,
  ([open]) => {
    if (!open) return
    const base: Record<string, unknown> = {}
    props.fields.forEach((f) => {
      base[f.key] = f.type === 'switch' ? false : f.type === 'tags' ? [] : f.type === 'number' ? null : ''
    })
    form.value = { ...base, ...(props.initial || {}) }
    errors.value = {}
  },
  { immediate: true },
)

function validate(): boolean {
  const next: Record<string, string> = {}
  props.fields.forEach((f) => {
    if (!f.required) return
    const v = form.value[f.key]
    if (v === null || v === undefined || v === '' || (Array.isArray(v) && v.length === 0)) {
      next[f.key] = `${f.label}不能为空`
    }
  })
  errors.value = next
  return Object.keys(next).length === 0
}

function submit(): void {
  if (!validate()) return
  emit('submit', { ...form.value })
}
</script>

<template>
  <UiModal
    :model-value="modelValue"
    :title="title"
    :subtitle="subtitle"
    :width="width"
    @update:model-value="emit('update:modelValue', $event)"
  >
    <form class="grid grid-cols-12 gap-4" @submit.prevent="submit">
      <div
        v-for="field in fields"
        :key="field.key"
        :class="field.span === 12 ? 'col-span-12' : field.span === 6 ? 'col-span-12 sm:col-span-6' : field.span === 4 ? 'col-span-12 sm:col-span-4' : 'col-span-12 sm:col-span-6'"
      >
        <UiField v-model="form[field.key]" :field="field" :error="errors[field.key]" />
      </div>
    </form>

    <template #footer>
      <UiButton variant="ghost" @click="emit('update:modelValue', false)">取消</UiButton>
      <UiButton :loading="submitting" @click="submit">{{ submitText }}</UiButton>
    </template>
  </UiModal>
</template>
