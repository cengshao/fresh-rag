<script setup lang="ts">
import { computed, onMounted, ref, watch } from 'vue'
import { ArrowRight, Check, Circle, Rocket } from 'lucide-vue-next'
import { api, type Paged } from '@/lib/api'
import { currentCampus, hasCampus } from '@/lib/campus'
import { hasPerm } from '@/lib/auth'
import { calibrationMeta } from '@/lib/mapCalibration'

const props = defineProps<{
  studentTotal: number
  activeFlowId: string | null
}>()

const departmentCount = ref(0)
const collapsed = ref(false)
// 辅导员等只读角色不需要配置清单，也避免无权限接口报错
const canSetup = computed(() => hasPerm('org:read'))

const calibration = computed(() => calibrationMeta(currentCampus.value))

const items = computed(() => [
  {
    key: 'map',
    label: '上传校园底图',
    hint: '让新生看到学校平面图，而不是示意图',
    done: Boolean(currentCampus.value?.base_map_image),
    to: '/school',
  },
  {
    key: 'calibrate',
    label: '校准底图',
    hint: '点两个已知位置，点位才会压在建筑上',
    done: calibration.value.status === 'calibrated',
    to: '/map',
  },
  {
    key: 'org',
    label: '建立院系与宿舍',
    hint: '名单导入和床位分配都依赖组织架构',
    done: departmentCount.value > 0,
    to: '/org',
  },
  {
    key: 'students',
    label: '导入新生名单',
    hint: '支持 Excel / CSV，可先预检再导入',
    done: props.studentTotal > 0,
    to: '/students',
  },
  {
    key: 'flow',
    label: '启用迎新流程',
    hint: '启用后新生才能在 H5 开始办理',
    done: Boolean(props.activeFlowId),
    to: '/flows',
  },
])

const doneCount = computed(() => items.value.filter((i) => i.done).length)
const allDone = computed(() => doneCount.value === items.value.length)

async function loadDepartments(): Promise<void> {
  if (!currentCampus.value || !hasPerm('org:read')) {
    departmentCount.value = 0
    return
  }
  try {
    const data = await api.get<Paged<{ id: string }>>('/admin/school/departments', {
      campus_id: currentCampus.value.id,
      size: 1,
    })
    departmentCount.value = data.total
  } catch {
    departmentCount.value = 0
  }
}

watch(() => currentCampus.value?.id, loadDepartments)
onMounted(loadDepartments)
</script>

<template>
  <section v-if="hasCampus && canSetup" class="card mb-4 overflow-hidden">
    <header class="flex flex-wrap items-center justify-between gap-2 border-b border-paper-line px-5 py-3.5">
      <div class="flex items-center gap-2">
        <Rocket class="h-4 w-4 text-brand-500" />
        <div>
          <h3 class="text-[14px] font-semibold text-ink-900">迎新手把手配置</h3>
          <p class="text-[11.5px] text-slateish-500">
            {{ allDone ? '5 项都已就绪，新生可以正常报到了' : `已完成 ${doneCount} / 5 步，按顺序做完即可开通报到` }}
          </p>
        </div>
      </div>
      <div class="flex items-center gap-3">
        <div class="hidden h-1.5 w-32 overflow-hidden rounded-full bg-ink-900/[0.07] sm:block">
          <div
            class="h-full rounded-full bg-brand-500 transition-all"
            :style="{ width: `${(doneCount / 5) * 100}%` }"
          />
        </div>
        <button class="text-[11.5px] text-slateish-500 hover:text-brand-600" @click="collapsed = !collapsed">
          {{ collapsed ? '展开' : '收起' }}
        </button>
      </div>
    </header>

    <ol v-if="!collapsed" class="grid grid-cols-1 divide-y divide-paper-line/70 sm:grid-cols-5 sm:divide-x sm:divide-y-0">
      <li v-for="(item, index) in items" :key="item.key" class="px-4 py-3">
        <RouterLink :to="item.to" class="group block">
          <p class="flex items-center gap-1.5 text-[12px] font-medium" :class="item.done ? 'text-slateish-500' : 'text-ink-900'">
            <span
              class="grid h-4 w-4 shrink-0 place-items-center rounded-full"
              :class="item.done ? 'bg-teal-500 text-white' : 'border border-paper-line text-slateish-400'"
            >
              <Check v-if="item.done" class="h-2.5 w-2.5" />
              <Circle v-else class="h-1.5 w-1.5" />
            </span>
            {{ index + 1 }}. {{ item.label }}
          </p>
          <p class="mt-1 text-[11px] leading-relaxed text-slateish-500">{{ item.hint }}</p>
          <span v-if="!item.done" class="mt-1 inline-flex items-center gap-0.5 text-[11px] text-brand-600">
            去完成 <ArrowRight class="h-3 w-3" />
          </span>
        </RouterLink>
      </li>
    </ol>
  </section>
</template>
