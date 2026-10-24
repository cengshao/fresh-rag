import { describe, expect, it } from 'vitest'
import {
  boundsFromAnchors,
  isValidBounds,
  projectToPixels,
  unprojectFromPixels,
} from './geo'

const W = 720
const H = 430

const anchorA = { x: 144, y: 86, lng: '118.947000', lat: '32.117000' }
const anchorB = { x: 576, y: 344, lng: '118.953000', lat: '32.113000' }

describe('boundsFromAnchors', () => {
  it('反算出的边界能把锚点投影回原像素', () => {
    const bounds = boundsFromAnchors(anchorA, anchorB, W, H)
    expect(bounds).not.toBeNull()
    if (!bounds) return

    const a = projectToPixels(Number(anchorA.lng), Number(anchorA.lat), bounds, W, H)
    const b = projectToPixels(Number(anchorB.lng), Number(anchorB.lat), bounds, W, H)
    expect(a.x).toBeCloseTo(anchorA.x, 6)
    expect(a.y).toBeCloseTo(anchorA.y, 6)
    expect(b.x).toBeCloseTo(anchorB.x, 6)
    expect(b.y).toBeCloseTo(anchorB.y, 6)
  })

  it('边界外扩到整张图，而不是只包住两个锚点', () => {
    const bounds = boundsFromAnchors(anchorA, anchorB, W, H)
    expect(bounds!.minLng).toBeLessThan(Number(anchorA.lng))
    expect(bounds!.maxLng).toBeGreaterThan(Number(anchorB.lng))
    expect(bounds!.minLat).toBeLessThan(Number(anchorB.lat))
    expect(bounds!.maxLat).toBeGreaterThan(Number(anchorA.lat))
  })

  it('空字符串不会被当成 0 度', () => {
    expect(boundsFromAnchors({ ...anchorA, lng: '' }, anchorB, W, H)).toBeNull()
    expect(boundsFromAnchors(anchorA, { ...anchorB, lat: '  ' }, W, H)).toBeNull()
  })

  it('非数字与越界经纬度直接拒绝', () => {
    expect(boundsFromAnchors({ ...anchorA, lng: 'abc' }, anchorB, W, H)).toBeNull()
    expect(boundsFromAnchors(anchorA, { ...anchorB, lng: '190' }, W, H)).toBeNull()
    expect(boundsFromAnchors(anchorA, { ...anchorB, lat: '-91' }, W, H)).toBeNull()
  })

  it('两点过近或纬度相同无法定标', () => {
    expect(boundsFromAnchors(anchorA, { ...anchorB, x: 150, y: 90 }, W, H)).toBeNull()
    expect(
      boundsFromAnchors(anchorA, { ...anchorB, lat: anchorA.lat }, W, H),
    ).toBeNull()
  })

  it('宽高非法时返回 null', () => {
    expect(boundsFromAnchors(anchorA, anchorB, 0, H)).toBeNull()
    expect(boundsFromAnchors(anchorA, anchorB, W, -1)).toBeNull()
  })
})

describe('projectToPixels / unprojectFromPixels', () => {
  it('像素与经纬度往返一致', () => {
    const bounds = boundsFromAnchors(anchorA, anchorB, W, H)!
    const pixel = unprojectFromPixels(240, 180, bounds, W, H)
    const back = projectToPixels(pixel.lng, pixel.lat, bounds, W, H)
    expect(back.x).toBeCloseTo(240, 6)
    expect(back.y).toBeCloseTo(180, 6)
  })

  it('左上角对应西南角经度与最北纬度', () => {
    const bounds = { minLng: 118.9, minLat: 32.1, maxLng: 118.96, maxLat: 32.14 }
    const topLeft = unprojectFromPixels(0, 0, bounds, W, H)
    expect(topLeft.lng).toBeCloseTo(118.9, 6)
    expect(topLeft.lat).toBeCloseTo(32.14, 6)
  })
})

describe('isValidBounds', () => {
  it('拒绝反向与空边界', () => {
    expect(isValidBounds(null)).toBe(false)
    expect(isValidBounds({ minLng: 118.96, minLat: 32.1, maxLng: 118.9, maxLat: 32.14 })).toBe(false)
    expect(isValidBounds({ minLng: 118.9, minLat: 32.1, maxLng: 118.96, maxLat: 32.14 })).toBe(true)
  })
})
