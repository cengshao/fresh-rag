<script setup lang="ts">
/** AI 热门问题卡：4 个 chips，点击直达聊天并自动提问。 */
import { Sparkles } from 'lucide-vue-next'

export interface HotFaq {
  id: string
  question: string
  category: string
}

defineProps<{ items: HotFaq[] }>()
const emit = defineEmits<{ ask: [string]; more: [] }>()
</script>

<template>
  <article class="card flex h-full flex-col p-3.5">
    <div class="flex items-center gap-1.5">
      <Sparkles class="h-3.5 w-3.5 text-teal-500 i-inline" :stroke-width="2" />
      <h3 class="flex-1 text-[12.5px] font-semibold text-ink-900">大家都在问</h3>
      <button class="tap text-[10.5px] text-muted-400" @click="emit('more')">去提问</button>
    </div>

    <div class="mt-2 grid grid-cols-2 gap-1.5">
      <button
        v-for="faq in items.slice(0, 4)"
        :key="faq.id"
        class="tap rounded-lg bg-[rgb(17_17_16_/_0.028)] px-2 py-1.5 text-left"
        @click="emit('ask', faq.question)"
      >
        <span class="line-clamp-2 text-[10.5px] leading-[1.5] text-ink-800 pretty">{{ faq.question }}</span>
      </button>
      <p v-if="!items.length" class="col-span-2 py-4 text-center text-[11px] text-muted-400">
        还没有热门问题
      </p>
    </div>
  </article>
</template>
