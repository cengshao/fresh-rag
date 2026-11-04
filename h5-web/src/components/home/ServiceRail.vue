<script setup lang="ts">
/** 生活服务横滑卡：食堂、校医院、热线、缴费说明。 */
import type { Component } from 'vue'

export interface RailItem {
  key: string
  label: string
  hint: string
  icon: Component
  hue: string
  /** 有站内路由时直接跳转；没有则回抛 select 由父组件处理（如弹层） */
  to?: string
}

defineProps<{ items: RailItem[] }>()
const emit = defineEmits<{ (e: 'select', item: RailItem): void }>()
</script>

<template>
  <section class="px-4">
    <div class="card px-3.5 py-3">
      <div class="flex items-center justify-between">
        <h3 class="text-[12.5px] font-semibold text-ink-900">校园服务</h3>
        <span class="text-xs text-muted-500">报到期间以现场指引为准</span>
      </div>

      <div class="no-scrollbar -mx-1 mt-2.5 flex gap-1 overflow-x-auto px-1">
        <template v-for="item in items" :key="item.key">
          <RouterLink
            v-if="item.to"
            :to="item.to"
            class="tap flex w-[68px] shrink-0 flex-col items-center gap-1 py-1"
          >
            <span
              class="grid h-10 w-10 place-items-center rounded-full text-white"
              :style="{ background: `linear-gradient(145deg, ${item.hue}, ${item.hue}b3)` }"
            >
              <component :is="item.icon" class="h-[17px] w-[17px]" :stroke-width="2" />
            </span>
            <span class="text-[10.5px] text-ink-800">{{ item.label }}</span>
          </RouterLink>

          <button
            v-else
            type="button"
            class="tap flex w-[68px] shrink-0 flex-col items-center gap-1 py-1"
            @click="emit('select', item)"
          >
            <span
              class="grid h-10 w-10 place-items-center rounded-full text-white"
              :style="{ background: `linear-gradient(145deg, ${item.hue}, ${item.hue}b3)` }"
            >
              <component :is="item.icon" class="h-[17px] w-[17px]" :stroke-width="2" />
            </span>
            <span class="text-[10.5px] text-ink-800">{{ item.label }}</span>
          </button>
        </template>
      </div>
    </div>
  </section>
</template>
