<script setup lang="ts">
/**
 * 顶部学校切换器（仅平台超管可见）。
 * 胶囊按钮 + 320px 搜索浮层，切换后整站请求自动带 X-School-Id。
 */
import { computed, nextTick, ref, watch } from 'vue'
import { useRouter } from 'vue-router'
import { Building2, Check, ChevronDown, Search } from 'lucide-vue-next'
import {
  currentSchool, loadSchools, schoolState, schoolStatusLabel, setSchool,
} from '@/lib/school'
import { toast } from '@/lib/toast'

const router = useRouter()
const open = ref(false)
const keyword = ref('')
const searchInput = ref<HTMLInputElement | null>(null)
const panel = ref<HTMLElement | null>(null)

const filtered = computed(() => {
  const kw = keyword.value.trim().toLowerCase()
  if (!kw) return schoolState.items
  return schoolState.items.filter((s) =>
    `${s.name}${s.short_name}${s.code}`.toLowerCase().includes(kw),
  )
})

const current = computed(
  () => currentSchool.value || { name: '未选择学校', short_name: '选择学校', status: '' },
)

function dotTone(status?: string): string {
  if (status === 'active') return 'bg-teal-500'
  if (status === 'trial') return 'bg-amber-400'
  return 'bg-slate-300'
}

async function toggle(): Promise<void> {
  open.value = !open.value
  if (open.value) {
    await loadSchools(true)
    keyword.value = ''
    await nextTick()
    searchInput.value?.focus()
  }
}

function pick(id: string, name: string): void {
  setSchool(id)
  open.value = false
  toast.info(`已切换至 ${name}`)
  router.go(0)
}

function onBlur(event: FocusEvent): void {
  const target = event.relatedTarget as Node | null
  if (panel.value && target && panel.value.contains(target)) return
  open.value = false
}

watch(open, (value) => {
  if (!value) keyword.value = ''
})
</script>

<template>
  <div class="relative" @focusout="onBlur">
    <button
      class="flex items-center gap-2 rounded-full border border-paper-line bg-white/85 py-1.5 pl-2.5 pr-2 text-[13px] text-ink-800 transition hover:border-brand-200 hover:bg-white"
      @click="toggle"
    >
      <span class="h-2 w-2 shrink-0 rounded-full" :class="dotTone(current.status)" />
      <span class="max-w-[9rem] truncate font-medium">{{ current.short_name || current.name }}</span>
      <ChevronDown
        class="h-3.5 w-3.5 shrink-0 text-slateish-400 transition-transform"
        :class="open ? 'rotate-180' : ''"
      />
    </button>

    <div
      v-if="open"
      ref="panel"
      class="absolute right-0 top-[calc(100%+8px)] z-50 flex max-h-[70vh] w-[320px] origin-top-right animate-fade-in flex-col overflow-hidden rounded-xl2 border border-paper-line bg-white shadow-pop"
    >
      <div class="shrink-0 border-b border-paper-line/70 p-2.5">
        <div class="relative">
          <Search class="pointer-events-none absolute left-2.5 top-1/2 h-3.5 w-3.5 -translate-y-1/2 text-slateish-400" />
          <input
            ref="searchInput"
            v-model="keyword"
            class="field py-1.5 pl-8 text-[13px]"
            maxlength="40"
            placeholder="搜索学校名称或代码"
          />
        </div>
      </div>

      <div class="min-h-0 flex-1 overflow-y-auto p-1.5">
        <p v-if="!filtered.length" class="px-3 py-6 text-center text-[12px] text-slateish-400">
          没有匹配的学校
        </p>
        <button
          v-for="item in filtered"
          :key="item.id"
          class="flex w-full items-center gap-2.5 rounded-lg px-2.5 py-2 text-left transition hover:bg-brand-50/70"
          :class="item.id === currentSchool?.id ? 'bg-brand-50/60' : ''"
          @click="pick(item.id, item.name)"
        >
          <span
            class="grid h-8 w-8 shrink-0 place-items-center rounded-lg bg-gradient-to-br from-brand-500 to-teal-500 text-[12px] font-semibold text-white"
          >
            {{ item.short_name?.slice(0, 1) || item.name.slice(0, 1) }}
          </span>
          <span class="min-w-0 flex-1">
            <span class="block truncate text-[13px] font-medium text-ink-900">{{ item.name }}</span>
            <span class="block truncate text-xs text-slateish-500">
              {{ item.code }} · {{ schoolStatusLabel(item.status) }}
              <template v-if="item.student_count !== undefined"> · {{ item.student_count }} 名新生</template>
            </span>
          </span>
          <Check v-if="item.id === currentSchool?.id" class="h-4 w-4 shrink-0 text-brand-500" />
        </button>
      </div>

      <button
        class="flex w-full shrink-0 items-center gap-2 border-t border-paper-line/70 px-3 py-2.5 text-[12px] font-medium text-brand-600 transition hover:bg-brand-50/60"
        @click="open = false; router.push('/schools')"
      >
        <Building2 class="h-3.5 w-3.5" />
        学校管理
      </button>
    </div>
  </div>
</template>
