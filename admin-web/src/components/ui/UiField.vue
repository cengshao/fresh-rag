<script setup lang="ts">
import { computed, ref } from 'vue'
import { api } from '@/lib/api'
import { reportError, toast } from '@/lib/toast'
import { fieldMaxLength } from '@/lib/validation'
import type { FieldSpec } from '@/lib/types'

const props = defineProps<{
  modelValue: unknown
  field: FieldSpec
  error?: string
}>()

const emit = defineEmits<{
  'update:modelValue': [value: unknown]
  blur: []
}>()

const type = computed(() => props.field.type || 'text')
const maxLength = computed(() => fieldMaxLength(props.field))
const inputMode = computed(() => {
  if (props.field.inputMode) return props.field.inputMode
  switch (props.field.format) {
    case 'mobile':
      return 'tel'
    case 'email':
      return 'email'
    case 'url':
      return 'url'
    case 'longitude':
    case 'latitude':
      return 'decimal'
    case 'studentNo':
      return 'text'
    default:
      return type.value === 'number' ? 'decimal' : undefined
  }
})
const tagText = computed({
  get: () => (Array.isArray(props.modelValue) ? (props.modelValue as string[]).join('、') : ''),
  set: (v: string) =>
    emit(
      'update:modelValue',
      v
        .split(/[、,，\s]+/)
        .map((s) => s.trim())
        .filter(Boolean),
    ),
})

function update(v: unknown): void {
  emit('update:modelValue', v)
}

const uploading = ref(false)
const fileInput = ref<HTMLInputElement | null>(null)
const preview = computed(() => String(props.modelValue || '').trim())

function pickImage(): void {
  fileInput.value?.click()
}

async function onImagePicked(event: Event): Promise<void> {
  const input = event.target as HTMLInputElement
  const file = input.files?.[0]
  input.value = ''
  if (!file) return
  if (!['image/jpeg', 'image/png', 'image/webp'].includes(file.type)) {
    toast.error('格式不支持', '请上传 JPG、PNG 或 WebP 图片')
    return
  }
  if (file.size > 8 * 1024 * 1024) {
    toast.error('图片过大', '单张不能超过 8MB')
    return
  }

  uploading.value = true
  try {
    const form = new FormData()
    form.append('kind', props.field.uploadKind || 'base_map')
    form.append('file', file)
    const res = await api.upload<{ url: string }>('/admin/school/assets', form)
    update(res.url)
    toast.success('图片已上传', '保存表单后生效')
  } catch (err) {
    reportError(err, '上传图片失败')
  } finally {
    uploading.value = false
  }
}
</script>

