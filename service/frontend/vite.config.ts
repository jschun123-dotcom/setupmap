import react from '@vitejs/plugin-react'
import { configDefaults, defineConfig } from 'vitest/config'
import { BRAND } from './src/brand.ts'

// 백엔드 주소. 브라우저 시험은 다른 포트의 백엔드를 띄우므로 환경 변수로 바꾼다
const api = process.env.FOGMAP_API_TARGET ?? 'http://127.0.0.1:18081'

export default defineConfig({
  plugins: [react(), { name: 'brand', transformIndexHtml: (html) => html.replaceAll('%BRAND%', BRAND) }],
  // 개발 PC 에서만 쓴다. 운영은 만들어 둔 파일을 nginx 가 내보낸다(research R-03)
  server: {
    host: true,
    port: 18080,
    strictPort: true,
    allowedHosts: ['setupmap.example.com'],
    proxy: { '/api': api, '/health': api },
  },
  test: {
    environment: 'jsdom',
    globals: true,
    setupFiles: ['@testing-library/jest-dom/vitest'],
    include: ['{src,tests}/**/*.{test,spec}.{ts,tsx}'],
    exclude: [...configDefaults.exclude, 'tests/e2e/**'], // 브라우저 시험은 Playwright 가 돌린다
  },
})
