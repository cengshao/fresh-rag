import { fileURLToPath, URL } from 'node:url'
import { defineConfig } from 'vitest/config'

export default defineConfig({
  resolve: {
    alias: {
      '@': fileURLToPath(new URL('./src', import.meta.url)),
      '@shared': fileURLToPath(new URL('../packages/shared/src', import.meta.url)),
    },
  },
  test: {
    // 纯函数用例不需要 DOM；组件测试再加 environment: 'jsdom'
    environment: 'node',
    include: ['src/**/*.spec.ts'],
    reporters: 'dot',
  },
})
