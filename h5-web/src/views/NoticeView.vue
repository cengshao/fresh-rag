<script setup lang="ts">
import { onMounted, ref } from 'vue'
import { useRouter } from 'vue-router'
import { ArrowLeft, ChevronRight, Megaphone, MessageCircleQuestion } from 'lucide-vue-next'
import { api } from '@/lib/api'
import { relativeTime } from '@/lib/format'
import type { NoticeBrief } from '@/lib/types'

const router = useRouter()
const notices = ref<NoticeBrief[]>([])
const faqs = ref<{ id: string; question: string; answer: string; category: string }[]>([])
const active = ref<'notice' | 'faq'>('notice')
const detail = ref<{ title: string; content: string; published_at: string; author_name: string } | null>(null)
const openFaq = ref('')
const loading = ref(true)
const loadError = ref(false)

async function load(): Promise<void> {
  loading.value = true
  try {
    const [n, f] = await Promise.all([
      api.get<NoticeBrief[]>('/student/notice/list', { limit: 30 }),
      api.get<typeof faqs.value>('/student/notice/faqs/list', { limit: 40 }),
    ])
    notices.value = n
    faqs.value = f
  } catch (err) {
    console.error('[notice] 加载失败', err)
    loadError.value = true
  } finally {
    loading.value = false
  }
}

async function openNotice(id: string): Promise<void> {
  try {
    detail.value = await api.get(`/student/notice/${id}`)
  } catch (err) {
    console.error('[notice] 详情失败', err)
  }
}

onMounted(load)
</script>

<template>
  <div class="min-h-screen bg-paper">
    <div
      v-if="loadError"
      class="mx-4 mt-3 flex items-center justify-between gap-2 rounded-xl border border-red-100 bg-red-50 px-3.5 py-2.5 text-[11.5px] text-red-600"
    >
      <span>加载失败，可能是网络中断，请重试</span>
      <button class="shrink-0 underline" @click="load">重新加载</button>
    </div>

    <header class="sticky top-0 z-20 flex items-center gap-2 border-b border-paper-line bg-white/95 px-4 py-3 backdrop-blur">
      <button class="rounded-lg p-1.5 text-ink-800" @click="router.back()">
        <ArrowLeft class="h-5 w-5" />
      </button>
      <h1 class="text-[15px] font-semibold text-ink-900">通知公告</h1>
    </header>

    <div class="flex gap-1 px-4 pt-3">
      <button
        v-for="t in [
          { key: 'notice', label: '公告', icon: Megaphone },
          { key: 'faq', label: '常见问题', icon: MessageCircleQuestion },
        ]"
        :key="t.key"
        class="tap flex items-center gap-1.5 rounded-full px-3 py-1.5 text-[12px] font-medium"
        :class="active === t.key ? 'bg-brand-500 text-white' : 'bg-white text-muted-500'"
        @click="active = t.key as 'notice' | 'faq'"
      >
        <component :is="t.icon" class="h-3.5 w-3.5" />
        {{ t.label }}
      </button>
    </div>

    <!-- 公告列表 -->
    <section v-if="active === 'notice'" class="space-y-2.5 p-4">
      <button
        v-for="n in notices"
        :key="n.id"
        class="card w-full px-4 py-3.5 text-left"
        @click="openNotice(n.id)"
      >
        <div class="flex items-start gap-2">
          <span
            class="chip shrink-0"
            :class="
              n.is_top
                ? 'bg-brand-50 text-brand-600'
                : n.notice_type === 'urgent'
                  ? 'bg-red-50 text-red-600'
                  : 'bg-ink-900/[0.05] text-muted-500'
            "
          >
            {{ n.is_top ? '置顶' : n.notice_type === 'urgent' ? '紧急' : n.notice_type === 'guide' ? '指引' : '通知' }}
          </span>
          <p class="min-w-0 flex-1 text-[13.5px] font-medium leading-snug text-ink-900">{{ n.title }}</p>
          <ChevronRight class="mt-0.5 h-4 w-4 shrink-0 text-muted-300" />
        </div>
        <p class="mt-1.5 line-clamp-2 text-[11px] leading-relaxed text-muted-500">{{ n.summary }}</p>
        <p class="mt-1.5 text-xs text-muted-500">{{ relativeTime(n.published_at) }}</p>
      </button>
      <p v-if="!notices.length && !loading" class="py-10 text-center text-[12px] text-muted-400">暂无公告</p>
    </section>

    <!-- FAQ -->
    <section v-else class="space-y-2 px-4 py-4">
      <div v-for="f in faqs" :key="f.id" class="card overflow-hidden">
        <button class="flex w-full items-center gap-2 px-4 py-3.5 text-left" @click="openFaq = openFaq === f.id ? '' : f.id">
          <span class="chip shrink-0 bg-ink-900/[0.05] text-muted-500">{{ f.category }}</span>
          <p class="min-w-0 flex-1 text-[13px] font-medium leading-snug text-ink-900">{{ f.question }}</p>
          <ChevronRight
            class="h-4 w-4 shrink-0 text-muted-400 transition-transform"
            :class="openFaq === f.id ? 'rotate-90' : ''"
          />
        </button>
        <div v-if="openFaq === f.id" class="border-t border-paper-line bg-paper-soft/60 px-4 py-3">
          <p class="whitespace-pre-wrap text-[12px] leading-[1.8] text-muted-600">{{ f.answer }}</p>
        </div>
      </div>
      <p v-if="!faqs.length && !loading" class="py-10 text-center text-[12px] text-muted-400">暂无常见问题</p>
    </section>

    <!-- 公告详情 -->
    <Teleport to="body">
      <Transition
        enter-active-class="transition duration-250 ease-out"
        enter-from-class="opacity-0"
        leave-active-class="transition duration-150 ease-in"
        leave-to-class="opacity-0"
      >
        <div v-if="detail" class="fixed inset-0 z-40 flex items-end justify-center">
          <div class="absolute inset-0 bg-ink-950/40 backdrop-blur-[2px]" @click="detail = null" />
          <div class="relative max-h-[85vh] w-full max-w-[480px] animate-fade-up overflow-y-auto rounded-t-3xl bg-white px-5 pb-8 pt-5">
            <div class="mb-3 flex items-start justify-between gap-3">
              <div>
                <h2 class="text-[17px] font-semibold leading-snug text-ink-900">{{ detail.title }}</h2>
                <p class="mt-1 text-[11.5px] text-muted-500">
                  {{ detail.author_name || '学生工作处' }} · {{ relativeTime(detail.published_at) }}
                </p>
              </div>
              <button class="shrink-0 rounded-lg bg-paper-soft px-2 py-1 text-xs text-muted-500" @click="detail = null">
                关闭
              </button>
            </div>
            <div class="h-px bg-paper-line" />
            <p class="mt-3 whitespace-pre-wrap text-[13px] leading-[1.9] text-ink-800">{{ detail.content }}</p>
          </div>
        </div>
      </Transition>
    </Teleport>
  </div>
</template>
