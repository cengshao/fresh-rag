<script setup lang="ts">
import { computed } from 'vue'
import { useRoute } from 'vue-router'
import { House, ListChecks, Map as MapIcon, UserRound } from 'lucide-vue-next'

const route = useRoute()

const tabs = [
  { name: 'home', to: '/', label: '首页', icon: House },
  { name: 'flow', to: '/flow', label: '报到', icon: ListChecks },
  { name: 'map', to: '/map', label: '地图', icon: MapIcon },
  { name: 'me', to: '/me', label: '我的', icon: UserRound },
]

const activeName = computed(() => (route.name as string) || 'home')
</script>

<template>
  <div class="app-shell flex min-h-screen flex-col">
    <main class="flex-1 pb-[74px]">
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

    <nav class="fixed bottom-0 left-1/2 z-40 w-full max-w-[480px] -translate-x-1/2 border-t border-paper-line bg-white/95 backdrop-blur safe-bottom">
      <div class="flex items-stretch">
        <RouterLink
          v-for="t in tabs"
          :key="t.name"
          :to="t.to"
          class="relative flex flex-1 flex-col items-center gap-0.5 pb-2 pt-2.5 transition-colors"
          :class="activeName === t.name ? 'text-brand-500' : 'text-muted-400'"
        >
          <span v-if="activeName === t.name" class="absolute top-0 h-[2.5px] w-7 rounded-b-full bg-brand-500" />
          <component :is="t.icon" class="h-[21px] w-[21px]" :stroke-width="activeName === t.name ? 2.2 : 1.8" />
          <span class="text-[10px] font-medium">{{ t.label }}</span>
        </RouterLink>
      </div>
    </nav>
  </div>
</template>
