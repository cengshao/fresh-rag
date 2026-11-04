<script setup lang="ts">
/** 搜索胶囊：首页与 AI 页复用。回车或点右侧按钮提交。 */
import { ref } from 'vue'
import { Search, CornerDownLeft } from 'lucide-vue-next'

const props = withDefaults(
  defineProps<{
    modelValue?: string
    placeholder?: string
    actionLabel?: string
    compact?: boolean
  }>(),
  {
    modelValue: '',
    placeholder: '问点什么：报到流程、宿舍、学费…',
    actionLabel: '搜索',
    compact: false,
  },
)

const emit = defineEmits<{ 'update:modelValue': [string]; submit: [string] }>()

const text = ref(props.modelValue)
const pressed = ref(false)

function submit(): void {
  const value = text.value.trim().slice(0, 100)
  if (!value) return
  pressed.value = true
  window.setTimeout(() => (pressed.value = false), 420)
  emit('submit', value)
}

function onInput(event: Event): void {
  text.value = (event.target as HTMLInputElement).value
  emit('update:modelValue', text.value)
}
</script>

<template>
  <form class="pill" role="search" @submit.prevent="submit">
    <Search class="h-4 w-4 shrink-0 text-muted-400 i-inline" :stroke-width="2.1" />
    <input
      :value="text"
      maxlength="100"
      :placeholder="placeholder"
      enterkeyhint="search"
      class="min-w-0 flex-1 bg-transparent text-[13px] text-ink-800 outline-none placeholder:text-muted-400"
      :class="compact ? 'py-1' : 'py-1.5'"
      @input="onInput"
    />
    <button
      type="submit"
      class="tap shrink-0 rounded-full px-3.5 text-[12.5px] font-medium text-white transition-transform"
      :class="compact ? 'py-1.5' : 'py-2'"
      style="background: linear-gradient(135deg, rgb(var(--brand-400)), rgb(var(--brand-600)))"
    >
      <span class="flex items-center gap-1">
        <CornerDownLeft
          class="h-3 w-3 i-inline transition-transform duration-300"
          :class="pressed ? 'translate-x-0.5 rotate-90' : ''"
        />
        {{ actionLabel }}
      </span>
    </button>
  </form>
</template>
