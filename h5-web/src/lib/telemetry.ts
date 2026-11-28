/**
 * 轻量埋点：项目没有接第三方统计 SDK，这里把关键事件写到 console 与本地环形缓冲。
 *
 * 为什么不用 POST 上报：目前没有接收端点，硬造一个只会多一张没人看的表。
 * 目标是把「玄学问题」变成「现场可查」——出问题时在浏览器控制台执行
 * `JSON.parse(localStorage.fresh_telemetry)` 就能看到最近 40 条事件。
 */

const KEY = 'fresh_telemetry'
const MAX = 40

export interface TelemetryEvent {
  name: string
  at: string
  payload?: Record<string, unknown>
}

export function track(name: string, payload?: Record<string, unknown>): void {
  const event: TelemetryEvent = { name, at: new Date().toISOString(), payload }
  // 降级、中断这类事件用 warn 级别，浏览器过滤 ERROR 时也能看到
  console.warn(`[telemetry] ${name}`, payload || {})
  try {
    const raw = localStorage.getItem(KEY)
    const list: TelemetryEvent[] = raw ? JSON.parse(raw) : []
    list.unshift(event)
    localStorage.setItem(KEY, JSON.stringify(list.slice(0, MAX)))
  } catch {
    // 隐私模式或配额满：埋点失败绝不能影响主流程
  }
}

export function readTelemetry(): TelemetryEvent[] {
  try {
    const raw = localStorage.getItem(KEY)
    return raw ? (JSON.parse(raw) as TelemetryEvent[]) : []
  } catch {
    return []
  }
}
