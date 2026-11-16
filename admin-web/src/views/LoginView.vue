<script setup lang="ts">
import { onMounted, reactive, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { ArrowRight, Eye, EyeOff, KeyRound, MapPin, ShieldCheck, Sparkles, User } from 'lucide-vue-next'
import { api } from '@/lib/api'
import { login } from '@/lib/auth'

const router = useRouter()
const route = useRoute()

// 不预填默认账号：构建产物会把明文口令带到生产环境
const username = ref('')
const password = ref('')
const remember = ref(true)
const showPassword = ref(false)
const loading = ref(false)
const error = ref('')
const usernameInput = ref<HTMLInputElement | null>(null)
const passwordInput = ref<HTMLInputElement | null>(null)
const fieldErrors = reactive({ username: '', password: '' })

/** 登录只校验长度与空白：账号体系由后端决定，前端不做更严的字符限制 */
function checkUsername(): string {
  const raw = username.value
  if (!raw.trim()) return '请输入管理员账号'
  if (/\s/.test(raw)) return '账号不能包含空格'
  if (raw.trim().length < 2) return '账号至少 2 个字符'
  if (raw.trim().length > 64) return '账号不能超过 64 个字符'
  return ''
}

function checkPassword(): string {
  if (!password.value) return '请输入登录密码'
  if (password.value.length < 6) return '密码至少 6 位'
  if (password.value.length > 128) return '密码不能超过 128 位'
  return ''
}

/** 失焦只检查已填内容，不让空表单刚聚焦就报错 */
function blurUsername(): void {
  if (username.value.trim()) fieldErrors.username = checkUsername()
}

function blurPassword(): void {
  if (password.value) fieldErrors.password = checkPassword()
}

function validate(): boolean {
  fieldErrors.username = checkUsername()
  fieldErrors.password = checkPassword()
  if (fieldErrors.username) {
    usernameInput.value?.focus()
    return false
  }
  if (fieldErrors.password) {
    passwordInput.value?.focus()
    return false
  }
  return true
}
const season = new Date().getFullYear()
const isDev = import.meta.env.DEV

interface SchoolBrief {
  id: string
  name: string
  short_name: string
  code: string
  status: string
  campus_count: number
}
const schools = ref<SchoolBrief[]>([])

const features = [
  { icon: MapPin, title: '校园地图配置', desc: '点位、路线与接驳时刻，一处维护、多端生效。' },
  { icon: Sparkles, title: '知识库即问即答', desc: '上传文档自动切块建索引，回答带引用。' },
  { icon: ShieldCheck, title: '流程可编排', desc: '环节、材料与核验角色全部可视化配置。' },
]

onMounted(async () => {
  try {
    schools.value = await api.get<SchoolBrief[]>('/public/schools')
  } catch (err) {
    console.error('[login] 读取学校列表失败', err)
  }
})

/** 登录后只允许跳回站内路径，避免 redirect 参数被当成外链 */
function safeRedirect(raw: unknown): string {
  const value = typeof raw === 'string' ? raw : ''
  if (!value.startsWith('/') || value.startsWith('//')) return ''
  // 指回登录/改密页会造成「登录成功却仍在登录页」的错觉
  if (value === '/login' || value.startsWith('/password')) return ''
  return value
}

async function submit(): Promise<void> {
  error.value = ''
  if (!validate()) return
  loading.value = true
  try {
    const res = await login(username.value.trim(), password.value, remember.value)
    const redirect = safeRedirect(route.query.redirect)
    // 未改密优先去改密页；平台超管先选校；学校管理员直接进本校
    const target = res.must_change_password
      ? '/password'
      : redirect || (res.is_platform_admin ? '/platform' : '/')
    await router.replace(target)
  } catch (err) {
    error.value = err instanceof Error ? err.message : '登录失败，请稍后重试'
    // 后端明确说账号或密码错时，把焦点还给输入框，方便直接重试
    password.value = ''
    passwordInput.value?.focus()
  } finally {
    loading.value = false
  }
}
</script>

<template>
  <div class="login-shell">
    <section class="brand-panel">
      <div class="brand-grid" aria-hidden="true" />
      <svg class="route-map" viewBox="0 0 720 620" fill="none" aria-hidden="true">
        <path
          d="M-40 500C96 470 126 346 260 356C392 366 384 250 512 226C604 208 654 150 760 122"
          stroke="rgba(255,255,255,.14)"
          stroke-width="1.5"
          stroke-dasharray="2 9"
        />
        <path
          d="M-40 552C112 520 156 420 284 424C420 428 430 318 552 292C640 274 688 220 780 196"
          stroke="rgba(45,212,191,.16)"
          stroke-width="1"
        />
        <circle cx="126" cy="458" r="5" fill="#2dd4bf" />
        <circle cx="284" cy="424" r="4" fill="rgba(255,255,255,.45)" />
        <circle cx="512" cy="300" r="4" fill="rgba(255,255,255,.45)" />
        <circle cx="656" cy="240" r="5" fill="#5b86ff" />
        <text x="142" y="452" fill="rgba(255,255,255,.4)" font-size="10" letter-spacing="2">GATE</text>
        <text x="520" y="286" fill="rgba(255,255,255,.4)" font-size="10" letter-spacing="2">CHECK-IN</text>
      </svg>

      <header class="brand-top">
        <div class="brand-lockup">
          <span class="brand-mark display">迎</span>
          <span class="brand-name">
            <b class="display">迎新中枢</b>
            <small>FRESHMAN OPERATIONS SUITE</small>
          </span>
        </div>
        <span class="brand-edition num">{{ season }} / 01</span>
      </header>

      <div class="brand-center">
        <p class="brand-kicker"><i class="signal-dot" /> {{ season }} FALL ADMISSION · CONTROL ROOM</p>
        <h1 class="display">把迎新，<br /><span>调度成秩序。</span></h1>
        <p class="brand-copy">
          多校配置、流程编排、现场核销与数据看板，<br />
          在同一张操作台前完成。
        </p>

        <ul class="feature-list">
          <li v-for="(f, i) in features" :key="f.title">
            <span class="feature-no num">{{ String(i + 1).padStart(2, '0') }}</span>
            <span class="feature-icon"><component :is="f.icon" :size="15" :stroke-width="1.7" /></span>
            <span class="feature-copy">
              <b>{{ f.title }}</b>
              <small>{{ f.desc }}</small>
            </span>
          </li>
        </ul>
      </div>

      <footer class="brand-foot">
        <div class="school-strip">
          <span class="strip-label">CONNECTED</span>
          <span v-for="s in schools.slice(0, 4)" :key="s.id" class="school-initial">{{ (s.short_name || s.name).slice(0, 1) }}</span>
          <span v-if="schools.length > 4" class="school-more num">+{{ schools.length - 4 }}</span>
          <span class="strip-copy">{{ schools.length ? `${schools.length} 所学校已接入` : '迎新季统一入口' }}</span>
        </div>
        <div class="coords num">118.9502°E · 32.1156°N <span>·</span> SYSTEM ONLINE</div>
      </footer>
    </section>

    <section class="form-panel">
      <div class="form-inner">
        <div class="form-topline">
          <span>ACCESS TERMINAL</span>
          <span>SECURE / v1.0</span>
        </div>

        <div class="form-heading">
          <p class="form-eyebrow">管理员入口 / ADMIN</p>
          <h2 class="display">迎新调度台</h2>
          <p class="form-sub">
            平台管理员可创建并管理多所学校；学校管理员登录后直接进入本校迎新后台。
          </p>
        </div>

        <div v-if="schools.length" class="school-pills">
          <span v-for="s in schools.slice(0, 4)" :key="s.id" class="school-pill">
            <i />{{ s.short_name || s.name }}
          </span>
          <span v-if="schools.length > 4" class="school-pill muted num">+{{ schools.length - 4 }}</span>
        </div>

        <form class="login-form" @submit.prevent="submit">
          <label class="fld">
            <span class="fld-label"><i class="num">01</i> 管理员账号</span>
            <span class="fld-box" :class="fieldErrors.username ? 'is-invalid' : ''">
              <User :size="16" :stroke-width="1.8" />
              <input
                ref="usernameInput"
                v-model="username"
                type="text"
                maxlength="64"
                placeholder="请输入管理员账号"
                autocomplete="username"
                :aria-invalid="Boolean(fieldErrors.username)"
                @input="fieldErrors.username = ''; error = ''"
                @blur="blurUsername"
              />
            </span>
            <span v-if="fieldErrors.username" class="fld-error">{{ fieldErrors.username }}</span>
          </label>

          <label class="fld">
            <span class="fld-label"><i class="num">02</i> 登录密码</span>
            <span class="fld-box" :class="fieldErrors.password ? 'is-invalid' : ''">
              <KeyRound :size="16" :stroke-width="1.8" />
              <input
                ref="passwordInput"
                v-model="password"
                :type="showPassword ? 'text' : 'password'"
                maxlength="128"
                placeholder="请输入登录密码"
                autocomplete="current-password"
                :aria-invalid="Boolean(fieldErrors.password)"
                @input="fieldErrors.password = ''; error = ''"
                @blur="blurPassword"
              />
              <button
                type="button"
                class="eye-btn"
                :aria-label="showPassword ? '隐藏密码' : '显示密码'"
                @click="showPassword = !showPassword"
              >
                <component :is="showPassword ? EyeOff : Eye" :size="16" />
              </button>
            </span>
            <span v-if="fieldErrors.password" class="fld-error">{{ fieldErrors.password }}</span>
          </label>

          <div class="form-row">
            <label class="check">
              <input v-model="remember" type="checkbox" />
              <span>保持登录状态</span>
            </label>
            <span class="help">忘记密码请联系信息中心</span>
          </div>

          <p v-if="error" class="error animate-fade-in">{{ error }}</p>

          <button type="submit" class="access-btn" :disabled="loading">
            <span>{{ loading ? '正在验证…' : '登录管理后台' }}</span>
            <span class="arrow"><ArrowRight :size="15" :stroke-width="2" /></span>
          </button>
        </form>

        <div v-if="isDev" class="demo-pass">
          <span class="stamp num">DEMO</span>
          <p class="demo-title">演示账号</p>
          <div class="demo-line"><span>平台超管</span><b class="num">admin / Admin@12345</b></div>
          <div class="demo-line"><span>学校管理员</span><b class="num">qztc_admin / Qztc@12345</b></div>
        </div>

        <div class="form-foot">
          <ShieldCheck :size="13" :stroke-width="1.8" />
          <span>仅用于迎新业务 · 全链路审计 · 敏感字段加密</span>
          <span class="foot-signal"><i /><i /><i /></span>
        </div>
      </div>
    </section>
  </div>
</template>

<style scoped>
.login-shell {
  --ink: #070d17;
  --ink-2: #0c1725;
  --paper: #f2efe7;
  --paper-2: #faf8f2;
  --brand: #1e5eff;
  --teal: #2dd4bf;
  --line: rgba(7, 13, 23, 0.13);
  min-height: 100vh;
  display: grid;
  grid-template-columns: minmax(0, 1.16fr) minmax(0, 0.84fr);
  overflow: hidden;
  color: var(--ink);
  background: var(--paper);
}

.brand-panel {
  position: relative;
  isolation: isolate;
  display: flex;
  flex-direction: column;
  justify-content: space-between;
  padding: clamp(28px, 4vw, 58px);
  overflow: hidden;
  color: #fff;
  background:
    radial-gradient(720px 480px at 78% 6%, rgba(30, 94, 255, 0.24), transparent 66%),
    radial-gradient(640px 440px at 6% 94%, rgba(45, 212, 191, 0.14), transparent 64%),
    var(--ink);
}

.brand-grid {
  position: absolute;
  inset: 0;
  z-index: -2;
  background-image:
    linear-gradient(to right, rgba(255, 255, 255, 0.045) 1px, transparent 1px),
    linear-gradient(to bottom, rgba(255, 255, 255, 0.045) 1px, transparent 1px);
  background-size: 72px 72px;
  mask-image: linear-gradient(180deg, #000 0%, transparent 88%);
}

.brand-panel::after {
  content: '';
  position: absolute;
  z-index: -1;
  top: -190px;
  right: -170px;
  width: 540px;
  height: 540px;
  border: 1px solid rgba(255, 255, 255, 0.09);
  border-radius: 50%;
  box-shadow: 0 0 0 44px rgba(255, 255, 255, 0.022), 0 0 0 118px rgba(255, 255, 255, 0.014);
}

.route-map {
  position: absolute;
  inset: 0;
  z-index: -1;
  width: 100%;
  height: 100%;
  opacity: 0.9;
}

.brand-top,
.brand-foot {
  position: relative;
  z-index: 1;
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 20px;
}

.brand-lockup {
  display: flex;
  align-items: center;
  gap: 12px;
}

.brand-mark {
  display: grid;
  width: 40px;
  height: 40px;
  place-items: center;
  color: #fff;
  font-size: 19px;
  line-height: 1;
  border: 1px solid rgba(255, 255, 255, 0.22);
  border-radius: 5px;
  background: rgba(255, 255, 255, 0.055);
}

.brand-name {
  display: flex;
  flex-direction: column;
  gap: 2px;
}

.brand-name b {
  font-size: 16px;
  font-weight: 600;
  letter-spacing: 0.04em;
}

.brand-name small,
.brand-edition,
.brand-kicker,
.strip-label,
.coords,
.form-topline,
.fld-label,
.form-eyebrow,
.stamp,
.foot-signal {
  font-family: 'JetBrains Mono', ui-monospace, SFMono-Regular, Consolas, monospace;
}

.brand-name small {
  font-size: 8.5px;
  letter-spacing: 0.2em;
  color: rgba(255, 255, 255, 0.36);
}

.brand-edition {
  font-size: 10px;
  letter-spacing: 0.2em;
  color: rgba(255, 255, 255, 0.32);
}

.brand-center {
  position: relative;
  z-index: 1;
  max-width: 720px;
  margin: auto 0;
  padding: clamp(20px, 4vh, 48px) 0;
}

.brand-kicker {
  display: flex;
  align-items: center;
  gap: 9px;
  margin: 0;
  font-size: 10px;
  letter-spacing: 0.18em;
  color: rgba(255, 255, 255, 0.43);
}

.signal-dot {
  width: 6px;
  height: 6px;
  border-radius: 50%;
  background: var(--teal);
  box-shadow: 0 0 0 4px rgba(45, 212, 191, 0.1);
  animation: signal 2.4s ease-in-out infinite;
}

.brand-center h1 {
  margin: 18px 0 0;
  font-size: clamp(42px, 4.7vw, 82px);
  font-weight: 600;
  line-height: 1.08;
  letter-spacing: -0.045em;
  color: #f4f0e7;
}

.brand-center h1 span {
  color: #8faeff;
  position: relative;
}

.brand-center h1 span::after {
  content: '';
  position: absolute;
  left: 2px;
  right: 2px;
  bottom: 3px;
  height: 1px;
  background: linear-gradient(90deg, rgba(143, 174, 255, 0.8), transparent);
}

.brand-copy {
  margin: 20px 0 0;
  max-width: 440px;
  font-size: 13px;
  line-height: 1.9;
  color: rgba(255, 255, 255, 0.5);
}

.feature-list {
  display: grid;
  gap: 0;
  max-width: 570px;
  margin: 34px 0 0;
  padding: 0;
  list-style: none;
  border-top: 1px solid rgba(255, 255, 255, 0.11);
}

.feature-list li {
  display: grid;
  grid-template-columns: 26px 28px minmax(0, 1fr);
  align-items: start;
  gap: 9px;
  padding: 12px 0;
  border-bottom: 1px solid rgba(255, 255, 255, 0.09);
}

.feature-no {
  padding-top: 2px;
  font-size: 9px;
  letter-spacing: 0.12em;
  color: rgba(255, 255, 255, 0.3);
}

.feature-icon {
  display: grid;
  place-items: center;
  width: 26px;
  height: 26px;
  color: #8faeff;
  border: 1px solid rgba(255, 255, 255, 0.14);
  border-radius: 50%;
}

.feature-copy {
  display: flex;
  flex-wrap: wrap;
  align-items: baseline;
  gap: 4px 12px;
}

.feature-copy b {
  font-size: 12.5px;
  font-weight: 550;
  color: rgba(255, 255, 255, 0.88);
}

.feature-copy small {
  font-size: 11px;
  color: rgba(255, 255, 255, 0.35);
}

.brand-foot {
  margin-top: 34px;
  padding-top: 16px;
  border-top: 1px solid rgba(255, 255, 255, 0.1);
}

.school-strip {
  display: flex;
  align-items: center;
  gap: 5px;
  min-width: 0;
}

.strip-label {
  margin-right: 3px;
  font-size: 8.5px;
  letter-spacing: 0.16em;
  color: rgba(255, 255, 255, 0.3);
}

.school-initial {
  display: grid;
  width: 22px;
  height: 22px;
  place-items: center;
  font-size: 9px;
  color: rgba(255, 255, 255, 0.72);
  border: 1px solid rgba(255, 255, 255, 0.16);
  border-radius: 50%;
}

.school-more {
  font-size: 9px;
  color: rgba(255, 255, 255, 0.38);
}

.strip-copy {
  margin-left: 4px;
  overflow: hidden;
  font-size: 10px;
  color: rgba(255, 255, 255, 0.35);
  text-overflow: ellipsis;
  white-space: nowrap;
}

.coords {
  flex: 0 0 auto;
  font-size: 8.5px;
  letter-spacing: 0.1em;
  color: rgba(255, 255, 255, 0.27);
}

.coords span {
  margin: 0 5px;
  color: rgba(255, 255, 255, 0.16);
}

.form-panel {
  position: relative;
  display: flex;
  align-items: center;
  justify-content: center;
  padding: clamp(30px, 5vw, 68px);
  background:
    radial-gradient(560px 360px at 100% 0%, rgba(30, 94, 255, 0.055), transparent 66%),
    var(--paper-2);
}

.form-panel::before {
  content: '';
  position: absolute;
  top: 9%;
  bottom: 9%;
  left: 0;
  width: 1px;
  background: linear-gradient(180deg, transparent, rgba(7, 13, 23, 0.2), transparent);
}

.form-inner {
  width: 100%;
  max-width: 418px;
}

.form-topline {
  display: flex;
  justify-content: space-between;
  gap: 16px;
  padding-bottom: 14px;
  border-bottom: 1px solid var(--line);
  font-size: 9px;
  letter-spacing: 0.14em;
  color: #8a8f98;
}

.form-heading {
  margin-top: 24px;
}

.form-eyebrow {
  margin: 0;
  font-size: 9.5px;
  letter-spacing: 0.16em;
  color: #7d6f5e;
}

.form-heading h2 {
  margin: 9px 0 0;
  font-size: clamp(32px, 3.2vw, 44px);
  font-weight: 600;
  line-height: 1.1;
  letter-spacing: -0.03em;
  color: var(--ink);
}

.form-sub {
  max-width: 390px;
  margin: 12px 0 0;
  font-size: 12.5px;
  line-height: 1.8;
  color: #626873;
}

.school-pills {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
  margin-top: 18px;
}

.school-pill {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  padding: 4px 8px;
  font-size: 10.5px;
  color: #4d5562;
  background: #fff;
  border: 1px solid var(--line);
  border-radius: 3px;
}

.school-pill i {
  width: 4px;
  height: 4px;
  border-radius: 50%;
  background: #0f9f8f;
}

.school-pill.muted {
  color: #9298a2;
  background: transparent;
}

.login-form {
  margin-top: 27px;
}

.fld {
  display: block;
  margin-bottom: 15px;
}

.fld-label {
  display: flex;
  align-items: center;
  gap: 8px;
  margin-bottom: 7px;
  font-size: 10px;
  letter-spacing: 0.12em;
  text-transform: uppercase;
  color: #5c6470;
}

.fld-label i {
  font-style: normal;
  font-size: 8.5px;
  color: #9aa0a8;
}

.fld-box {
  display: flex;
  align-items: center;
  gap: 10px;
  height: 52px;
  padding: 0 14px;
  background: #fff;
  border: 1px solid rgba(7, 13, 23, 0.15);
  border-radius: 8px;
  transition: border-color 0.2s ease, box-shadow 0.2s ease, transform 0.2s ease;
}

.fld-box:focus-within {
  border-color: var(--brand);
  box-shadow: 0 0 0 4px rgba(30, 94, 255, 0.09);
}

.fld-box.is-invalid {
  border-color: #e5484d;
  box-shadow: 0 0 0 3px rgba(229, 72, 77, 0.08);
}

.fld-error {
  display: block;
  margin-top: 6px;
  font-size: 11px;
  line-height: 1.5;
  color: #b42318;
}

.fld-box > svg {
  flex: 0 0 auto;
  color: #7b8494;
}

.fld-box input {
  flex: 1;
  min-width: 0;
  height: 100%;
  padding: 0;
  font-size: 13.5px;
  color: var(--ink);
  background: transparent;
  border: 0;
  outline: 0;
}

.fld-box input::placeholder {
  color: #a6adb8;
}

.eye-btn {
  display: grid;
  flex: 0 0 auto;
  width: 28px;
  height: 28px;
  place-items: center;
  color: #8a919c;
  border-radius: 5px;
  transition: color 0.2s ease, background 0.2s ease;
}

.eye-btn:hover {
  color: var(--ink);
  background: rgba(7, 13, 23, 0.05);
}

.form-row {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  margin: 1px 0 18px;
  font-size: 11px;
  color: #6b7280;
}

.check {
  display: flex;
  align-items: center;
  gap: 7px;
  cursor: pointer;
}

.check input {
  width: 14px;
  height: 14px;
  accent-color: var(--brand);
}

.help {
  color: #9298a2;
}

.error {
  margin: 0 0 14px;
  padding: 9px 12px;
  font-size: 11.5px;
  line-height: 1.6;
  color: #b42318;
  background: #fff4f3;
  border-left: 2px solid #e5484d;
}

.access-btn {
  display: flex;
  align-items: center;
  justify-content: space-between;
  width: 100%;
  height: 52px;
  padding: 0 9px 0 18px;
  color: #fff;
  font-size: 13px;
  font-weight: 600;
  letter-spacing: 0.02em;
  background: var(--ink);
  border: 1px solid var(--ink);
  border-radius: 8px;
  transition: background 0.2s ease, border-color 0.2s ease, transform 0.2s ease;
}

.access-btn:hover:not(:disabled) {
  background: var(--brand);
  border-color: var(--brand);
}

.access-btn:active:not(:disabled) {
  transform: translateY(1px);
}

.access-btn:disabled {
  cursor: wait;
  opacity: 0.7;
}

.access-btn .arrow {
  display: grid;
  width: 32px;
  height: 32px;
  place-items: center;
  border-radius: 50%;
  background: rgba(255, 255, 255, 0.12);
  transition: transform 0.2s ease;
}

.access-btn:hover:not(:disabled) .arrow {
  transform: translateX(2px);
}

.demo-pass {
  position: relative;
  margin-top: 20px;
  padding: 13px 14px 11px;
  background: rgba(255, 255, 255, 0.45);
  border: 1px dashed rgba(7, 13, 23, 0.19);
  border-radius: 6px;
}

.stamp {
  position: absolute;
  top: 10px;
  right: 11px;
  padding: 2px 4px;
  font-size: 8px;
  letter-spacing: 0.16em;
  color: rgba(7, 13, 23, 0.35);
  border: 1px solid rgba(7, 13, 23, 0.14);
  transform: rotate(-4deg);
}

.demo-title {
  margin: 0 0 7px;
  font-size: 10.5px;
  font-weight: 650;
  color: #59616e;
}

.demo-line {
  display: flex;
  justify-content: space-between;
  gap: 12px;
  padding: 2px 0;
  font-size: 10.5px;
  color: #8a8f98;
}

.demo-line b {
  font-size: 10px;
  font-weight: 500;
  color: #424b59;
}

.form-foot {
  display: flex;
  align-items: center;
  gap: 6px;
  margin-top: 15px;
  font-size: 10px;
  color: #9aa0a8;
}

.foot-signal {
  display: inline-flex;
  align-items: flex-end;
  gap: 2px;
  margin-left: auto;
}

.foot-signal i {
  display: block;
  width: 2px;
  height: 7px;
  background: #0f9f8f;
  border-radius: 2px;
}

.foot-signal i:nth-child(2) {
  height: 10px;
  opacity: 0.7;
}

.foot-signal i:nth-child(3) {
  height: 5px;
  opacity: 0.4;
}

@keyframes signal {
  0%, 100% { box-shadow: 0 0 0 3px rgba(45, 212, 191, 0.08); opacity: 1; }
  50% { box-shadow: 0 0 0 6px rgba(45, 212, 191, 0.02); opacity: 0.7; }
}

@media (max-height: 820px) and (min-width: 1025px) {
  .brand-panel {
    padding: 26px 40px;
  }

  .feature-list,
  .brand-foot {
    display: none;
  }

  .brand-center {
    padding: 4px 0;
  }

  .brand-center h1 {
    font-size: clamp(38px, 4vw, 60px);
  }

  .brand-copy {
    margin-top: 14px;
  }
}

@media (max-width: 1024px) {
  .login-shell {
    grid-template-columns: 1fr;
    overflow: visible;
  }

  .brand-panel {
    min-height: 350px;
    padding: 28px 28px 54px;
  }

  .brand-center {
    margin: 34px 0 0;
    padding: 0;
  }

  .brand-center h1 {
    font-size: clamp(38px, 7vw, 58px);
  }

  .brand-copy {
    max-width: 480px;
  }

  .feature-list {
    display: none;
  }

  .brand-foot {
    display: none;
  }

  .form-panel {
    align-items: flex-start;
    margin-top: -30px;
    padding: 34px 24px 54px;
    border-radius: 28px 28px 0 0;
    box-shadow: 0 -24px 50px -40px rgba(7, 13, 23, 0.7);
  }

  .form-panel::before {
    display: none;
  }

  .form-inner {
    max-width: 460px;
    margin: 0 auto;
  }
}

@media (max-width: 560px) {
  .brand-panel {
    min-height: 305px;
    padding: 22px 20px 52px;
  }

  .brand-mark {
    width: 35px;
    height: 35px;
    font-size: 16px;
  }

  .brand-name b {
    font-size: 14px;
  }

  .brand-name small,
  .brand-edition {
    display: none;
  }

  .brand-center {
    margin-top: 27px;
  }

  .brand-kicker {
    font-size: 8.5px;
    letter-spacing: 0.13em;
  }

  .brand-center h1 {
    margin-top: 12px;
    font-size: clamp(34px, 9vw, 44px);
  }

  .brand-copy {
    margin-top: 12px;
    font-size: 11.5px;
    line-height: 1.75;
  }

  .form-panel {
    margin-top: -24px;
    padding: 28px 18px 42px;
    border-radius: 24px 24px 0 0;
  }

  .form-topline {
    font-size: 8px;
  }

  .form-heading h2 {
    font-size: 32px;
  }

  .form-sub {
    font-size: 11.5px;
  }

  .school-pill {
    font-size: 10px;
  }

  .fld-box {
    height: 50px;
  }

  .demo-line {
    flex-direction: column;
    gap: 1px;
  }

  .form-foot {
    font-size: 9px;
  }
}
</style>
