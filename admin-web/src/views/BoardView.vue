<script setup lang="ts">
/** 现场大屏：全屏只读，10 秒轮询预聚合指标。 */
import { computed, onMounted, onUnmounted, ref } from 'vue'
import { Activity, ArrowLeft, QrCode, ShieldCheck, Users } from 'lucide-vue-next'
import { useRouter } from 'vue-router'
import { api } from '@/lib/api'
import { currentSchool } from '@/lib/school'

interface Metrics {
  students_total: number
  checked_in: number
  submitted: number
  by_department: { name: string; total: number; checked_in: number }[]
  node_backlog: { name: string; count: number }[]
  cached?: boolean
}

interface BoardData {
  school_name: string
  metrics: Metrics
  recent: { id: string; student_name: string; node_name: string; operator_name: string; created_at: string }[]
  queue: { today_total: number; waiting: number; current: { queue_no: number } | null }
  pending_materials: number
}

const router = useRouter()
const data = ref<BoardData | null>(null)
const loading = ref(true)
const now = ref(new Date())
const season = new Date().getFullYear()
let timer: number | undefined
let clock: number | undefined

const percent = computed(() => {
  const m = data.value?.metrics
  if (!m || !m.students_total) return 0
  return Math.round((m.checked_in / m.students_total) * 100)
})

const deptRows = computed(() =>
  [...(data.value?.metrics.by_department || [])]
    .sort((a, b) => b.checked_in - a.checked_in || a.name.localeCompare(b.name, 'zh-CN'))
    .slice(0, 6)
    .map((item) => ({
      ...item,
      pct: item.total ? Math.round((item.checked_in / item.total) * 100) : 0,
    })),
)

const maxDept = computed(() => Math.max(1, ...deptRows.value.map((d) => d.total)))
const maxBacklog = computed(() =>
  Math.max(1, ...(data.value?.metrics.node_backlog || []).map((n) => n.count)),
)

const ringRadius = 62
const ringCircumference = 2 * Math.PI * ringRadius
const ringOffset = computed(() => ringCircumference * (1 - percent.value / 100))

const nowTime = computed(() =>
  now.value.toLocaleTimeString('zh-CN', { hour12: false }),
)
const nowDate = computed(() =>
  now.value.toLocaleDateString('zh-CN', { month: 'long', day: 'numeric', weekday: 'long' }),
)

function fmtTime(iso: string): string {
  const d = new Date(iso)
  if (Number.isNaN(d.getTime())) return iso.slice(11, 16)
  return d.toLocaleTimeString('zh-CN', { hour: '2-digit', minute: '2-digit', hour12: false })
}

function rankLabel(index: number): string {
  return String(index + 1).padStart(2, '0')
}

function backlogTone(count: number): string {
  if (count >= 20) return 'is-danger'
  if (count >= 8) return 'is-warn'
  return 'is-ok'
}

let inflight = false

async function load(): Promise<void> {
  // 接口慢于轮询间隔时跳过本轮，避免响应乱序导致大屏数字回跳
  if (inflight) return
  inflight = true
  try {
    data.value = await api.get<BoardData>('/admin/checkin/board')
    loading.value = false
  } catch (err) {
    console.error('[board] 加载失败', err)
    loading.value = false
  } finally {
    inflight = false
  }
}

onMounted(() => {
  void load()
  timer = window.setInterval(load, 10000)
  clock = window.setInterval(() => (now.value = new Date()), 1000)
})

onUnmounted(() => {
  if (timer) window.clearInterval(timer)
  if (clock) window.clearInterval(clock)
})
</script>

