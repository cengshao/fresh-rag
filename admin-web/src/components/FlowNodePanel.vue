<script setup lang="ts">
import { computed } from 'vue'
import { GripVertical, Plus, Trash2 } from 'lucide-vue-next'
import UiField from '@/components/ui/UiField.vue'
import UiBadge from '@/components/ui/UiBadge.vue'
import FeeItemsEditor from '@/components/FeeItemsEditor.vue'
import type { CheckinPoint, FieldSpec, FlowNode } from '@/lib/types'
import { NODE_TYPE } from '@/lib/format'

const props = withDefaults(
  defineProps<{
    node: FlowNode
    nodes: FlowNode[]
    points: CheckinPoint[]
    readonly?: boolean
    /** 高级模式才显示内部编码 / key，默认给非技术用户隐藏 */
    advanced?: boolean
  }>(),
  { readonly: false, advanced: false },
)

const emit = defineEmits<{ patch: [patch: Partial<FlowNode>]; remove: [] }>()

const typeOptions = Object.entries(NODE_TYPE).map(([value, v]) => ({ label: v.label, value }))

const baseFields = computed<FieldSpec[]>(() => {
  const fields: FieldSpec[] = [
    { key: 'name', label: '环节名称', required: true, span: 7, maxLength: 60, minLength: 2 },
    {
      key: 'code',
      label: '环节编号',
      span: 5,
      hint: '由系统生成，一般不用改',
      maxLength: 40,
      pattern: '^[A-Za-z0-9][A-Za-z0-9_-]*$',
      patternMessage: '编号只能使用字母、数字、- 和 _',
    },
    { key: 'node_type', label: '环节类型', type: 'select', options: typeOptions, span: 7 },
    { key: 'estimated_minutes', label: '预计耗时', type: 'number', suffix: '分钟', span: 5, min: 0, max: 480, integer: true },
    { key: 'description', label: '环节说明', type: 'textarea', rows: 3, span: 12, maxLength: 500 },
    {
      key: 'checkin_point_id',
      label: '关联报到点',
      type: 'select',
      options: [{ label: '不关联', value: '' }, ...props.points.map((p) => ({ label: p.name, value: p.id }))],
      span: 7,
    },
    { key: 'is_required', label: '计入完成度', type: 'switch', span: 5 },
    { key: 'need_verify', label: '需要人工核验', type: 'switch', span: 6 },
  ]
  return props.advanced ? fields : fields.filter((f) => f.key !== 'code')
})

const others = computed(() => props.nodes.filter((n) => n.code !== props.node.code))

function patch(partial: Partial<FlowNode>): void {
  emit('patch', partial)
}

function toggleDep(code: string): void {
  const set = new Set(props.node.depends_on || [])
  if (set.has(code)) set.delete(code)
  else set.add(code)
  patch({ depends_on: Array.from(set) })
}

/** 取已有 key 的最大序号 +1，避免删除中间项后与现存 key 冲突。 */
function nextKey(prefix: string, keys: string[]): string {
  const used = new Set(keys)
  let index = 1
  while (used.has(`${prefix}_${index}`)) index += 1
  return `${prefix}_${index}`
}

function addFormField(): void {
  const list = [...(props.node.form_fields || [])]
  list.push({
    key: nextKey('field', list.map((f) => String(f.key || ''))),
    label: '',
    type: 'text',
    required: false,
  })
  patch({ form_fields: list })
}

function updateFormField(index: number, key: string, value: unknown): void {
  const list = [...(props.node.form_fields || [])]
  list[index] = { ...list[index], [key]: value }
  patch({ form_fields: list })
}

function removeFormField(index: number): void {
  const list = [...(props.node.form_fields || [])]
  list.splice(index, 1)
  patch({ form_fields: list })
}

function addMaterial(): void {
  const list = [...(props.node.required_materials || [])]
  list.push({
    key: nextKey('material', list.map((m) => String(m.key || ''))),
    label: '',
    accept: 'image',
    max_count: 2,
    required: true,
  })
  patch({ required_materials: list })
}

function updateMaterial(index: number, key: string, value: unknown): void {
  const list = [...(props.node.required_materials || [])]
  list[index] = { ...list[index], [key]: value }
  patch({ required_materials: list })
}

function removeMaterial(index: number): void {
  const list = [...(props.node.required_materials || [])]
  list.splice(index, 1)
  patch({ required_materials: list })
}
</script>

