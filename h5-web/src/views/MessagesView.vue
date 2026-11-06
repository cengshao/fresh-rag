<script setup lang="ts">
/** 消息中心：分类筛选、未读高亮、点击标记已读并可跳转办理。 */
import { computed, onMounted, ref } from 'vue'
import { useRouter } from 'vue-router'
import { Bell, CheckCheck, ClipboardList, Info, ShieldCheck } from 'lucide-vue-next'
import { api } from '@/lib/api'
import { reportError } from '@/lib/store'

interface Msg {
  id: string
  category: string
  title: string
  body: string
  link_type: string
  link_id: string
  sender_name: string
  is_read: boolean
  created_at: string
}

const TABS = [
  { key: '', label: '全部' },
  { key: 'todo', label: '待办' },
  { key: 'approval', label: '审批' },
  { key: 'notice', label: '公告' },
]

const ICONS: Record<string, typeof Bell> = {
  todo: ClipboardList,
  approval: ShieldCheck,
  notice: Bell,
  system: Info,
}

const router = useRouter()
const items = ref<Msg[]>([])
const total = ref(0)
const tab = ref('')
const loading = ref(true)
const openId = ref('')

// 未读数以服务端为准（全量口径），不能按当前页 items 数，否则翻页/切分类就会变
const unreadTotal = ref(0)
const unread = computed(() => unreadTotal.value)

async function load(): Promise<void> {
  loading.value = true
  try {
    const data = await api.get<{ items: Msg[]; total: number; unread: number }>(
      '/student/messages',
      {
        category: tab.value,
        size: 50,
      },
    )
    items.value = data.items
    total.value = data.total
    unreadTotal.value = data.unread ?? 0
  } catch (err) {
    reportError(err, '读取消息失败')
  } finally {
    loading.value = false
  }
}

async function toggle(msg: Msg): Promise<void> {
  openId.value = openId.value === msg.id ? '' : msg.id
  if (!msg.is_read) {
    try {
      await api.post(`/student/messages/${msg.id}/read`)
      msg.is_read = true
      unreadTotal.value = Math.max(0, unreadTotal.value - 1)
    } catch (err) {
      console.error('[messages] 标记已读失败', err)
    }
  }
}

function go(msg: Msg): void {
  if (msg.link_type === 'flow') router.push('/flow')
  else if (msg.link_type === 'notice') router.push('/notices')
  else if (msg.link_type === 'chat') router.push('/chat')
  else if (msg.link_type === 'dorm') router.push('/dorm')
}

function fmt(iso: string): string {
  const d = new Date(iso)
  if (Number.isNaN(d.getTime())) return iso.slice(5, 16)
  const today = new Date()
  const sameDay = d.toDateString() === today.toDateString()
  return sameDay
    ? d.toLocaleTimeString('zh-CN', { hour: '2-digit', minute: '2-digit', hour12: false })
    : `${d.getMonth() + 1}/${d.getDate()}`
}

onMounted(load)
</script>

<template>
  <div class="min-h-full bg-paper pb-4">
    <header class="flex items-center gap-2 px-4 pb-1 pt-4">
      <h1 class="text-[17px] font-semibold text-ink-900">消息中心</h1>
      <span v-if="unread" class="chip bg-[rgb(229_72_77_/_0.09)] text-[10px] text-[#E5484D] tnum">
        {{ unread }} 条未读
      </span>
    </header>

    <div class="mt-3 flex gap-2 px-4">
      <button
        v-for="t in TABS"
        :key="t.key"
        class="rounded-full px-3 py-1.5 text-[12px] transition"
        :class="tab === t.key ? 'bg-ink-900 text-white' : 'bg-white text-muted-500'"
        @click="tab = t.key; load()"
      >
        {{ t.label }}
      </button>
    </div>

    <div class="mt-3 space-y-2 px-4">
      <p v-if="loading" class="py-10 text-center text-[12px] text-muted-400">加载中…</p>
      <p v-else-if="!items.length" class="py-16 text-center text-[12px] text-muted-400">
        暂无消息，学校发布通知后会出现在这里
      </p>

      <article
        v-for="msg in items"
        :key="msg.id"
        class="card overflow-hidden"
        @click="toggle(msg)"
      >
        <div class="flex items-start gap-3 p-3.5">
          <span
            class="mt-0.5 grid h-9 w-9 shrink-0 place-items-center rounded-xl"
            :class="msg.category === 'todo' ? 'bg-amber-50 text-amber-600' : msg.category === 'approval' ? 'bg-teal-50 text-teal-600' : 'bg-brand-50 text-brand-600'"
          >
            <component :is="ICONS[msg.category] || Bell" class="h-4 w-4" />
          </span>
          <div class="min-w-0 flex-1">
            <div class="flex items-start gap-2">
              <p class="min-w-0 flex-1 text-[13px]" :class="msg.is_read ? 'text-muted-600' : 'font-medium text-ink-900'">
                {{ msg.title }}
              </p>
              <span class="num shrink-0 text-xs text-muted-500">{{ fmt(msg.created_at) }}</span>
              <span v-if="!msg.is_read" class="mt-1.5 h-1.5 w-1.5 shrink-0 rounded-full bg-brand-500" />
            </div>
            <p
              class="mt-1 text-[11.5px] leading-relaxed text-muted-500"
              :class="openId === msg.id ? '' : 'line-clamp-2'"
            >
              {{ msg.body || '点击查看详情' }}
            </p>
            <div v-if="openId === msg.id" class="mt-2 flex items-center justify-between">
              <span class="text-[11.5px] text-muted-500">{{ msg.sender_name }}</span>
              <button
                v-if="msg.link_type"
                class="rounded-lg bg-brand-500 px-3 py-1 text-[11.5px] text-white"
                @click.stop="go(msg)"
              >
                去办理
              </button>
              <span v-else class="flex items-center gap-1 text-[10.5px] text-teal-600">
                <CheckCheck class="h-3 w-3" /> 已读
              </span>
            </div>
          </div>
        </div>
      </article>
    </div>
  </div>
</template>