<template>
  <div class="board-shell">
    <div class="board-noise" aria-hidden="true" />

    <header class="board-head">
      <div class="board-brand">
        <button class="back-btn" aria-label="返回管理端" @click="router.push('/')">
          <ArrowLeft :size="17" :stroke-width="1.8" />
        </button>
        <span class="board-mark display">迎</span>
        <div class="board-school">
          <p class="board-kicker">FRESHMAN OPERATIONS / LIVE BOARD</p>
          <h1 class="display">{{ data?.school_name || currentSchool?.name || '迎新现场' }}</h1>
        </div>
      </div>

      <div class="board-title">
        <span>现场报到</span>
        <b class="display">指挥屏</b>
      </div>

      <div class="board-meta">
        <span class="live-pill"><i /> LIVE · 10s</span>
        <div class="board-clock">
          <strong class="num">{{ nowTime }}</strong>
          <small>{{ nowDate }}</small>
        </div>
      </div>
    </header>

    <main class="board-main">
      <section class="panel hero-panel">
        <div class="panel-cap"><span class="num">01</span> ARRIVAL / 已报到</div>
        <div class="hero-inner">
          <div class="hero-copy">
            <p class="hero-label">CHECKED IN</p>
            <div class="hero-number num">
              {{ data?.metrics.checked_in ?? '—' }}<span>/ {{ data?.metrics.students_total ?? '—' }}</span>
            </div>
            <p class="hero-note">
              完成率 <b>{{ percent }}%</b>
              <i />
              待核验 <b>{{ data?.metrics.submitted ?? 0 }}</b>
              <i />
              待审材料 <b>{{ data?.pending_materials ?? 0 }}</b>
            </p>
          </div>

          <div class="gauge" aria-label="报到完成率">
            <svg viewBox="0 0 160 160" aria-hidden="true">
              <circle class="gauge-track" cx="80" cy="80" :r="ringRadius" />
              <circle
                class="gauge-value"
                cx="80"
                cy="80"
                :r="ringRadius"
                :stroke-dasharray="ringCircumference"
                :stroke-dashoffset="ringOffset"
              />
            </svg>
            <div class="gauge-center">
              <strong class="num">{{ percent }}<small>%</small></strong>
              <span>完成率</span>
            </div>
          </div>
        </div>
        <div class="hero-track">
          <span :style="{ width: `${percent}%` }" />
          <i class="hero-tick tick-25" />
          <i class="hero-tick tick-50" />
          <i class="hero-tick tick-75" />
        </div>
      </section>

      <section class="kpi-grid">
        <article class="panel kpi-card">
          <div class="panel-cap"><span class="num">02</span> QUEUE / 今日预约</div>
          <strong class="kpi-value num">{{ data?.queue.today_total ?? 0 }}</strong>
          <p class="kpi-note">排队 <b>{{ data?.queue.waiting ?? 0 }}</b> 人</p>
          <QrCode class="kpi-icon" :size="22" :stroke-width="1.4" />
        </article>

        <article class="panel kpi-card accent-card">
          <div class="panel-cap"><span class="num">03</span> CALL / 当前叫号</div>
          <strong class="kpi-value num">{{ data?.queue.current?.queue_no ?? '—' }}</strong>
          <p class="kpi-note">请留意现场广播</p>
          <Activity class="kpi-icon" :size="22" :stroke-width="1.4" />
        </article>

        <article class="panel kpi-card">
          <div class="panel-cap"><span class="num">04</span> VERIFY / 待核验</div>
          <strong class="kpi-value num">{{ data?.metrics.submitted ?? 0 }}</strong>
          <p class="kpi-note">个环节等待核验</p>
          <Users class="kpi-icon" :size="22" :stroke-width="1.4" />
        </article>

        <article class="panel kpi-card">
          <div class="panel-cap"><span class="num">05</span> REVIEW / 待审材料</div>
          <strong class="kpi-value num">{{ data?.pending_materials ?? 0 }}</strong>
          <p class="kpi-note">辅导员待处理</p>
          <ShieldCheck class="kpi-icon" :size="22" :stroke-width="1.4" />
        </article>
      </section>

      <section class="panel dept-panel">
        <header class="panel-head">
          <div>
            <div class="panel-cap"><span class="num">06</span> DEPARTMENTS / 院系</div>
            <h2>报到排行</h2>
          </div>
          <span class="panel-meta">TOP 6</span>
        </header>

        <div class="dept-list">
          <div v-for="(d, i) in deptRows" :key="d.name" class="dept-row">
            <span class="dept-rank num">{{ rankLabel(i) }}</span>
            <div class="dept-main">
              <div class="dept-line">
                <span class="dept-name">{{ d.name }}</span>
                <span class="dept-count num">{{ d.checked_in }}<em>/{{ d.total }}</em></span>
              </div>
              <div class="track">
                <span :style="{ width: `${(d.total / maxDept) * 100}%` }" />
                <b :style="{ width: `${d.pct}%` }" />
              </div>
            </div>
            <span class="dept-pct num">{{ d.pct }}<small>%</small></span>
          </div>
          <p v-if="!deptRows.length" class="empty-note">暂无院系数据</p>
        </div>
      </section>

      <section class="panel backlog-panel">
        <header class="panel-head">
          <div>
            <div class="panel-cap"><span class="num">07</span> BACKLOG / 积压</div>
            <h2>环节积压</h2>
          </div>
          <span class="panel-meta">待核验</span>
        </header>

        <div class="backlog-list">
          <div v-for="item in data?.metrics.node_backlog || []" :key="item.name" class="backlog-row">
            <div class="backlog-line">
              <span>{{ item.name }}</span>
              <b class="num" :class="backlogTone(item.count)">{{ item.count }}</b>
            </div>
            <div class="backlog-track">
              <span
                :class="backlogTone(item.count)"
                :style="{ width: `${(item.count / maxBacklog) * 100}%` }"
              />
            </div>
          </div>
          <div v-if="!data?.metrics.node_backlog?.length" class="clear-state">
            <span class="clear-ring"><i /></span>
            <p>暂无积压，现场通畅</p>
            <small>NO BACKLOG / ALL CLEAR</small>
          </div>
        </div>
      </section>

      <section class="panel feed-panel">
        <header class="panel-head">
          <div>
            <div class="panel-cap"><span class="num">08</span> LIVE FEED / 播报</div>
            <h2>实时核销</h2>
          </div>
          <span class="live-mini"><i /> LIVE</span>
        </header>

        <div class="feed-list">
          <div v-for="item in data?.recent || []" :key="item.id" class="feed-row">
            <time class="num">{{ fmtTime(item.created_at) }}</time>
            <div class="feed-copy">
              <strong>{{ item.student_name }}</strong>
              <span>{{ item.node_name }}</span>
            </div>
            <i class="feed-dot" />
          </div>
          <div v-if="!data?.recent?.length" class="feed-empty">
            <span class="feed-bars"><i /><i /><i /><i /><i /></span>
            <p>等待第一条核销记录</p>
            <small>LIVE FEED STANDBY</small>
          </div>
        </div>
      </section>
    </main>

    <footer class="board-foot">
      <span>FRESHMAN OPERATIONS SUITE / {{ season }}</span>
      <span class="foot-center"><i /> 数据每 10 秒自动刷新 · 本校迎新库</span>
      <span>CHECK-IN CONTROL ROOM</span>
    </footer>

    <p v-if="loading" class="loading-note">数据加载中…</p>
  </div>
