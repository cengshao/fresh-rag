<script setup lang="ts">
import { computed, onMounted, ref, watch } from 'vue'
import { Megaphone, MessageCircleQuestion } from 'lucide-vue-next'
import PageHeader from '@/components/PageHeader.vue'
import CrudSection from '@/components/CrudSection.vue'
import { hasPerm } from '@/lib/auth'
import UiBadge from '@/components/ui/UiBadge.vue'
import { api, type Paged } from '@/lib/api'
import { currentCampus } from '@/lib/campus'
import { formatDateTime } from '@/lib/format'
import type { ColumnSpec, FieldSpec } from '@/lib/types'

const tab = ref<'notice' | 'faq'>('notice')
const canWrite = computed(() => hasPerm('notice:write'))
const faqCount = ref(0)
const noticeCount = ref(0)

const noticeFields: FieldSpec[] = [
  { key: 'title', label: '公告标题', required: true, span: 12, maxLength: 80, minLength: 4 },
  {
    key: 'notice_type',
    label: '公告类型',
    type: 'select',
    span: 6,
    options: [
      { label: '普通通知', value: 'notice' },
      { label: '紧急提醒', value: 'urgent' },
      { label: '办事指引', value: 'guide' },
    ],
  },
  {
    key: 'status',
    label: '发布状态',
    type: 'select',
    span: 6,
    options: [
      { label: '立即发布', value: 'published' },
      { label: '保存草稿', value: 'draft' },
    ],
  },
  { key: 'summary', label: '摘要', span: 12, placeholder: '一句话说明，显示在列表中', maxLength: 120 },
  { key: 'content', label: '正文', type: 'textarea', rows: 8, span: 12, maxLength: 10000 },
  { key: 'is_top', label: '置顶显示', type: 'switch', span: 6 },
]

const faqFields: FieldSpec[] = [
  { key: 'question', label: '问题', required: true, span: 12, maxLength: 200, minLength: 4 },
  { key: 'answer', label: '答案', type: 'textarea', rows: 5, required: true, span: 12, maxLength: 3000, minLength: 4 },
  {
    key: 'category',
    label: '分类',
    type: 'select',
    span: 6,
    options: ['报到', '缴费', '宿舍', '交通', '资助', '户籍', '校园卡', 'general'].map((v) => ({ label: v, value: v })),
  },
  { key: 'sort_order', label: '排序', type: 'number', span: 6, min: 0, max: 9999, integer: true },
  { key: 'keywords', label: '关键词', span: 12, hint: '问答未命中时用于匹配，逗号分隔', maxLength: 200 },
  { key: 'is_hot', label: '设为热门', type: 'switch', span: 6 },
  { key: 'is_active', label: '启用', type: 'switch', span: 6 },
]

const noticeColumns: ColumnSpec[] = [
  { key: 'title', label: '标题', max: 34 },
  { key: 'notice_type', label: '类型', width: '110px' },
  { key: 'status', label: '状态', width: '100px' },
  { key: 'is_top', label: '置顶', width: '80px', align: 'center' },
  { key: 'published_at', label: '发布时间', width: '160px', mono: true },
  { key: 'view_count', label: '浏览', width: '80px', align: 'right', mono: true },
]

const faqColumns: ColumnSpec[] = [
  { key: 'question', label: '问题', max: 36 },
  { key: 'category', label: '分类', width: '100px' },
  { key: 'is_hot', label: '热门', width: '80px', align: 'center' },
  { key: 'hit_count', label: '命中', width: '80px', align: 'right', mono: true },
  { key: 'is_active', label: '启用', width: '80px', align: 'center' },
]

const noticeQuery = computed(() => ({ campus_id: currentCampus.value?.id }))
const faqQuery = computed(() => ({ campus_id: currentCampus.value?.id }))

