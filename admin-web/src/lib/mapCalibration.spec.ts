import { describe, expect, it } from 'vitest'

import {
  boundsFromCampus,
  calibrationMeta,
  calibrationStatus,
  canRestoreCalibration,
  type MapBoundsSnapshot,
} from './mapCalibration'

const bounds = {
  map_min_lng: 118.94,
  map_min_lat: 32.11,
  map_max_lng: 118.95,
  map_max_lat: 32.12,
}

const snapshot = (image: string): MapBoundsSnapshot => ({
  image,
  min_lng: 118.941,
  min_lat: 32.111,
  max_lng: 118.951,
  max_lat: 32.121,
})

describe('boundsFromCampus', () => {
  it('四个边界齐全才返回投影范围', () => {
    expect(boundsFromCampus(bounds)).toEqual({
      minLng: 118.94,
      minLat: 32.11,
      maxLng: 118.95,
      maxLat: 32.12,
    })
  })

  it('缺字段或边界颠倒时返回 null', () => {
    expect(boundsFromCampus({ ...bounds, map_max_lng: null })).toBeNull()
    expect(boundsFromCampus({ ...bounds, map_max_lng: 118.93 })).toBeNull()
    expect(boundsFromCampus({ ...bounds, map_max_lat: 32.1 })).toBeNull()
    expect(boundsFromCampus(null)).toBeNull()
  })
})

describe('calibrationStatus', () => {
  it('没有底图时是示意图模式', () => {
    expect(calibrationStatus({ base_map_image: '' })).toBe('no-image')
    expect(calibrationMeta({ base_map_image: '' }).label).toBe('示意图模式')
  })

  it('有底图但没有边界时未校准', () => {
    expect(calibrationStatus({ base_map_image: '/a.jpg' })).toBe('uncalibrated')
    expect(calibrationMeta({ base_map_image: '/a.jpg' }).status).toBe('uncalibrated')
  })

  it('老数据没有校准标记时按已校准兼容', () => {
    expect(calibrationStatus({ base_map_image: '/a.jpg', ...bounds })).toBe('calibrated')
  })

  it('标记与当前底图一致时已校准', () => {
    expect(
      calibrationStatus({
        base_map_image: '/a.jpg',
        map_calibrated_image: '/a.jpg',
        ...bounds,
      }),
    ).toBe('calibrated')
  })

  it('换图后标记仍是旧图时待校准', () => {
    const campus = {
      base_map_image: '/b.jpg',
      map_calibrated_image: '/a.jpg',
      ...bounds,
    }
    expect(calibrationStatus(campus)).toBe('stale')
    expect(calibrationMeta(campus).label).toContain('待重新校准')
  })
})

describe('canRestoreCalibration', () => {
  it('同一张底图且有完整快照时可还原', () => {
    expect(
      canRestoreCalibration({
        base_map_image: '/a.jpg',
        map_prev_bounds: snapshot('/a.jpg'),
        ...bounds,
      }),
    ).toEqual({ ok: true, reason: '' })
  })

  it('没有底图或没有快照时不可还原', () => {
    expect(canRestoreCalibration({ base_map_image: '' }).ok).toBe(false)
    expect(
      canRestoreCalibration({ base_map_image: '/a.jpg', ...bounds }).ok,
    ).toBe(false)
  })

  it('快照属于旧底图时禁止还原', () => {
    const result = canRestoreCalibration({
      base_map_image: '/b.jpg',
      map_prev_bounds: snapshot('/a.jpg'),
      ...bounds,
    })
    expect(result.ok).toBe(false)
    expect(result.reason).toContain('另一张底图')
  })

  it('快照数据损坏时提示重新校准', () => {
    const broken = { image: '/a.jpg', min_lng: 118.9, min_lat: 32.1, max_lng: 118.8, max_lat: 32.2 }
    const result = canRestoreCalibration({
      base_map_image: '/a.jpg',
      map_prev_bounds: broken,
      ...bounds,
    })
    expect(result.ok).toBe(false)
    expect(result.reason).toContain('不完整')
  })
})
