<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { useRoute } from 'vue-router'
import { House, ListChecks, Sparkles, UserRound, Bell } from 'lucide-vue-next'
import { api } from '@/lib/api'

const route = useRoute()

/** 五项等分：中间位是占位容器，AI 按钮绝对定位溢出栏面，避免被 flex 压扁 */
const leftTabs = [
  { name: 'home', to: '/', label: '首页', icon: House },
  { name: 'flow', to: '/flow', label: '报到', icon: ListChecks },
]
const rightTabs = [
  { name: 'messages', to: '/messages', label: '消息', icon: Bell },
  { name: 'me', to: '/me', label: '我的', icon: UserRound },
]

const activeName = computed(() => (route.name as string) || 'home')
const unread = ref(0)

async function loadUnread(): Promise<void> {
  try {
    const data = await api.get<{ count: number }>('/student/messages/unread')
    unread.value = data.count ?? 0
  } catch (err) {
    console.error('[layout] 未读数读取失败', err)
  }
}

onMounted(loadUnread)

defineExpose({ loadUnread })
</script>

<template>
  <div class="app-shell flex min-h-screen flex-col">
    <!-- 凸起 AI 按钮需要溢出栏面，因此 main 不裁剪、下边距留出 86px -->
    <main class="flex-1 pb-[108px]">
      <RouterView v-slot="{ Component }">
        <Transition
          enter-active-class="transition duration-250 ease-out"
          enter-from-class="opacity-0 translate-y-1.5"
          mode="out-in"
        >
          <component :is="Component" />
        </Transition>
      </RouterView>
    </main>

    <nav
      class="fixed bottom-0 left-1/2 z-40 w-full max-w-[480px] -translate-x-1/2 bg-paper-soft/95 backdrop-blur"
      style="box-shadow: 0 -1px 0 rgba(17, 17, 16, 0.045), 0 -12px 28px -22px rgba(17, 17, 16, 0.3)"
    >
      <div class="flex items-stretch safe-bottom">
        <RouterLink
          v-for="t in leftTabs"
          :key="t.name"
          :to="t.to"
          class="relative flex flex-1 flex-col items-center gap-0.5 pb-1.5 pt-2.5 transition-colors"
          :class="activeName === t.name ? 'text-brand-500' : 'text-muted-400'"
        >
          <span
            v-if="activeName === t.name"
            class="absolute top-0 h-[2.5px] w-7 rounded-b-full bg-brand-500"
          />
          <component :is="t.icon" class="h-[21px] w-[21px]" :stroke-width="activeName === t.name ? 2.2 : 1.8" />
          <span class="text-[10px] font-medium">{{ t.label }}</span>
        </RouterLink>

        <!-- 中间 AI：占位 + 溢出按钮；文字与其它 Tab 基线对齐 -->
        <div class="relative flex flex-1 flex-col items-center justify-end pb-1.5 pt-2.5">
          <RouterLink
            to="/chat"
            aria-label="AI 助手"
            class="absolute left-1/2 top-0 -translate-x-1/2 -translate-y-[38%]"
          >
            <span
              class="grid h-[52px] w-[52px] place-items-center rounded-full text-white ring-[3px] ring-paper-soft transition-transform duration-200 active:scale-90"
              style="
                background: linear-gradient(145deg, rgb(var(--brand-400)) 0%, rgb(var(--brand-500)) 48%, rgb(var(--brand-700)) 100%);
                animation: breathe 4s ease-in-out infinite;
              "
            >
              <Sparkles class="h-[21px] w-[21px]" :stroke-width="2.1" />
            </span>
          </RouterLink>
          <span class="h-[21px] w-[21px]" aria-hidden="true" />
          <span
            class="mt-0.5 text-[10px] font-medium"
            :class="activeName === 'chat' ? 'text-brand-500' : 'text-muted-400'"
          >
            AI
          </span>
        </div>

        <RouterLink
          v-for="t in rightTabs"
          :key="t.name"
          :to="t.to"
          class="relative flex flex-1 flex-col items-center gap-0.5 pb-1.5 pt-2.5 transition-colors"
          :class="activeName === t.name ? 'text-brand-500' : 'text-muted-400'"
        >
          <span
            v-if="activeName === t.name"
            class="absolute top-0 h-[2.5px] w-7 rounded-b-full bg-brand-500"
          />
          <span class="relative">
            <component :is="t.icon" class="h-[21px] w-[21px]" :stroke-width="activeName === t.name ? 2.2 : 1.8" />
            <span
              v-if="t.name === 'messages' && unread > 0"
              class="absolute -right-2 -top-1 grid h-4 min-w-4 place-items-center rounded-full bg-[#E5484D] px-1 text-[9px] font-semibold text-white tnum"
            >
              {{ unread > 99 ? '99+' : unread }}
            </span>
          </span>
          <span class="text-[10px] font-medium">{{ t.label }}</span>
        </RouterLink>
      </div>
    </nav>
  </div>
</template>