<template>
  <label class="block">
    <span class="mb-1.5 flex items-baseline gap-1 text-[13px] font-medium text-ink-800">
      {{ field.label }}
      <span v-if="field.required" class="text-red-500">*</span>
      <span v-if="field.hint" class="ml-1 text-[11px] font-normal text-slateish-400">{{ field.hint }}</span>
    </span>

    <textarea
      v-if="type === 'textarea'"
      :value="(modelValue as string) ?? ''"
      :rows="field.rows || 4"
      :maxlength="maxLength"
      :placeholder="field.placeholder || `请输入${field.label}`"
      class="field resize-y leading-relaxed"
      :class="error ? 'field-error' : ''"
      :aria-invalid="Boolean(error)"
      @input="update(($event.target as HTMLTextAreaElement).value)"
      @blur="emit('blur')"
    />

    <select
      v-else-if="type === 'select'"
      :value="(modelValue as string) ?? ''"
      class="field cursor-pointer appearance-none bg-[url('data:image/svg+xml;utf8,<svg xmlns=%22http://www.w3.org/2000/svg%22 width=%2212%22 height=%2212%22 viewBox=%220 0 24 24%22 fill=%22none%22 stroke=%22%2364748B%22 stroke-width=%222%22><path d=%22M6 9l6 6 6-6%22/></svg>')] bg-[right_0.75rem_center] bg-no-repeat pr-9"
      :class="error ? 'field-error' : ''"
      :aria-invalid="Boolean(error)"
      @change="update(($event.target as HTMLSelectElement).value)"
      @blur="emit('blur')"
    >
      <option value="" disabled>{{ field.placeholder || `请选择${field.label}` }}</option>
      <option v-for="opt in field.options || []" :key="String(opt.value)" :value="opt.value">
        {{ opt.label }}
      </option>
    </select>

    <button
      v-else-if="type === 'switch'"
      type="button"
      class="mt-0.5 inline-flex items-center gap-2 text-sm"
      @click="update(!modelValue)"
    >
      <span
        class="relative h-[22px] w-[38px] rounded-full transition-colors"
        :class="modelValue ? 'bg-brand-500' : 'bg-ink-900/15'"
      >
        <span
          class="absolute top-[3px] h-4 w-4 rounded-full bg-white shadow-sm transition-all"
          :class="modelValue ? 'left-[19px]' : 'left-[3px]'"
        />
      </span>
      <span class="text-slateish-500">{{ modelValue ? '已开启' : '已关闭' }}</span>
    </button>

    <div v-else-if="type === 'tags'" class="relative">
      <input
        v-model="tagText"
        type="text"
        class="field pr-12"
        :maxlength="maxLength"
        :placeholder="field.placeholder || '多个值用顿号分隔'"
        :class="error ? 'field-error' : ''"
        :aria-invalid="Boolean(error)"
        @blur="emit('blur')"
      />
      <span class="pointer-events-none absolute right-3 top-1/2 -translate-y-1/2 text-xs text-slateish-500">
        {{ Array.isArray(modelValue) ? (modelValue as string[]).length : 0 }} 项
      </span>
    </div>

    <div v-else-if="type === 'color'" class="flex items-center gap-2">
      <input
        type="color"
        :value="(modelValue as string) || '#1E5EFF'"
        class="h-9 w-12 cursor-pointer rounded-md border border-paper-line bg-white p-1"
        @input="update(($event.target as HTMLInputElement).value)"
      />
      <input
        :value="(modelValue as string) || '#1E5EFF'"
        class="field"
        maxlength="9"
        :aria-invalid="Boolean(error)"
        @input="update(($event.target as HTMLInputElement).value)"
        @blur="emit('blur')"
      />
    </div>

    <div v-else-if="type === 'image'" class="space-y-2">
      <div class="flex items-stretch gap-2">
        <input
          :value="(modelValue as string) ?? ''"
          class="field"
          :class="error ? 'field-error' : ''"
          maxlength="500"
          :placeholder="field.placeholder || 'https://... 或点击右侧上传'"
          :aria-invalid="Boolean(error)"
          @input="update(($event.target as HTMLInputElement).value)"
          @blur="emit('blur')"
        />
        <button
          type="button"
          class="shrink-0 rounded-lg border border-paper-line bg-white px-3 text-[12px] font-medium text-ink-800 transition hover:border-brand-200 hover:text-brand-600 disabled:cursor-not-allowed disabled:opacity-60"
          :disabled="uploading"
          @click.prevent.stop="pickImage"
        >
          {{ uploading ? '上传中' : '上传图片' }}
        </button>
      </div>
      <input
        ref="fileInput"
        type="file"
        accept="image/jpeg,image/png,image/webp"
        class="hidden"
        @change="onImagePicked"
      />
      <div v-if="preview" class="overflow-hidden rounded-lg border border-paper-line bg-paper-soft">
        <img :src="preview" alt="图片预览" class="block h-32 w-full object-contain" />
      </div>
      <p class="text-[11px] leading-relaxed text-slateish-400">
        支持 JPG/PNG/WebP，单张不超过 8MB；上传成功后自动填入地址。
      </p>
    </div>

    <div v-else class="relative">
      <input
        :type="type === 'number' ? 'number' : type === 'date' ? 'date' : type === 'password' ? 'password' : 'text'"
        :value="type === 'number' ? (modelValue as number) ?? '' : (modelValue as string) ?? ''"
        :min="field.min"
        :max="field.max"
        :step="field.step"
        :maxlength="type === 'number' || type === 'date' ? undefined : maxLength"
        :inputmode="inputMode"
        :placeholder="field.placeholder || `请输入${field.label}`"
        :disabled="field.disabled"
        :aria-invalid="Boolean(error)"
        class="field"
        :class="[error ? 'field-error' : '', field.suffix ? 'pr-14' : '']"
        @input="
          update(
            type === 'number'
              ? ($event.target as HTMLInputElement).value === ''
                ? null
                : Number(($event.target as HTMLInputElement).value)
              : ($event.target as HTMLInputElement).value,
          )
        "
        @blur="emit('blur')"
      />
      <span
        v-if="field.suffix"
        class="pointer-events-none absolute right-3 top-1/2 -translate-y-1/2 text-xs text-slateish-500"
      >
        {{ field.suffix }}
      </span>
    </div>

    <p v-if="error" class="mt-1 text-[11px] text-red-500">{{ error }}</p>
  </label>
</template>
