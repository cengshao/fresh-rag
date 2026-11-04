<script setup lang="ts">
/** 学校选择底部弹层：搜索校名/简称/代码，选中即回填。 */
import { nextTick, ref, watch } from 'vue'
import { Check, Search, X } from 'lucide-vue-next'
import { fetchSchools, type SchoolBrief } from '@/lib/store'

const props = defineProps<{ open: boolean; selectedId: string }>()
const emit = defineEmits<{ (e: 'close'): void; (e: 'pick', school: SchoolBrief): void }>()

const keyword = ref('')
const list = ref<SchoolBrief[]>([])
const loading = ref(false)
const searchInput = ref<HTMLInputElement | null>(null)

async function load(): Promise<void> {
  loading.value = true
  try {
    list.value = await fetchSchools(keyword.value.trim())
  } catch (err) {
    console.error('[school-picker] 加载学校失败', err)
    list.value = []
  } finally {
    loading.value = false
  }
}

watch(
  () => props.open,
  async (value) => {
    if (!value) return
    keyword.value = ''
    await load()
    await nextTick()
    searchInput.value?.focus()
  },
)

let timer: number | undefined
function onInput(): void {
  window.clearTimeout(timer)
  timer = window.setTimeout(load, 220)
}

function pick(school: SchoolBrief): void {
  emit('pick', school)
  emit('close')
}
</script>

<template>
  <Teleport to="body">
    <Transition
      enter-active-class="transition duration-300 ease-out"
      enter-from-class="opacity-0"
      leave-active-class="transition duration-200 ease-in"
      leave-to-class="opacity-0"
    >
      <div
        v-if="open"
        class="fixed inset-0 z-[60] bg-ink-950/45 backdrop-blur-[2px]"
        @click="emit('close')"
      />
    </Transition>

    <Transition
      enter-active-class="transition duration-300 cubic-bezier(0.22,1,0.36,1)"
      enter-from-class="translate-y-full"
      leave-active-class="transition duration-200 ease-in"
      leave-to-class="translate-y-full"
    >
      <section
        v-if="open"
        class="fixed inset-x-0 bottom-0 z-[61] flex max-h-[78vh] flex-col rounded-t-[24px] bg-white shadow-[0_-8px_40px_-12px_rgba(11,18,32,0.28)]"
      >
        <div class="flex justify-center pt-2.5">
          <span class="h-1 w-10 rounded-full bg-ink-900/15" />
        </div>

        <div class="flex items-center justify-between px-5 pb-2 pt-3">
          <div>
            <h2 class="text-[16px] font-semibold text-ink-900">选择学校</h2>
            <p class="mt-0.5 text-xs text-muted-500">先选择你就读的学校，再用学号登录</p>
          </div>
          <button class="rounded-full p-1.5 text-muted-400 active:bg-ink-900/5" @click="emit('close')">
            <X class="h-4 w-4" />
          </button>
        </div>

        <div class="px-5 pb-3">
          <div class="relative">
            <Search class="pointer-events-none absolute left-3.5 top-1/2 h-4 w-4 -translate-y-1/2 text-muted-400" />
            <input
              ref="searchInput"
              v-model="keyword"
              maxlength="40"
              class="field pl-10"
              placeholder="搜索学校名称、简称或代码"
              @input="onInput"
            />
          </div>
        </div>

        <div class="flex-1 overflow-y-auto px-3 pb-[max(1rem,env(safe-area-inset-bottom))]">
          <p v-if="loading && !list.length" class="py-10 text-center text-[12px] text-muted-400">加载中…</p>
          <p v-else-if="!list.length" class="py-10 text-center text-[12px] text-muted-400">
            没有匹配的学校，请确认学校名称
          </p>
          <button
            v-for="item in list"
            :key="item.id"
            class="mb-1.5 flex w-full items-center gap-3 rounded-xl2 px-3 py-3 text-left transition active:scale-[0.99]"
            :class="item.id === selectedId ? 'bg-brand-50' : 'active:bg-ink-900/[0.04]'"
            @click="pick(item)"
          >
            <span
              class="grid h-10 w-10 shrink-0 place-items-center rounded-xl text-[13px] font-semibold text-white"
              :style="{ background: item.theme_color || '#1E5EFF' }"
            >
              {{ item.short_name?.slice(0, 1) || item.name.slice(0, 1) }}
            </span>
            <span class="min-w-0 flex-1">
              <span class="block truncate text-[14px] font-medium text-ink-900">{{ item.name }}</span>
              <span class="mt-0.5 block truncate text-xs text-muted-500">
                {{ item.short_name || item.code }}
                <template v-if="item.campus_count"> · {{ item.campus_count }} 个校区</template>
              </span>
            </span>
            <Check v-if="item.id === selectedId" class="h-4 w-4 shrink-0 text-brand-500" />
          </button>
        </div>
      </section>
    </Transition>
  </Teleport>
</template>
