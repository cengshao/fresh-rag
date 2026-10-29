import { describe, expect, it } from 'vitest'
import { parseFieldErrors } from '@shared/errors'
import { projectPoint, unprojectPoint } from '@shared/map'

describe('shared field errors', () => {
  it('extracts last field segment and skips empty messages', () => {
    const result = parseFieldErrors([
      { field: 'body.name', msg: '不能为空' },
      { field: 'body.name', msg: '重复消息' },
      { field: 'ignored', msg: '' },
    ])
    expect(result).toEqual({ name: '不能为空' })
    expect(parseFieldErrors(null)).toEqual({})
  })
})

describe('shared map projection', () => {
  it('round-trips a point', () => {
    const bounds = { minLng: 118.6, minLat: 24.8, maxLng: 118.7, maxLat: 24.9 }
    const pixel = projectPoint({ longitude: 118.65, latitude: 24.85 }, bounds, 460, 274)
    const back = unprojectPoint(pixel.x, pixel.y, bounds, 460, 274)
    expect(back.lng).toBeCloseTo(118.65, 6)
    expect(back.lat).toBeCloseTo(24.85, 6)
  })
})
