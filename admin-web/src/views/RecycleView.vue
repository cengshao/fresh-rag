<script setup lang="ts">
import { onMounted, ref } from 'vue'
import { RotateCcw, Trash2 } from 'lucide-vue-next'
import PageHeader from '@/components/PageHeader.vue'
import UiButton from '@/components/ui/UiButton.vue'
import UiBadge from '@/components/ui/UiBadge.vue'
import UiModal from '@/components/ui/UiModal.vue'
import { api } from '@/lib/api'
import { formatDateTime } from '@/lib/format'
import { reportError, toast } from '@/lib/toast'

interface RecycleItem {
  id: string
  entity: string
  label: string
  item_id: string
  name: string
  deleted_by: string
  deleted_at: string
}

interface SoftDeletedItem {
  id: string
  kind: 'student' | 'user'
  label: string
  name: string
  deleted_at: string
}

const items = ref<RecycleItem[]>([])
const softItems = ref<SoftDeletedItem[]>([])
const loading = ref(true)
const restoring = ref('')
const purgeTarget = ref<RecycleItem | null>(null)
const purging = ref(false)
const loadError = ref(false)

async function load(): Promise<void> {
  loading.value = true
  loadError.value = false
  try {
    const [res, soft] = await Promise.all([
      api.get<{ items: RecycleItem[] }>('/admin/recycle-bin'),
      api.get<{ items: SoftDeletedItem[] }>('/admin/recycle-bin/soft-deleted'),
    ])
    items.value = res.items
    softItems.value = soft.items
  } catch (err) {
    reportError(err, '加载回收站失败')
    loadError.value = true
  } finally {
    loading.value = false
  }
}

async function restore(item: RecycleItem): Promise<void> {
  restoring.value = item.id
  try {
    await api.post(`/admin/recycle-bin/${item.id}/restore`)
    toast.success('已恢复', `${item.label}「${item.name}」已回到原位置`)
    await load()
  } catch (err) {
    reportError(err, '恢复失败，原记录可能已被重建')
  } finally {
    restoring.value = ''
  }
}

async function restoreSoft(item: SoftDeletedItem): Promise<void> {
  restoring.value = item.id
  try {
    await api.post(`/admin/recycle-bin/soft-deleted/${item.kind}/${item.id}/restore`)
    toast.success('已恢复', `${item.name} 已重新启用`)
    await load()
  } catch (err) {
    reportError(err, '恢复失败，请刷新后重试')
  } finally {
    restoring.value = ''
  }
}

async function purge(): Promise<void> {
  if (!purgeTarget.value || purging.value) return
  purging.value = true
  try {
    await api.del(`/admin/recycle-bin/${purgeTarget.value.id}`)
    toast.success('已彻底删除')
    purgeTarget.value = null
    await load()
  } catch (err) {
    reportError(err, '彻底删除失败')
  } finally {
    purging.value = false
  }
}

onMounted(load)
</script>

<template>
  <div>
    <PageHeader
      eyebrow="Recycle Bin"
      title="回收站"
      subtitle="删除的地图点位、路线、公告和常见问题会先放到这里，确认不需要后再彻底删除。列表最多显示最近 100 条回收记录与各 200 条软删除记录。"
    >
      <UiButton variant="outline" size="sm" :loading="loading" @click="load">刷新</UiButton>
    </PageHeader>

    <div class="card overflow-hidden">
      <div v-if="loading" class="space-y-2 p-4">
        <div v-for="i in 4" :key="i" class="skeleton h-12 w-full" />
      </div>

      <div v-else-if="loadError" class="flex flex-col items-center gap-2 px-6 py-16 text-center">
        <p class="text-sm font-medium text-ink-800">加载回收站失败</p>
        <p class="text-xs text-slateish-500">可能是网络中断或权限不足</p>
        <UiButton size="sm" variant="outline" @click="load">重新加载</UiButton>
      </div>

      <div v-else-if="!items.length" class="px-6 py-16 text-center">
        <p class="text-sm font-medium text-ink-800">回收站是空的</p>
        <p class="mt-1 text-xs text-slateish-500">删除内容后会先出现在这里，可以随时恢复。</p>
      </div>

      <ul v-else class="divide-y divide-paper-line/70">
        <li v-for="item in items" :key="item.id" class="flex flex-wrap items-center gap-3 px-5 py-3">
          <div class="min-w-0 flex-1">
            <p class="flex items-center gap-2 text-[13px] font-medium text-ink-900">
              <UiBadge tone="slate">{{ item.label }}</UiBadge>
              <span class="truncate">{{ item.name }}</span>
            </p>
            <p class="mt-0.5 text-[11.5px] text-slateish-500">
              {{ item.deleted_by || '未知操作人' }} · {{ formatDateTime(item.deleted_at) }}
            </p>
          </div>
          <div class="flex shrink-0 gap-1.5">
            <UiButton size="sm" variant="outline" :loading="restoring === item.id" @click="restore(item)">
              <template #icon><RotateCcw class="h-3.5 w-3.5" /></template>
              恢复
            </UiButton>
            <button
              class="rounded-md p-1.5 text-slateish-500 transition hover:bg-red-50 hover:text-red-500"
              title="彻底删除"
              @click="purgeTarget = item"
            >
              <Trash2 class="h-3.5 w-3.5" />
            </button>
          </div>
        </li>
      </ul>
    </div>

    <div v-if="softItems.length" class="card mt-4 overflow-hidden">
      <div class="border-b border-paper-line/70 px-5 py-3">
        <p class="text-[13px] font-medium text-ink-900">已删除的新生与管理员</p>
        <p class="mt-0.5 text-[11.5px] text-slateish-500">恢复后账号重新启用，原学号/用户名和密码保持不变。</p>
      </div>
      <ul class="divide-y divide-paper-line/70">
        <li v-for="item in softItems" :key="`${item.kind}-${item.id}`" class="flex flex-wrap items-center gap-3 px-5 py-3">
          <div class="min-w-0 flex-1">
            <p class="flex items-center gap-2 text-[13px] font-medium text-ink-900">
              <UiBadge tone="amber">{{ item.label }}</UiBadge>
              <span class="truncate">{{ item.name }}</span>
            </p>
            <p class="mt-0.5 text-[11.5px] text-slateish-500">
              删除于 {{ formatDateTime(item.deleted_at) }}
            </p>
          </div>
          <UiButton size="sm" variant="outline" :loading="restoring === item.id" @click="restoreSoft(item)">
            <template #icon><RotateCcw class="h-3.5 w-3.5" /></template>
            恢复账号
          </UiButton>
        </li>
      </ul>
    </div>

    <p class="mt-3 text-[11.5px] leading-relaxed text-slateish-500">
      回收站不是长期备份：彻底删除后不可恢复。恢复地图路线前，请确认它引用的点位仍然存在。
    </p>

    <UiModal
      :model-value="Boolean(purgeTarget)"
      title="彻底删除"
      width="sm"
      @update:model-value="purgeTarget = null"
    >
      <p class="text-sm leading-relaxed text-slateish-600">
        将永久删除「{{ purgeTarget?.name }}」，之后无法恢复。确定继续吗？
      </p>
      <template #footer>
        <UiButton variant="ghost" @click="purgeTarget = null">取消</UiButton>
        <UiButton variant="danger" :loading="purging" @click="purge">彻底删除</UiButton>
      </template>
    </UiModal>
  </div>
</template>
