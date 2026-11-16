<script setup lang="ts">
/** 宿舍床位总览：按楼栋/房间查看占用，支持释放与一键生成床位。 */
import { computed, onMounted, ref } from 'vue'
import { BedDouble, Building2, Lock, RefreshCw, UserRound } from 'lucide-vue-next'
import PageHeader from '@/components/PageHeader.vue'
import StatCard from '@/components/StatCard.vue'
import UiButton from '@/components/ui/UiButton.vue'
import UiConfirm from '@/components/ui/UiConfirm.vue'
import { api } from '@/lib/api'
import { hasPerm } from '@/lib/auth'
import { reportError, toast } from '@/lib/toast'

interface Bed {
  id: string
  bed_no: string
  status: string
  student_name: string
}
interface Room {
  room_id: string
  building_name: string
  room_no: string
  floor: number
  room_type: string
  capacity: number
  occupied: number
  locked: number
  beds: Bed[]
}
interface Overview {
  rooms: Room[]
  total_beds: number
  occupied: number
  free: number
  locked: number
}

const data = ref<Overview | null>(null)
const loading = ref(false)
const seeding = ref(false)
const building = ref('')
const keyword = ref('')

const buildings = computed(() => {
  const set = new Set((data.value?.rooms || []).map((r) => r.building_name))
  return [...set]
})

const rooms = computed(() =>
  (data.value?.rooms || []).filter(
    (r) =>
      (!building.value || r.building_name === building.value) &&
      (!keyword.value || r.room_no.includes(keyword.value.trim())),
  ),
)

const loadError = ref(false)
const canWrite = computed(() => hasPerm('student:write'))
const confirmTarget = ref<{ kind: 'release' | 'seed'; bed?: Bed } | null>(null)
const acting = ref(false)

const rate = computed(() => {
  const total = data.value?.total_beds || 0
  if (!total) return 0
  return Math.round(((data.value?.occupied || 0) / total) * 100)
})

async function load(): Promise<void> {
  loading.value = true
  loadError.value = false
  try {
    data.value = await api.get<Overview>('/admin/dorm/overview')
  } catch (err) {
    reportError(err, '读取床位失败')
    loadError.value = true
  } finally {
    loading.value = false
  }
}

async function seedRooms(): Promise<void> {
  seeding.value = true
  try {
    const res = await api.post<{ created: number }>('/admin/dorm/seed')
    toast.success(res.created ? `已生成 ${res.created} 个床位` : '床位已存在，无需重复生成')
    await load()
  } catch (err) {
    reportError(err, '生成床位失败')
  } finally {
    seeding.value = false
  }
}

async function runConfirm(): Promise<void> {
  const target = confirmTarget.value
  if (!target || acting.value) return
  acting.value = true
  try {
    if (target.kind === 'seed') {
      await seedRooms()
    } else if (target.bed) {
      const bed = target.bed
      await api.post(`/admin/dorm/beds/${bed.id}/release`)
      toast.success(`已释放 ${bed.student_name} 的床位`)
      await load()
    }
  } catch (err) {
    reportError(err, target.kind === 'seed' ? '生成床位失败' : '释放失败')
  } finally {
    acting.value = false
    confirmTarget.value = null
  }
}

onMounted(load)
</script>

