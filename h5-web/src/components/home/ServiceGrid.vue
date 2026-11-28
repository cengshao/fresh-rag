<script setup lang="ts">
/**
 * 4×2 金刚区：8 个业务入口。
 * 配色规则：只有主入口用校色实底，其余统一中性浅底 + ink 图标。
 * 颜色在这里只表示「优先级」，不表示「业务类别」——8 格 8 色会让所有入口看起来同等重要，
 * 反而没有层级；真实产品（美团、支付宝）的金刚区都是同色系或单色，靠图标形状区分功能。
 */
import type { Component } from 'vue'

export interface ServiceItem {
  key: string
  label: string
  icon: Component
  to: string
  /** 角标文案，如「必办」「2」 */
  badge?: string
  /** 主入口：校色实底 + 白图标。一屏只允许一个，否则等于没有主入口 */
  primary?: boolean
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
          class="grid h-11 w-11 place-items-center rounded-[15px] transition duration-200 group-active:scale-90"
          :class="
            item.primary
              ? 'bg-brand-500 text-white shadow-float group-active:bg-brand-600'
              : 'bg-ink-900/[0.05] text-brand-600 group-active:bg-ink-900/[0.09]'
          "
        >
          <component :is="item.icon" class="h-[19px] w-[19px]" :stroke-width="2" />
        </span>
        <span
          v-if="item.badge"
          class="absolute -right-2 -top-1 rounded-full bg-[#E5484D] px-1 text-2xs font-semibold leading-[15px] text-white tnum"
        >
          {{ item.badge }}
        </span>
      </span>
      <span class="text-xs leading-none text-ink-800">{{ item.label }}</span>
    </button>
  </section>
</template>
