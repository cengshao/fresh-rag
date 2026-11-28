<script setup lang="ts">
/**
 * 历史会话抽屉：把「关掉页面就失忆」补上。
 * 数据来自 GET /student/chat/sessions，点击载入该会话消息。
 */
import { ref } from 'vue'
import { MessageSquare, Plus, Trash2, X } from 'lucide-vue-next'
import { relativeTime } from '@/lib/format'
import type { ChatSessionBrief } from '@/lib/types'

defineProps<{
  open: boolean
  sessions: ChatSessionBrief[]
  currentId: string
  loading: boolean
}>()
const emit = defineEmits<{
  (e: 'close'): void
  (e: 'open-session', session: ChatSessionBrief): void
  (e: 'remove-session', session: ChatSessionBrief): void
  (e: 'new-chat'): void
}>()

// 两步确认：第一下进入确认态，3 秒内没有再点就自熄，避免误删
const pendingDelete = ref('')
let timer = 0

function askRemove(session: ChatSessionBrief): void {
  if (pendingDelete.value !== session.id) {
    pendingDelete.value = session.id
    window.clearTimeout(timer)
    timer = window.setTimeout(() => {
      if (pendingDelete.value === session.id) pendingDelete.value = ''
    }, 3000)
    return
  }
  pendingDelete.value = ''
  window.clearTimeout(timer)
  emit('remove-session', session)
}
</script>

<template>
  <Teleport to="body">
    <Transition
      enter-active-class="transition duration-250 ease-out"
      enter-from-class="opacity-0"
      leave-active-class="transition duration-150 ease-in"
      leave-to-class="opacity-0"
    >
      <div v-if="open" class="fixed inset-0 z-50 flex items-end justify-center">
        <div class="absolute inset-0 bg-ink-950/45 backdrop-blur-[2px]" @click="emit('close')" />
        <section
          class="relative flex max-h-[72vh] w-full max-w-[480px] animate-fade-up flex-col rounded-t-3xl bg-white"
          style="padding-bottom: calc(0.75rem + env(safe-area-inset-bottom))"
          role="dialog"
          aria-modal="true"
          aria-label="历史对话"
        >
          <header class="flex items-center gap-2 px-5 pt-4">
            <h3 class="flex-1 text-lg font-semibold text-ink-900">历史对话</h3>
            <button
              class="tap flex items-center gap-1 rounded-full bg-[rgb(17_17_16_/_0.05)] px-2.5 py-1.5 text-xs font-medium text-ink-800"
              @click="emit('new-chat')"
            >
              <Plus class="h-3.5 w-3.5" :stroke-width="2.2" />新对话
            </button>
            <button class="rounded-lg p-1.5 text-muted-400 active:bg-ink-900/5" @click="emit('close')">
              <X class="h-4 w-4" />
            </button>
          </header>

          <div class="min-h-0 flex-1 overflow-y-auto px-3 pt-2">
            <p v-if="loading" class="py-8 text-center text-xs text-muted-500">正在加载…</p>
            <p v-else-if="!sessions.length" class="py-10 text-center text-xs text-muted-500">
              还没有历史对话，问第一个问题试试。
            </p>

            <ul v-else class="space-y-0.5 pb-2">
              <li v-for="s in sessions" :key="s.id">
                <div
                  class="flex items-center gap-2 rounded-xl px-2 py-2 transition-colors"
                  :class="s.id === currentId ? 'bg-brand-50' : 'active:bg-ink-900/[0.04]'"
                >
                  <button class="flex min-w-0 flex-1 items-center gap-2 text-left" @click="emit('open-session', s)">
                    <MessageSquare
                      class="h-3.5 w-3.5 shrink-0 i-inline"
                      :class="s.id === currentId ? 'text-brand-600' : 'text-muted-400'"
                    />
                    <span class="min-w-0 flex-1">
                      <span class="block truncate text-sm" :class="s.id === currentId ? 'text-brand-700' : 'text-ink-800'">
                        {{ s.title || '未命名对话' }}
                      </span>
                      <span class="num mt-0.5 block text-2xs text-muted-400">
                        {{ relativeTime(s.created_at) }} · {{ s.message_count }} 条
                      </span>
                    </span>
                  </button>
                  <button
                    class="tap grid h-8 shrink-0 place-items-center rounded-md px-1.5 text-2xs"
                    :class="pendingDelete === s.id ? 'bg-red-50 px-2 text-red-600' : 'text-muted-400'"
                    :aria-label="pendingDelete === s.id ? '确认删除该对话' : '删除该对话'"
                    @click="askRemove(s)"
                  >
                    {{ pendingDelete === s.id ? '确认删除' : '' }}
                    <Trash2 v-if="pendingDelete !== s.id" class="h-3.5 w-3.5" />
                  </button>
                </div>
              </li>
            </ul>
          </div>
        </section>
      </div>
    </Transition>
  </Teleport>
</template>
