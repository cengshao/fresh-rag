<script setup lang="ts">
/** 平台总览：跨校汇总指标 + 各校状态与快捷进入。 */
import { computed, onMounted, ref } from 'vue'
import { useRouter } from 'vue-router'
import {
  ArrowRight, BookOpen, Building2, GraduationCap, Plus, RefreshCw, Users,
} from 'lucide-vue-next'
import PageHeader from '@/components/PageHeader.vue'
import StatCard from '@/components/StatCard.vue'
import { api } from '@/lib/api'
import {
  loadSchools, schoolState, schoolStatusLabel, schoolStatusTone, setSchool, type SchoolOption,
} from '@/lib/school'
import { toast } from '@/lib/toast'

interface PlatformStats {
  school_count: number
  active_school_count: number
  student_count: number
  checked_in_count: number
  checkin_rate: number
  document_count: number
  chunk_count: number
}

const router = useRouter()
const stats = ref<PlatformStats | null>(null)
const loading = ref(false)
const loadError = ref(false)

const schools = computed(() => schoolState.items)

const cards = computed(() => [
  {
    label: '接入学校', value: stats.value?.school_count ?? '—', unit: '所',
    hint: `${stats.value?.active_school_count ?? 0} 所正常运行`, icon: Building2, accent: 'brand' as const,
  },
  {
    label: '新生总数', value: stats.value?.student_count ?? '—', unit: '人',
    hint: `已完成报到 ${stats.value?.checked_in_count ?? 0} 人`, icon: Users, accent: 'teal' as const,
  },
  {
    label: '报到完成率', value: stats.value?.checkin_rate ?? '—', unit: '%',
    hint: '跨全部学校的加权平均', icon: GraduationCap, accent: 'amber' as const,
    progress: stats.value?.checkin_rate ?? 0,
  },
  {
    label: '知识库文档', value: stats.value?.document_count ?? '—', unit: '份',
    hint: `已切分 ${stats.value?.chunk_count ?? 0} 个片段`, icon: BookOpen, accent: 'ink' as const,
  },
])

async function load(): Promise<void> {
  loading.value = true
  try {
    const [s] = await Promise.all([
      api.get<PlatformStats>('/admin/schools/platform/stats'),
      loadSchools(true),
    ])
    stats.value = s
  } catch (err) {
    console.error('[platform] 加载失败', err)
    loadError.value = true
  } finally {
    loading.value = false
  }
}

function enter(school: SchoolOption): void {
  setSchool(school.id)
  toast.info(`已进入 ${school.name}`)
  router.push('/')
}

onMounted(load)
</script>

<template>
  <div>
    <div
      v-if="loadError"
      class="mb-4 flex flex-wrap items-center justify-between gap-2 rounded-xl border border-red-100 bg-red-50 px-4 py-3 text-[12px] text-red-600"
    >
      <span>平台统计加载失败，卡片数值可能为 —，请稍后重试。</span>
      <button class="underline" @click="load">重新加载</button>
    </div>
    <PageHeader
      eyebrow="PLATFORM OVERVIEW"
      title="平台总览"
      description="统一管理接入系统的学校。新建学校后按模板或克隆方式初始化配置，再交给该校管理员维护。"
    >
      <button class="btn-outline" :disabled="loading" @click="load">
        <RefreshCw class="h-3.5 w-3.5" :class="loading ? 'animate-spin' : ''" />
        刷新
      </button>
      <button class="btn-primary" @click="router.push('/schools')">
        <Plus class="h-4 w-4" />
        新建学校
      </button>
    </PageHeader>

    <div class="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
      <StatCard v-for="c in cards" :key="c.label" v-bind="c" />
    </div>

    <section class="card mt-6 overflow-hidden">
      <div class="flex items-center justify-between border-b border-paper-line/70 px-5 py-3.5">
        <div>
          <h2 class="text-[14px] font-semibold text-ink-900">学校状态</h2>
          <p class="mt-0.5 text-xs text-slateish-500">点击进入即可切换到该校后台</p>
        </div>
        <span class="tag bg-brand-50 text-brand-600">{{ schools.length }} 所</span>
      </div>

      <div v-if="loading && !schools.length" class="space-y-2 p-5">
        <div v-for="i in 3" :key="i" class="skeleton h-12 w-full" />
      </div>

      <div v-else-if="!schools.length" class="px-5 py-14 text-center">
        <p class="text-[13px] text-slateish-500">还没有接入任何学校</p>
        <button class="btn-primary mt-4" @click="router.push('/schools')">
          <Plus class="h-4 w-4" />
          新建第一所学校
        </button>
      </div>

      <table v-else class="w-full text-left">
        <thead>
          <tr class="border-b border-paper-line/70 text-[11px] uppercase tracking-wider text-slateish-400">
            <th class="px-5 py-2.5 font-medium">学校</th>
            <th class="px-3 py-2.5 font-medium">状态</th>
            <th class="px-3 py-2.5 text-right font-medium">校区</th>
            <th class="px-3 py-2.5 text-right font-medium">新生</th>
            <th class="px-3 py-2.5 font-medium">流程</th>
            <th class="px-5 py-2.5 text-right font-medium">操作</th>
          </tr>
        </thead>
        <tbody>
          <tr
            v-for="s in schools"
            :key="s.id"
            class="group border-b border-paper-line/50 transition-all last:border-0 hover:bg-brand-50/40 hover:pl-1"
          >
            <td class="px-5 py-3">
              <div class="flex items-center gap-2.5">
                <span
                  class="grid h-8 w-8 shrink-0 place-items-center rounded-lg bg-gradient-to-br from-brand-500 to-teal-500 text-[12px] font-semibold text-white"
                >
                  {{ s.short_name?.slice(0, 1) || s.name.slice(0, 1) }}
                </span>
                <div class="min-w-0">
                  <p class="truncate text-[13px] font-medium text-ink-900">{{ s.name }}</p>
                  <p class="num truncate text-xs text-slateish-500">{{ s.code }}</p>
                </div>
              </div>
            </td>
            <td class="px-3 py-3">
              <span class="tag border" :class="schoolStatusTone(s.status)">
                {{ schoolStatusLabel(s.status) }}
              </span>
            </td>
            <td class="num px-3 py-3 text-right text-[13px] text-ink-800">{{ s.campus_count ?? 0 }}</td>
            <td class="num px-3 py-3 text-right text-[13px] text-ink-800">{{ s.student_count ?? 0 }}</td>
            <td class="px-3 py-3">
              <span
                class="tag"
                :class="s.flow_status === 'active' ? 'bg-teal-50 text-teal-700' : 'bg-slate-100 text-slate-500'"
              >
                {{ s.flow_status === 'active' ? '已启用' : '未启用' }}
              </span>
            </td>
            <td class="px-5 py-3 text-right">
              <button
                class="btn-outline ml-auto !px-2.5 !py-1 text-[12px]"
                @click="enter(s)"
              >
                进入该校
                <ArrowRight class="h-3.5 w-3.5" />
              </button>
            </td>
          </tr>
        </tbody>
      </table>
    </section>
  </div>
</template>
