import { createApp } from 'vue'
import App from './App.vue'
import router from './router'
import { toast } from './lib/toast'
import './index.css'

const app = createApp(App)
app.config.errorHandler = (err) => {
  console.error('[vue] 未捕获渲染错误', err)
  toast.error('页面出现异常', '请刷新重试；问题持续时把浏览器控制台信息发给管理员')
}
window.addEventListener('unhandledrejection', (event) => {
  console.error('[promise] 未处理异常', event.reason)
})
app.use(router).mount('#app')
