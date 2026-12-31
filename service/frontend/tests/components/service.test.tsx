import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { render, screen, within } from '@testing-library/react'
import type { ReactNode } from 'react'
import { MemoryRouter } from 'react-router'
import { afterEach, beforeEach, expect, test, vi } from 'vitest'
import type { ServiceState } from '../../src/api/types'
import Service, { Trouble } from '../../src/pages/ops/Service'

const at = '2026-12-29T06:37:00Z'
const pod = (name: string, more: Partial<ServiceState['pods'][number]> = {}): ServiceState['pods'][number] => ({
  name, app: 'fogmap-web', phase: 'Running', ready: 3, want: 3, boxes: ['front', 'api', 'worker'], restarts: 0, started_at: '2026-12-29T04:37:00Z', images: ['fogmap-web:0.1.49'], check: false, trouble: null, ...more })
const stuck = pod('fogmap-judge-x', { phase: 'Pending', ready: 0, want: 1, images: ['fogmap-judge:0.1.6'], trouble: { box: 'judge', reason: 'ImagePullBackOff', message: '이미지 받기를 미룸' } })
let told: ServiceState
beforeEach(() => {
  told = { read_at: at, is_old: false, why_not: null, pods: [pod('fogmap-web-a')], deployments: [{ name: 'fogmap-web', want: 1, ready: 1, updated: 1, moving: false, stuck: null, images: ['fogmap-web:0.1.49'] }], events: [],
    uses: [{ pod_name: 'fogmap-web-a', box_name: 'api', measured_at: at, cpu_milli: 120, cpu_limit: 500, mem_mib: 200, mem_limit: 512 }],
    requests: { since: at, entries: { web: { count: 1234, failed: 2, avg_s: 0.051, max_s: 1.2 }, mcp: null } } }
  vi.stubGlobal('fetch', async (request: Request) => new Response(JSON.stringify(request.url.endsWith('/ops/state') ? told : { rolls: [], uptime: null }), { status: 200, headers: { 'content-type': 'application/json' } }))
})
afterEach(() => vi.unstubAllGlobals())
const show = (what: ReactNode) => render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}><MemoryRouter>{what}</MemoryRouter></QueryClientProvider>)
const rows = async (name: string) => within(await screen.findByRole('table', { name })).getAllByRole('row').slice(1).map((each) => [...each.children].map((cell) => cell.textContent))

test('뜨지 못한 Pod가 맨 위에 말로 나온다', async () => {
  told.pods = [stuck, pod('fogmap-web-a')]
  told.deployments.push({ name: 'fogmap-judge', want: 1, ready: 1, updated: 1, moving: true, stuck: 'ProgressDeadlineExceeded', images: ['fogmap-judge:0.1.6'] })
  show(<Service />)
  const list = await screen.findByRole('list', { name: '고장 난 것' })
  expect(within(list).getAllByRole('listitem').map((each) => each.querySelector('b')!.textContent)).toEqual([
    'fogmap-judge-x: 이미지를 받지 못해 다시 시도하는 중', '배포 fogmap-judge: 교체가 정한 시간 안에 끝나지 않음'])
  expect(list).toHaveTextContent('fogmap-judge:0.1.6 · 컨테이너 judge · 이미지 받기를 미룸')
  expect(list).toHaveTextContent('교체가 정한 시간 안에 끝나지 않음정한 시간을 넘김')
  expect((await rows('Pod'))[0]).toEqual(['fogmap-judge-x', '이미지를 받지 못해 다시 시도하는 중', '0/1', '0', '2시간', 'fogmap-judge:0.1.6'])
  expect((await rows('배포'))[1]).toEqual(['fogmap-judge', '1/1', '멈춤', 'fogmap-judge:0.1.6'])
})

