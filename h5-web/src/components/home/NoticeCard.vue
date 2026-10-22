<script setup lang="ts">
/** 公告卡：最多 2 条，置顶用主题色小徽标，右侧相对时间。 */
import { Megaphone, ChevronRight } from 'lucide-vue-next'

export interface NoticeItem {
  id: string
  title: string
  is_top: boolean
  published_at: string
}

defineProps<{ items: NoticeItem[] }>()
const emit = defineEmits<{ more: [] }>()

function shortDate(iso: string): string {
  if (!iso) return ''
  const date = new Date(iso)
  if (Number.isNaN(date.getTime())) return iso.slice(5, 10)
  return `${date.getMonth() + 1}/${date.getDate()}`
}
</script>

<template>
  <article class="card flex h-full flex-col p-3.5">
    <div class="flex items-center gap-1.5">
      <Megaphone class="h-3.5 w-3.5 text-brand-500 i-inline" :stroke-width="2" />
      <h3 class="flex-1 text-[12.5px] font-semibold text-ink-900">通知公告</h3>
      <button class="tap flex items-center text-[10.5px] text-muted-400" @click="emit('more')">
        全部
        <ChevronRight class="h-3 w-3 i-inline" />
      </button>
    </div>

    <ul class="mt-2 space-y-2">
      <li v-for="item in items.slice(0, 2)" :key="item.id">
        <button class="w-full text-left" @click="emit('more')">
          <p class="line-clamp-2 text-[11.5px] leading-[1.6] text-ink-800 pretty">
            <span v-if="item.is_top" class="mr-1 rounded bg-brand-50 px-1 py-0.5 text-[9px] font-medium text-brand-600">
              置顶
            </span>
            {{ item.title }}
          </p>
          <p class="mt-0.5 text-[10px] text-muted-400 tnum">{{ shortDate(item.published_at) }}</p>
        </button>
      </li>
      <li v-if="!items.length" class="py-4 text-center text-[11px] text-muted-400">暂无公告</li>
    </ul>
  </article>
</template>
