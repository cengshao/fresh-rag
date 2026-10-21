<script setup lang="ts">
import { nextTick, onMounted, onBeforeUnmount, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import {
  ArrowLeft, BookOpen, ChevronDown, Phone, Send, Sparkles, Square, ThumbsDown, ThumbsUp,
} from 'lucide-vue-next'
import { api, streamChat } from '@/lib/api'
import { pushToast } from '@/lib/store'
import type { ChatBubble, ChatCitation } from '@/lib/types'

const route = useRoute()
const router = useRouter()

const bubbles = ref<ChatBubble[]>([])
const input = ref('')
const sending = ref(false)
const sessionId = ref<string>(sessionStorage.getItem('fresh_chat_session') || '')
const scrollBox = ref<HTMLElement | null>(null)
const expanded = ref<Record<string, boolean>>({})
let controller: AbortController | null = null

const presets = [
  '报到需要带哪些材料？',
  '宿舍可以调换吗？',
  '学费怎么交？',
  '家长车辆能进校吗？',
  '绿色通道怎么申请？',
]

function scrollToBottom(): void {
  nextTick(() => {
    const el = scrollBox.value
    if (el) el.scrollTop = el.scrollHeight
  })
}

function push(bubble: ChatBubble): ChatBubble {
  bubbles.value.push(bubble)
  scrollToBottom()
  return bubbles.value[bubbles.value.length - 1]
}

async function send(text?: string): Promise<void> {
  const question = (text ?? input.value).trim()
  if (!question || sending.value) return
  input.value = ''
  sending.value = true
  push({ id: `u-${Date.now()}`, role: 'user', content: question })
  const answer = push({
    id: `a-${Date.now()}`,
    role: 'assistant',
    content: '',
    streaming: true,
  })

  controller = new AbortController()
  await streamChat(
    { question, session_id: sessionId.value || undefined },
    {
      onMeta: (meta) => {
        if (meta.session_id) {
          sessionId.value = String(meta.session_id)
          sessionStorage.setItem('fresh_chat_session', sessionId.value)
        }
        answer.citations = (meta.citations as ChatCitation[]) || []
        answer.actions = (meta.actions as ChatBubble['actions']) || []
        answer.suggestions = (meta.suggestions as ChatBubble['suggestions']) || []
        answer.id = String(meta.session_id || answer.id)
        scrollToBottom()
      },
      onDelta: (piece) => {
        answer.content += piece
        scrollToBottom()
      },
      onDone: (done) => {
        answer.streaming = false
        answer.isFallback = Boolean(done.is_fallback)
        answer.messageId = done.message_id ? String(done.message_id) : undefined
        scrollToBottom()
      },
      onError: (message) => {
        answer.streaming = false
        answer.content = answer.content || message
        scrollToBottom()
      },
    },
    controller.signal,
  )
  sending.value = false
  controller = null
}

function stop(): void {
  controller?.abort()
  sending.value = false
  const last = bubbles.value[bubbles.value.length - 1]
  if (last && last.streaming) {
    last.streaming = false
    last.content += '\n\n（已停止生成）'
  }
}

async function feedback(bubble: ChatBubble, value: 1 | -1): Promise<void> {
  if (!bubble.messageId) return
  try {
    await api.post(`/student/chat/messages/${bubble.messageId}/feedback`, { feedback: value })
    bubble.feedback = value
    pushToast('感谢反馈', value === 1 ? '已标记为有帮助' : '我们会继续优化', 'success')
  } catch (err) {
    console.error('[chat] 反馈失败', err)
  }
}

function toggleCite(id: string): void {
  expanded.value[id] = !expanded.value[id]
}

onMounted(() => {
  const q = route.query.q as string | undefined
  if (q) void send(q)
})

onBeforeUnmount(() => {
  controller?.abort()
})
</script>

<template>
  <div class="flex min-h-screen flex-col bg-paper">
    <header class="sticky top-0 z-20 flex items-center gap-2 border-b border-paper-line bg-white/95 px-4 py-3 backdrop-blur">
      <button class="rounded-lg p-1.5 text-ink-800" @click="router.back()">
        <ArrowLeft class="h-5 w-5" />
      </button>
      <div class="flex min-w-0 flex-1 items-center gap-2">
        <div class="relative grid h-8 w-8 place-items-center rounded-full bg-gradient-to-br from-brand-500 to-teal-500">
          <Sparkles class="h-4 w-4 text-white" />
          <span class="absolute -bottom-0.5 -right-0.5 h-2.5 w-2.5 rounded-full border-2 border-white bg-emerald-500" />
        </div>
        <div class="min-w-0">
          <p class="truncate text-[14px] font-semibold text-ink-900">迎新智能助手</p>
          <p class="text-[10px] text-muted-400">基于学校知识库 · 回答附来源</p>
        </div>
      </div>
      <a class="flex shrink-0 items-center gap-1 rounded-lg bg-paper-soft px-2 py-1.5 text-[10px] text-muted-500" href="tel:02588880123">
        <Phone class="h-3 w-3" /> 热线
      </a>
    </header>

    <!-- 消息区 -->
    <div ref="scrollBox" class="flex-1 space-y-4 overflow-y-auto px-4 py-4 pb-32">
      <div v-if="!bubbles.length" class="pt-6">
        <div class="card p-5 text-center">
          <div class="mx-auto grid h-12 w-12 place-items-center rounded-2xl bg-gradient-to-br from-brand-500 to-teal-500">
            <Sparkles class="h-5 w-5 text-white" />
          </div>
          <p class="mt-3 text-[15px] font-semibold text-ink-900">有什么可以帮你？</p>
          <p class="mt-1 text-[11.5px] leading-relaxed text-muted-500">
            报到材料、宿舍安排、缴费方式、接站交通……我都能基于学校官方资料回答，并告诉你出处。
          </p>
        </div>

        <div class="mt-4 space-y-2">
          <p class="px-1 text-[11px] font-medium text-muted-400">你可以这样问</p>
          <button
            v-for="p in presets"
            :key="p"
            class="card tap flex w-full items-center gap-2 px-4 py-3 text-left"
            @click="send(p)"
          >
            <span class="grid h-6 w-6 shrink-0 place-items-center rounded-full bg-brand-50 text-[10px] text-brand-600">Q</span>
            <span class="min-w-0 flex-1 text-[12.5px] text-ink-800">{{ p }}</span>
          </button>
        </div>
      </div>

      <template v-for="b in bubbles" :key="b.id">
        <!-- 用户 -->
        <div v-if="b.role === 'user'" class="flex justify-end">
          <div class="max-w-[80%] rounded-2xl rounded-tr-md bg-brand-500 px-3.5 py-2.5 text-[13px] leading-relaxed text-white shadow-float">
            {{ b.content }}
          </div>
        </div>

        <!-- 助手 -->
        <div v-else class="flex gap-2">
          <div class="grid h-7 w-7 shrink-0 place-items-center rounded-full bg-gradient-to-br from-brand-500 to-teal-500">
            <Sparkles class="h-3.5 w-3.5 text-white" />
          </div>
          <div class="min-w-0 flex-1">
            <div class="rounded-2xl rounded-tl-md bg-white px-3.5 py-3 shadow-card">
              <p class="whitespace-pre-wrap text-[13px] leading-[1.75] text-ink-800">
                {{ b.content }}<span v-if="b.streaming" class="ml-0.5 inline-block h-3.5 w-[2px] animate-blink bg-brand-500 align-middle" />
              </p>

              <div v-if="b.streaming && !b.content" class="flex items-center gap-1.5 py-1 text-[11px] text-muted-400">
                <span class="h-1.5 w-1.5 animate-pulse rounded-full bg-brand-400" />
                正在检索学校资料…
              </div>

              <!-- 引用 -->
              <div v-if="b.citations && b.citations.length" class="mt-2.5 border-t border-paper-line pt-2">
                <button class="flex w-full items-center justify-between text-left" @click="toggleCite(b.id)">
                  <span class="flex items-center gap-1 text-[10.5px] font-medium text-brand-600">
                    <BookOpen class="h-3 w-3" /> {{ b.citations.length }} 条来源
                  </span>
                  <ChevronDown class="h-3 w-3 text-muted-400 transition-transform" :class="expanded[b.id] ? 'rotate-180' : ''" />
                </button>
                <div v-if="expanded[b.id]" class="mt-1.5 space-y-1.5">
                  <div v-for="c in b.citations" :key="c.index" class="rounded-lg bg-paper-soft px-2.5 py-2">
                    <p class="text-[10.5px] font-medium text-ink-800">
                      <span class="num mr-1 text-brand-600">[{{ c.index }}]</span>{{ c.document_title }}
                      <span v-if="c.page_no" class="text-muted-400">· 第 {{ c.page_no }} 页</span>
                    </p>
                    <p class="mt-0.5 line-clamp-2 text-[10.5px] leading-relaxed text-muted-500">{{ c.snippet }}</p>
                  </div>
                </div>
              </div>

              <!-- 可点击办理 -->
              <div v-if="b.actions && b.actions.length" class="mt-2.5 flex flex-wrap gap-2">
                <button
                  v-for="a in b.actions"
                  :key="a.type"
                  class="rounded-lg border border-brand-200 bg-brand-50/70 px-2.5 py-1.5 text-[11px] font-medium text-brand-600 active:scale-[0.98]"
                  @click="router.push(a.path)"
                >
                  {{ a.label }} →
                </button>
              </div>

              <!-- 兜底建议 -->
              <div v-if="b.suggestions && b.suggestions.length" class="mt-2.5 rounded-lg bg-amber-50/70 px-2.5 py-2">
                <p class="text-[10px] font-medium text-amber-700">相关问题</p>
                <button
                  v-for="s in b.suggestions"
                  :key="s.id"
                  class="mt-1 block w-full text-left text-[10.5px] leading-relaxed text-muted-600"
                  @click="send(s.question)"
                >
                  · {{ s.question }}
                </button>
              </div>
            </div>

            <div v-if="!b.streaming && b.messageId" class="mt-1.5 flex items-center gap-1 pl-1">
              <button
                class="flex items-center gap-1 rounded-md px-1.5 py-0.5 text-[10px] transition"
                :class="b.feedback === 1 ? 'text-emerald-600' : 'text-muted-400'"
                @click="feedback(b, 1)"
              >
                <ThumbsUp class="h-3 w-3" /> 有帮助
              </button>
              <button
                class="flex items-center gap-1 rounded-md px-1.5 py-0.5 text-[10px] transition"
                :class="b.feedback === -1 ? 'text-red-500' : 'text-muted-400'"
                @click="feedback(b, -1)"
              >
                <ThumbsDown class="h-3 w-3" /> 不准确
              </button>
            </div>
          </div>
        </div>
      </template>
    </div>

    <!-- 输入区 -->
    <footer class="fixed bottom-0 left-1/2 z-30 w-full max-w-[480px] -translate-x-1/2 border-t border-paper-line bg-white/95 px-3 py-2.5 backdrop-blur safe-bottom">
      <div class="flex items-end gap-2">
        <textarea
          v-model="input"
          rows="1"
          class="field max-h-24 min-h-[42px] flex-1 resize-none py-2.5 text-[13px]"
          placeholder="问问报到材料、宿舍、缴费…"
          @keydown.enter.exact.prevent="send()"
        />
        <button
          v-if="sending"
          class="tap grid h-[42px] w-[42px] shrink-0 place-items-center rounded-xl bg-ink-900 text-white"
          @click="stop"
        >
          <Square class="h-4 w-4" />
        </button>
        <button
          v-else
          class="tap grid h-[42px] w-[42px] shrink-0 place-items-center rounded-xl bg-brand-500 text-white shadow-float disabled:opacity-40"
          :disabled="!input.trim()"
          @click="send()"
        >
          <Send class="h-4 w-4" />
        </button>
      </div>
      <p class="mt-1.5 text-center text-[9.5px] text-muted-400">
        回答由 AI 依据学校资料生成，重要事项请以官方通知为准
      </p>
    </footer>
  </div>
</template>