test('확인용 Pod는 따로 한 줄이고 고장이 아니다', async () => {
  told.pods.push(pod('fogmap-image-check-1a2b', { ready: 0, want: 2, boxes: ['c0', 'c1'], images: ['fogmap-judge:0.1.5'], check: true }))
  show(<><Trouble /><Service /></>)
  expect((await rows('Pod')).at(-1)!.slice(0, 2)).toEqual(['fogmap-image-check-1a2b', '확인용(옛 판의 이미지가 있는지 보는 것)'])
  expect(screen.getByRole('region', { name: '지금' })).toHaveTextContent('뜨지 못한 것이 없습니다.')
  expect(screen.queryByRole('alert')).toBeNull()
  expect((await rows('CPU와 메모리')).flat()).not.toContain('fogmap-image-check-1a2b')
})

test('재지 못한 것은 0이 아니라 재지 못함이다', async () => {
  told.pods.push(pod('fogmap-web-b', { boxes: ['api', 'front'] }), pod('fogmap-door-b', { boxes: ['door'], ready: 1, want: 1 }))
  told.uses.push({ ...told.uses[0]!, box_name: 'worker', cpu_milli: null, mem_limit: 0 }, { ...told.uses[0]!, box_name: 'front', cpu_limit: 0, mem_limit: null })
  told.uses.push({ ...told.uses[0]!, pod_name: 'fogmap-web-b' })
  show(<Service />)
  expect(await rows('CPU와 메모리')).toEqual([
    ['fogmap-web-a', 'api', '120 / 500 (24%)', '200MiB / 512MiB (39%)'], ['fogmap-web-a', 'worker', '재지 못함', '200MiB (한도 없음)'], ['fogmap-web-a', 'front', '120 (한도 없음)', '200MiB (한도는 재지 못함)'], ['fogmap-web-b', 'api', '120 / 500 (24%)', '200MiB / 512MiB (39%)'], ['fogmap-web-b', 'front', '재지 못함'], ['fogmap-door-b', 'door', '재지 못함']])
  expect(await rows('요청')).toEqual([['웹', '1,234', '2', '0.05초', '1.20초'], ['MCP', '아직 없음']])
})

test('옛 모습을 지금처럼 보이지 않는다', async () => {
  Object.assign(told, { is_old: true, why_not: '쿠버네티스를 읽지 못함: 방에 닿지 않음' })
  show(<Service />)
  const area = await screen.findByRole('region', { name: '지금' })
  expect(area).toHaveTextContent('지금 모습이 아닙니다')
  expect(area).toHaveTextContent('쿠버네티스를 읽지 못함: 방에 닿지 않음')
  expect(area).toHaveTextContent('그때 뜨지 못한 것은 없었습니다.')
})

test('아직 읽은 것이 없으면 고장이 없다고 하지 않는다', async () => {
  Object.assign(told, { read_at: null, is_old: true, pods: [], deployments: [], uses: [] })
  show(<Service />)
  expect(await screen.findByRole('region', { name: '지금' })).toHaveTextContent('작업자가 읽기를 기다리는 중입니다')
  expect(screen.queryByText(/뜨지 못한 것이 없/)).toBeNull()
  expect(screen.queryByRole('table', { name: 'Pod' })).toBeNull()
})

test('다른 화면의 알림은 고장이 있을 때만 보이고 이 화면으로 이어진다', async () => {
  told.pods = [stuck]
  const first = show(<Trouble />)
  const alert = await screen.findByRole('alert')
  expect(alert).toHaveTextContent('뜨지 못한 것이 1개 있습니다. fogmap-judge-x: 이미지를 받지 못해 다시 시도하는 중.')
  expect(within(alert).getByRole('link', { name: '서비스 상태' })).toHaveAttribute('href', '/ops/service')
  first.unmount()
  told.pods = [pod('fogmap-web-a')]
  const { container } = show(<Trouble />)
  await new Promise((done) => setTimeout(done, 50))
  expect(container).toBeEmptyDOMElement()
})
