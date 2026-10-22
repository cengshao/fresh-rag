<script setup lang="ts">
/** 顶部定位栏：学校/校区 + 消息（红点）+ 报到码。 */
import { Bell, QrCode, MapPin } from 'lucide-vue-next'
import { useRouter } from 'vue-router'

defineProps<{
  schoolName: string
  campusName?: string
  unread?: number
}>()

const router = useRouter()
</script>

<template>
  <header class="flex items-center gap-2 px-4 pb-1 pt-3">
    <MapPin class="h-[15px] w-[15px] shrink-0 text-brand-500 i-inline" :stroke-width="2.2" />
    <div class="min-w-0 flex-1">
      <p class="truncate text-[13.5px] font-medium text-ink-900">
        {{ schoolName }}
        <span v-if="campusName" class="text-[11.5px] font-normal text-muted-400">· {{ campusName }}</span>
      </p>
    </div>

    <button
      class="tap relative grid h-9 w-9 place-items-center rounded-full bg-[rgb(17_17_16_/_0.035)] text-ink-800"
      aria-label="消息中心"
      @click="router.push('/messages')"
    >
      <Bell class="h-[17px] w-[17px]" :stroke-width="1.9" />
      <span
        v-if="unread"
        class="absolute right-1.5 top-1.5 h-[15px] min-w-[15px] rounded-full bg-[#E5484D] px-[3px] text-center text-[9px] font-semibold leading-[15px] text-white tnum"
      >
        {{ unread > 99 ? '99+' : unread }}
      </span>
    </button>

    <button
      class="tap grid h-9 w-9 place-items-center rounded-full bg-[rgb(17_17_16_/_0.035)] text-ink-800"
      aria-label="电子报到单"
      @click="router.push('/checkin-code')"
    >
      <QrCode class="h-[17px] w-[17px]" :stroke-width="1.9" />
    </button>
  </header>
</template>
