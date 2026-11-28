import animate from 'tailwindcss-animate'

/**
 * 色板约定：
 * - brand 全部走 CSS 变量（由学校 theme_color 派生），因此必须写成通道值 + <alpha-value>，
 *   否则 `bg-brand-50/60` 这类带透明度的既有写法会失效。
 * - 去边框：靠 1%–3% 的明度差分层，ink/paper 都不含纯黑 #000。
 */
/** @type {import('tailwindcss').Config} */
export default {
  content: ['./index.html', './src/**/*.{vue,js,ts,jsx,tsx}'],
  theme: {
    extend: {
      colors: {
        ink: { 950: '#0b0b0a', 900: '#151515', 800: '#20201e', 700: '#2c2c29' },
        paper: {
          DEFAULT: '#f5f5f3',
          soft: '#fcfcfb',
          line: 'rgba(17, 17, 16, 0.055)',
        },
        brand: {
          50: 'rgb(var(--brand-50) / <alpha-value>)',
          100: 'rgb(var(--brand-100) / <alpha-value>)',
          200: 'rgb(var(--brand-200) / <alpha-value>)',
          300: 'rgb(var(--brand-300) / <alpha-value>)',
          400: 'rgb(var(--brand-400) / <alpha-value>)',
          500: 'rgb(var(--brand-500) / <alpha-value>)',
          600: 'rgb(var(--brand-600) / <alpha-value>)',
          700: 'rgb(var(--brand-700) / <alpha-value>)',
          900: 'rgb(var(--brand-700) / <alpha-value>)',
        },
        teal: { 400: '#33D2BE', 500: '#00C2A8', 600: '#00A08B' },
        muted: { 400: '#73736C', 500: '#5E5E58', 600: '#4a4a46' },
      },
      /**
       * 字号档位：只允许 6 档正文 + 2 档展示数字，共 8 个值。
       * 2xs 11 / xs 12 / sm 13 / base 15 / lg 17 / xl 20 / 2xl 24 / 3xl 28
       * - 禁止再写 text-[12.5px] 这类就近微调；不够用说明是层级没想清楚，不是字号不够多。
       * - 每档带固定行高，避免同一字号在不同位置行距不一致（12px 行高 18px 与原继承值一致）。
       * - xl/2xl/3xl 只用于页标题与关键数字，正文区不出现。
       */
      fontSize: {
        '2xs': ['11px', { lineHeight: '1.3' }],
        xs: ['12px', { lineHeight: '1.5' }],
        sm: ['13px', { lineHeight: '1.45' }],
        base: ['15px', { lineHeight: '1.45' }],
        lg: ['17px', { lineHeight: '1.4' }],
        xl: ['20px', { lineHeight: '1.35' }],
        '2xl': ['24px', { lineHeight: '1.3' }],
        '3xl': ['28px', { lineHeight: '1.25' }],
      },
      fontFamily: {
        sans: ['"PingFang SC"', '"Microsoft YaHei"', '"Noto Sans SC"', 'system-ui', 'sans-serif'],
        display: ['"Songti SC"', '"Noto Serif SC"', '"Source Han Serif SC"', 'Georgia', 'serif'],
        mono: ['"JetBrains Mono"', 'ui-monospace', 'Consolas', 'monospace'],
      },
      boxShadow: {
        card: '0 1px 2px rgba(17,17,16,0.03), 0 12px 28px -20px rgba(17,17,16,0.18)',
        float: '0 8px 30px -14px rgb(var(--brand-500) / 0.45)',
        ring: '0 0 0 1px rgb(var(--brand-500) / 0.35), 0 0 0 4px rgb(var(--brand-500) / 0.1)',
      },
      transitionTimingFunction: {
        silk: 'cubic-bezier(.215,.61,.355,1)',
      },
      keyframes: {
        'fade-up': {
          '0%': { opacity: '0', transform: 'translateY(12px)' },
          '100%': { opacity: '1', transform: 'translateY(0)' },
        },
        'fade-in': { '0%': { opacity: '0' }, '100%': { opacity: '1' } },
        'pop-in': {
          '0%': { opacity: '0', transform: 'scale(0.92)' },
          '70%': { transform: 'scale(1.02)' },
          '100%': { opacity: '1', transform: 'scale(1)' },
        },
        float: {
          '0%,100%': { transform: 'translateY(0)' },
          '50%': { transform: 'translateY(-6px)' },
        },
        blink: { '0%,100%': { opacity: '1' }, '50%': { opacity: '0.2' } },
        // 流式字：从模糊到清晰，配合 30ms 逐字错开
        'char-in': {
          '0%': { opacity: '0', filter: 'blur(6px)', transform: 'translateY(1px)' },
          '100%': { opacity: '1', filter: 'blur(0)', transform: 'translateY(0)' },
        },
        // 欠阻尼微弹：对勾 / 点赞（380/18 的近似）
        'spring-pop': {
          '0%': { transform: 'scale(0.7)' },
          '55%': { transform: 'scale(1.06)' },
          '78%': { transform: 'scale(0.985)' },
          '100%': { transform: 'scale(1)' },
        },
        // 过阻尼零回弹：拖拽松手（1200/80 的近似，单调收敛）
        'settle': {
          '0%': { transform: 'scale(1.03)', opacity: '0.9' },
          '100%': { transform: 'scale(1)', opacity: '1' },
        },
        breathe: {
          '0%,100%': { boxShadow: '0 6px 18px -6px rgb(var(--brand-500) / 0.5), 0 0 0 0 rgb(var(--brand-500) / 0.28)' },
          '50%': { boxShadow: '0 10px 26px -8px rgb(var(--brand-500) / 0.62), 0 0 0 8px rgb(var(--brand-500) / 0)' },
        },
      },
      animation: {
        'fade-up': 'fade-up 0.5s cubic-bezier(0.22,1,0.36,1) both',
        'fade-in': 'fade-in 0.35s ease-out both',
        'pop-in': 'pop-in 0.35s cubic-bezier(0.22,1,0.36,1) both',
        float: 'float 4s ease-in-out infinite',
        blink: 'blink 1s steps(2) infinite',
        'char-in': 'char-in 90ms cubic-bezier(.215,.61,.355,1) both',
        'spring-pop': 'spring-pop 420ms cubic-bezier(.215,.61,.355,1) both',
        settle: 'settle 260ms cubic-bezier(.16,.84,.44,1) both',
        breathe: 'breathe 4s ease-in-out infinite',
      },
    },
  },
  plugins: [animate],
}
