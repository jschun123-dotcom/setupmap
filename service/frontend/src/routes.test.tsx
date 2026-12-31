import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import type { ComponentType } from 'react'
import { createMemoryRouter, matchRoutes, RouterProvider } from 'react-router'
import { afterEach, expect, test, vi } from 'vitest'
import Shelf from './pages/cases/Shelf'
import { routes } from './routes'

// 화면의 속은 뒤 이슈가 채우므로 글자를 보지 않고, 주소가 그 파일의 부품에 이어졌는지만 본다.
// 기대 목록은 tasks.md I-02 의 표에서 옮겼다.
const SCREENS: [url: string, file: string][] = [
  ['/login', 'Login'],
  ['/', 'Home'],
  ['/cases', 'cases/List'],
  ['/cases/new', 'cases/NewCase'],
  ['/cases/7/scope', 'cases/Scope'],
  ['/cases/7/progress', 'cases/Progress'],
  ['/cases/7/shelf', 'cases/Shelf'],
  ['/cases/7/concepts/3', 'cases/Concept'],
  ['/cases/7/method', 'cases/Method'],
  ['/cases/7/extra', 'cases/Extra'],
  ['/cases/7/setup/2', 'cases/Setup'],
  ['/env-card', 'EnvCard'],
  ['/settings/tokens', 'settings/Tokens'],
  ['/orgs/5/overlay', 'orgs/Overlay'],
  ['/orgs/5/admin', 'orgs/OrgAdmin'],
  ['/ops', 'ops/OpsConsole'],
  ['/ops/approvals', 'ops/Approvals'],
  ['/ops/settings', 'ops/Settings'],
  ['/ops/training', 'ops/Training'],
  ['/ops/service', 'ops/Service'],
  ['/ops/model', 'ops/ModelChange'],
  ['/ops/rollout', 'ops/Rollout'],
  ['/ops/models', 'ops/Models'],
  ['/ops/drift', 'ops/Drift'],
  ['/ops/admin', 'ops/Admin'],
]
const pages = import.meta.glob<ComponentType>('./pages/**/*.tsx', { eager: true, import: 'default' })

vi.mock('./pages/cases/Proof', () => ({ default: () => <p>숫자 증명 자리</p> }))
vi.mock('./pages/cases/FogMap', () => ({ default: () => <p>셋업 지도 자리</p> }))

afterEach(() => vi.unstubAllGlobals())

test.each(SCREENS)('%s 는 pages/%s 를 연다', (url, file) => {
  const page = pages[`./pages/${file}.tsx`]
  expect(page).toBeTypeOf('function')
  expect(matchRoutes(routes, url)?.at(-1)?.route.Component).toBe(page)
})

// 탭은 서버 답을 기다리는 동안에도 눌린다
test('서가의 탭을 누르면 숫자 증명과 셋업 지도가 나온다', async () => {
  vi.stubGlobal('fetch', () => new Promise(() => {}))
  const router = createMemoryRouter([{ path: '/cases/:id/shelf', Component: Shelf }], {
    initialEntries: ['/cases/7/shelf'],
  })
  render(
    <QueryClientProvider client={new QueryClient()}>
      <RouterProvider router={router} />
    </QueryClientProvider>,
  )
  expect(screen.queryByText(/자리$/)).toBeNull()
  await userEvent.click(screen.getByRole('link', { name: '숫자 증명' }))
  expect(screen.getByText('숫자 증명 자리')).toBeVisible()
  await userEvent.click(screen.getByRole('link', { name: '셋업 지도' }))
  expect(screen.getByText('셋업 지도 자리')).toBeVisible()
  expect(router.state.location.pathname + router.state.location.search).toBe('/cases/7/shelf?tab=map')
})
