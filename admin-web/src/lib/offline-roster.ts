/**
 * 核销台离线兜底。
 *
 * 现场最常见的故障不是「服务挂」而是「网络断/极慢」：工作人员扫完码要等 30 秒超时，
 * 队伍立刻堵住。这里做两件事：
 * 1. 把「未核验学生 + 待核验环节」缓存到 localStorage，断网时仍能查人；
 * 2. 断网时的核验写入本地队列，恢复网络后按顺序回放，服务端 token_jti 唯一约束保证不会重复。
 */

import { ApiError, api } from './api'
import { auth } from './auth'

export interface RosterNode {
  node_id: string
  name: string
  status: string
}

export interface RosterStudent {
  student_id: string
  student_no: string
  name: string
  department_name: string
  class_name: string
  dorm_name: string
  room_no: string
  bed_no: string
  progress_percent: number
  checkin_status: string
  nodes: RosterNode[]
}

export interface CachedRoster {
  generated_at: string
  items: RosterStudent[]
}

export interface QueueItem {
  key: string
  student_id: string
  student_no: string
  student_name: string
  node_id: string
  node_name: string
  method: string
  jti: string
  at: string
  error?: string
}

const ROSTER_KEY = 'fresh_checkin_roster'
const QUEUE_KEY = 'fresh_checkin_queue'

/**
 * 缓存必须按学校隔离：平台超管切换学校后，若沿用同一份缓存，
 * 会在 A 校的核销台上查出 B 校学生——既是数据泄漏，也会导致核验落到错误学校。
 */
function scope(): string {
  // 优先用当前登录账号的学校：fresh_admin_school 只在平台超管切校时写入，
  // 学校管理员登录时为空，会让不同学校复用同一份缓存。
  const sid = auth.user?.school_id
  if (sid) return sid
  return localStorage.getItem('fresh_admin_school') || 'default'
}

function rosterKey(): string {
  return `${ROSTER_KEY}:${scope()}`
}

function queueKey(): string {
  return `${QUEUE_KEY}:${scope()}`
}

/** 超过 30 分钟提示「缓存偏旧」，但仍允许使用——断网时旧数据也比没有强 */
export const ROSTER_TTL_MS = 30 * 60 * 1000

export function isNetworkError(err: unknown): boolean {
  return err instanceof ApiError ? err.code === 'NETWORK_ERROR' : false
}

/* ------------------------------ 名单缓存 ------------------------------ */

export async function refreshRoster(): Promise<CachedRoster> {
  const data = await api.get<CachedRoster>('/admin/checkin/roster')
  localStorage.setItem(rosterKey(), JSON.stringify(data))
  return data
}

export function loadRoster(): CachedRoster | null {
  const raw = localStorage.getItem(rosterKey())
  if (!raw) return null
  try {
    const parsed = JSON.parse(raw) as CachedRoster
    return Array.isArray(parsed?.items) ? parsed : null
  } catch (err) {
    console.error('[offline] 名单缓存解析失败', err)
    return null
  }
}

export function rosterAgeMs(): number {
  const cached = loadRoster()
  if (!cached?.generated_at) return Number.POSITIVE_INFINITY
  const at = new Date(cached.generated_at).getTime()
  return Number.isNaN(at) ? Number.POSITIVE_INFINITY : Date.now() - at
}

export function findStudent(studentNo: string): RosterStudent | null {
  const cached = loadRoster()
  if (!cached) return null
  const target = studentNo.trim()
  return cached.items.find((s) => s.student_no === target) || null
}

/** 本地标记已核验，避免断网时对同一环节重复操作 */
export function markLocalVerified(studentId: string, nodeId: string): void {
  const cached = loadRoster()
  if (!cached) return
  const student = cached.items.find((s) => s.student_id === studentId)
  if (!student) return
  student.nodes = student.nodes.filter((n) => n.node_id !== nodeId)
  student.progress_percent = Math.min(100, student.progress_percent + 10)
  localStorage.setItem(rosterKey(), JSON.stringify(cached))
}

/* ------------------------------ 待同步队列 ------------------------------ */

export function readQueue(): QueueItem[] {
  const raw = localStorage.getItem(queueKey())
  if (!raw) return []
  try {
    const parsed = JSON.parse(raw)
    return Array.isArray(parsed) ? (parsed as QueueItem[]) : []
  } catch (err) {
    console.error('[offline] 队列解析失败', err)
    return []
  }
}

function writeQueue(items: QueueItem[]): void {
  localStorage.setItem(queueKey(), JSON.stringify(items))
}

export function queueCount(): number {
  return readQueue().length
}

export function enqueue(item: Omit<QueueItem, 'key' | 'at'>): void {
  const list = readQueue()
  const key = `${item.student_id}:${item.node_id}`
  if (list.some((i) => i.key === key)) return
  list.push({ ...item, key, at: new Date().toISOString() })
  writeQueue(list)
}

/**
 * 回放队列。三种结果：
 * - 成功 → 出队
 * - 409/404（已核验或环节不存在）→ 出队并计入 failed，交给人工确认
 * - 网络仍不可用 → 保留在队列，下次再试
 */
export async function flushQueue(): Promise<{ ok: number; failed: number; remaining: number }> {
  const list = readQueue()
  if (!list.length) return { ok: 0, failed: 0, remaining: 0 }

  let ok = 0
  let failed = 0
  const rest: QueueItem[] = []

  for (const item of list) {
    try {
      await api.post('/admin/checkin/confirm', {
        student_id: item.student_id,
        node_id: item.node_id,
        // 离线队列里的码早已过期，按人工核验补传，服务端会记 verified_by_code=false
        method: 'manual',
        token: '',
      })
      ok += 1
    } catch (err) {
      if (isNetworkError(err)) {
        rest.push(item)
        continue
      }
      // 令牌过期/无权限时不能丢队列：重新登录后应继续补传
      if (err instanceof ApiError && (err.status === 401 || err.status === 403)) {
        rest.push(item)
        continue
      }
      failed += 1
      console.warn('[offline] 补传被拒绝', item.student_no, item.node_name, err)
    }
  }

  writeQueue(rest)
  return { ok, failed, remaining: rest.length }
}

export function clearQueue(): void {
  localStorage.removeItem(queueKey())
}
