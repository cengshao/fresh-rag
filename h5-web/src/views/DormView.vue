<script setup lang="ts">
/** 宿舍自选：楼栋 → 房间 → 床位，选中锁 15 分钟后确认入住。 */
import { computed, onMounted, ref } from 'vue'
import { useRouter } from 'vue-router'
import { ArrowLeft, BedDouble, Check, Lock, ShieldCheck } from 'lucide-vue-next'
import { api } from '@/lib/api'
import { reportError, pushToast } from '@/lib/store'

interface Bed {
  id: string
  bed_no: string
  status: string
  selectable: boolean
  is_mine: boolean
}
interface Room {
  id: string
  room_no: string
  floor: number
  room_type: string
  capacity: number
  free_count: number
  beds: Bed[]
}
interface Building {
  id: string
  name: string
  gender: string
  rooms: Room[]
  free_count: number
}
interface Options {
  buildings: Building[]
  my_bed: { bed_id: string; building_name: string; room_no: string; bed_no: string } | null
  /** 前置环节未完成时后端返回 locked，选床入口需要先回到流程 */
  locked?: boolean
  lock_reason?: string
}

const router = useRouter()
const data = ref<Options | null>(null)
const loading = ref(true)
const activeBuilding = ref('')
const activeRoom = ref('')
const picked = ref<{ bed: Bed; room: Room; building: Building } | null>(null)
const locking = ref(false)

const building = computed(() => data.value?.buildings.find((b) => b.id === activeBuilding.value) || null)
const room = computed(() => building.value?.rooms.find((r) => r.id === activeRoom.value) || null)

async function load(): Promise<void> {
  loading.value = true
  try {
    data.value = await api.get<Options>('/student/dorm/options')
    if (!activeBuilding.value && data.value.buildings.length) {
      activeBuilding.value = data.value.buildings[0].id
    }
    if (!activeRoom.value && building.value?.rooms.length) {
      activeRoom.value = building.value.rooms[0].id
    }
  } catch (err) {
    reportError(err, '读取床位失败')
  } finally {
    loading.value = false
  }
}

function pickBed(bed: Bed): void {
  if (!bed.selectable || !room.value || !building.value) return
  picked.value = { bed, room: room.value, building: building.value }
}

async function confirmPick(): Promise<void> {
  if (!picked.value) return
  locking.value = true
  try {
    await api.post(`/student/dorm/beds/${picked.value.bed.id}/lock`)
    await api.post(`/student/dorm/beds/${picked.value.bed.id}/confirm`)
    pushToast('床位已确认', `${picked.value.room.room_no} 房 ${picked.value.bed.bed_no} 号床`, 'success')
    picked.value = null
    await load()
  } catch (err) {
    reportError(err, '选床失败')
  } finally {
    locking.value = false
  }
}

onMounted(load)
</script>

