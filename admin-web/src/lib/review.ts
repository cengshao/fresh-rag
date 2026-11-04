/** 审核入口的显示规则：纯函数，便于单测，也让「为什么这个按钮没了」有据可查。 */

export interface ReviewNodeLike {
  status: string
  need_verify: boolean
  material_count?: number
  required_materials?: unknown[]
}

/** 该环节是否挂了材料（模板配置了必填材料，或学生实际传过） */
export function nodeHasMaterials(item: ReviewNodeLike): boolean {
  return (item.required_materials?.length || 0) > 0 || (item.material_count || 0) > 0
}

/**
 * 环节级「通过/驳回」按钮是否显示。
 *
 * 有材料的环节一律先审材料（全部通过后自动核验），不再给第二个入口；
 * 只有材料已全部审完、环节仍停在待核验（历史数据/异常）时，才兜底露出按钮。
 */
export function shouldShowNodeReview(
  item: ReviewNodeLike,
  pendingByNode: Record<string, number>,
  nodeId: string,
): boolean {
  if (item.status !== 'submitted' || !item.need_verify) return false
  if (!nodeHasMaterials(item)) return true
  return !pendingByNode[nodeId]
}