<template>
  <div class="space-y-5" :class="readonly ? 'pointer-events-none opacity-65' : ''">
    <!-- 基础 -->
    <section>
      <p class="eyebrow mb-2.5">基础信息</p>
      <div class="grid grid-cols-12 gap-3">
        <div
          v-for="f in baseFields"
          :key="f.key"
          :class="f.span === 12 ? 'col-span-12' : f.span === 7 ? 'col-span-12 sm:col-span-7' : f.span === 5 ? 'col-span-12 sm:col-span-5' : 'col-span-12 sm:col-span-6'"
        >
          <UiField
            :model-value="(node as unknown as Record<string, unknown>)[f.key]"
            :field="f"
            @update:model-value="patch({ [f.key]: $event } as Partial<FlowNode>)"
          />
        </div>
      </div>
    </section>

    <!-- 依赖 -->
    <section>
      <p class="eyebrow mb-2">前置依赖</p>
      <p class="mb-2 text-[11px] leading-relaxed text-slateish-400">
        只有前置环节完成后，新生才能办理本环节。系统会在保存时检测环路。
      </p>
      <div class="flex flex-wrap gap-1.5">
        <button
          v-for="n in others"
          :key="n.code"
          class="rounded-md border px-2 py-1 text-[11px] transition"
          :class="
            (node.depends_on || []).includes(n.code)
              ? 'border-brand-300 bg-brand-50 text-brand-600'
              : 'border-paper-line bg-white text-slateish-500 hover:border-brand-200'
          "
          @click="toggleDep(n.code)"
        >
          {{ n.order_no }}. {{ n.name }}
        </button>
        <span v-if="!others.length" class="text-xs text-slateish-500">这是首个环节，无需依赖</span>
      </div>
    </section>

    <!-- 表单字段 -->
    <section v-if="node.node_type === 'form' || node.form_fields.length">
      <div class="mb-2 flex items-center justify-between">
        <p class="eyebrow">表单字段</p>
        <button class="btn-ghost px-1.5 py-1 text-[11px]" @click="addFormField">
          <Plus class="h-3 w-3" /> 添加字段
        </button>
      </div>
      <div v-if="!node.form_fields.length" class="rounded-lg border border-dashed border-paper-line px-3 py-4 text-center text-xs text-slateish-500">
        新生进入该环节将只看到说明文字
      </div>
      <div v-else class="space-y-2">
        <div
          v-for="(field, idx) in node.form_fields"
          :key="idx"
          class="rounded-lg border border-paper-line bg-paper-soft/50 p-2.5"
        >
          <div class="flex items-center gap-2">
            <GripVertical class="h-3.5 w-3.5 shrink-0 text-slateish-400" />
            <input
              :value="field.label"
              class="field py-1 text-[12px]"
              maxlength="40"
              placeholder="字段名称，如 手机号"
              @input="updateFormField(idx, 'label', ($event.target as HTMLInputElement).value)"
            />
            <input
              v-if="advanced"
              :value="field.key"
              class="field w-28 py-1 font-mono text-[11px]"
              maxlength="30"
              placeholder="key"
              @input="updateFormField(idx, 'key', ($event.target as HTMLInputElement).value)"
            />
            <select
              :value="field.type"
              class="field w-24 cursor-pointer py-1 text-[11px]"
              @change="updateFormField(idx, 'type', ($event.target as HTMLSelectElement).value)"
            >
              <option value="text">文本</option>
              <option value="phone">手机号</option>
              <option value="textarea">多行</option>
              <option value="radio">单选</option>
              <option value="date">日期</option>
            </select>
            <label class="flex shrink-0 cursor-pointer items-center gap-1 text-xs text-slateish-500">
              <input
                type="checkbox"
                class="h-3 w-3 rounded border-paper-line text-brand-500"
                :checked="field.required"
                @change="updateFormField(idx, 'required', ($event.target as HTMLInputElement).checked)"
              />
              必填
            </label>
            <button class="rounded p-1 text-slateish-400 hover:bg-red-50 hover:text-red-500" @click="removeFormField(idx)">
              <Trash2 class="h-3.5 w-3.5" />
            </button>
          </div>
          <input
            v-if="field.type === 'radio'"
            :value="(field.options || []).join('、')"
            class="field mt-2 py-1 text-[11px]"
            maxlength="300"
            placeholder="选项，用顿号分隔"
            @input="
              updateFormField(
                idx,
                'options',
                ($event.target as HTMLInputElement).value.split(/[、,，]/).map((s) => s.trim()).filter(Boolean),
              )
            "
          />
        </div>
        <p v-if="node.form_fields.some((f) => !String(f.label || '').trim())" class="text-[11px] text-red-500">
          有字段还没填名称，新生端会显示为空白项
        </p>
      </div>
    </section>

    <!-- 材料 -->
    <section v-if="node.node_type === 'material' || node.required_materials.length">
      <div class="mb-2 flex items-center justify-between">
        <p class="eyebrow">所需材料</p>
        <button class="btn-ghost px-1.5 py-1 text-[11px]" @click="addMaterial">
          <Plus class="h-3 w-3" /> 添加材料
        </button>
      </div>
      <div v-if="!node.required_materials.length" class="rounded-lg border border-dashed border-paper-line px-3 py-4 text-center text-xs text-slateish-500">
        未配置材料，新生可直接提交
      </div>
      <div v-else class="space-y-2">
        <div
          v-for="(mat, idx) in node.required_materials"
          :key="idx"
          class="flex items-center gap-2 rounded-lg border border-paper-line bg-paper-soft/50 p-2.5"
        >
          <input
            :value="mat.label"
            class="field py-1 text-[12px]"
            maxlength="40"
            placeholder="材料名称，如 录取通知书"
            @input="updateMaterial(idx, 'label', ($event.target as HTMLInputElement).value)"
          />
          <input
            v-if="advanced"
            :value="mat.key"
            class="field w-28 py-1 font-mono text-[11px]"
            maxlength="30"
            placeholder="key"
            @input="updateMaterial(idx, 'key', ($event.target as HTMLInputElement).value)"
          />
          <select
            :value="mat.accept"
            class="field w-24 cursor-pointer py-1 text-[11px]"
            @change="updateMaterial(idx, 'accept', ($event.target as HTMLSelectElement).value)"
          >
            <option value="image">图片</option>
            <option value="pdf">PDF</option>
            <option value="any">不限</option>
          </select>
          <label class="flex shrink-0 cursor-pointer items-center gap-1 text-xs text-slateish-500">
            <input
              type="checkbox"
              class="h-3 w-3 rounded border-paper-line text-brand-500"
              :checked="mat.required"
              @change="updateMaterial(idx, 'required', ($event.target as HTMLInputElement).checked)"
            />
            必传
          </label>
          <button class="rounded p-1 text-slateish-400 hover:bg-red-50 hover:text-red-500" @click="removeMaterial(idx)">
            <Trash2 class="h-3.5 w-3.5" />
          </button>
        </div>
        <p v-if="node.required_materials.some((m) => !String(m.label || '').trim())" class="text-[11px] text-red-500">
          有材料还没填名称，新生端会看到空材料项
        </p>
      </div>
    </section>

    <!-- 缴费配置 -->
    <section v-if="node.node_type === 'payment'">
      <p class="eyebrow mb-2">缴费信息</p>
      <div class="grid grid-cols-2 gap-3">
        <UiField
          :model-value="(node.config?.amount as number) ?? null"
          :field="{ key: 'amount', label: '默认应缴金额', type: 'number', suffix: '元', min: 0, max: 1000000, step: 0.01 }"
          @update:model-value="patch({ config: { ...node.config, amount: $event } })"
        />
        <UiField
          :model-value="(node.config?.pay_channel as string) ?? ''"
          :field="{ key: 'pay_channel', label: '缴费渠道', placeholder: '线上支付 / 现场 POS' }"
          @update:model-value="patch({ config: { ...node.config, pay_channel: $event } })"
        />
      </div>
      <!-- 收费项目需要节点已保存（有 id）才能挂上去 -->
      <FeeItemsEditor v-if="node.id && !readonly" :node-id="node.id" />
      <p v-else class="mt-2 text-[11px] text-amber-600">先保存流程，再配置分项收费规则</p>
    </section>

    <div class="flex items-center justify-between border-t border-paper-line pt-3">
      <UiBadge tone="slate">{{ NODE_TYPE[node.node_type]?.hint || '自定义环节' }}</UiBadge>
      <button
        class="flex items-center gap-1 rounded-md px-2 py-1 text-[11px] text-red-500 transition hover:bg-red-50"
        @click="emit('remove')"
      >
        <Trash2 class="h-3.5 w-3.5" />
        删除此环节
      </button>
    </div>
  </div>
</template>
