import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { render, screen, within } from '@testing-library/react'
import { afterEach, expect, test, vi } from 'vitest'
import type { Rolls as Whole } from '../../src/api/types'
import Rolls from '../../src/pages/ops/Rolls'

type Roll = Whole['rolls'][number]
const roll = (more: Partial<Roll> = {}): Roll => ({
  key: 'web-1', target: 'web', kind: 'deploy', before_label: '0.1.47', after_label: '0.1.48', result: 'deployed', began_at: '2026-12-29T01:00:00Z', ended_at: '2026-12-29T01:01:00Z',
  total: 100, failed: 0, over_1s: 97, back_s: null, cases: { went_on: 0, finished: 0, stuck: 0, unsure: 0 }, ...more })
const up = { since: '2026-12-29T01:00:00Z', last_at: '2026-12-29T09:00:00Z', total: 12345, failed: 0, over_1s: 6, gap_s: 0, last_failed_at: null, rolls: 7 }

const show = async (told: Whole) => {
  vi.stubGlobal('fetch', async () => new Response(JSON.stringify(told), { status: 200, headers: { 'content-type': 'application/json' } }))
  render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}><Rolls /></QueryClientProvider>)
  await screen.findByText('어떻게 재나')
}
afterEach(() => vi.unstubAllGlobals())
const cellsOf = () => within(screen.getByRole('table')).getAllByRole('row').slice(1).map((each) => [...each.children].slice(2).map((cell) => cell.textContent))

test('교체마다 부른 수, 실패, 1초 넘김, 되돌린 시간, 이어진 조사가 한 줄에 보인다', async () => {
  await show({ uptime: null, rolls: [
    roll({ key: 'web-4', kind: 'rollback', result: 'rolled_back', before_label: '0.1.48', after_label: '0.1.47', back_s: 41, cases: { went_on: 3, finished: 1, stuck: 1, unsure: 2 } }),
    roll({ key: 'web-3', result: 'restored', failed: 2, back_s: 185 }), roll({ key: 'judge-2', target: 'judge', cases: null }), roll()] })
  expect(cellsOf()).toEqual([
    ['0.1.48 → 0.1.47', '되돌리기', '100', '0', '97', '41초', '3건 이어짐(마침 1), 1건 멈춤, 2건 확인 못 함'],
    ['0.1.47 → 0.1.48', '배포 실패, 앞 판으로 저절로 되돌림', '100', '2', '97', '3분 5초', '도는 조사 없음'],
    ['0.1.47 → 0.1.48', '배포', '100', '0', '97', '', '재지 않음'], ['0.1.47 → 0.1.48', '배포', '100', '0', '97', '', '도는 조사 없음']])
})

test('재지 못한 교체는 실패 0으로 보이지 않고, 확인 못 한 조사는 없음으로 보이지 않는다', async () => {
  await show({ uptime: null, rolls: [roll({ target: 'judge', total: null, failed: null, over_1s: null, cases: null }), roll({ key: 'web-0', cases: { went_on: 0, finished: 0, stuck: 0, unsure: 1 } })] })
  expect(cellsOf()).toEqual([['0.1.47 → 0.1.48', '배포', '재지 못함', '', '재지 않음'], ['0.1.47 → 0.1.48', '배포', '100', '0', '97', '', '1건 확인 못 함']])
})

test('가용률 한 줄에는 재지 못한 시간이 언제나 함께 있다', async () => {
  await show({ uptime: up, rolls: [] })
  expect(screen.getByRole('status')).toHaveTextContent('12,345번 불러 실패 0, 1초를 넘긴 것 6. 그 사이 교체 7번. 재지 못한 시간 없음.')
  expect(screen.getByText('아직 기록된 교체가 없습니다.')).toBeVisible()
})

test('실패와 빈 시간이 있으면 그대로 말한다', async () => {
  await show({ uptime: { ...up, failed: 3, gap_s: 7800, last_failed_at: '2026-12-29T05:00:00Z' }, rolls: [] })
  expect(screen.getByRole('status')).toHaveTextContent(/실패 3.*재지 못한 시간 2시간 10분\. 마지막 실패/)
})
