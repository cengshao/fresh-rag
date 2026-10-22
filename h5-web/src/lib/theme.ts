/**
 * 主题色系统：把学校 theme_color 派生为 8 档色阶，写入 CSS 变量。
 *
 * 为什么不用内联 style：全站按钮、气泡、底栏、AI 按钮都要跟着校色走，
 * 逐处写 style 既容易漏，也无法在切校时统一联动。
 *
 * 变量值是「R G B」纯通道，供 Tailwind 的 `rgb(var(--brand-500) / <alpha-value>)` 使用，
 * 这样 `bg-brand-50/60`、`text-brand-600` 这类既有写法可以继续工作。
 */

export type BrandScale = Record<50 | 100 | 200 | 300 | 400 | 500 | 600 | 700, string>

const DEFAULT_HEX = '#1E5EFF'
const CACHE_KEY = 'fresh_theme_color'

function hexToRgb(hex: string): [number, number, number] | null {
  let value = hex.trim().replace('#', '')
  if (value.length === 3) {
    value = value.split('').map((c) => c + c).join('')
  }
  if (!/^[0-9a-fA-F]{6}$/.test(value)) return null
  return [
    parseInt(value.slice(0, 2), 16),
    parseInt(value.slice(2, 4), 16),
    parseInt(value.slice(4, 6), 16),
  ]
}

/** 与白色混合（ratio 越大越白） */
function toWhite(rgb: [number, number, number], ratio: number): [number, number, number] {
  return [
    Math.round(rgb[0] + (255 - rgb[0]) * ratio),
    Math.round(rgb[1] + (255 - rgb[1]) * ratio),
    Math.round(rgb[2] + (255 - rgb[2]) * ratio),
  ]
}

/** 与黑色混合（ratio 越大越暗） */
function toBlack(rgb: [number, number, number], ratio: number): [number, number, number] {
  return [
    Math.round(rgb[0] * (1 - ratio)),
    Math.round(rgb[1] * (1 - ratio)),
    Math.round(rgb[2] * (1 - ratio)),
  ]
}

function luminance(rgb: [number, number, number]): number {
  const [r, g, b] = rgb.map((v) => {
    const s = v / 255
    return s <= 0.03928 ? s / 12.92 : ((s + 0.055) / 1.055) ** 2.4
  })
  return 0.2126 * r + 0.7152 * g + 0.0722 * b
}

const toChannels = (rgb: [number, number, number]): string => rgb.join(' ')

/** 由主色派生八档色阶；非法输入回退默认蓝 */
export function buildScale(hex?: string | null): BrandScale {
  const base = hexToRgb(hex || '') || hexToRgb(DEFAULT_HEX)!
  const stops: Array<[50 | 100 | 200 | 300 | 400 | 500 | 600 | 700, [number, number, number]]> = [
    [50, toWhite(base, 0.94)],
    [100, toWhite(base, 0.86)],
    [200, toWhite(base, 0.7)],
    [300, toWhite(base, 0.48)],
    [400, toWhite(base, 0.26)],
    [500, base],
    [600, toBlack(base, 0.16)],
    [700, toBlack(base, 0.32)],
  ]

  const scale = {} as BrandScale
  for (const [stop, rgb] of stops) {
    scale[stop] = toChannels(rgb)
  }

  // 深色主色（如川美紫 #7C3AED）派生出的 50 档可能偏灰，
  // 强制提亮到亮度 ≥ 0.93，避免「浅底浅字」看不见。
  let lightest = scale[50].split(' ').map(Number) as [number, number, number]
  while (luminance(lightest) < 0.93) {
    lightest = toWhite(lightest, 0.12)
  }
  scale[50] = toChannels(lightest)

  return scale
}

/** 写入 :root 的 --brand-* 并缓存；返回实际生效的主色通道值 */
export function applyTheme(hex?: string | null): string {
  const normalized = hexToRgb(hex || '') ? (hex as string) : DEFAULT_HEX
  const scale = buildScale(normalized)

  const root = document.documentElement
  for (const stop of [50, 100, 200, 300, 400, 500, 600, 700] as const) {
    root.style.setProperty(`--brand-${stop}`, scale[stop])
  }
  localStorage.setItem(CACHE_KEY, normalized)
  return scale[500]
}

/** 首屏先套缓存色，避免先蓝后紫的闪色 */
export function applyCachedTheme(): void {
  const cached = localStorage.getItem(CACHE_KEY)
  if (cached) applyTheme(cached)
}

export function currentThemeHex(): string {
  return localStorage.getItem(CACHE_KEY) || DEFAULT_HEX
}
