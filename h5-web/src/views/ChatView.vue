<script setup lang="ts">
/**
 * AI 助手：搜索优先的问答页。
 * - 顶部吸顶搜索胶囊（与首页同款）
 * - 空态按分类展示快捷问题（数据来自本校 FAQ，不硬编码）
 * - 回答卡片化：正文 + 引用折叠 + 可办理动作 + 降级提示
 * - 流式逐字：90ms 从 blur(6px) 到清晰，相邻字错开 30ms
 * - 会话存 localStorage 并可翻历史：关掉页面回来还在，避免重复提问
 */
import { computed, nextTick, onBeforeUnmount, onMounted, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import {
  BookOpen, ChevronDown, CloudOff, Copy, Check, History, Plus, Send, Sparkles, Square,
  ThumbsDown, ThumbsUp,
} from 'lucide-vue-next'
import SearchPill from '@/components/home/SearchPill.vue'
import SessionDrawer from '@/components/chat/SessionDrawer.vue'
import { api, streamChat } from '@/lib/api'
import { pushToast } from '@/lib/store'
import { track } from '@/lib/telemetry'
import type {
  ChatBubble, ChatCitation, ChatDegraded, ChatMessageRecord, ChatSessionBrief,
} from '@/lib/types'

interface PresetGroup {
  key: string
  label: string
  questions: string[]
}

const SESSION_KEY = 'fresh_chat_session'
const RECENT_KEY = 'fresh_chat_recent'

/** 老版本把会话 id 存在 sessionStorage，这里一次性迁到 localStorage，升级后不丢上下文 */
function readStored(key: string): string {
  try {
    const local = localStorage.getItem(key)
    if (local) return local
    const legacy = sessionStorage.getItem(key)
    if (legacy) {
      localStorage.setItem(key, legacy)
      sessionStorage.removeItem(key)
      return legacy
    }
  } catch {
    // 隐私模式下 localStorage 抛错，退化为「不记住」，不影响问答
  }
  return ''
}

const route = useRoute()
const router = useRouter()

const bubbles = ref<ChatBubble[]>([])
const input = ref('')
const sending = ref(false)
const sessionId = ref<string>(readStored(SESSION_KEY))
const scrollBox = ref<HTMLElement | null>(null)
const expanded = ref<Record<string, boolean>>({})
const copied = ref('')
const groups = ref<PresetGroup[]>([])
const recent = ref<string[]>(JSON.parse(readStored(RECENT_KEY) || '[]'))
const drawerOpen = ref(false)
const sessions = ref<ChatSessionBrief[]>([])
const sessionLoading = ref(false)
let controller: AbortController | null = null

const hasChat = computed(() => bubbles.value.length > 0)

function persistSession(id: string): void {
  sessionId.value = id
  try {
    if (id) localStorage.setItem(SESSION_KEY, id)
    else localStorage.removeItem(SESSION_KEY)
  } catch {
    // 忽略：存不下不影响当前会话
  }
}

function scrollToBottom(): void {
  nextTick(() => {
    const el = scrollBox.value
    if (el) el.scrollTop = el.scrollHeight
  })
}

/** 流式文本拆分：已输出部分保持静态，新到的字符逐字入场 */
function chars(bubble: ChatBubble): { text: string; index: number }[] {
  return bubble.content.split('').map((text, index) => ({ text, index }))
}

async function loadPresets(): Promise<void> {
  try {
    groups.value = await api.get<PresetGroup[]>('/student/chat/presets')
  } catch (err) {
    console.error('[chat] 快捷问题读取失败', err)
  }
}

function rememberRecent(question: string): void {
  recent.value = [question, ...recent.value.filter((q) => q !== question)].slice(0, 5)
  try {
    localStorage.setItem(RECENT_KEY, JSON.stringify(recent.value))
  } catch {
    // 忽略：记不住「最近问过」不影响提问
  }
}

async function send(text?: string): Promise<void> {
  const question = (text ?? input.value).trim()
  if (!question || sending.value) return
  if (question.length > 500) {
    pushToast('问题太长了', '单次提问请控制在 500 字以内', 'error')
    return
  }
  input.value = ''
  sending.value = true
  rememberRecent(question)

  bubbles.value.push({ id: `u-${Date.now()}`, role: 'user', content: question })
  const answer: ChatBubble = { id: `a-${Date.now()}`, role: 'assistant', content: '', streaming: true }
  bubbles.value.push(answer)
  scrollToBottom()

  controller = new AbortController()
  try {
    await streamChat(
    { question, session_id: sessionId.value || undefined },
    {
      onMeta: (meta) => {
        if (meta.session_id) persistSession(String(meta.session_id))
        answer.citations = (meta.citations as ChatCitation[]) || []
        answer.actions = (meta.actions as ChatBubble['actions']) || []
        answer.suggestions = (meta.suggestions as ChatBubble['suggestions']) || []
        const degraded = meta.degraded as ChatDegraded | undefined
        if (degraded?.degraded) {
          answer.degraded = degraded
          // 降级是「静默变傻」的根源：记一条事件，方便现场用控制台核对
          track('chat_degraded', {
            reason: degraded.reason,
            provider: degraded.provider,
            question: question.slice(0, 40),
            session_id: sessionId.value,
          })
        }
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
  } catch (err) {
    // 读取流时断网会抛错，这里必须兜底，否则 sending 永远为 true，输入框卡在「停止」
    answer.streaming = false
    answer.content = answer.content || '生成中断，请检查网络后重试'
    pushToast('回答生成中断', err instanceof Error ? err.message : '请检查网络后重试', 'error')
  } finally {
    sending.value = false
    controller = null
  }
}

function stop(): void {
  controller?.abort()
  sending.value = false
  const last = bubbles.value[bubbles.value.length - 1]
  if (last?.streaming) {
    last.streaming = false
    last.content += '\n\n（已停止生成）'
  }
}

function resetChat(): void {
  controller?.abort()
  bubbles.value = []
  expanded.value = {}
  persistSession('')
  drawerOpen.value = false
}

/** 后端消息记录 → 气泡：字段名与前端不一致，映射只放在这一处 */
function toBubbles(rows: ChatMessageRecord[]): ChatBubble[] {
  return rows.map((m) => ({
    id: m.id,
    role: m.role,
    content: m.content,
    citations: m.citations || [],
    isFallback: m.is_fallback,
    messageId: m.role === 'assistant' ? m.id : undefined,
    feedback: m.feedback || undefined,
  }))
}

async function loadSessions(): Promise<void> {
  sessionLoading.value = true
  try {
    sessions.value = await api.get<ChatSessionBrief[]>('/student/chat/sessions')
  } catch (err) {
    console.error('[chat] 历史会话读取失败', err)
  } finally {
    sessionLoading.value = false
  }
}

async function openDrawer(): Promise<void> {
  drawerOpen.value = true
  await loadSessions()
}

async function openSession(session: ChatSessionBrief): Promise<void> {
  if (session.id === sessionId.value && bubbles.value.length) {
    drawerOpen.value = false
    return
  }
  controller?.abort()
  try {
    const rows = await api.get<ChatMessageRecord[]>(`/student/chat/sessions/${session.id}/messages`)
    bubbles.value = toBubbles(rows)
    expanded.value = {}
    persistSession(session.id)
    drawerOpen.value = false
    scrollToBottom()
  } catch (err) {
    console.error('[chat] 会话消息读取失败', err)
    // 会话可能已被删除或在别的设备上清空，清掉本地指针，避免反复 404
    persistSession('')
    sessions.value = sessions.value.filter((s) => s.id !== session.id)
    pushToast('会话已失效', '请开始新的对话', 'error')
  }
}

async function removeSession(session: ChatSessionBrief): Promise<void> {
  try {
    await api.del(`/student/chat/sessions/${session.id}`)
    sessions.value = sessions.value.filter((s) => s.id !== session.id)
    if (session.id === sessionId.value) {
      bubbles.value = []
      persistSession('')
    }
    pushToast('已删除', '该对话记录已清除', 'success')
  } catch (err) {
    console.error('[chat] 会话删除失败', err)
    pushToast('删除失败', '请稍后重试', 'error')
  }
}

/** 回到页面时恢复上次会话：这是「重复问 10 次」的直接解法 */
async function restoreLastSession(): Promise<void> {
  if (!sessionId.value) return
  try {
    const rows = await api.get<ChatMessageRecord[]>(
      `/student/chat/sessions/${sessionId.value}/messages`,
    )
    bubbles.value = toBubbles(rows)
    scrollToBottom()
  } catch (err) {
    console.error('[chat] 恢复上次会话失败', err)
    persistSession('')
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

async function copyAnswer(bubble: ChatBubble): Promise<void> {
  try {
    await navigator.clipboard.writeText(bubble.content)
    copied.value = bubble.id
    // 反馈自熄：2.5s 后自动恢复
    window.setTimeout(() => {
      if (copied.value === bubble.id) copied.value = ''
    }, 2500)
  } catch (err) {
    console.error('[chat] 复制失败', err)
  }
}

function toggleCite(id: string): void {
  expanded.value[id] = !expanded.value[id]
}

onMounted(() => {
  void loadPresets()
  const q = route.query.q as string | undefined
  if (q) {
    void send(q)
    return
  }
  // 带着上下文回来：没有新问题时先恢复上次会话
  void restoreLastSession()
})

onBeforeUnmount(() => {
  controller?.abort()
})
</script>

<template>
  <div class="flex min-h-[calc(100vh-86px)] flex-col bg-paper">
    <!-- 吸顶搜索头 -->
    <header
      class="sticky top-0 z-20 flex items-center gap-2 bg-paper/92 px-4 py-2.5 backdrop-blur"
      style="box-shadow: 0 1px 0 rgba(17, 17, 16, 0.045)"
    >
      <SearchPill class="flex-1" compact placeholder="继续问：材料、宿舍、缴费…" action-label="提问" @submit="send" />
      <button
        class="tap grid h-9 w-9 shrink-0 place-items-center rounded-full bg-[rgb(17_17_16_/_0.035)] text-ink-800"
        aria-label="历史对话"
        @click="openDrawer"
      >
        <History class="h-[17px] w-[17px]" :stroke-width="2" />
      </button>
      <button
        class="tap grid h-9 w-9 shrink-0 place-items-center rounded-full bg-[rgb(17_17_16_/_0.035)] text-ink-800"
        aria-label="新对话"
        @click="resetChat"
      >
        <Plus class="h-[17px] w-[17px]" :stroke-width="2" />
      </button>
    </header>

    <div ref="scrollBox" class="flex-1 overflow-y-auto px-4 py-3">
      <!-- 空态：分组快捷问题 -->
      <div v-if="!hasChat">
        <div
          class="relative overflow-hidden rounded-2xl px-4 py-5 text-white"
          style="background: linear-gradient(145deg, rgb(var(--brand-400)) 0%, rgb(var(--brand-600)) 78%, rgb(var(--brand-700)) 100%)"
        >
          <div class="absolute -right-6 -top-8 h-28 w-28 rounded-full bg-white/15 blur-2xl" />
          <Sparkles class="h-5 w-5" :stroke-width="2" />
          <p class="mt-2 text-base font-semibold">有什么可以帮你？</p>
          <p class="mt-1 text-xs leading-relaxed text-white/75 pretty">
            报到材料、宿舍安排、缴费方式、接站交通，都基于学校官方资料回答，并告诉你出处。
          </p>
        </div>

        <div v-for="group in groups" :key="group.key" class="mt-4">
          <p class="px-1 text-xs font-medium text-muted-400">{{ group.label }}</p>
          <div class="mt-1.5 grid grid-cols-2 gap-1.5">
            <button
              v-for="q in group.questions"
              :key="q"
              class="tap rounded-xl bg-paper-soft px-2.5 py-2 text-left shadow-card"
              @click="send(q)"
            >
              <span class="line-clamp-2 text-xs leading-[1.5] text-ink-800 pretty">{{ q }}</span>
            </button>
          </div>
        </div>

        <div v-if="recent.length" class="mt-4">
          <p class="px-1 text-xs font-medium text-muted-400">最近问过</p>
          <div class="no-scrollbar mt-1.5 flex gap-1.5 overflow-x-auto pb-1">
            <button
              v-for="q in recent"
              :key="q"
              class="tap shrink-0 rounded-full bg-[rgb(17_17_16_/_0.035)] px-2.5 py-1.5 text-xs text-ink-800"
              @click="send(q)"
            >
              {{ q }}
            </button>
          </div>
        </div>
      </div>

      <!-- 对话 -->
      <template v-for="b in bubbles" :key="b.id">
        <div v-if="b.role === 'user'" class="mt-3 flex justify-end">
          <div
            class="max-w-[80%] rounded-2xl rounded-br-md px-3.5 py-2.5 text-sm leading-relaxed text-white"
            style="background: rgb(var(--brand-500))"
          >
            {{ b.content }}
          </div>
        </div>

        <article v-else class="mt-3 rounded-2xl bg-paper-soft px-3.5 py-3 shadow-card">
          <div class="flex items-center gap-1.5">
            <span
              class="grid h-5 w-5 place-items-center rounded-full text-white"
              style="background: linear-gradient(145deg, rgb(var(--brand-400)), rgb(var(--brand-600)))"
            >
              <Sparkles class="h-3 w-3" :stroke-width="2.2" />
            </span>
            <span class="text-xs font-medium text-muted-400">AI 助手</span>
            <button
              v-if="b.content && !b.streaming"
              class="tap ml-auto flex items-center gap-0.5 text-xs text-muted-500"
              @click="copyAnswer(b)"
            >
              <Check v-if="copied === b.id" class="h-3 w-3 text-teal-600 spring-pop i-inline" />
              <Copy v-else class="h-3 w-3 i-inline" />
              {{ copied === b.id ? '已复制' : '复制' }}
            </button>
          </div>

          <p class="mt-2 whitespace-pre-wrap text-sm leading-[1.78] text-ink-800 pretty">
            <span
              v-for="c in chars(b)"
              :key="c.index"
              :class="b.streaming ? 'char-in' : ''"
              :style="b.streaming ? { animationDelay: `${(c.index % 24) * 30}ms` } : undefined"
            >{{ c.text }}</span>
            <span
              v-if="b.streaming"
              class="ml-0.5 inline-block h-3.5 w-[2px] animate-blink align-middle"
              style="background: rgb(var(--brand-500))"
            />
          </p>

          <p v-if="b.streaming && !b.content" class="mt-2 flex items-center gap-1.5 text-xs text-muted-500">
            <span class="h-1.5 w-1.5 animate-pulse rounded-full bg-brand-400" />
            正在检索学校资料…
          </p>

          <!-- 降级提示：模型不可用时链路会退回离线摘录，必须明说，否则用户只感到「变傻了」 -->
          <p
            v-if="b.degraded?.degraded && !b.streaming"
            class="mt-2 flex items-start gap-1.5 rounded-lg bg-[rgb(245_158_11_/_0.09)] px-2.5 py-2 text-xs leading-relaxed text-amber-700"
          >
            <CloudOff class="mt-0.5 h-3 w-3 shrink-0 i-inline" :stroke-width="2" />
            <span>
              当前为离线摘录回答（未接入大模型），内容仅摘自校园资料原文，建议核对后使用。
            </span>
          </p>

          <!-- 引用 -->
          <div v-if="b.citations?.length" class="mt-2.5">
            <button
              class="flex w-full items-center justify-between rounded-lg bg-[rgb(17_17_16_/_0.03)] px-2.5 py-1.5"
              @click="toggleCite(b.id)"
            >
              <span class="flex items-center gap-1 text-xs font-medium text-brand-600">
                <BookOpen class="h-3 w-3 i-inline" /> {{ b.citations.length }} 条来源
              </span>
              <ChevronDown
                class="h-3 w-3 text-muted-400 transition-transform duration-300 i-inline"
                :class="expanded[b.id] ? 'rotate-180' : ''"
              />
            </button>
            <div class="collapse-grid" :class="expanded[b.id] ? 'is-open' : ''">
              <div>
                <div class="space-y-1.5 pt-1.5">
                  <div v-for="c in b.citations" :key="c.index" class="rounded-lg bg-paper px-2.5 py-2">
                    <p class="text-xs font-medium text-ink-800">
                      <span class="mr-1 text-brand-600 tnum">[{{ c.index }}]</span>{{ c.document_title }}
                      <span v-if="c.page_no" class="text-muted-400 tnum">· 第 {{ c.page_no }} 页</span>
                    </p>
                    <p class="mt-0.5 line-clamp-2 text-xs leading-relaxed text-muted-500 pretty">
                      {{ c.snippet }}
                    </p>
                  </div>
                </div>
              </div>
            </div>
          </div>

          <!-- 可点击办理 -->
          <div v-if="b.actions?.length" class="mt-2.5 flex flex-wrap gap-1.5">
            <button
              v-for="a in b.actions"
              :key="a.type"
              class="tap rounded-full px-2.5 py-1 text-xs font-medium"
              style="color: rgb(var(--brand-600)); box-shadow: inset 0 0 0 1px rgb(var(--brand-500) / 0.35)"
              @click="router.push(a.path)"
            >
              {{ a.label }} →
            </button>
          </div>

          <!-- 兜底建议 -->
          <div v-if="b.suggestions?.length" class="mt-2 rounded-lg bg-[rgb(245_158_11_/_0.08)] px-2.5 py-2">
            <p class="text-xs font-medium text-amber-700">相关问题</p>
            <button
              v-for="s in b.suggestions"
              :key="s.id"
              class="mt-1 block w-full text-left text-xs leading-relaxed text-muted-600 pretty"
              @click="send(s.question)"
            >
              {{ s.question }}
            </button>
          </div>

          <div v-if="!b.streaming && b.messageId" class="mt-2 flex items-center gap-2">
            <button
              class="tap flex items-center gap-0.5 text-xs"
              :class="b.feedback === 1 ? 'text-teal-600' : 'text-muted-400'"
              @click="feedback(b, 1)"
            >
              <ThumbsUp class="h-3 w-3 i-inline" :class="b.feedback === 1 ? 'spring-pop' : ''" /> 有帮助
            </button>
            <button
              class="tap flex items-center gap-0.5 text-xs"
              :class="b.feedback === -1 ? 'text-[#E5484D]' : 'text-muted-400'"
              @click="feedback(b, -1)"
            >
              <ThumbsDown class="h-3 w-3 i-inline" :class="b.feedback === -1 ? 'spring-pop' : ''" /> 没帮助
            </button>
          </div>
        </article>
      </template>
    </div>

    <!-- 输入条：sticky 贴在底栏之上，不覆盖 Tab -->
    <footer class="sticky bottom-0 z-10 bg-paper/95 px-3 pb-2 pt-2 backdrop-blur">
      <form class="pill items-end" @submit.prevent="send()">
        <input
          v-model="input"
          maxlength="500"
          placeholder="输入你的问题，例如：学费怎么交"
          enterkeyhint="send"
          class="min-w-0 flex-1 bg-transparent py-1.5 text-sm text-ink-800 outline-none placeholder:text-muted-400"
        />
        <button
          v-if="sending"
          type="button"
          class="tap grid h-9 w-9 shrink-0 place-items-center rounded-full bg-[rgb(17_17_16_/_0.08)] text-ink-800"
          aria-label="停止生成"
          @click="stop"
        >
          <Square class="h-3.5 w-3.5" :stroke-width="2.4" />
        </button>
        <button
          v-else
          type="submit"
          class="tap grid h-9 w-9 shrink-0 place-items-center rounded-full text-white disabled:opacity-40"
          style="background: linear-gradient(145deg, rgb(var(--brand-400)), rgb(var(--brand-600)))"
          :disabled="!input.trim()"
          aria-label="发送"
        >
          <Send class="h-4 w-4" :stroke-width="2.2" />
        </button>
      </form>
    </footer>

    <SessionDrawer
      :open="drawerOpen"
      :sessions="sessions"
      :current-id="sessionId"
      :loading="sessionLoading"
      @close="drawerOpen = false"
      @open-session="openSession"
      @remove-session="removeSession"
      @new-chat="resetChat"
    />
  </div>
</template>
