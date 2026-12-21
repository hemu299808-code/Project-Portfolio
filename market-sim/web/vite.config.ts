import { defineConfig, configDefaults } from 'vitest/config'
import react from '@vitejs/plugin-react'

export default defineConfig({
  plugins: [react()],
  // 真后端模式的本地开发：vite 把 /api 代理给本机的 FastAPI（python -m market_sim serve）。
  // 假数据模式用不到这个代理，但配上没有影响；docker 里则是 nginx 干同样的事。
  server: { proxy: { '/api': 'http://localhost:8000' } },
  test: { exclude: [...configDefaults.exclude, 'e2e/**'] },
})
