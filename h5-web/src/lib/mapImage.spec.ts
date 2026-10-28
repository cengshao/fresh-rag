import { describe, expect, it } from 'vitest'
import { normalizeMapImage } from './mapImage'

describe('normalizeMapImage', () => {
  it('站点根路径在 /m/ 部署下补前缀', () => {
    expect(normalizeMapImage('/campus-map.jpg', '/m/')).toBe('/m/campus-map.jpg')
  })

  it('已经带前缀的地址保持原样，不重复拼接', () => {
    expect(normalizeMapImage('/m/campus-map.jpg', '/m/')).toBe('/m/campus-map.jpg')
  })

  it('根路径部署不做改动', () => {
    expect(normalizeMapImage('/campus-map.jpg', '/')).toBe('/campus-map.jpg')
  })

  it('后端接口地址保持站点根路径，不补 /m/ 前缀', () => {
    expect(normalizeMapImage('/api/v1/public/branding/s1/a.png', '/m/')).toBe(
      '/api/v1/public/branding/s1/a.png',
    )
  })

  it('外链与 data URL 原样返回', () => {
    expect(normalizeMapImage('https://cdn.example.com/a.jpg', '/m/')).toBe(
      'https://cdn.example.com/a.jpg',
    )
    expect(normalizeMapImage('data:image/png;base64,AAA', '/m/')).toBe('data:image/png;base64,AAA')
  })

  it('协议相对地址按 https 处理', () => {
    expect(normalizeMapImage('//cdn.example.com/a.jpg', '/m/')).toBe(
      'https://cdn.example.com/a.jpg',
    )
  })

  it('相对路径同样补齐前缀', () => {
    expect(normalizeMapImage('campus-map.jpg', '/m/')).toBe('/m/campus-map.jpg')
  })

  it('空值返回空字符串', () => {
    expect(normalizeMapImage('', '/m/')).toBe('')
    expect(normalizeMapImage(null, '/m/')).toBe('')
    expect(normalizeMapImage(undefined, '/m/')).toBe('')
    expect(normalizeMapImage('   ', '/m/')).toBe('')
  })
})
