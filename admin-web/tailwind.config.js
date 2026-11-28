import animate from 'tailwindcss-animate'

/** @type {import('tailwindcss').Config} */
export default {
  content: ['./index.html', './src/**/*.{vue,js,ts,jsx,tsx}'],
  theme: {
    extend: {
      colors: {
        ink: {
          950: '#070C16',
          900: '#0B1220',
          800: '#141E33',
          700: '#1E2B45',
          600: '#2C3B58',
        },
        paper: {
          DEFAULT: '#F4F6FB',
          soft: '#FAFBFE',
          line: '#E4E9F2',
        },
        brand: {
          50: '#EEF3FF',
          100: '#DCE6FF',
          200: '#B9CEFF',
          300: '#8FAEFF',
          400: '#5B86FF',
          500: '#1E5EFF',
          600: '#1449D6',
          700: '#0E379F',
          800: '#0B2A76',
          900: '#081D52',
        },
        teal: {
          400: '#33D2BE',
          500: '#00C2A8',
          600: '#00A08B',
        },
        slateish: {
          400: '#6E7C95',
          500: '#64748B',
          600: '#475569',
          700: '#334151',
        },
      },
      /**
       * 字号档位：与 h5-web 共用同一套刻度，改一边必须同步另一边。
       * 2xs 11 / xs 12 / sm 13 / base 15 / lg 17 / xl 20 / 2xl 24 / 3xl 28
       * 后台文本密集，只用 xs / sm / base 三档，lg 以上留给页标题与统计数字。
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
        mono: ['"JetBrains Mono"', 'ui-monospace', 'SFMono-Regular', 'Consolas', 'monospace'],
      },
      boxShadow: {
        card: '0 1px 2px rgba(11,18,32,0.04), 0 8px 24px -12px rgba(11,18,32,0.12)',
        lift: '0 2px 6px rgba(11,18,32,0.06), 0 18px 48px -20px rgba(11,18,32,0.24)',
        glow: '0 0 0 1px rgba(30,94,255,0.25), 0 12px 32px -12px rgba(30,94,255,0.45)',
        pop: '0 2px 8px rgba(11,18,32,0.06), 0 24px 48px -18px rgba(11,18,32,0.28)',
      },
      borderRadius: {
        xl2: '1.125rem',
      },
      keyframes: {
        'fade-up': {
          '0%': { opacity: '0', transform: 'translateY(10px)' },
          '100%': { opacity: '1', transform: 'translateY(0)' },
        },
        'fade-in': {
          '0%': { opacity: '0' },
          '100%': { opacity: '1' },
        },
        shimmer: {
          '100%': { transform: 'translateX(100%)' },
        },
        'pulse-ring': {
          '0%': { transform: 'scale(0.85)', opacity: '0.7' },
          '80%,100%': { transform: 'scale(1.9)', opacity: '0' },
        },
      },
      animation: {
        'fade-up': 'fade-up 0.45s cubic-bezier(0.22,1,0.36,1) both',
        'fade-in': 'fade-in 0.3s ease-out both',
        shimmer: 'shimmer 1.6s infinite',
        'pulse-ring': 'pulse-ring 1.8s cubic-bezier(0.24,0,0.38,1) infinite',
      },
    },
  },
  plugins: [animate],
}
