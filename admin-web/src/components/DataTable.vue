<script setup lang="ts">
import { computed, watch } from 'vue'
import { ChevronLeft, ChevronRight, Inbox } from 'lucide-vue-next'
import type { ColumnSpec } from '@/lib/types'

const props = withDefaults(
  defineProps<{
    columns: ColumnSpec[]
    rows: Record<string, unknown>[]
    loading?: boolean
    page?: number
    size?: number
    total?: number
    emptyText?: string
    emptyHint?: string
    rowKey?: string
  }>(),
  { loading: false, page: 1, size: 20, total: 0, emptyText: '暂无数据', rowKey: 'id' },
)

const emit = defineEmits<{ 'update:page': [page: number] }>()

const pages = computed(() => Math.max(1, Math.ceil((props.total || 0) / (props.size || 20))))

function totalPages(): number {
  return pages.value
}

// 筛选/删除会让 total 变小，若还停在越界页，用户既看不到数据也没有翻页条可退回
watch(
  () => [props.total, props.page],
  () => {
    if (props.page > pages.value) emit('update:page', pages.value)
  },
  { flush: 'post' },
)

function cellValue(row: Record<string, unknown>, key: string): unknown {
  return row[key]
}
</script>

<template>
  <div class="overflow-hidden">
    <div class="overflow-x-auto">
      <table class="w-full min-w-full border-collapse text-sm">
        <thead>
          <tr class="border-b border-paper-line bg-paper-soft/60">
            <th
              v-for="col in columns"
              :key="col.key"
              class="whitespace-nowrap px-4 py-2.5 text-[12px] font-semibold uppercase tracking-wide text-slateish-500"
              :class="col.align === 'right' ? 'text-right' : col.align === 'center' ? 'text-center' : 'text-left'"
              :style="col.width ? { width: col.width } : undefined"
            >
              {{ col.label }}
            </th>
            <th v-if="$slots.actions" class="w-px px-4 py-2.5" />
          </tr>
        </thead>
        <tbody>
          <template v-if="loading">
            <tr v-for="i in 5" :key="`sk-${i}`" class="border-b border-paper-line/70">
              <td v-for="col in columns" :key="col.key" class="px-4 py-3.5">
                <div class="skeleton h-3.5" :style="{ width: `${45 + ((i * 13 + col.key.length * 7) % 45)}%` }" />
              </td>
              <td v-if="$slots.actions" class="px-4 py-3.5">
                <div class="skeleton h-3.5 w-10" />
              </td>
            </tr>
          </template>

          <tr v-else-if="!rows.length">
            <td :colspan="columns.length + ($slots.actions ? 1 : 0)" class="px-4 py-16">
              <div class="flex flex-col items-center gap-2 text-center">
                <div class="grid h-11 w-11 place-items-center rounded-full bg-ink-900/[0.04]">
                  <Inbox class="h-5 w-5 text-slateish-400" />
                </div>
                <p class="text-sm font-medium text-ink-800">{{ emptyText }}</p>
                <p v-if="emptyHint" class="max-w-sm text-xs leading-relaxed text-slateish-400">{{ emptyHint }}</p>
                <slot name="empty-action" />
              </div>
            </td>
          </tr>

          <template v-else>
            <tr
              v-for="(row, idx) in rows"
              :key="String(row[rowKey] ?? idx)"
              class="row-hover animate-fade-in border-b border-paper-line/70 last:border-0"
              :style="{ animationDelay: `${Math.min(idx, 8) * 18}ms` }"
            >
              <td
                v-for="col in columns"
                :key="col.key"
                class="px-4 py-3 align-middle text-ink-800"
                :class="[
                  col.align === 'right' ? 'text-right' : col.align === 'center' ? 'text-center' : 'text-left',
                  col.mono ? 'num text-[13px]' : '',
                ]"
              >
                <slot :name="`cell-${col.key}`" :row="row" :value="cellValue(row, col.key)">
                  <span
                    :class="[
                      col.mono ? 'num' : '',
                      col.max ? 'inline-block max-w-[28rem] truncate align-bottom' : '',
                    ]"
                    :title="col.max ? String(cellValue(row, col.key) ?? '') : undefined"
                  >
                    {{ cellValue(row, col.key) ?? '—' }}
                  </span>
                </slot>
              </td>
              <td v-if="$slots.actions" class="whitespace-nowrap px-4 py-3 text-right">
                <slot name="actions" :row="row" />
              </td>
            </tr>
          </template>
        </tbody>
      </table>
    </div>

    <div
      v-if="!loading && total > size"
      class="flex items-center justify-between border-t border-paper-line px-4 py-3 text-xs text-slateish-500"
    >
      <span>
        共 <span class="num font-semibold text-ink-800">{{ total }}</span> 条 · 第 {{ page }}/{{ totalPages() }} 页
      </span>
      <div class="flex items-center gap-1">
        <button
          class="rounded-md p-1.5 transition hover:bg-ink-900/5 disabled:opacity-35"
          :disabled="page <= 1"
          aria-label="上一页"
          @click="emit('update:page', page - 1)"
        >
          <ChevronLeft class="h-4 w-4" />
        </button>
        <button
          class="rounded-md p-1.5 transition hover:bg-ink-900/5 disabled:opacity-35"
          :disabled="page >= totalPages()"
          aria-label="下一页"
          @click="emit('update:page', page + 1)"
        >
          <ChevronRight class="h-4 w-4" />
        </button>
      </div>
    </div>
  </div>
</template>