<template>
  <div class="min-h-screen bg-paper-soft pb-24">
    <header class="flex items-center gap-2 px-4 pt-5">
      <button class="rounded-lg p-1.5 text-muted-500 active:bg-ink-900/5" @click="router.back()">
        <ArrowLeft class="h-[18px] w-[18px]" />
      </button>
      <h1 class="text-[16px] font-semibold text-ink-900">选择宿舍床位</h1>
    </header>

    <div class="px-4 pt-3">
      <!-- 前置环节未完成：先回去办流程，不给床表 -->
      <section v-if="data?.locked" class="card mt-1 p-6 text-center">
        <span class="mx-auto grid h-12 w-12 place-items-center rounded-full bg-amber-50 text-amber-600">
          <Lock class="h-5 w-5" />
        </span>
        <p class="mt-3 text-[14px] font-semibold text-ink-900">还没到选床位的时候</p>
        <p class="mt-1.5 text-[11.5px] leading-relaxed text-muted-600">
          {{ data.lock_reason || '请先完成报到流程中的前置环节，再来选择宿舍床位。' }}
        </p>
        <button class="btn-primary mt-4" @click="router.push('/flow')">去完成前置环节</button>
      </section>

      <!-- 已分配 -->
      <section v-if="!data?.locked && data?.my_bed" class="card flex items-center gap-3 p-4">
        <span class="grid h-11 w-11 place-items-center rounded-xl bg-teal-50 text-teal-600">
          <BedDouble class="h-5 w-5" />
        </span>
        <div class="min-w-0">
          <p class="text-[13px] font-medium text-ink-900">已确认床位</p>
          <p class="mt-0.5 text-[12px] text-muted-500">
            {{ data.my_bed.building_name }} · {{ data.my_bed.room_no }} 房 {{ data.my_bed.bed_no }} 号床
          </p>
        </div>
        <span class="tag ml-auto bg-teal-50 text-teal-700">已入住</span>
      </section>

      <p
        v-else-if="!data?.locked"
        class="rounded-xl bg-amber-50 px-3 py-2.5 text-[11.5px] leading-relaxed text-amber-700"
      >
        床位先到先得，选中后为你锁定 15 分钟，超时自动释放。分配后可联系辅导员调整。
      </p>

      <!-- 楼栋 -->
      <div v-if="data?.buildings.length" class="mt-4 flex gap-2 overflow-x-auto no-scrollbar">
        <button
          v-for="b in data.buildings"
          :key="b.id"
          class="shrink-0 rounded-xl border px-3 py-2 text-left transition"
          :class="activeBuilding === b.id ? 'border-brand-400 bg-brand-50/60' : 'border-paper-line bg-white'"
          @click="activeBuilding = b.id; activeRoom = ''"
        >
          <p class="text-[12.5px] font-medium text-ink-900">{{ b.name }}</p>
          <p class="mt-0.5 text-[11.5px] text-muted-500">空 {{ b.free_count }} 床 · {{ b.gender }}</p>
        </button>
      </div>

      <!-- 房间 -->
      <div v-if="building" class="mt-3 flex gap-2 overflow-x-auto no-scrollbar">
        <button
          v-for="r in building.rooms"
          :key="r.id"
          class="shrink-0 rounded-lg border px-2.5 py-1.5 text-[11.5px]"
          :class="activeRoom === r.id ? 'border-brand-400 text-brand-600' : 'border-paper-line bg-white text-muted-500'"
          @click="activeRoom = r.id"
        >
          {{ r.room_no }} 房
          <span class="num text-xs text-muted-500">({{ r.free_count }})</span>
        </button>
      </div>

      <!-- 床位网格 -->
      <section v-if="room" class="card mt-3 p-4">
        <div class="flex items-center justify-between">
          <p class="text-[12.5px] font-medium text-ink-900">
            {{ building?.name }} · {{ room.room_no }} 房 · {{ room.room_type }}
          </p>
          <span class="tag bg-paper-soft text-xs text-muted-500">空 {{ room.free_count }} / {{ room.capacity }}</span>
        </div>
        <div class="mt-3 grid grid-cols-4 gap-2">
          <button
            v-for="bed in room.beds"
            :key="bed.id"
            class="relative flex h-[62px] flex-col items-center justify-center rounded-xl border text-[11px] transition"
            :class="[
              bed.selectable
                ? 'border-brand-200 bg-white text-ink-800 active:scale-[0.97]'
                : bed.is_mine
                  ? 'border-teal-400 bg-teal-50 text-teal-700'
                  : 'cursor-not-allowed border-paper-line bg-paper-soft text-muted-300',
              picked?.bed.id === bed.id ? 'ring-2 ring-brand-400' : '',
            ]"
            :disabled="!bed.selectable"
            @click="pickBed(bed)"
          >
            <BedDouble class="h-4 w-4" />
            <span class="num mt-1">{{ bed.bed_no }} 号</span>
            <Lock v-if="!bed.selectable && !bed.is_mine" class="absolute right-1 top-1 h-3 w-3 text-muted-300" />
            <Check v-if="bed.is_mine" class="absolute right-1 top-1 h-3 w-3 text-teal-600" />
          </button>
        </div>
        <p v-if="!room.free_count" class="mt-3 text-center text-xs text-muted-500">
          本房间已满，试试其他房间
        </p>
      </section>

      <p v-if="loading" class="mt-6 text-center text-[12px] text-muted-400">加载中…</p>
      <p v-else-if="!data?.buildings.length && !data?.locked" class="mt-8 text-center text-[12px] text-muted-400">
        学校暂未开放线上选床，请到报到点由老师分配
      </p>
    </div>

    <!-- 确认栏 -->
    <div
      v-if="picked"
      class="fixed inset-x-0 bottom-0 z-40 animate-fade-up border-t border-paper-line bg-white/95 px-4 py-3 backdrop-blur"
      style="padding-bottom: calc(0.75rem + env(safe-area-inset-bottom))"
    >
      <div class="flex items-center gap-3">
        <div class="min-w-0 flex-1">
          <p class="text-[12.5px] font-medium text-ink-900">
            {{ picked.building.name }} · {{ picked.room.room_no }} 房 {{ picked.bed.bed_no }} 号床
          </p>
          <p class="mt-0.5 flex items-center gap-1 text-[11.5px] text-muted-500">
            <ShieldCheck class="h-3 w-3" /> 确认后不可自行更改
          </p>
        </div>
        <button class="btn-primary !w-auto px-5" :disabled="locking" @click="confirmPick">
          {{ locking ? '确认中…' : '确认床位' }}
        </button>
      </div>
    </div>
  </div>
</template>
