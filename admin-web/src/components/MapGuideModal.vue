<script setup lang="ts">
import { computed } from 'vue'
import {
  Crosshair, Image as ImageIcon, MapPin, Route, ShieldCheck, Users,
} from 'lucide-vue-next'
import UiButton from '@/components/ui/UiButton.vue'
import UiModal from '@/components/ui/UiModal.vue'

const props = defineProps<{ modelValue: boolean }>()
const emit = defineEmits<{ 'update:modelValue': [value: boolean] }>()

const visible = computed({
  get: () => props.modelValue,
  set: (value: boolean) => emit('update:modelValue', value),
})

const steps = [
  {
    icon: Users,
    title: '先确认入口',
    lines: [
      '学校管理员：登录后直接进「迎新业务 → 校园地图」。',
      '平台运营：先在顶栏选择学校，再进入同一页面。',
    ],
  },
  {
    icon: ImageIcon,
    title: '1. 换底图',
    lines: [
      '「学校配置 → 学校信息 → 校区管理」编辑主校区。',
      '在「底图图片」点上传，选 JPG/PNG/WebP（≤8MB），保存后回到「校园地图」。',
      '换图后必须重新校准，否则所有点位都会偏移。',
    ],
  },
  {
    icon: Crosshair,
    title: '2. 校准',
    lines: [
      '点右上「底图校准」，在图上点两个你确定位置的地方（如正大门、学生公寓）。',
      '填入这两点的经纬度（可在地图软件搜索后复制），点「应用校准」。',
      '两点要分别靠近图片两端，横向、纵向都拉开；离太近会算不准。',
    ],
  },
  {
    icon: MapPin,
    title: '3. 调点位',
    lines: [
      '已校准时，直接拖动地图上的圆点，松手自动保存，路线距离同步重算。',
      '也可以点圆点 →「编辑点位」，精确修改经纬度、名称、说明。',
      '新增点位：先点左侧「在地图上取点新增」，再点地图上的目标建筑。',
    ],
  },
  {
    icon: Route,
    title: '4. 配路线',
    lines: [
      '切到「路线」页签 →「新增路线」，选起点、终点与通行方式。',
      '保存后系统自动计算距离、耗时与折线；可勾选「设为推荐路线」。',
    ],
  },
  {
    icon: ShieldCheck,
    title: '5. 检查与回退',
    lines: [
      '保存后用手机打开 H5「校园地图」，确认点位压在建筑上。',
      '校错了点右上「还原上次校准」；还原只对同一张底图有效，可再次撤销。',
    ],
  },
]

const tips = [
  '顶部出现琥珀色提示，说明底图换了或还没校准，点「立即校准」处理。',
  '没有进入取点模式时，点击地图空白处不会弹出新增表单，避免误触。',
  '校准前点位按近似范围摆放，可能整体偏移，属正常现象。',
  '底图比例变化较大时，个别点位仍需拖动微调，不必强求一次到位。',
]
</script>

<template>
  <UiModal v-model="visible" title="校园地图维护说明" subtitle="无需改代码，按下面 5 步即可完成换图、校准、调点和配路线" width="lg">
    <div class="grid grid-cols-1 gap-3 sm:grid-cols-2">
      <div
        v-for="step in steps"
        :key="step.title"
        class="rounded-xl border border-paper-line bg-white p-3.5"
      >
        <p class="flex items-center gap-1.5 text-[12.5px] font-semibold text-ink-900">
          <component :is="step.icon" class="h-3.5 w-3.5 text-brand-500" />
          {{ step.title }}
        </p>
        <ul class="mt-2 space-y-1.5">
          <li
            v-for="line in step.lines"
            :key="line"
            class="text-[11.5px] leading-relaxed text-slateish-500"
          >
            · {{ line }}
          </li>
        </ul>
      </div>
    </div>

    <div class="mt-3 rounded-xl bg-amber-50/80 px-3.5 py-3">
      <p class="text-[12px] font-medium text-amber-800">常见坑</p>
      <ul class="mt-1.5 space-y-1">
        <li v-for="tip in tips" :key="tip" class="text-[11.5px] leading-relaxed text-amber-700">
          · {{ tip }}
        </li>
      </ul>
    </div>

    <template #footer>
      <UiButton @click="visible = false">知道了</UiButton>
    </template>
  </UiModal>
</template>