async function loadCounts(): Promise<void> {
  if (!currentCampus.value) return
  try {
    const [n, f] = await Promise.all([
      api.get<Paged<Record<string, unknown>>>('/admin/notice/notices', { campus_id: currentCampus.value.id, size: 1 }),
      api.get<Paged<Record<string, unknown>>>('/admin/notice/faqs', { campus_id: currentCampus.value.id, size: 1 }),
    ])
    noticeCount.value = n.total
    faqCount.value = f.total
  } catch (err) {
    console.error('[notice] 统计失败', err)
  }
}

watch(() => currentCampus.value?.id, loadCounts)
onMounted(loadCounts)
</script>

<template>
  <div>
    <PageHeader
      eyebrow="Announcements"
      title="公告与常见问题"
      description="公告会出现在 H5 首页跑马灯与通知列表；常见问题在 AI 无法命中知识库时作为兜底内容展示，也会成为推荐提问。"
    >
      <UiBadge tone="blue">公告 {{ noticeCount }}</UiBadge>
      <UiBadge tone="teal">FAQ {{ faqCount }}</UiBadge>
    </PageHeader>

    <div class="mb-4 inline-flex rounded-lg border border-paper-line bg-white p-1">
      <button
        v-for="t in [
          { key: 'notice', label: '通知公告', icon: Megaphone },
          { key: 'faq', label: '常见问题', icon: MessageCircleQuestion },
        ]"
        :key="t.key"
        class="flex items-center gap-1.5 rounded-md px-3.5 py-1.5 text-[13px] font-medium transition"
        :class="tab === t.key ? 'bg-brand-50 text-brand-600' : 'text-slateish-500 hover:text-ink-800'"
        @click="tab = t.key as 'notice' | 'faq'"
      >
        <component :is="t.icon" class="h-3.5 w-3.5" />
        {{ t.label }}
      </button>
    </div>

    <CrudSection
      v-if="tab === 'notice'"
      key="notice"
      :can-write="canWrite"
      api-path="/admin/notice/notices"
      entity-name="公告"
      subtitle="置顶公告会显示在新生首页第一条"
      :columns="noticeColumns"
      :fields="noticeFields"
      :defaults="{ status: 'published', notice_type: 'notice', campus_id: currentCampus?.id, is_top: false }"
      :query="noticeQuery"
      :badge-map="{
        status: { published: { label: '已发布', tone: 'green' }, draft: { label: '草稿', tone: 'slate' } },
        notice_type: { notice: { label: '通知', tone: 'blue' }, urgent: { label: '紧急', tone: 'red' }, guide: { label: '指引', tone: 'teal' } },
      }"
      empty-hint="发布报到须知、接站安排等公告，减少新生反复询问。"
      @changed="loadCounts"
    >
    </CrudSection>

    <CrudSection
      v-else
      key="faq"
      :can-write="canWrite"
      api-path="/admin/notice/faqs"
      entity-name="常见问题"
      subtitle="热门问题会作为 AI 助手的推荐提问展示"
      :columns="faqColumns"
      :fields="faqFields"
      :defaults="{ campus_id: currentCampus?.id, category: '报到', is_active: true, is_hot: false, sort_order: 0 }"
      :query="faqQuery"
      :badge-map="{
        is_hot: { true: { label: '热门', tone: 'amber' } },
        is_active: { true: { label: '启用', tone: 'green' }, false: { label: '停用', tone: 'slate' } },
      }"
      empty-hint="把高频问题整理成 FAQ，既能减少人工咨询，也能提升问答兜底体验。"
      @changed="loadCounts"
    />

    <div class="mt-4 rounded-xl border border-paper-line bg-white/70 px-4 py-3 text-[11px] leading-relaxed text-slateish-500">
      提示：公告与 FAQ 的发布时间由系统在发布时自动记录；已发布公告修改后会立即在新端生效，无需重新发布。
      <span class="ml-1 text-slateish-400">最近更新：{{ formatDateTime(new Date().toISOString()) }}</span>
    </div>
  </div>
</template>