</template>

<style scoped>
.board-shell {
  --ink: #070d17;
  --panel: rgba(255, 255, 255, 0.035);
  --line: rgba(255, 255, 255, 0.105);
  --soft: rgba(255, 255, 255, 0.5);
  --dim: rgba(255, 255, 255, 0.33);
  --blue: #5b86ff;
  --teal: #2dd4bf;
  --amber: #fbbf24;
  --danger: #fb7185;
  position: relative;
  isolation: isolate;
  display: flex;
  flex-direction: column;
  gap: clamp(14px, 1.6vw, 22px);
  min-height: 100vh;
  padding: clamp(18px, 2.2vw, 34px);
  overflow: hidden;
  color: #f4f2ec;
  background:
    radial-gradient(900px 560px at 78% -10%, rgba(30, 94, 255, 0.21), transparent 64%),
    radial-gradient(740px 520px at 4% 108%, rgba(45, 212, 191, 0.11), transparent 64%),
    #070d17;
}

.board-shell::before {
  content: '';
  position: absolute;
  inset: 0;
  z-index: -2;
  background-image:
    linear-gradient(to right, rgba(255, 255, 255, 0.035) 1px, transparent 1px),
    linear-gradient(to bottom, rgba(255, 255, 255, 0.035) 1px, transparent 1px);
  background-size: 88px 88px;
  mask-image: linear-gradient(180deg, #000 0%, transparent 100%);
}

.board-shell::after {
  content: '';
  position: absolute;
  inset: 0;
  z-index: -1;
  pointer-events: none;
  background: repeating-linear-gradient(
    to bottom,
    transparent 0,
    transparent 3px,
    rgba(255, 255, 255, 0.012) 3px,
    rgba(255, 255, 255, 0.012) 4px
  );
  opacity: 0.6;
}

.board-noise {
  position: absolute;
  z-index: -1;
  top: -220px;
  right: -160px;
  width: 620px;
  height: 620px;
  border: 1px solid rgba(255, 255, 255, 0.09);
  border-radius: 50%;
  box-shadow: 0 0 0 52px rgba(255, 255, 255, 0.018), 0 0 0 132px rgba(255, 255, 255, 0.012);
  pointer-events: none;
}

.board-head,
.board-main,
.board-foot,
.loading-note {
  position: relative;
  z-index: 1;
}

.board-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 22px;
  padding-bottom: clamp(12px, 1.4vw, 18px);
  border-bottom: 1px solid var(--line);
}