<template>
  <div>
    <PageHeader
      eyebrow="DORMITORY"
      title="宿舍床位"
      description="按楼栋与房间查看床位占用情况。学生可在 H5 自助选床（锁定 15 分钟），也可由辅导员在此直接分配。"
    >
      <UiButton variant="outline" :loading="loading" @click="load">
        <template #icon><RefreshCw class="h-3.5 w-3.5" /></template>
        刷新
      </UiButton>
      <UiButton v-if="canWrite" :loading="seeding" @click="confirmTarget = { kind: 'seed' }">
        按楼栋生成床位
      </UiButton>
    </PageHeader>

    <div class="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
      <StatCard label="床位总数" :value="data?.total_beds ?? '—'" unit="个" :icon="BedDouble" accent="brand" />
      <StatCard label="已入住" :value="data?.occupied ?? '—'" unit="人" :icon="UserRound" accent="teal" :progress="rate" />
      <StatCard label="空闲床位" :value="data?.free ?? '—'" unit="个" :icon="Building2" accent="amber" />
      <StatCard label="临时锁定" :value="data?.locked ?? '—'" unit="个" :icon="Lock" accent="ink" />
    </div>

    <div class="mt-5 flex flex-wrap items-center gap-2">
      <button
        class="rounded-lg border px-3 py-1.5 text-[12px] transition"
        :class="!building ? 'border-brand-300 bg-brand-50 text-brand-600' : 'border-paper-line bg-white text-slateish-500'"
        @click="building = ''"
      >
        全部楼栋
      </button>
      <button
        v-for="b in buildings"
        :key="b"
        class="rounded-lg border px-3 py-1.5 text-[12px] transition"
        :class="building === b ? 'border-brand-300 bg-brand-50 text-brand-600' : 'border-paper-line bg-white text-slateish-500'"
        @click="building = b"
      >
        {{ b }}
      </button>
      <input v-model="keyword" class="field ml-auto w-40 py-1.5 text-[12px]" maxlength="20" placeholder="搜索房间号" />
    </div>

    <div v-if="loadError" class="card mt-4 flex flex-col items-center gap-2 px-6 py-14 text-center">
      <p class="text-[13px] font-medium text-ink-800">读取床位失败</p>
      <p class="text-[11.5px] text-slateish-400">可能是网络中断或权限不足</p>
      <UiButton size="sm" variant="outline" @click="load">重新加载</UiButton>
    </div>

    <div v-else-if="!rooms.length" class="card mt-4 px-6 py-14 text-center">
      <p class="text-[13px] text-slateish-500">还没有房间数据</p>
      <p class="mt-1 text-[11.5px] text-slateish-400">
        点击右上角「按楼栋生成床位」，会按每栋楼 6 层、每层 6 间、每间 4 床生成，可再手工调整。
      </p>
    </div>

    <div class="mt-4 grid gap-3 md:grid-cols-2 xl:grid-cols-3">
      <article v-for="room in rooms" :key="room.room_id" class="card p-4">
        <div class="flex items-start justify-between">
          <div>
            <p class="text-[13px] font-medium text-ink-900">{{ room.building_name }} · {{ room.room_no }}</p>
            <p class="mt-0.5 text-xs text-slateish-500">{{ room.floor }} 层 · {{ room.room_type }}</p>
          </div>
          <span
            class="tag text-[10px]"
            :class="room.occupied >= room.capacity ? 'bg-red-50 text-red-600' : 'bg-teal-50 text-teal-700'"
          >
            {{ room.occupied }}/{{ room.capacity }}
          </span>
        </div>
        <div class="mt-3 grid grid-cols-4 gap-1.5">
          <button
            v-for="bed in room.beds"
            :key="bed.id"
            class="group flex h-[52px] flex-col items-center justify-center rounded-lg border text-[10.5px] transition"
            :class="
              bed.status === 'occupied'
                ? 'border-brand-200 bg-brand-50/70 text-brand-700 hover:border-red-200 hover:bg-red-50 hover:text-red-600'
                : bed.status === 'locked'
                  ? 'border-amber-200 bg-amber-50 text-amber-600'
                  : 'border-paper-line bg-white text-slateish-400'
            "
            :title="bed.student_name ? `点击释放 ${bed.student_name}` : `空床 ${bed.bed_no}`"
            @click="bed.student_name && canWrite ? (confirmTarget = { kind: 'release', bed }) : undefined"
          >
            <BedDouble class="h-3.5 w-3.5" />
            <span class="num mt-0.5">{{ bed.bed_no }}</span>
            <span v-if="bed.student_name" class="max-w-full truncate px-0.5 text-[9.5px]">
              {{ bed.student_name.slice(0, 3) }}
            </span>
          </button>
        </div>
      </article>
    </div>

    <UiConfirm
      :model-value="Boolean(confirmTarget)"
      :title="confirmTarget?.kind === 'seed' ? '生成床位' : '释放床位'"
      :message="
        confirmTarget?.kind === 'seed'
          ? '将按每栋楼 6 层、每层 6 间、每间 4 床的规则，为主校区批量生成床位。'
          : `确定释放「${confirmTarget?.bed?.student_name || ''}」的 ${confirmTarget?.bed?.bed_no || ''} 号床位？`
      "
      :hint="
        confirmTarget?.kind === 'seed'
          ? '已存在的床位不会重复创建；该操作只作用于主校区。'
          : '释放后该学生将失去床位分配，需重新选床或由管理员重新分配，且没有撤销入口。'
      "
      :confirm-text="confirmTarget?.kind === 'seed' ? '确认生成' : '确认释放'"
      :danger="confirmTarget?.kind === 'release'"
      :loading="acting"
      @update:model-value="confirmTarget = null"
      @confirm="runConfirm"
    />
  </div>
</template>
