import { defineConfig, devices } from '@playwright/test'

// 개발 서버(18080·18081)와 겹치지 않는 포트. 여러 세션이 함께 돌리면 환경 변수로 바꾼다
const web = Number(process.env.FOGMAP_E2E_PORT ?? 9614)
const api = Number(process.env.FOGMAP_E2E_API_PORT ?? web + 20)

export default defineConfig({
  testDir: 'tests/e2e',
  forbidOnly: !!process.env.CI,
  reporter: 'list',
  use: { baseURL: `http://127.0.0.1:${web}`, locale: 'ko-KR', timezoneId: 'Asia/Seoul', trace: 'retain-on-failure' },
  projects: [{ name: 'chromium', use: { ...devices['Desktop Chrome'] } }],
  // 떠 있는 서버를 다시 쓰지 않는다. 다른 세션의 코드를 시험하게 되기 때문
  webServer: [
    {
      command: `uv run --frozen uvicorn fogmap_web.main:app --host 127.0.0.1 --port ${api}`,
      cwd: '..',
      url: `http://127.0.0.1:${api}/health`,
      reuseExistingServer: false,
    },
    {
      command: `npx vite --host 127.0.0.1 --port ${web}`,
      env: { FOGMAP_API_TARGET: `http://127.0.0.1:${api}` },
      url: `http://127.0.0.1:${web}/`,
      reuseExistingServer: false,
    },
  ],
})
