/**
 * 底图校准状态：判断当前边界属于哪张底图，决定是“已校准 / 待校准 / 未校准”，
 * 以及能否一键还原上一次校准。纯函数，便于单测与地图页复用。
 */

export interface MapBounds {
  minLng: number
  minLat: number
  maxLng: number
  maxLat: number
}

/** 后端 map_prev_bounds 的结构：底图地址 + 经纬度范围 */
export interface MapBoundsSnapshot {
  image: string
  min_lng: number
  min_lat: number
  max_lng: number
  max_lat: number
}

export type CalibrationStatus = 'no-image' | 'uncalibrated' | 'calibrated' | 'stale'

export interface CalibrationCampus {
  base_map_image?: string | null
  map_calibrated_image?: string | null
  map_prev_bounds?: MapBoundsSnapshot | null
  map_min_lng?: number | null
  map_min_lat?: number | null
  map_max_lng?: number | null
  map_max_lat?: number | null
}

export interface CalibrationStatusMeta {
  status: CalibrationStatus
  /** 顶部徽标文案 */
  label: string
  /** 需要用户处理时展示的说明 */
  hint: string
}

function isFiniteNumber(value: unknown): value is number {
  return typeof value === 'number' && Number.isFinite(value)
}

/** 把校区四个边界转成投影用的 MapBounds；不完整或无效时返回 null */
export function boundsFromCampus(campus: CalibrationCampus | null | undefined): MapBounds | null {
  if (!campus) return null
  const { map_min_lng, map_min_lat, map_max_lng, map_max_lat } = campus
  if (
    !isFiniteNumber(map_min_lng) ||
    !isFiniteNumber(map_min_lat) ||
    !isFiniteNumber(map_max_lng) ||
    !isFiniteNumber(map_max_lat)
  ) {
    return null
  }
  if (map_max_lng <= map_min_lng || map_max_lat <= map_min_lat) return null
  return {
    minLng: map_min_lng,
    minLat: map_min_lat,
    maxLng: map_max_lng,
    maxLat: map_max_lat,
  }
}

export function calibrationStatus(
  campus: CalibrationCampus | null | undefined,
): CalibrationStatus {
  if (!campus?.base_map_image?.trim()) return 'no-image'
  if (!boundsFromCampus(campus)) return 'uncalibrated'
  const calibrated = (campus.map_calibrated_image || '').trim()
  // 老数据没有标记：升级前已经校准过，按“已校准”兼容，避免全员误报
  if (!calibrated) return 'calibrated'
  return calibrated === campus.base_map_image.trim() ? 'calibrated' : 'stale'
}

export function calibrationMeta(
  campus: CalibrationCampus | null | undefined,
): CalibrationStatusMeta {
  switch (calibrationStatus(campus)) {
    case 'no-image':
      return {
        status: 'no-image',
        label: '示意图模式',
        hint: '还没有上传校园底图，点位按经纬度近似投影；上传底图后即可按建筑精确对位。',
      }
    case 'uncalibrated':
      return {
        status: 'uncalibrated',
        label: '校园底图（未校准）',
        hint: '底图还没有校准，点位可能整体偏移。点「立即校准」，选两个已知位置即可。',
      }
    case 'stale':
      return {
        status: 'stale',
        label: '底图已更换，待重新校准',
        hint: '底图换过，当前点位仍按旧图校准，可能压不到建筑上。请重新校准一次。',
      }
    default:
      return {
        status: 'calibrated',
        label: '校园底图已校准',
        hint: '点位已按底图对齐；可以直接拖动圆点微调位置。',
      }
  }
}

function snapshotBounds(snapshot: MapBoundsSnapshot | null | undefined): MapBounds | null {
  if (!snapshot || typeof snapshot !== 'object') return null
  return boundsFromCampus({
    map_min_lng: snapshot.min_lng,
    map_min_lat: snapshot.min_lat,
    map_max_lng: snapshot.max_lng,
    map_max_lat: snapshot.max_lat,
  })
}

/** 还原条件：同一张底图、存在完整快照；不满足时给出可直接展示的原因 */
export function canRestoreCalibration(campus: CalibrationCampus | null | undefined): {
  ok: boolean
  reason: string
} {
  const image = campus?.base_map_image?.trim() || ''
  if (!image) return { ok: false, reason: '当前校区还没有底图' }
  const previous = campus?.map_prev_bounds
  if (!previous) return { ok: false, reason: '还没有可还原的上一次校准' }
  if ((previous.image || '').trim() !== image) {
    return { ok: false, reason: '上一次校准属于另一张底图，不能还原' }
  }
  if (!snapshotBounds(previous)) {
    return { ok: false, reason: '上一次校准记录不完整，请重新校准' }
  }
  return { ok: true, reason: '' }
}
