<script setup lang="ts">
/** 当前待办大卡：主题色 8% 底，左侧图标 + 环节名 + 主按钮。 */
import { CircleAlert, ArrowRight, CheckCircle2 } from 'lucide-vue-next'

defineProps<{
  nodeName: string
  hint?: string
  rejected?: boolean
  done?: boolean
}>()

const emit = defineEmits<{ action: [] }>()
</script>

<template>
  <section class="px-4">
    <div
      class="tap flex items-center gap-3 rounded-2xl px-3.5 py-3"
      :style="{ background: 'rgb(var(--brand-500) / 0.07)' }"
      @click="emit('action')"
    >
      <span
        class="grid h-9 w-9 shrink-0 place-items-center rounded-xl text-white"
        :style="{
          background: done
            ? 'linear-gradient(145deg, #34D399, #059669)'
            : rejected
              ? 'linear-gradient(145deg, #F87171, #DC2626)'
              : 'linear-gradient(145deg, rgb(var(--brand-400)), rgb(var(--brand-600)))',
        }"
      >
        <CheckCircle2 v-if="done" class="h-[18px] w-[18px]" :stroke-width="2.2" />
        <CircleAlert v-else-if="rejected" class="h-[18px] w-[18px]" :stroke-width="2.2" />
        <ArrowRight v-else class="h-[18px] w-[18px]" :stroke-width="2.2" />
      </span>

      <div class="min-w-0 flex-1">
        <p class="truncate text-[12.5px] font-semibold text-ink-900">
          {{ done ? '报到流程已全部完成' : nodeName }}
        </p>
        <p class="mt-0.5 truncate text-[10.5px] text-muted-500 pretty">
          {{ hint || (done ? '可在「我的」查看报到单与材料' : '预计几分钟完成，可随时中断继续') }}
        </p>
      </div>

      <span
        v-if="!done"
        class="shrink-0 rounded-full px-2.5 py-1 text-[11px] font-medium text-white"
        style="background: rgb(var(--brand-500))"
      >
        去办理
      </span>
    </div>
  </section>
</template>
