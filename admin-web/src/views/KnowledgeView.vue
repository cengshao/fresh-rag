<script setup lang="ts">
import { computed, onMounted, ref, watch } from 'vue'
import {
  BookOpen, CircleAlert, FileText, Loader2, RefreshCw, Send, Sparkles, Trash2, Upload,
} from 'lucide-vue-next'
import PageHeader from '@/components/PageHeader.vue'
import UiButton from '@/components/ui/UiButton.vue'
import UiBadge from '@/components/ui/UiBadge.vue'
import UiModal from '@/components/ui/UiModal.vue'
import { api, type Paged } from '@/lib/api'
import { hasPerm } from '@/lib/auth'
import { currentCampus, hasCampus } from '@/lib/campus'
import { DOC_STATUS, formatBytes, formatDateTime, truncate } from '@/lib/format'
import { reportError, toast } from '@/lib/toast'

interface Doc {
  id: string
  title: string
  category: string
  file_name: string
  file_type: string
  file_size: number
  status: string
  error_message: string
  chunk_count: number
  char_count: number
  is_enabled: boolean
  indexed_at: string
  created_at: string
}

interface Hit {
  chunk_id: string
  document_title: string
  content: string
  heading: string
  page_no: number
  rerank_score: number
  vector_score: number
  keyword_score: number
}

interface AskResult {
  answer: string
  citations: { index: number; document_title: string; snippet: string; page_no: number }[]
  stats: Record<string, number>
  suggestions: { id: string; question: string; answer: string }[]
  is_fallback: boolean
}

const docs = ref<Doc[]>([])
const loading = ref(true)
const stats = ref<Record<string, number>>({})
const uploadOpen = ref(false)
const canWrite = computed(() => hasPerm('knowledge:write'))
const removing = ref(false)
const canChat = computed(() => hasPerm('knowledge:chat'))
const uploading = ref(false)
const uploadFile = ref<File | null>(null)
const uploadTitle = ref('')
const uploadCategory = ref('报到')
const chunkDoc = ref<Doc | null>(null)
const chunks = ref<{ id: string; chunk_index: number; content: string; heading: string; tokens: number }[]>([])
const chunkLoading = ref(false)
const confirmDelete = ref<Doc | null>(null)

const question = ref('报到需要带哪些材料？')
const asking = ref(false)
const result = ref<AskResult | null>(null)
const showHits = ref(false)
const showAdvanced = ref(false)
const hits = ref<Hit[]>([])
const hitLoading = ref(false)

const categories = ['报到', '缴费', '宿舍', '交通', '资助', '户籍', '校园卡', 'general']
const presets = [
  '报到需要带哪些材料？',
  '宿舍可以调换吗？',
  '家长车辆能进校吗？',
  '绿色通道怎么申请？',
]

const readyCount = computed(() => docs.value.filter((d) => d.status === 'ready').length)
const pendingCount = computed(() => docs.value.filter((d) => ['pending', 'parsing', 'indexing'].includes(d.status)).length)

async function load(): Promise<void> {
  if (!currentCampus.value) {
    loading.value = false
    return
  }
  loading.value = true
  try {
    const [list, st] = await Promise.all([
      api.get<Paged<Doc>>('/admin/knowledge/documents', { campus_id: currentCampus.value.id, size: 100 }),
      api.get<Record<string, number>>('/admin/knowledge/stats', { campus_id: currentCampus.value.id }).catch(() => ({})),
    ])
    docs.value = list.items
    stats.value = st
  } catch (err) {
    reportError(err, '加载知识库失败')
  } finally {
    loading.value = false
  }
}

