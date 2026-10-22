import { createApp } from 'vue'
import App from './App.vue'
import router from './router'
import { applyCachedTheme } from './lib/theme'
import './index.css'

// 先套上次的校色再挂载，避免「先蓝后紫」的闪色
applyCachedTheme()

createApp(App).use(router).mount('#app')
