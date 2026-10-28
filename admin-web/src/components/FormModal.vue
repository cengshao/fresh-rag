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
    /** 后端 422 返回的字段错误：key 与 field.key 对齐 */
    serverErrors?: Record<string, string>
  }>(),
  { submitText: '保存', width: 'md', submitting: false, serverErrors: () => ({}) },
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

const normalFields = computed(() => props.fields.filter((f) => !f.advanced))
const advancedFields = computed(() => props.fields.filter((f) => f.advanced))

const serverSummary = computed(() => {
  const keys = Object.keys(props.serverErrors || {})
  if (!keys.length) return ''
  const labels = keys.map((key) => props.fields.find((f) => f.key === key)?.label || key)
  return `请检查：${labels.slice(0, 4).join('、')}${labels.length > 4 ? ' 等' : ''}`
})

function errorOf(key: string): string | undefined {
  return errors.value[key] || props.serverErrors?.[key]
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
      <p
        v-if="serverSummary"
        class="col-span-12 rounded-lg bg-red-50 px-3 py-2 text-[12px] leading-relaxed text-red-600"
      >
        {{ serverSummary }}
      </p>
      <div
        v-for="field in normalFields"
        :key="field.key"
        :class="field.span === 12 ? 'col-span-12' : field.span === 6 ? 'col-span-12 sm:col-span-6' : field.span === 4 ? 'col-span-12 sm:col-span-4' : 'col-span-12 sm:col-span-6'"
      >
        <UiField v-model="form[field.key]" :field="field" :error="errorOf(field.key)" />
      </div>

      <details v-if="advancedFields.length" class="col-span-12 rounded-xl border border-paper-line bg-paper-soft/40 px-3.5 py-3">
        <summary class="cursor-pointer text-[12.5px] font-medium text-slateish-600">
          高级设置（信息中心填写，不确定请保持默认）
        </summary>
        <div class="mt-3 grid grid-cols-12 gap-4">
          <div
            v-for="field in advancedFields"
            :key="field.key"
            :class="field.span === 12 ? 'col-span-12' : field.span === 6 ? 'col-span-12 sm:col-span-6' : field.span === 4 ? 'col-span-12 sm:col-span-4' : 'col-span-12 sm:col-span-6'"
          >
            <UiField v-model="form[field.key]" :field="field" :error="errorOf(field.key)" />
          </div>
        </div>
      </details>
    </form>

    <template #footer>
      <UiButton variant="ghost" @click="emit('update:modelValue', false)">取消</UiButton>
      <UiButton :loading="submitting" @click="submit">{{ submitText }}</UiButton>
    </template>
  </UiModal>
</template>