function pickFile(e: Event): void {
  const input = e.target as HTMLInputElement
  const file = input.files?.[0]
  if (!file) return
  const ext = file.name.split('.').pop()?.toLowerCase() || ''
  if (!['pdf', 'docx', 'xlsx', 'csv', 'txt', 'md', 'html', 'htm'].includes(ext)) {
    toast.error('文件格式不支持', '请上传 PDF、Word、Excel、CSV、TXT、Markdown 或 HTML')
    input.value = ''
    return
  }
  if (file.size > 30 * 1024 * 1024) {
    toast.error('文件过大', '单个文档不能超过 30MB，扫描件请先做 OCR')
    input.value = ''
    return
  }
  uploadFile.value = file
  if (!uploadTitle.value) uploadTitle.value = file.name.replace(/\.[^.]+$/, '').slice(0, 80)
}

async function upload(): Promise<void> {
  if (!currentCampus.value) return
  if (!uploadFile.value) {
    toast.error('请选择要上传的文件')
    return
  }
  const title = uploadTitle.value.trim() || uploadFile.value.name
  if (title.length > 80) {
    toast.error('标题过长', '文档标题不能超过 80 个字符')
    return
  }
  uploading.value = true
  try {
    const form = new FormData()
    form.append('campus_id', currentCampus.value.id)
    form.append('title', title)
    form.append('category', uploadCategory.value)
    form.append('file', uploadFile.value)
    await api.upload('/admin/knowledge/documents', form)
    toast.success('文档已上传', '系统正在后台整理资料，稍后刷新查看状态')
    uploadOpen.value = false
    uploadFile.value = null
    uploadTitle.value = ''
    await load()
    window.setTimeout(load, 4000)
  } catch (err) {
    reportError(err, '上传失败')
  } finally {
    uploading.value = false
  }
}

async function reindex(doc: Doc): Promise<void> {
  try {
    await api.post(`/admin/knowledge/documents/${doc.id}/reindex`)
    toast.info('已提交重建任务', doc.title)
    await load()
    window.setTimeout(load, 4000)
  } catch (err) {
    reportError(err, '重建索引失败')
  }
}

async function openChunks(doc: Doc): Promise<void> {
  chunkDoc.value = doc
  chunkLoading.value = true
  chunks.value = []
  try {
    const res = await api.get<Paged<{ id: string; chunk_index: number; content: string; heading: string; tokens: number }>>(
      `/admin/knowledge/documents/${doc.id}/chunks`,
      { size: 50 },
    )
    chunks.value = res.items
  } catch (err) {
    reportError(err, '加载文档分段失败')
  } finally {
    chunkLoading.value = false
  }
}

async function remove(): Promise<void> {
  if (!confirmDelete.value || removing.value) return
  removing.value = true
  try {
    await api.del(`/admin/knowledge/documents/${confirmDelete.value.id}`)
    toast.success('文档与索引已删除')
    confirmDelete.value = null
    await load()
  } catch (err) {
    reportError(err, '删除失败')
  } finally {
    removing.value = false
    confirmDelete.value = null
  }
}

async function ask(preset?: string): Promise<void> {
  if (!canChat.value) return
  if (!currentCampus.value) return
  const q = (preset || question.value).trim()
  if (q.length < 2) {
    toast.error('请输入问题', '至少 2 个字符，便于检索知识库')
    return
  }
  if (q.length > 200) {
    toast.error('问题过长', '请把问题控制在 200 个字符以内')
    return
  }
  question.value = q
  asking.value = true
  result.value = null
  try {
    const res = await api.post<AskResult>('/admin/knowledge/ask', { question: q, campus_id: currentCampus.value.id })
    result.value = res
    if (showHits.value) await search()
  } catch (err) {
    reportError(err, '问答失败')
  } finally {
    asking.value = false
  }
}

async function search(): Promise<void> {
  if (!currentCampus.value) return
  hitLoading.value = true
  try {
    const res = await api.post<{ hits: Hit[] }>('/admin/knowledge/search', {
      query: question.value,
      campus_id: currentCampus.value.id,
      rerank_top_n: 8,
    })
    hits.value = res.hits
  } catch (err) {
    reportError(err, '检索失败')
  } finally {
    hitLoading.value = false
  }
}

async function toggleHits(): Promise<void> {
  showHits.value = !showHits.value
  if (showHits.value) await search()
}

watch(() => currentCampus.value?.id, load)
onMounted(load)
</script>

