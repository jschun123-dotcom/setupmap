import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import { createBrowserRouter, RouterProvider } from 'react-router'
import { ApiError } from './api/client'
import { applyLook } from './components/look'
import { routes } from './routes'

// src/styles/ 에 넣은 CSS 는 모두 저절로 들어간다(이름 순서)
import.meta.glob('./styles/*.css', { eager: true })

const queryClient = new QueryClient({
  defaultOptions: {
    queries: {
      // 권한·게이트처럼 다시 불러도 같은 거절은 되풀이하지 않는다
      retry: (count, error) => count < 2 && !(error instanceof ApiError && error.status >= 400 && error.status < 500),
    },
  },
})

applyLook()
createRoot(document.getElementById('root')!).render(
  <StrictMode>
    <QueryClientProvider client={queryClient}>
      <RouterProvider router={createBrowserRouter(routes)} />
    </QueryClientProvider>
  </StrictMode>,
)