.board-brand {
  display: flex;
  align-items: center;
  gap: 13px;
  min-width: 0;
}

.back-btn {
  display: grid;
  flex: 0 0 auto;
  width: 34px;
  height: 34px;
  place-items: center;
  color: rgba(255, 255, 255, 0.58);
  border: 1px solid var(--line);
  border-radius: 6px;
  transition: color 0.2s ease, border-color 0.2s ease, background 0.2s ease;
}

.back-btn:hover {
  color: #fff;
  border-color: rgba(255, 255, 255, 0.24);
  background: rgba(255, 255, 255, 0.06);
}

.board-mark {
  display: grid;
  flex: 0 0 auto;
  width: 42px;
  height: 42px;
  place-items: center;
  color: #fff;
  font-size: 20px;
  line-height: 1;
  border: 1px solid rgba(255, 255, 255, 0.2);
  border-radius: 5px;
  background: rgba(255, 255, 255, 0.05);
}

.board-school {
  min-width: 0;
}

.board-kicker,
.panel-cap,
.panel-meta,
.kpi-note,
.hero-label,
.hero-note,
.board-foot,
.board-clock small,
.live-pill,
.live-mini,
.dept-pct,
.dept-count {
  font-family: 'JetBrains Mono', ui-monospace, SFMono-Regular, Consolas, monospace;
}

.board-kicker {
  margin: 0 0 4px;
  overflow: hidden;
  font-size: clamp(8px, 0.65vw, 10px);
  letter-spacing: 0.16em;
  color: var(--dim);
  text-overflow: ellipsis;
  white-space: nowrap;
}

