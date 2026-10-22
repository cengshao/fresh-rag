<script setup lang="ts">
/** 生活服务横滑卡：食堂、校医院、热线、地图导航。 */
import type { Component } from 'vue'

export interface RailItem {
  key: string
  label: string
  hint: string
  icon: Component
  hue: string
  to?: string
  href?: string
}

defineProps<{ items: RailItem[] }>()

function open(item: RailItem): void {
  if (item.href) window.location.href = item.href
}
</script>

<template>
  <section class="px-4">
    <div class="card px-3.5 py-3">
      <div class="flex items-center justify-between">
        <h3 class="text-[12.5px] font-semibold text-ink-900">校园服务</h3>
        <span class="text-[10px] text-muted-400">报到期间以现场指引为准</span>
      </div>

      <div class="no-scrollbar -mx-1 mt-2.5 flex gap-1 overflow-x-auto px-1">
        <RouterLink
          v-for="item in items.filter((i) => i.to)"
          :key="item.key"
          :to="item.to!"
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

        <a
          v-for="item in items.filter((i) => i.href)"
          :key="item.key"
          :href="item.href"
          class="tap flex w-[68px] shrink-0 flex-col items-center gap-1 py-1"
          @click.prevent="open(item)"
        >
          <span
            class="grid h-10 w-10 place-items-center rounded-full text-white"
            :style="{ background: `linear-gradient(145deg, ${item.hue}, ${item.hue}b3)` }"
          >
            <component :is="item.icon" class="h-[17px] w-[17px]" :stroke-width="2" />
          </span>
          <span class="text-[10.5px] text-ink-800">{{ item.label }}</span>
        </a>
      </div>
    </div>
  </section>
</template>
