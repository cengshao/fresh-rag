/** 底图地理配准：像素坐标与经纬度互转。
 *
 * 手绘平面图没有地理坐标，只能靠两个已知地物定标；
 * 这里把换算从组件里抽出来，便于单测与复用（管理端预览、H5 渲染共用同一套数学）。
 */

export interface MapBounds {
  minLng: number
  minLat: number
  maxLng: number
  maxLat: number
}

export interface PixelAnchor {
  x: number
  y: number
  lng: number | string
  lat: number | string
}

export interface PixelPoint {
  x: number
  y: number
}

const MIN_SEPARATION = 24

function toNumber(value: number | string): number {
  if (typeof value === 'number') return value
  const text = value.trim()
  if (!text) return Number.NaN
  return Number(text)
}

/** 由两个「图上像素 + 真实经纬度」的锚点反算整张图的覆盖范围。 */
export function boundsFromAnchors(
  a: PixelAnchor,
  b: PixelAnchor,
  width: number,
  height: number,
  minSeparation = MIN_SEPARATION,
): MapBounds | null {
  if (!(width > 0) || !(height > 0)) return null
  if (Math.abs(b.x - a.x) < minSeparation || Math.abs(b.y - a.y) < minSeparation) return null

  const lng1 = toNumber(a.lng)
  const lat1 = toNumber(a.lat)
  const lng2 = toNumber(b.lng)
  const lat2 = toNumber(b.lat)
  if (![lng1, lat1, lng2, lat2].every((v) => Number.isFinite(v))) return null
  if (Math.abs(lng1) > 180 || Math.abs(lng2) > 180) return null
  if (Math.abs(lat1) > 90 || Math.abs(lat2) > 90) return null
  if (Math.abs(lng2 - lng1) < 1e-7 || Math.abs(lat2 - lat1) < 1e-7) return null

  const kLng = (lng2 - lng1) / (b.x - a.x)
  // 屏幕 y 向下、纬度向上，斜率取反
  const kLat = (lat2 - lat1) / (a.y - b.y)

  return {
    minLng: lng1 - a.x * kLng,
    maxLng: lng1 + (width - a.x) * kLng,
    minLat: lat1 - (height - a.y) * kLat,
    maxLat: lat1 + a.y * kLat,
  }
}

/** 经纬度 → 图上像素（与 MapCanvas 的 viewBox 同一坐标系）。 */
export function projectToPixels(
  lng: number,
  lat: number,
  bounds: MapBounds,
  width: number,
  height: number,
): PixelPoint {
  const spanLng = Math.max(bounds.maxLng - bounds.minLng, 1e-9)
  const spanLat = Math.max(bounds.maxLat - bounds.minLat, 1e-9)
  return {
    x: ((lng - bounds.minLng) / spanLng) * width,
    y: height - ((lat - bounds.minLat) / spanLat) * height,
  }
}

/** 图上像素 → 经纬度（取点、校准弹窗使用）。 */
export function unprojectFromPixels(
  x: number,
  y: number,
  bounds: MapBounds,
  width: number,
  height: number,
): { lng: number; lat: number } {
  const spanLng = Math.max(bounds.maxLng - bounds.minLng, 1e-9)
  const spanLat = Math.max(bounds.maxLat - bounds.minLat, 1e-9)
  return {
    lng: bounds.minLng + (x / Math.max(width, 1e-9)) * spanLng,
    lat: bounds.minLat + ((height - y) / Math.max(height, 1e-9)) * spanLat,
  }
}

export function isValidBounds(bounds: MapBounds | null | undefined): bounds is MapBounds {
  if (!bounds) return false
  return (
    bounds.maxLng > bounds.minLng &&
    bounds.maxLat > bounds.minLat &&
    Number.isFinite(bounds.minLng) &&
    Number.isFinite(bounds.maxLng) &&
    Number.isFinite(bounds.minLat) &&
    Number.isFinite(bounds.maxLat)
  )
}