.board-school h1 {
  margin: 0;
  overflow: hidden;
  font-size: clamp(18px, 1.7vw, 26px);
  font-weight: 600;
  line-height: 1.15;
  letter-spacing: -0.02em;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.board-title {
  display: flex;
  align-items: baseline;
  gap: 8px;
  margin-left: auto;
  white-space: nowrap;
}

.board-title span {
  font-size: clamp(11px, 0.85vw, 14px);
  color: var(--dim);
}

.board-title b {
  font-size: clamp(20px, 1.8vw, 28px);
  font-weight: 500;
  letter-spacing: 0.04em;
  color: #f4f2ec;
}

.board-meta {
  display: flex;
  align-items: center;
  gap: clamp(14px, 1.8vw, 26px);
}

.live-pill,
.live-mini {
  display: inline-flex;
  align-items: center;
  gap: 7px;
  font-size: 9px;
  letter-spacing: 0.14em;
  color: var(--teal);
}

.live-pill {
  padding: 6px 9px;
  border: 1px solid rgba(45, 212, 191, 0.24);
  border-radius: 4px;
  background: rgba(45, 212, 191, 0.06);
}

.live-pill i,
.live-mini i,
.foot-center i {
  display: block;
  width: 5px;
  height: 5px;
  border-radius: 50%;
  background: var(--teal);
  box-shadow: 0 0 0 4px rgba(45, 212, 191, 0.08);
  animation: livePulse 2s ease-in-out infinite;
}

.board-clock {
  display: flex;
  flex-direction: column;
  align-items: flex-end;
  gap: 2px;
}

.board-clock strong {
  font-size: clamp(20px, 1.7vw, 28px);
  font-weight: 500;
  line-height: 1;
  letter-spacing: 0.04em;
}

.board-clock small {
  font-size: 9px;
  letter-spacing: 0.08em;
  color: var(--dim);
}

.board-main {
  display: grid;
  flex: 1;
  grid-template-columns: minmax(0, 1.45fr) minmax(0, 1fr) minmax(0, 1.1fr);
  grid-template-rows: minmax(0, 0.82fr) minmax(0, 1.18fr);
  gap: clamp(12px, 1.3vw, 18px);
  min-height: 0;
}

.panel {
  position: relative;
  min-width: 0;
  overflow: hidden;
  padding: clamp(15px, 1.55vw, 24px);
  background:
    linear-gradient(145deg, rgba(255, 255, 255, 0.06), rgba(255, 255, 255, 0.018)),
    rgba(8, 17, 30, 0.7);
  border: 1px solid var(--line);
  border-radius: 12px;
  box-shadow: inset 0 1px 0 rgba(255, 255, 255, 0.035);
}

.panel::before,
.panel::after {
  content: '';
  position: absolute;
  width: 22px;
  height: 22px;
  pointer-events: none;
  opacity: 0.55;
}

.panel::before {
  top: -1px;
  left: -1px;
  border-top: 1px solid rgba(91, 134, 255, 0.8);
  border-left: 1px solid rgba(91, 134, 255, 0.8);
}

.panel::after {
  right: -1px;
  bottom: -1px;
  border-right: 1px solid rgba(255, 255, 255, 0.18);
  border-bottom: 1px solid rgba(255, 255, 255, 0.18);
}

.panel-cap {
  display: flex;
  align-items: center;
  gap: 8px;
  font-size: clamp(8px, 0.62vw, 9.5px);
  letter-spacing: 0.13em;
  color: var(--dim);
  white-space: nowrap;
}

.panel-cap span {
  color: var(--blue);
}

.hero-panel {
  grid-column: 1 / 3;
  display: flex;
  flex-direction: column;
  justify-content: space-between;
  min-height: 0;
}

.hero-inner {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 28px;
  min-height: 0;
  padding: clamp(10px, 1.4vw, 20px) 0;
}

.hero-copy {
  min-width: 0;
}

.hero-label {
  margin: 0;
  font-size: clamp(9px, 0.7vw, 11px);
  letter-spacing: 0.2em;
  color: var(--teal);
}

.hero-number {
  margin-top: 5px;
  font-size: clamp(78px, 9vw, 148px);
  font-weight: 650;
  line-height: 0.82;
  letter-spacing: -0.075em;
  color: #f7f4ea;
  text-shadow: 0 0 40px rgba(45, 212, 191, 0.08);
}

.hero-number span {
  margin-left: 13px;
  font-size: 0.2em;
  font-weight: 450;
  letter-spacing: 0.01em;
  color: var(--dim);
}

.hero-note {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px;
  margin: clamp(14px, 1.5vw, 22px) 0 0;
  font-size: clamp(10px, 0.8vw, 12px);
  letter-spacing: 0.03em;
  color: var(--dim);
}

.hero-note b {
  color: rgba(255, 255, 255, 0.82);
  font-weight: 500;
}

.hero-note i {
  width: 2px;
  height: 2px;
  border-radius: 50%;
  background: rgba(255, 255, 255, 0.25);
}

.hero-track {
  position: relative;
  height: 4px;
  margin-top: 4px;
  overflow: hidden;
  background: rgba(255, 255, 255, 0.1);
  border-radius: 999px;
}

.hero-track > span {
  display: block;
  height: 100%;
  background: linear-gradient(90deg, var(--blue), var(--teal));
  border-radius: inherit;
  transition: width 0.8s cubic-bezier(0.22, 1, 0.36, 1);
  box-shadow: 0 0 18px rgba(45, 212, 191, 0.3);
}

.hero-tick {
  position: absolute;
  top: 0;
  width: 1px;
  height: 4px;
  background: rgba(7, 13, 23, 0.55);
}

.tick-25 { left: 25%; }
.tick-50 { left: 50%; }
.tick-75 { left: 75%; }

.gauge {
  position: relative;
  flex: 0 0 auto;
  width: clamp(140px, 13vw, 196px);
  height: clamp(140px, 13vw, 196px);
}

.gauge svg {
  width: 100%;
  height: 100%;
  transform: rotate(-90deg);
}

.gauge-track,
.gauge-value {
  fill: none;
  stroke-width: 7;
}

.gauge-track {
  stroke: rgba(255, 255, 255, 0.08);
}

.gauge-value {
  stroke: var(--teal);
  stroke-linecap: round;
  transition: stroke-dashoffset 0.9s cubic-bezier(0.22, 1, 0.36, 1);
  filter: drop-shadow(0 0 7px rgba(45, 212, 191, 0.42));
}

.gauge-center {
  position: absolute;
  inset: 0;
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  gap: 2px;
}

.gauge-center strong {
  font-size: clamp(25px, 2.5vw, 38px);
  font-weight: 600;
  line-height: 1;
  letter-spacing: -0.03em;
}

.gauge-center strong small {
  margin-left: 1px;
  font-size: 0.45em;
  color: var(--dim);
}

.gauge-center span {
  font-size: 9px;
  letter-spacing: 0.16em;
  color: var(--dim);
}

.kpi-grid {
  grid-column: 3;
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: clamp(10px, 1vw, 14px);
  min-height: 0;
}

.kpi-card {
  display: flex;
  flex-direction: column;
  justify-content: space-between;
  min-height: 0;
  padding: clamp(13px, 1.3vw, 20px);
}

.accent-card {
  border-color: rgba(45, 212, 191, 0.26);
  background:
    linear-gradient(145deg, rgba(45, 212, 191, 0.10), rgba(255, 255, 255, 0.018)),
    rgba(8, 17, 30, 0.7);
}

.kpi-value {
  margin-top: auto;
  font-size: clamp(32px, 3.2vw, 48px);
  font-weight: 600;
  line-height: 1;
  letter-spacing: -0.05em;
  color: #f7f4ea;
}

.accent-card .kpi-value {
  color: var(--teal);
}

.kpi-note {
  margin: 5px 0 0;
  font-size: 9px;
  letter-spacing: 0.04em;
  color: var(--dim);
}

.kpi-note b {
  color: rgba(255, 255, 255, 0.75);
  font-weight: 500;
}

.kpi-icon {
  position: absolute;
  right: clamp(12px, 1.1vw, 17px);
  bottom: clamp(12px, 1.1vw, 17px);
  color: rgba(255, 255, 255, 0.2);
}

.dept-panel {
  grid-column: 1 / 2;
  grid-row: 2;
  display: flex;
  flex-direction: column;
  min-height: 0;
}

.backlog-panel {
  grid-column: 2 / 3;
  grid-row: 2;
  display: flex;
  flex-direction: column;
  min-height: 0;
}

.feed-panel {
  grid-column: 3 / 4;
  grid-row: 2;
  display: flex;
  flex-direction: column;
  min-height: 0;
}

.panel-head {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 14px;
  padding-bottom: 10px;
  border-bottom: 1px solid rgba(255, 255, 255, 0.08);
}

.panel-head h2 {
  margin: 5px 0 0;
  font-size: clamp(15px, 1.2vw, 19px);
  font-weight: 550;
  letter-spacing: 0.02em;
  color: #f4f2ec;
}

.panel-meta {
  padding-top: 3px;
  font-size: 9px;
  letter-spacing: 0.1em;
  color: var(--dim);
}

.dept-list {
  display: flex;
  flex: 1;
  flex-direction: column;
  justify-content: space-around;
  gap: 4px;
  min-height: 0;
  padding-top: 7px;
}

.dept-row {
  display: grid;
  grid-template-columns: 24px minmax(0, 1fr) 46px;
  align-items: center;
  gap: 9px;
}

.dept-rank {
  font-size: 9px;
  color: var(--dim);
}

.dept-main {
  min-width: 0;
}

.dept-line {
  display: flex;
  align-items: baseline;
  justify-content: space-between;
  gap: 8px;
  margin-bottom: 4px;
}

.dept-name {
  overflow: hidden;
  font-size: clamp(11px, 0.82vw, 13px);
  color: rgba(255, 255, 255, 0.74);
  text-overflow: ellipsis;
  white-space: nowrap;
}

.dept-count {
  flex: 0 0 auto;
  font-size: 10px;
  color: rgba(255, 255, 255, 0.55);
}

.dept-count em {
  font-style: normal;
  color: rgba(255, 255, 255, 0.25);
}

.dept-pct {
  text-align: right;
  font-size: 11px;
  color: rgba(255, 255, 255, 0.62);
}

.dept-pct small {
  font-size: 8px;
  color: var(--dim);
}

.track {
  position: relative;
  height: 5px;
  overflow: hidden;
  background: rgba(255, 255, 255, 0.07);
  border-radius: 999px;
}

.track > span {
  position: absolute;
  inset: 0 auto 0 0;
  background: rgba(91, 134, 255, 0.18);
  border-radius: inherit;
}

.track > b {
  position: absolute;
  inset: 0 auto 0 0;
  background: linear-gradient(90deg, var(--blue), var(--teal));
  border-radius: inherit;
  box-shadow: 0 0 10px rgba(45, 212, 191, 0.2);
  transition: width 0.8s cubic-bezier(0.22, 1, 0.36, 1);
}

.backlog-list {
  display: flex;
  flex: 1;
  flex-direction: column;
  justify-content: flex-start;
  gap: 12px;
  min-height: 0;
  padding-top: 13px;
}

.backlog-row {
  display: flex;
  flex-direction: column;
  gap: 5px;
}

.backlog-line {
  display: flex;
  align-items: baseline;
  justify-content: space-between;
  gap: 10px;
  font-size: clamp(10px, 0.78vw, 12px);
  color: rgba(255, 255, 255, 0.62);
}

.backlog-line b {
  font-size: clamp(14px, 1.2vw, 18px);
  font-weight: 500;
}

.backlog-track {
  height: 3px;
  overflow: hidden;
  background: rgba(255, 255, 255, 0.07);
  border-radius: 999px;
}

.backlog-track span {
  display: block;
  height: 100%;
  border-radius: inherit;
  transition: width 0.8s cubic-bezier(0.22, 1, 0.36, 1);
}

.is-ok { color: var(--teal); }
.is-warn { color: var(--amber); }
.is-danger { color: var(--danger); }

.backlog-track span.is-ok { background: var(--teal); }
.backlog-track span.is-warn { background: var(--amber); }
.backlog-track span.is-danger { background: var(--danger); }

.clear-state {
  display: flex;
  flex: 1;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  gap: 8px;
  color: var(--dim);
}

.clear-ring {
  display: grid;
  width: 42px;
  height: 42px;
  place-items: center;
  margin-bottom: 4px;
  border: 1px solid rgba(45, 212, 191, 0.28);
  border-radius: 50%;
  box-shadow: 0 0 0 7px rgba(45, 212, 191, 0.035);
}

.clear-ring i {
  display: block;
  width: 13px;
  height: 7px;
  border-bottom: 1px solid var(--teal);
  border-left: 1px solid var(--teal);
  transform: translateY(-2px) rotate(-45deg);
}

.clear-state p {
  margin: 0;
  font-size: 11px;
  color: rgba(255, 255, 255, 0.48);
}

.clear-state small {
  font-family: 'JetBrains Mono', ui-monospace, SFMono-Regular, Consolas, monospace;
  font-size: 7.5px;
  letter-spacing: 0.12em;
  color: rgba(255, 255, 255, 0.2);
}

.feed-empty {
  display: flex;
  flex: 1;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  gap: 7px;
  min-height: 100px;
}

.feed-bars {
  display: flex;
  align-items: flex-end;
  gap: 4px;
  height: 24px;
  margin-bottom: 5px;
}

.feed-bars i {
  display: block;
  width: 3px;
  border-radius: 2px;
  background: rgba(45, 212, 191, 0.5);
  animation: feedBar 1.8s ease-in-out infinite;
}

.feed-bars i:nth-child(1) { height: 8px; animation-delay: 0s; }
.feed-bars i:nth-child(2) { height: 15px; animation-delay: 0.18s; }
.feed-bars i:nth-child(3) { height: 22px; animation-delay: 0.36s; }
.feed-bars i:nth-child(4) { height: 12px; animation-delay: 0.54s; }
.feed-bars i:nth-child(5) { height: 6px; animation-delay: 0.72s; }

.feed-empty p {
  margin: 0;
  font-size: 10.5px;
  color: rgba(255, 255, 255, 0.42);
}

.feed-empty small {
  font-family: 'JetBrains Mono', ui-monospace, SFMono-Regular, Consolas, monospace;
  font-size: 7.5px;
  letter-spacing: 0.12em;
  color: rgba(255, 255, 255, 0.2);
}

@keyframes feedBar {
  0%, 100% { opacity: 0.3; transform: scaleY(0.75); }
  50% { opacity: 0.9; transform: scaleY(1); }
}

.feed-list {
  display: flex;
  flex: 1;
  flex-direction: column;
  justify-content: flex-start;
  gap: 0;
  min-height: 0;
  padding-top: 6px;
}

.feed-row {
  display: grid;
  grid-template-columns: 40px minmax(0, 1fr) 5px;
  align-items: center;
  gap: 9px;
  padding: clamp(7px, 0.7vw, 11px) 0;
  border-bottom: 1px solid rgba(255, 255, 255, 0.065);
}

.feed-row:last-child {
  border-bottom: 0;
}

.feed-row time {
  font-size: 9px;
  color: var(--dim);
}

.feed-copy {
  display: flex;
  min-width: 0;
  flex-direction: column;
  gap: 1px;
}

.feed-copy strong {
  overflow: hidden;
  font-size: clamp(11px, 0.8vw, 13px);
  font-weight: 500;
  color: rgba(255, 255, 255, 0.82);
  text-overflow: ellipsis;
  white-space: nowrap;
}

.feed-copy span {
  overflow: hidden;
  font-size: 9px;
  color: var(--dim);
  text-overflow: ellipsis;
  white-space: nowrap;
}

.feed-dot {
  width: 5px;
  height: 5px;
  border-radius: 50%;
  background: var(--teal);
  box-shadow: 0 0 0 3px rgba(45, 212, 191, 0.08);
}

.empty-note {
  margin: auto 0;
  padding: 10px 0;
  text-align: center;
  font-size: 10px;
  color: var(--dim);
}

.live-mini {
  padding-top: 3px;
  font-size: 8px;
}

.board-foot {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 16px;
  padding-top: 4px;
  font-size: 8px;
  letter-spacing: 0.11em;
  color: rgba(255, 255, 255, 0.23);
}

.foot-center {
  display: inline-flex;
  align-items: center;
  gap: 7px;
  color: rgba(255, 255, 255, 0.3);
}

.foot-center i {
  width: 4px;
  height: 4px;
}

.loading-note {
  position: absolute;
  bottom: 18px;
  left: 50%;
  margin: 0;
  transform: translateX(-50%);
  font-size: 10px;
  color: var(--dim);
}

@keyframes livePulse {
  0%, 100% { opacity: 1; box-shadow: 0 0 0 3px rgba(45, 212, 191, 0.08); }
  50% { opacity: 0.45; box-shadow: 0 0 0 6px rgba(45, 212, 191, 0.015); }
}

@media (max-height: 820px) and (min-width: 821px) {
  .board-shell {
    overflow: auto;
  }
}

@media (max-width: 1240px) {
  .board-main {
    grid-template-columns: minmax(0, 1fr) minmax(0, 1fr);
    grid-template-rows: auto auto auto;
  }

  .hero-panel {
    grid-column: 1 / 3;
  }

  .kpi-grid {
    grid-column: 1 / 3;
    grid-template-columns: repeat(4, minmax(0, 1fr));
    min-height: 112px;
  }

  .dept-panel {
    grid-column: 1 / 3;
    grid-row: auto;
    min-height: 240px;
  }

  .backlog-panel,
  .feed-panel {
    grid-row: auto;
    min-height: 240px;
  }

  .backlog-panel {
    grid-column: 1 / 2;
  }

  .feed-panel {
    grid-column: 2 / 3;
  }

  .board-title {
    display: none;
  }
}

@media (max-width: 820px) {
  .board-shell {
    min-height: 100vh;
    padding: 16px;
    overflow: visible;
  }

  .board-head {
    flex-wrap: wrap;
    gap: 14px;
  }

  .board-meta {
    width: 100%;
    justify-content: space-between;
  }

  .board-main {
    display: flex;
    flex-direction: column;
  }

  .hero-panel {
    min-height: 250px;
  }

  .hero-number {
    font-size: clamp(66px, 17vw, 94px);
  }

  .hero-inner {
    align-items: flex-start;
    padding-top: 14px;
  }

  .gauge {
    width: 118px;
    height: 118px;
    margin-top: 8px;
  }

  .kpi-grid {
    display: grid;
    grid-template-columns: 1fr 1fr;
    min-height: 0;
  }

  .kpi-card {
    min-height: 110px;
  }

  .dept-panel,
  .backlog-panel,
  .feed-panel {
    min-height: 230px;
  }

  .board-foot {
    flex-wrap: wrap;
    font-size: 7.5px;
  }

  .board-foot .foot-center {
    order: 3;
    width: 100%;
  }
}

@media (max-width: 480px) {
  .board-shell {
    padding: 12px;
    gap: 12px;
  }

  .board-mark {
    width: 36px;
    height: 36px;
    font-size: 17px;
  }

  .board-school h1 {
    font-size: 18px;
  }

  .board-kicker {
    font-size: 7.5px;
  }

  .board-clock strong {
    font-size: 20px;
  }

  .hero-panel {
    min-height: 225px;
  }

  .hero-number {
    font-size: 62px;
  }

  .hero-note {
    gap: 5px;
    font-size: 9px;
  }

  .gauge {
    width: 92px;
    height: 92px;
  }

  .gauge-center strong {
    font-size: 22px;
  }

  .gauge-center span {
    font-size: 7px;
  }

  .kpi-card {
    min-height: 102px;
    padding: 12px;
  }

  .kpi-value {
    font-size: 30px;
  }

  .panel {
    padding: 13px;
  }

  .dept-row {
    grid-template-columns: 20px minmax(0, 1fr) 38px;
    gap: 6px;
  }

  .dept-name {
    font-size: 11px;
  }

  .feed-row {
    grid-template-columns: 35px minmax(0, 1fr) 5px;
  }
}
</style>
