import { QueryClient, QueryClientProvider, useQuery } from '@tanstack/react-query'
import { act, render, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { createMemoryRouter, RouterProvider } from 'react-router'
import { afterEach, beforeEach, describe, expect, test, vi } from 'vitest'
import { api, call } from '../../src/api/client'
import { BRAND } from '../../src/brand'
import { safeReturn, useMe, type Me } from '../../src/components/session'
import { routes } from '../../src/routes'

// 화면 속은 뒤 이슈가 채운다. 여기서는 보호된 자료를 부르는 화면을 하나 흉내 낸다
vi.mock('../../src/pages/Home', async (original) => {
  const { default: Real } = await original<typeof import('../../src/pages/Home')>()
  function Mine() {
    const cases = useQuery({ queryKey: ['cases'], queryFn: () => call(api.GET('/cases')) })
    return <><h1>내 조사</h1><button onClick={() => cases.refetch()}>새로 받기</button>{cases.data?.map((each) => <p key={each.case_id}>{each.title}</p>)}</>
  }
  // 로그인하지 않은 사람의 소개는 진짜를 쓴다
  return { default: () => (useMe().data ? <Mine /> : <Real />) }
})

const user: Me = { user_id: 1, display_name: '김사용', user_role: 'user', orgs: [] }
const operator: Me = { user_id: 2, display_name: '박운영', user_role: 'operator', orgs: [] }

// I-15 가 생기기 전의 가짜 서버. 주소와 응답 번호는 contracts/openapi.yaml
let server: { me: Me | null; healthy: boolean; down: boolean; tokens: Record<string, unknown>[]; calls: string[] }
beforeEach(() => {
  server = { me: null, healthy: true, down: false, tokens: [], calls: [] }
  vi.stubGlobal('fetch', async (request: Request) => {
    const path = new URL(request.url).pathname.replace('/api/v1', '')
    const key = `${request.method} ${path}`
    server.calls.push(key)
    if (server.down) throw new TypeError('network')
    const reply = (status: number, body?: unknown) => new Response(body === undefined ? null : JSON.stringify(body), { status })
    if (key === 'GET /health') return reply(server.healthy ? 200 : 503, { db: 'ok', judge: { status: 'none' }, worker: {} })
    if (key === 'POST /auth/login') {
      const { login_id, password } = await request.json()
      if (`${login_id}/${password}` !== 'kim/right') return reply(401, { code: 'unauthenticated', message: '로그인이 필요합니다.' })
      server.me = user
      return reply(204)
    }
    if (!server.me) return reply(401, { code: 'unauthenticated', message: '로그인이 필요합니다.' })
    if (key === 'GET /me') return reply(200, server.me)
    if (key === 'POST /auth/logout') { server.me = null; return reply(204) }
    if (key === 'GET /cases') return reply(200, [{ case_id: 1, title: `${server.me.display_name}의 조사` }])
    if (key === 'GET /agent/tokens') return reply(200, server.tokens)
    if (key === 'POST /agent/tokens') {
      const body = await request.json()
      server.tokens = [...server.tokens, { token_id: 5, ...body, created_at: '2026-12-22T00:00:00Z', revoked_at: null }]
      return reply(201, { token_id: 5, token: 'fake-token-shown-once' })
    }
    if (key === 'DELETE /agent/tokens/5') {
      server.tokens = server.tokens.map((token) => ({ ...token, revoked_at: '2026-12-22T01:00:00Z' }))
      return reply(204)
    }
    return reply(404, { code: 'not_found', message: '찾을 수 없습니다.' })
  })
})
afterEach(() => vi.unstubAllGlobals())

function open(url: string) {
  const router = createMemoryRouter(routes, { initialEntries: [url] })
  render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}><RouterProvider router={router} /></QueryClientProvider>)
  return router
}
const signIn = async (typed = 'right') => {
  await userEvent.type(await screen.findByLabelText('아이디'), 'kim')
  await userEvent.type(screen.getByLabelText('비밀번호'), `${typed}{Enter}`)
}

