<script setup lang="ts">
/** 4×2 金刚区：8 个业务入口，主入口用校色，其余用辅助色相拉开区分度。 */
import type { Component } from 'vue'

export interface ServiceItem {
  key: string
  label: string
  icon: Component
  to: string
  /** 角标文案，如「必办」「2」 */
  badge?: string
  /** 主入口用校色 */
  primary?: boolean
  /** 辅助色相（hex），primary 为 true 时忽略 */
  hue?: string
}

defineProps<{ items: ServiceItem[] }>()
</script>

<template>
  <section class="grid grid-cols-4 gap-x-1 gap-y-3.5 px-4">
    <button
      v-for="(item, index) in items"
      :key="item.key"
      class="tap group flex flex-col items-center gap-1.5"
      :style="{ animation: `fade-up 420ms cubic-bezier(.215,.61,.355,1) ${index * 40}ms both` }"
      @click="$router.push(item.to)"
    >
      <span class="relative">
        <span
          class="grid h-11 w-11 place-items-center rounded-[15px] text-white transition-transform duration-200 group-active:scale-90"
          :style="{
            background: item.primary
              ? 'linear-gradient(145deg, rgb(var(--brand-400)), rgb(var(--brand-600)))'
              : `linear-gradient(145deg, ${item.hue}, ${item.hue}cc)`,
            boxShadow: `0 6px 14px -8px ${item.primary ? 'rgb(var(--brand-600))' : item.hue}`,
          }"
        >
          <component :is="item.icon" class="h-[19px] w-[19px]" :stroke-width="2" />
        </span>
        <span
          v-if="item.badge"
          class="absolute -right-2 -top-1 rounded-full bg-[#E5484D] px-1 text-[9px] font-semibold leading-[15px] text-white tnum"
        >
          {{ item.badge }}
        </span>
      </span>
      <span class="text-[11.5px] leading-none text-ink-800">{{ item.label }}</span>
    </button>
  </section>
</template>
