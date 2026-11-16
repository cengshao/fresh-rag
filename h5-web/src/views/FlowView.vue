<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { useRouter } from 'vue-router'
import { ChevronRight, Clock3, Info, Lock } from 'lucide-vue-next'
import { api } from '@/lib/api'
import { NODE_TYPE, PROGRESS } from '@/lib/format'
import type { ProgressOverview } from '@/lib/types'

const router = useRouter()
const data = ref<ProgressOverview | null>(null)
const loading = ref(true)
const loadError = ref(false)

const completed = computed(() => data.value?.completed ?? 0)
const total = computed(() => data.value?.total ?? 0)
const percent = computed(() => data.value?.percent ?? 0)

const circumference = 2 * Math.PI * 34

async function load(): Promise<void> {
  loading.value = true
  try {
    data.value = await api.get<ProgressOverview>('/student/flow')
  } catch (err) {
    console.error('[flow] 加载失败', err)
    loadError.value = true
  } finally {
    loading.value = false
  }
}

function open(nodeId: string, blocked: boolean): void {
  if (blocked) return
  router.push(`/flow/${nodeId}`)
}

onMounted(load)
</script>

<template>
  <div class="min-h-screen">
    <div
      v-if="loadError"
      class="mx-4 mt-3 flex items-center justify-between gap-2 rounded-xl border border-red-100 bg-red-50 px-3.5 py-2.5 text-[11.5px] text-red-600"
    >
      <span>加载失败，可能是网络中断，请重试</span>
      <button class="shrink-0 underline" @click="load">重新加载</button>
    </div>

    <header class="sticky top-0 z-20 border-b border-paper-line bg-white/92 px-5 py-3 backdrop-blur">
      <h1 class="text-[16px] font-semibold text-ink-900">报到流程</h1>
      <p class="mt-0.5 text-xs text-muted-500">{{ data?.template_name || '2026 级新生报到流程' }}</p>
    </header>

    <!-- 总进度 -->
    <section class="px-4 pt-4">
      <div class="card overflow-hidden">
        <div class="relative flex items-center gap-4 bg-gradient-to-br from-brand-500 to-brand-700 p-5 text-white">
          <div class="grain absolute inset-0 opacity-20" />
          <div class="relative shrink-0">
            <svg width="84" height="84" class="-rotate-90">
              <circle cx="42" cy="42" r="34" fill="none" stroke="rgba(255,255,255,0.2)" stroke-width="6" />
              <circle
                cx="42"
                cy="42"
                r="34"
                fill="none"
                stroke="#fff"
                stroke-width="6"
                stroke-linecap="round"
                :stroke-dasharray="circumference"
                :stroke-dashoffset="circumference - (percent / 100) * circumference"
                class="transition-[stroke-dashoffset] duration-1000"
              />
            </svg>
            <div class="absolute inset-0 grid place-items-center">
              <p class="num text-[17px] font-semibold">{{ percent }}%</p>
            </div>
          </div>
          <div class="relative min-w-0">
            <p class="text-[11px] text-white/65">已完成 {{ completed }} / {{ total }} 个环节</p>
            <p class="display mt-1 text-[19px] leading-tight">
              {{ percent >= 100 ? '报到已完成，祝大学生活愉快' : percent > 0 ? '继续完成剩余环节' : '从信息确认开始吧' }}
            </p>
            <p class="mt-1 text-[11px] leading-relaxed text-white/60">
              {{ percent >= 100 ? '可在「我的」中查看提交记录' : '按顺序办理，前置环节完成后才会解锁下一项' }}
            </p>
          </div>
        </div>

        <div class="flex items-center gap-2 px-5 py-3 text-xs text-muted-500">
          <Info class="h-3.5 w-3.5 shrink-0 text-brand-500" />
          材料提交后由辅导员审核，通常 1 个工作日内完成
        </div>
      </div>
    </section>

    <!-- 时间线 -->
    <section class="px-4 pb-8 pt-4">
      <div v-if="loading" class="space-y-3">
        <div v-for="i in 5" :key="i" class="skeleton h-20 rounded-2xl" />
      </div>

      <ol v-else class="relative">
        <div class="absolute bottom-8 left-[22px] top-6 w-px bg-paper-line" />
        <li v-for="(item, idx) in data?.items || []" :key="item.node_id" class="relative mb-3">
          <button
            class="card tap flex w-full items-start gap-3 p-4 text-left disabled:opacity-60"
            :disabled="item.blocked_by.length > 0"
            @click="open(item.node_id, item.blocked_by.length > 0)"
          >
            <div
              class="relative z-10 grid h-9 w-9 shrink-0 place-items-center rounded-full text-[12px] font-semibold"
              :class="
                item.status === 'completed' || item.status === 'verified'
                  ? 'bg-teal-500 text-white'
                  : item.status === 'rejected'
                    ? 'bg-red-500 text-white'
                    : item.can_submit
                      ? 'bg-brand-500 text-white shadow-float'
                      : 'border border-paper-line bg-white text-muted-400'
              "
            >
              <span v-if="item.status === 'completed' || item.status === 'verified'">✓</span>
              <Lock v-else-if="item.blocked_by.length" class="h-3.5 w-3.5" />
              <span v-else>{{ idx + 1 }}</span>
            </div>

            <div class="min-w-0 flex-1">
              <div class="flex items-center gap-1.5">
                <p class="truncate text-[14px] font-semibold text-ink-900">{{ item.name }}</p>
                <span
                  v-if="NODE_TYPE[item.node_type] && NODE_TYPE[item.node_type] !== item.name"
                  class="chip shrink-0 bg-ink-900/[0.05] text-muted-500"
                >
                  {{ NODE_TYPE[item.node_type] }}
                </span>
              </div>
              <p class="mt-1 line-clamp-2 text-[11px] leading-relaxed text-muted-500">
                {{ item.description }}
              </p>

              <div class="mt-1.5 flex flex-wrap items-center gap-2 text-xs text-muted-500">
                <span class="chip" :class="`bg-ink-900/[0.05] ${PROGRESS[item.status] ? '' : ''}`">
                  {{ PROGRESS[item.status]?.label || item.status }}
                </span>
                <span v-if="item.estimated_minutes" class="flex items-center gap-0.5">
                  <Clock3 class="h-3 w-3" />{{ item.estimated_minutes }} 分钟
                </span>
                <span v-if="item.required_materials.length">{{ item.required_materials.length }} 份材料</span>
                <span v-if="item.checkin_point_name" class="truncate">{{ item.checkin_point_name }}</span>
              </div>

              <p v-if="item.blocked_by.length" class="mt-1.5 text-[10px] text-amber-600">
                需先完成：{{ item.blocked_by.join('、') }}
              </p>
              <p v-else-if="item.reject_reason" class="mt-1.5 rounded-lg bg-red-50 px-2 py-1 text-[10px] leading-relaxed text-red-600">
                驳回原因：{{ item.reject_reason }}
              </p>
            </div>

            <ChevronRight v-if="!item.blocked_by.length" class="mt-1 h-4 w-4 shrink-0 text-muted-300" />
          </button>
        </li>
      </ol>

      <p class="mt-4 text-center text-xs text-muted-500">
        报到过程中如遇问题，可随时向 AI 助手提问
      </p>
    </section>
  </div>
</template>