describe('로그인', () => {
  test.each(['/cases', '/cases/new', '/cases/7/shelf', '/settings/tokens', '/orgs/5/admin', '/ops', '/ops/admin', '/nowhere'])(
    '로그인 전에 %s 로 들어오면 로그인 화면만 보이고 자료를 부르지 않는다', async (url) => {
      const router = open(url)
      expect(await screen.findByRole('heading', { name: '로그인' })).toBeVisible()
      expect(router.state.location.pathname).toBe('/login')
      expect(screen.getByRole('link', { name: '로그인' })).toBeVisible()
      expect(screen.queryByRole('navigation')).toBeNull()
      // 둘러보기가 열려 있는지는 자료가 아니다
      expect(server.calls.filter((key) => !['GET /me', 'GET /health', 'GET /auth/tour', 'GET /auth/guest'].includes(key))).toEqual([])
    })

  test('로그인하지 않고 첫 화면에 오면 스킬 소개를 보이고, 조사 자료를 부르지 않는다', async () => {
    const router = open('/')
    expect(await screen.findByRole('heading', { name: `${BRAND} 만들고 싶은 것에서 셋업까지, 이유까지 보이는 지도` })).toBeVisible()
    expect(router.state.location.pathname).toBe('/')
    expect(document.title).toBe(BRAND)
    expect(screen.queryByRole('navigation', { name: '주 메뉴' })).toBeNull()
    expect(server.calls.filter((key) => !['GET /me', 'GET /health'].includes(key) && !key.includes('/install/'))).toEqual([])
    await userEvent.click(screen.getByRole('link', { name: '로그인하고 해 보기' }))
    await signIn()
    expect(await screen.findByText('김사용의 조사')).toBeVisible()
    expect(router.state.location.pathname).toBe('/')
  })

  test('로그아웃한 뒤 이름을 누르면 소개가 나온다', async () => {
    server.me = user
    open('/')
    await userEvent.click(await screen.findByRole('button', { name: '로그아웃' }))
    expect(await screen.findByRole('heading', { name: '로그인' })).toBeVisible()
    await userEvent.click(screen.getByRole('link', { name: BRAND }))
    expect(await screen.findByRole('heading', { name: '동작 과정' })).toBeVisible()
  })

  test('로그인하면 처음 열려던 주소로 간다', async () => {
    const router = open('/cases/7/shelf?tab=proof')
    await signIn()
    expect(await screen.findByText('김사용')).toBeVisible()
    expect(router.state.location.pathname + router.state.location.search).toBe('/cases/7/shelf?tab=proof')
    expect(screen.queryByRole('link', { name: '로그인' })).toBeNull()
  })

  test('틀리면 어느 칸인지 알리지 않고 비밀번호를 비운다', async () => {
    open('/login')
    await signIn('wrong')
    expect(await screen.findByRole('alert')).toHaveTextContent('아이디 또는 비밀번호가 맞지 않습니다.')
    expect(screen.getByLabelText('비밀번호')).toHaveValue('')
    expect(screen.getByLabelText('아이디')).toHaveValue('kim')
  })

  test('로그아웃하면 자료가 사라지고, 다음 사람에게 앞 사람 자료와 주소가 이어지지 않는다', async () => {
    server.me = operator
    const router = open('/')
    expect(await screen.findByText('박운영의 조사')).toBeVisible()
    await act(() => router.navigate('/ops'))
    await userEvent.click(await screen.findByRole('button', { name: '로그아웃' }))
    await signIn()
    expect(await screen.findByText('김사용의 조사')).toBeVisible()
    expect(screen.queryByText('박운영의 조사')).toBeNull()
    expect(router.state.location.pathname).toBe('/')
  })

  test('쓰는 도중 세션이 끝나면 로그인 화면으로 간다', async () => {
    server.me = user
    open('/')
    await screen.findByText('김사용의 조사')
    server.me = null
    await userEvent.click(screen.getByRole('button', { name: '새로 받기' }))
    expect(await screen.findByRole('heading', { name: '로그인' })).toBeVisible()
    expect(screen.queryByText('김사용의 조사')).toBeNull()
  })

  test.each([['/cases/7/shelf?tab=map', '/cases/7/shelf?tab=map'], ['//evil.example/a', '/'], ['/\\evil.example', '/'], ['https://evil.example', '/'], [undefined, '/']])(
    '돌아갈 주소 %s 는 %s 로', (from, to) => expect(safeReturn(from)).toBe(to))
})

