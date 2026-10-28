/** 底图地址归一化。
 *
 * 管理端把底图存成站点根路径（如 `/campus-map.jpg`），而 H5 部署在 `/m/` 下，
 * 直接用会 404。这里统一补齐 base 前缀，外链与已经带前缀的地址保持原样。
 */

const ABSOLUTE_PATTERN = /^(https?:|data:|blob:)/i
// 后端接口返回的地址（上传的品牌图片）是站点根路径，不能补 /m/ 前缀
const SITE_API_PATTERN = /^\/api\//i

export function normalizeMapImage(
  raw: string | null | undefined,
  baseUrl: string = '/',
): string {
  const value = (raw || '').trim()
  if (!value) return ''
  if (ABSOLUTE_PATTERN.test(value)) return value
  // 协议相对地址（//cdn.example.com/x.jpg）按 https 处理
  if (value.startsWith('//')) return `https:${value}`
  // 后端接口地址（如 /api/v1/public/branding/...）必须保持站点根路径
  if (SITE_API_PATTERN.test(value)) return value

  const base = baseUrl || '/'
  if (base === '/' || value.startsWith(base)) return value
  return `${base.replace(/\/+$/, '/')}${value.replace(/^\/+/, '')}`
}
