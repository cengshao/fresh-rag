/** 两端共用的底图投影数学，坐标系由调用方传入（管理端 720×430，H5 460×274）。 */

export interface MapBounds {
  minLng: number
  minLat: number
  maxLng: number
  maxLat: number
}

export function projectPoint(
  point: { longitude: number; latitude: number },
  bounds: MapBounds,
  width: number,
  height: number,
): { x: number; y: number } {
  return {
    x: ((point.longitude - bounds.minLng) / Math.max(bounds.maxLng - bounds.minLng, 1e-9)) * width,
    y: height - ((point.latitude - bounds.minLat) / Math.max(bounds.maxLat - bounds.minLat, 1e-9)) * height,
  }
}

export function unprojectPoint(
  x: number,
  y: number,
  bounds: MapBounds,
  width: number,
  height: number,
): { lng: number; lat: number } {
  return {
    lng: bounds.minLng + (x / width) * (bounds.maxLng - bounds.minLng),
    lat: bounds.minLat + ((height - y) / height) * (bounds.maxLat - bounds.minLat),
  }
}