describe('역할에 맞는 화면', () => {
  const orgs = (member_role: 'member' | 'admin') => [{ org_id: 5, member_role }]
  // 권한표: 운영자와 조직 관리자는 서로를 포함하지 않는다
  test.each<[string, Me, string, boolean]>([
    ['일반', user, '/ops', false], ['일반', user, '/orgs/5/overlay', false],
    ['구성원', { ...user, orgs: orgs('member') }, '/orgs/5/overlay', true],
    ['구성원', { ...user, orgs: orgs('member') }, '/orgs/5/admin', false],
    ['조직 관리자', { ...user, orgs: orgs('admin') }, '/orgs/5/admin', true],
    ['조직 관리자', { ...user, orgs: orgs('admin') }, '/orgs/6/admin', false],
    ['조직 관리자', { ...user, orgs: orgs('admin') }, '/ops', false],
    ['운영자', operator, '/ops/admin', true], ['운영자', operator, '/orgs/5/admin', false],
    ['운영자 겸 관리자', { ...operator, orgs: orgs('admin') }, '/orgs/5/admin', true],
  ])('%s: %#', async (_, me, url, ok) => {
    server.me = me
    open(url)
    await screen.findByRole('button', { name: '로그아웃' })
    expect(screen.queryByRole('heading', { name: '권한 없음' }) === null).toBe(ok)
  })

  test('메뉴에는 갈 수 있는 곳만 있다', async () => {
    server.me = { ...user, orgs: orgs('member') }
    open('/')
    const menu = await screen.findByRole('navigation', { name: '주 메뉴' })
    expect(within(menu).getAllByRole('link').map((link) => link.textContent)).toEqual(['새 조사', '내 조사', '내 도구', '에이전트 토큰', '조직 서가'])
  })
})

describe('엔진에 닿지 않음', () => {
  const block = '지금은 조사 엔진에 닿지 않습니다 - 기록은 보존됨'

  test('블록이 고정되고 닫기가 없으며, 다시 시도해 닿으면 기록이 그대로 있다', async () => {
    server.me = user
    server.healthy = false
    open('/')
    const alert = (await screen.findByText(block, {}, { timeout: 3000 })).closest('[role=alert]') as HTMLElement
    expect(within(alert).getAllByRole('button').map((button) => button.textContent)).toEqual(['다시 시도'])
    expect(screen.getByText('김사용의 조사')).toBeVisible()
    server.healthy = true
    await userEvent.click(within(alert).getByRole('button'))
    await waitFor(() => expect(screen.queryByText(block)).toBeNull())
    expect(screen.getByText('김사용의 조사')).toBeVisible()
  })

  test('서버에 닿지 못한 것을 로그인하지 않은 것으로 보지 않고 화면도 열지 않는다', async () => {
    server.down = true
    const router = open('/')
    expect(await screen.findByText(/계정을 확인하지 못해/)).toBeVisible()
    expect(router.state.location.pathname).toBe('/')
    expect(screen.queryByRole('heading', { name: '내 조사' })).toBeNull()
  })
})

describe('토큰', () => {
  test('원문은 발급한 때 한 번만 보이고, 옮겨 적기 전에는 새로 발급하지 못한다', async () => {
    server.me = user
    const router = open('/settings/tokens')
    await userEvent.type(await screen.findByLabelText('이름'), '노트북{Enter}')
    expect(await screen.findByText('fake-token-shown-once')).toBeVisible()
    await userEvent.type(screen.getByLabelText('이름'), '둘째{Enter}')
    expect(server.calls.filter((each) => each === 'POST /agent/tokens')).toHaveLength(1)
    await act(() => router.navigate('/'))
    expect(await screen.findByRole('heading', { name: '내 조사' })).toBeVisible()
    await act(() => router.navigate('/settings/tokens'))
    expect(await screen.findByRole('rowheader', { name: '노트북' })).toBeVisible()
    expect(screen.queryByText('fake-token-shown-once')).toBeNull()
  })

  test('폐기는 한 번 더 물은 뒤에 한다', async () => {
    server.me = user
    server.tokens = [{ token_id: 5, label: '노트북', kind: 'agent', created_at: '2026-12-22T00:00:00Z', revoked_at: null }]
    open('/settings/tokens')
    await userEvent.click(await screen.findByRole('button', { name: '노트북 폐기' }))
    expect(server.calls).not.toContain('DELETE /agent/tokens/5')
    await userEvent.click(screen.getByRole('button', { name: '폐기 확정' }))
    expect(await screen.findByText(/^폐기됨/)).toBeVisible()
    expect(screen.queryByRole('button', { name: '노트북 폐기' })).toBeNull()
  })

  test.each([['일반 사용자', user, false], ['운영자', operator, true]])('CI 종류: %s', async (_, me, visible) => {
    server.me = me
    open('/settings/tokens')
    await screen.findByLabelText('이름')
    expect(screen.queryByRole('radio', { name: /CI/ }) !== null).toBe(visible)
  })
})
