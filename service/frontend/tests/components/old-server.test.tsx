// 롤링 업데이트 동안의 짝: 새 화면이 옛 서버(찾는 자리가 열둘이고 slots 칸을 주지 않음)의 답을 받는다 (이슈 #439, PR #453 검토 3)
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { cleanup, render, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { createMemoryRouter, RouterProvider } from 'react-router'
import { afterEach, expect, test, vi } from 'vitest'
import { routes } from '../../src/routes'

// 옛 서버의 자리 열둘, 흐름 차례. main 2d3f338f 의 화면이 갖고 있던 목록 그대로
const OLD = ['평가지표·기준선', '꼭 알아야 할 개념', '데이터', '진행 방법론·표준', '알고리즘·모델·연구 방법', '다른 분야의 같은 원리·비AI 해결책', '라이브러리', '사전학습 모델', '스킬·MCP', '비슷한 서비스·선례', '인프라', '라이선스·비용·보안']
const items = [
  { candidate_id: 11, name: '지형 모형', slot: '데이터', flow_stage: 'data', selected: true, generality: 'general', badge: 'verified', reason: '무료', has_evidence: true },
  { candidate_id: 12, name: '버린 것', slot: '라이브러리', flow_stage: 'build', selected: false, generality: 'general', badge: 'verified', reason: '오래됨', has_evidence: true },
]
const oldShelf = { case_id: 7, bundle_version: 1, read_only: false, stale_selection: false, items }
const twoSlots = [{ slot: '데이터', flow_stage: 'data' }, { slot: '아키텍처', flow_stage: 'method' }]

function open(url: string, shelf: object) {
  vi.stubGlobal('fetch', async (request: Request) => {
    const path = new URL(request.url).pathname.replace('/api/v1', '')
    const said: Record<string, unknown> = {
      '/me': { user_id: 1, display_name: '김사용', user_role: 'user', orgs: [] },
      '/health': { db: 'ok', judge: { status: 'ok' }, worker: {} },
      '/cases/7': { case_id: 7, title: '새 충돌구 찾기', status: 'shelf_ready', clarify: [], rail: { shelf: { state: '고르는 중', no_evidence: 0 } } },
      '/cases/7/shelf': shelf,
      '/cases/7/scope': { version_no: 1, status: 'fixed', items: [] },
      '/cases/7/concepts': [],
    }
    return new Response(JSON.stringify(said[path] ?? { code: 'not_found', message: '찾을 수 없습니다.' }), { status: path in said ? 200 : 404 })
  })
  const router = createMemoryRouter(routes, { initialEntries: [url] })
  render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}><RouterProvider router={router} /></QueryClientProvider>)
  return router
}
afterEach(() => { cleanup(); vi.unstubAllGlobals() })

test('옛 서버의 서가: 고른 것이 없는 옛 자리 열하나와 더 찾아보러 가는 길이 보인다', async () => {
  const router = open('/cases/7/shelf', oldShelf)
  const box = await screen.findByRole('region', { name: '고른 것이 없는 자리' })
  expect(within(box).getAllByRole('listitem').map((each) => each.querySelector('b')!.textContent)).toEqual(OLD.filter((slot) => slot !== '데이터'))
  await userEvent.click(within(box).getByRole('button', { name: '인프라 더 찾아보기' }))
  await waitFor(() => expect(router.state.location.pathname).toBe('/cases/7/extra'))
  expect(new URLSearchParams(router.state.location.search).get('place')).toContain('인프라')
})

test('옛 서버의 고른 이유: 아직 고른 것이 없는 옛 자리도 줄로 보인다', async () => {
  open('/cases/7/shelf?tab=reasons', oldShelf)
  await screen.findByText('지형 모형')
  const heads = screen.getAllByRole('rowheader').map((each) => each.textContent!)
  expect(heads).toHaveLength(12)
  OLD.forEach((slot, at) => expect(heads[at]).toContain(slot))
})

test('새 서버가 준 목록은 그대로 쓴다. 옛 자리를 섞지 않는다', async () => {
  open('/cases/7/shelf', { ...oldShelf, slots: twoSlots })
  const box = await screen.findByRole('region', { name: '고른 것이 없는 자리' })
  expect(within(box).getAllByRole('listitem').map((each) => each.querySelector('b')!.textContent)).toEqual(['아키텍처'])
})
