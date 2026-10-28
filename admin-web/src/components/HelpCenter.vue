<script setup lang="ts">
import { computed, ref } from 'vue'
import { CircleHelp, Compass, ListChecks, MessageCircleQuestion } from 'lucide-vue-next'
import UiBadge from '@/components/ui/UiBadge.vue'
import UiButton from '@/components/ui/UiButton.vue'
import UiModal from '@/components/ui/UiModal.vue'

const props = defineProps<{ modelValue: boolean }>()
const emit = defineEmits<{ 'update:modelValue': [value: boolean] }>()

const visible = computed({
  get: () => props.modelValue,
  set: (value: boolean) => emit('update:modelValue', value),
})

const tab = ref<'start' | 'terms' | 'faq'>('start')

const steps = [
  {
    title: '1. 补全学校信息',
    desc: '填写学校名称、校区和报到时间；校区底图可以稍后再传。',
    to: '/school',
  },
  {
    title: '2. 建立组织架构',
    desc: '先建院系，再建专业、宿舍楼和报到点。新生名单会按院系名称匹配。',
    to: '/org',
  },
  {
    title: '3. 配置迎新流程',
    desc: '决定新生报到要经过哪些环节、哪些环节需要人工核验。',
    to: '/flows',
  },
  {
    title: '4. 上传校园底图并校准',
    desc: '上传平面图后，在地图上点两个已知位置完成校准，点位才会落在建筑上。',
    to: '/map',
  },
  {
    title: '5. 导入新生名单',
    desc: '下载模板填好后导入；建议先预检，确认没有问题再正式导入。',
    to: '/students',
  },
]

const terms = [
  ['底图 / 平面图', '学校的校园地图图片；不是高德地图截图也可以。'],
  ['校准', '告诉系统图片上两个位置的真实坐标，让点位能压准建筑。'],
  ['环节', '新生报到流程中的一步，例如“信息确认”“材料上传”。'],
  ['核验', '老师确认新生这一步真的完成了。'],
  ['文档分段', '知识库把长文档切成小段，方便问答时找到相关内容。'],
  ['建立检索索引', '让上传的文档能被 AI 问答搜索到，处理需要一小段时间。'],
  ['回收站', '删除的内容先放这里，确认不再需要后再彻底删除。'],
]

const faqs = [
  ['为什么保存时提示“有填写项不符合要求”？', '系统会把有问题的输入框标红，并在弹窗顶部列出需要修改的字段，照着改即可。'],
  ['换了底图，点位为什么全偏了？', '换图后必须重新校准。进入「校园地图」点「底图校准」，选两个已知位置重新取点。'],
  ['为什么有的菜单看不到？', '菜单按账号权限显示。需要新增权限时联系学校管理员或平台管理员。'],
  ['导入名单后能撤销吗？', '可以。导入结果里提供「撤销本次导入」，但只撤销本批次新建的新生，已更新的记录不会回退。'],
  ['忘记密码怎么办？', '联系学校管理员在「账号与审计」中重置密码；新生请联系辅导员。'],
  ['出现“请求编号”是什么？', '这是本次操作的追踪编号。报障时把编号发给管理员，可以快速定位日志。'],
]

function go(): void {
  visible.value = false
}
</script>

<template>
  <UiModal
    v-model="visible"
    title="帮助中心"
    subtitle="给非技术老师的操作指引；完整手册见 docs/26-学校管理员上手指南"
    width="lg"
  >
    <div class="mb-4 inline-flex rounded-lg border border-paper-line bg-white p-1">
      <button
        v-for="item in [
          { key: 'start', label: '快速开始', icon: Compass },
          { key: 'terms', label: '术语表', icon: ListChecks },
          { key: 'faq', label: '常见问题', icon: MessageCircleQuestion },
        ]"
        :key="item.key"
        class="flex items-center gap-1.5 rounded-md px-3 py-1.5 text-[12.5px] font-medium transition"
        :class="tab === item.key ? 'bg-brand-50 text-brand-600' : 'text-slateish-500 hover:text-ink-800'"
        @click="tab = item.key as typeof tab"
      >
        <component :is="item.icon" class="h-3.5 w-3.5" />
        {{ item.label }}
      </button>
    </div>

    <div v-if="tab === 'start'" class="space-y-2.5">
      <div class="rounded-lg bg-brand-50/60 px-3 py-2 text-[12px] leading-relaxed text-brand-700">
        <p class="flex items-center gap-1.5 font-medium"><CircleHelp class="h-3.5 w-3.5" />先用学校管理员账号完成下面 5 步，新生就能正常报到。</p>
        <p class="mt-1">平台运营需要先在顶栏选择学校，再按同样步骤配置。辅导员只负责审核与现场核销。</p>
      </div>
      <RouterLink
        v-for="(step, index) in steps"
        :key="step.title"
        :to="step.to"
        class="block rounded-xl border border-paper-line bg-white px-3.5 py-3 transition hover:border-brand-200 hover:bg-brand-50/30"
        @click="go"
      >
        <p class="flex items-center gap-2 text-[13px] font-medium text-ink-900">
          <span class="grid h-5 w-5 place-items-center rounded-full bg-brand-500 text-[11px] text-white">{{ index + 1 }}</span>
          {{ step.title }}
        </p>
        <p class="mt-1 pl-7 text-[12px] leading-relaxed text-slateish-500">{{ step.desc }}</p>
      </RouterLink>
    </div>

    <div v-else-if="tab === 'terms'" class="overflow-hidden rounded-xl border border-paper-line">
      <dl class="divide-y divide-paper-line/70">
        <div v-for="term in terms" :key="term[0]" class="grid grid-cols-[8rem_1fr] gap-3 px-3.5 py-2.5">
          <dt class="text-[12.5px] font-medium text-ink-900">{{ term[0] }}</dt>
          <dd class="text-[12px] leading-relaxed text-slateish-500">{{ term[1] }}</dd>
        </div>
      </dl>
    </div>

    <div v-else class="space-y-2">
      <details
        v-for="faq in faqs"
        :key="faq[0]"
        class="rounded-lg border border-paper-line bg-white px-3.5 py-2.5"
      >
        <summary class="cursor-pointer text-[12.5px] font-medium text-ink-900">{{ faq[0] }}</summary>
        <p class="mt-1.5 text-[12px] leading-relaxed text-slateish-500">{{ faq[1] }}</p>
      </details>
    </div>

    <div class="mt-3 flex items-center justify-between rounded-lg bg-paper-soft px-3 py-2 text-[11.5px] text-slateish-500">
      <span>找不到答案？先看完整手册，或联系平台管理员。</span>
      <UiBadge tone="blue">管理员手册 docs/26</UiBadge>
    </div>

    <template #footer>
      <UiButton @click="visible = false">关闭</UiButton>
    </template>
  </UiModal>
</template>
