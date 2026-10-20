import animate from 'tailwindcss-animate'

/** @type {import('tailwindcss').Config} */
export default {
  content: ['./index.html', './src/**/*.{vue,js,ts,jsx,tsx}'],
  theme: {
    extend: {
      colors: {
        ink: { 950: '#070C16', 900: '#0B1220', 800: '#141E33', 700: '#1E2B45' },
        paper: { DEFAULT: '#F4F6FB', soft: '#FAFBFE', line: '#E6EBF4' },
        brand: {
          50: '#EEF3FF',
          100: '#DCE6FF',
          200: '#B9CEFF',
          300: '#8FAEFF',
          400: '#5B86FF',
          500: '#1E5EFF',
          600: '#1449D6',
          700: '#0E379F',
          900: '#081D52',
        },
        teal: { 400: '#33D2BE', 500: '#00C2A8', 600: '#00A08B' },
        muted: { 400: '#94A3B8', 500: '#64748B', 600: '#475569' },
      },
      fontFamily: {
        sans: ['"PingFang SC"', '"Microsoft YaHei"', '"Noto Sans SC"', 'system-ui', 'sans-serif'],
        display: ['"Songti SC"', '"Noto Serif SC"', '"Source Han Serif SC"', 'Georgia', 'serif'],
        mono: ['"JetBrains Mono"', 'ui-monospace', 'Consolas', 'monospace'],
      },
      boxShadow: {
        card: '0 2px 8px rgba(11,18,32,0.04), 0 12px 32px -18px rgba(11,18,32,0.22)',
        float: '0 8px 30px -12px rgba(30,94,255,0.45)',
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
      },
      animation: {
        'fade-up': 'fade-up 0.5s cubic-bezier(0.22,1,0.36,1) both',
        'fade-in': 'fade-in 0.35s ease-out both',
        'pop-in': 'pop-in 0.35s cubic-bezier(0.22,1,0.36,1) both',
        float: 'float 4s ease-in-out infinite',
        blink: 'blink 1s steps(2) infinite',
      },
    },
  },
  plugins: [animate],
}