<template>
  <div>
    <PageHeader
      eyebrow="Knowledge Base"
      title="知识库与问答测试"
      description="上传学校官方文档，系统会自动整理成新生问答资料。可在右侧测试常见问题能否答对，答不出来时补充文档即可。"
    >
      <UiButton variant="outline" size="sm" :loading="loading" @click="load">
        <template #icon><RefreshCw class="h-3.5 w-3.5" /></template>
        刷新
      </UiButton>
      <UiButton v-if="canWrite" size="sm" :disabled="!hasCampus" @click="uploadOpen = true">
        <template #icon><Upload class="h-3.5 w-3.5" /></template>
        上传文档
      </UiButton>
    </PageHeader>

    <div v-if="!hasCampus" class="card px-6 py-10 text-center text-sm text-slateish-500">
      请先在「学校信息」中创建校区。
    </div>

    <template v-else>
      <div class="mb-4 grid grid-cols-2 gap-3 sm:grid-cols-4">
        <div class="card px-4 py-3">
          <p class="text-xs text-slateish-500">文档总数</p>
          <p class="num mt-1 text-xl font-semibold text-ink-900">{{ docs.length }}</p>
        </div>
        <div class="card px-4 py-3">
          <p class="text-xs text-slateish-500">已就绪</p>
          <p class="num mt-1 text-xl font-semibold text-emerald-600">{{ readyCount }}</p>
        </div>
        <div class="card px-4 py-3">
          <p class="text-xs text-slateish-500">索引中</p>
          <p class="num mt-1 text-xl font-semibold text-amber-600">{{ pendingCount }}</p>
        </div>
        <div class="card px-4 py-3">
          <p class="text-xs text-slateish-500">已处理段落 / 累计提问</p>
          <p class="num mt-1 text-xl font-semibold text-ink-900">
            {{ stats.chunk_count ?? 0 }} <span class="text-xs text-slateish-400">/ {{ stats.total_queries ?? 0 }}</span>
          </p>
        </div>
      </div>

      <div class="grid grid-cols-1 gap-4 xl:grid-cols-[1.15fr_1fr]">
        <!-- 文档列表 -->
        <section class="card overflow-hidden">
          <header class="flex items-center justify-between border-b border-paper-line px-5 py-3.5">
            <div>
              <h3 class="text-[15px] font-semibold text-ink-900">知识文档</h3>
              <p class="mt-0.5 text-xs text-slateish-500">支持 PDF / Word / Excel / Markdown / HTML</p>
            </div>
            <div class="flex items-center gap-2">
              <UiBadge :tone="pendingCount ? 'amber' : 'green'" dot>
                {{ pendingCount ? '整理中' : '可用于问答' }}
              </UiBadge>
              <button
                class="rounded-md border border-paper-line px-2 py-1 text-xs text-slateish-500 hover:border-brand-200 hover:text-brand-600"
                @click="showAdvanced = !showAdvanced"
              >
                {{ showAdvanced ? '收起高级信息' : '高级信息' }}
              </button>
            </div>
          </header>

          <div v-if="loading" class="space-y-2 p-4">
            <div v-for="i in 4" :key="i" class="skeleton h-14 w-full" />
          </div>

          <ul v-else-if="docs.length" class="divide-y divide-paper-line/70">
            <li v-for="doc in docs" :key="doc.id" class="group px-5 py-3 transition hover:bg-paper-soft/60">
              <div class="flex items-start justify-between gap-3">
                <div class="min-w-0 flex-1">
                  <div class="flex flex-wrap items-center gap-1.5">
                    <FileText class="h-3.5 w-3.5 shrink-0 text-slateish-400" />
                    <p class="truncate text-[13px] font-medium text-ink-900">{{ doc.title }}</p>
                    <UiBadge :tone="DOC_STATUS[doc.status]?.tone || 'slate'" dot>
                      {{ DOC_STATUS[doc.status]?.label || doc.status }}
                    </UiBadge>
                    <span class="tag bg-ink-900/[0.04] text-xs text-slateish-500">{{ doc.category }}</span>
                  </div>
                  <p class="mt-1 flex flex-wrap items-center gap-2 text-xs text-slateish-500">
                    <span>{{ doc.file_type.toUpperCase() }}</span>
                    <span>{{ formatBytes(doc.file_size) }}</span>
                    <span>
                      {{ doc.char_count }} 字
                      <template v-if="showAdvanced"> · {{ doc.chunk_count }} 段</template>
                    </span>
                    <span v-if="doc.indexed_at">索引于 {{ formatDateTime(doc.indexed_at) }}</span>
                  </p>
                  <p v-if="doc.status === 'failed'" class="mt-1 flex items-start gap-1 text-[11px] leading-relaxed text-red-500">
                    <CircleAlert class="mt-0.5 h-3 w-3 shrink-0" />
                    处理失败：{{ truncate(doc.error_message, 100) }}。可重新上传或点右侧按钮重建索引。
                  </p>
                </div>
                <div class="flex shrink-0 items-center gap-0.5 opacity-0 transition group-hover:opacity-100">
                  <button
                    v-if="canWrite && ['pending', 'failed', 'parsing', 'indexing'].includes(doc.status)"
                    class="rounded p-1.5 text-slateish-400 hover:bg-brand-50 hover:text-brand-600"
                    title="重建索引"
                    @click="reindex(doc)"
                  >
                    <RefreshCw class="h-3.5 w-3.5" />
                  </button>
                  <button
                    class="rounded p-1.5 text-slateish-400 hover:bg-brand-50 hover:text-brand-600"
                    title="查看文档分段"
                    @click="openChunks(doc)"
                  >
                    <BookOpen class="h-3.5 w-3.5" />
                  </button>
                  <button
                    class="rounded p-1.5 text-slateish-400 hover:bg-red-50 hover:text-red-500"
                    title="删除"
                    v-if="canWrite"
                    @click="confirmDelete = doc"
                  >
                    <Trash2 class="h-3.5 w-3.5" />
                  </button>
                </div>
              </div>
            </li>
          </ul>

          <div v-else class="flex flex-col items-center px-6 py-14 text-center">
            <div class="grid h-11 w-11 place-items-center rounded-2xl bg-brand-50">
              <BookOpen class="h-5 w-5 text-brand-500" />
            </div>
            <p class="mt-3 text-sm font-medium text-ink-900">知识库还是空的</p>
            <p class="mt-1 max-w-sm text-[12px] leading-relaxed text-slateish-500">
              上传《新生报到手册》《校园交通指南》等官方文档，AI 助手就能基于这些内容回答新生提问。
            </p>
            <UiButton v-if="canWrite" size="sm" class="mt-3" @click="uploadOpen = true">上传第一份文档</UiButton>
          </div>
        </section>

        <!-- 问答测试台 -->
        <section class="card flex flex-col overflow-hidden">
          <header class="flex items-center justify-between border-b border-paper-line px-5 py-3.5">
            <div>
              <h3 class="flex items-center gap-1.5 text-[15px] font-semibold text-ink-900">
                <Sparkles class="h-4 w-4 text-brand-500" />
                问答测试台
              </h3>
              <p class="mt-0.5 text-xs text-slateish-500">
                模型 {{ stats.provider || 'mock' }} · 平均 {{ stats.avg_latency_ms ?? 0 }} ms
              </p>
            </div>
            <button
              v-if="showAdvanced"
              class="rounded-md border px-2 py-1 text-[11px] transition"
              :class="showHits ? 'border-brand-200 bg-brand-50 text-brand-600' : 'border-paper-line text-slateish-500'"
              @click="toggleHits"
            >
              匹配到的资料
            </button>
          </header>

          <div class="min-h-[220px] flex-1 space-y-3 overflow-y-auto px-5 py-4">
            <div class="flex flex-wrap gap-1.5">
              <button
                v-for="p in presets"
                :key="p"
                class="rounded-full border border-paper-line px-2.5 py-1 text-xs text-slateish-500 transition hover:border-brand-200 hover:text-brand-600"
                @click="ask(p)"
              >
                {{ p }}
              </button>
            </div>

            <div v-if="asking" class="flex items-center gap-2 py-6 text-[12px] text-slateish-400">
              <Loader2 class="h-3.5 w-3.5 animate-spin" />
              正在检索并生成回答…
            </div>

            <div v-else-if="result" class="animate-fade-up space-y-3">
              <div class="rounded-xl rounded-tl-sm border border-paper-line bg-paper-soft/70 px-3.5 py-3">
                <p class="whitespace-pre-wrap text-[13px] leading-relaxed text-ink-800">{{ result.answer }}</p>
              </div>

              <div v-if="result.citations.length" class="rounded-xl border border-brand-100 bg-brand-50/40 px-3.5 py-2.5">
                <p class="mb-1.5 text-[11px] font-medium text-brand-700">引用来源</p>
                <ul class="space-y-1">
                  <li v-for="c in result.citations" :key="c.index" class="text-[11px] leading-relaxed text-slateish-600">
                    <span class="num font-semibold text-brand-600">[{{ c.index }}]</span>
                    《{{ c.document_title }}》<span v-if="c.page_no">第 {{ c.page_no }} 页</span>
                    — {{ truncate(c.snippet, 60) }}
                  </li>
                </ul>
              </div>

              <div v-if="result.suggestions.length" class="rounded-xl border border-amber-100 bg-amber-50/50 px-3.5 py-2.5">
                <p class="mb-1 text-[11px] font-medium text-amber-700">没有找到相关资料，可以展示相关常见问题</p>
                <ul class="space-y-0.5">
                  <li v-for="s in result.suggestions" :key="s.id" class="text-[11px] text-slateish-600">· {{ s.question }}</li>
                </ul>
              </div>

              <div v-if="showAdvanced" class="flex flex-wrap gap-1.5 text-xs text-slateish-500">
                <span class="tag bg-ink-900/[0.04]">匹配资料 {{ result.stats.vector_hits ?? 0 }} 段</span>
                <span class="tag bg-ink-900/[0.04]">关键词命中 {{ result.stats.keyword_hits ?? 0 }} 次</span>
                <span class="tag bg-ink-900/[0.04]">返回 {{ result.stats.returned ?? 0 }} 段</span>
                <span class="tag bg-ink-900/[0.04]">耗时 {{ result.stats.latency_ms ?? 0 }} 毫秒</span>
              </div>

              <div v-if="showHits" class="space-y-1.5">
                <p class="text-[11px] font-medium text-ink-800">匹配到的资料（按相关度排序）</p>
                <div v-if="hitLoading" class="skeleton h-16 w-full" />
                <template v-else>
                  <div
                    v-for="(h, i) in hits"
                    :key="h.chunk_id"
                    class="rounded-lg border border-paper-line p-2.5"
                  >
                    <div class="flex items-center justify-between gap-2">
                      <p class="truncate text-[11px] font-medium text-ink-800">
                        [{{ i + 1 }}] {{ h.document_title }}
                        <span v-if="h.heading" class="text-slateish-400">· {{ truncate(h.heading, 18) }}</span>
                      </p>
                      <span class="num shrink-0 text-[10px] text-brand-600">{{ h.rerank_score.toFixed(3) }}</span>
                    </div>
                    <p class="mt-1 text-[11px] leading-relaxed text-slateish-500">{{ truncate(h.content, 100) }}</p>
                  </div>
                </template>
              </div>
            </div>

            <div v-else class="py-8 text-center text-[12px] leading-relaxed text-slateish-400">
              输入问题后点击发送，可查看回答与引用来源。<br />
              建议先用「报到需要带哪些材料」测试资料是否已经可用。
            </div>
          </div>

          <footer class="border-t border-paper-line p-3">
            <div class="flex items-center gap-2">
              <input
                v-model="question"
                class="field w-auto min-w-0 flex-1 py-2"
                maxlength="200"
                placeholder="输入新生可能提出的问题…"
                @keyup.enter="ask()"
              />
              <UiButton class="shrink-0 whitespace-nowrap" :loading="asking" :disabled="!canChat" @click="ask()">
                <template #icon><Send class="h-3.5 w-3.5" /></template>
                提问
              </UiButton>
            </div>
          </footer>
        </section>
      </div>
    </template>

    <!-- 上传 -->
    <UiModal v-model="uploadOpen" title="上传知识文档" subtitle="上传后系统会自动整理成可用于问答的资料" width="md">
      <div class="space-y-4">
        <label class="block">
          <span class="mb-1.5 block text-[13px] font-medium text-ink-800">选择文件</span>
          <input
            type="file"
            accept=".pdf,.docx,.xlsx,.csv,.txt,.md,.html,.htm"
            class="field cursor-pointer py-2 text-[12px] file:mr-3 file:rounded-md file:border-0 file:bg-brand-50 file:px-3 file:py-1 file:text-[12px] file:text-brand-600"
            @change="pickFile"
          />
          <span class="mt-1 block text-xs text-slateish-500">单文件不超过 30MB，扫描件请先做 OCR</span>
        </label>
        <label class="block">
          <span class="mb-1.5 block text-[13px] font-medium text-ink-800">文档标题</span>
          <input v-model="uploadTitle" class="field" maxlength="80" placeholder="如：2027 级新生报到手册" />
          <span class="mt-1 block text-right text-[10.5px] text-slateish-400">{{ uploadTitle.length }}/80</span>
        </label>
        <label class="block">
          <span class="mb-1.5 block text-[13px] font-medium text-ink-800">分类</span>
          <select v-model="uploadCategory" class="field cursor-pointer">
            <option v-for="c in categories" :key="c" :value="c">{{ c }}</option>
          </select>
        </label>
      </div>
      <template #footer>
        <UiButton variant="ghost" @click="uploadOpen = false">取消</UiButton>
        <UiButton :loading="uploading" @click="upload">上传并建立索引</UiButton>
      </template>
    </UiModal>

    <!-- 文档分段 -->
    <UiModal
      :model-value="Boolean(chunkDoc)"
      :title="`文档分段预览 · ${chunkDoc?.title || ''}`"
      subtitle="系统把长文档拆成小段，问答时会引用对应段落和页码"
      width="lg"
      @update:model-value="chunkDoc = null"
    >
      <div v-if="chunkLoading" class="space-y-2">
        <div v-for="i in 4" :key="i" class="skeleton h-20 w-full" />
      </div>
      <div v-else class="max-h-[60vh] space-y-2 overflow-y-auto">
        <div v-for="c in chunks" :key="c.id" class="rounded-lg border border-paper-line p-3">
          <div class="flex items-center justify-between">
            <p class="text-[11px] font-medium text-brand-600">
              #{{ c.chunk_index + 1 }}
              <span v-if="c.heading" class="ml-1 text-slateish-400">{{ c.heading }}</span>
            </p>
            <span class="num text-xs text-slateish-500">{{ c.tokens }} tokens</span>
          </div>
          <p class="mt-1.5 whitespace-pre-wrap text-[12px] leading-relaxed text-slateish-600">{{ c.content }}</p>
        </div>
        <p v-if="!chunks.length" class="py-8 text-center text-[12px] text-slateish-400">
          还没有分段，请先重建索引
        </p>
      </div>
    </UiModal>

    <UiModal :model-value="Boolean(confirmDelete)" title="删除文档" width="sm" @update:model-value="confirmDelete = null">
      <p class="text-sm leading-relaxed text-slateish-600">
        删除「{{ confirmDelete?.title }}」后，AI 助手将不再引用这份文档。
      </p>
      <template #footer>
        <UiButton variant="ghost" @click="confirmDelete = null">取消</UiButton>
        <UiButton variant="danger" :loading="removing" @click="remove">删除</UiButton>
      </template>
    </UiModal>
  </div>
</template>
