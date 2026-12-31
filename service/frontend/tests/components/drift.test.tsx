import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { fireEvent, render, screen, within } from '@testing-library/react'
import { MemoryRouter } from 'react-router'
import { afterEach, expect, test, vi } from 'vitest'
import type { Drift as Whole } from '../../src/api/types'
import { middle, moved } from '../../src/components/ScoreCurve'
import Drift from '../../src/pages/ops/Drift'

const good: Whole = {
  version_label: 'judge@0.1.7', state: 'warning', why_unknown: null, psi: 0.171, limits: { warning: 0.1, danger: 0.25, least: 100, days: 7 },
  answers: 1200, requests: 9, base: { source: '게이트', answers: 14000 },
  shares: [{ answer: 'use', train: 0.3, recent: 0.5 }, { answer: 'unclear', train: 0.3, recent: 0.2 }, { answer: 'irrelevant', train: 0.4, recent: 0.3 }],
  daily: [null, 0.02, 0.05, 0.09, 0.12, 0.15, 0.171].map((psi, i) => ({ day: `2026-12-${23 + i}`, psi })),
  new_words: { train: null, recent: null }, unsure: { train: 0.33, recent: 0.09 }, corrected: { answered: 4, changed: 1, rate: 0.25 }, mean_chars: { purpose: 80, name: 20 },
  scores: { train: { bins: [0, 0.01, 0.02, 0.04, 0.06, 0.08, 0.12, 0.23, 0.12, 0.08, 0.06, 0.05, 0.03, 0.03, 0.02, 0.02, 0.01, 0.01, 0.01, 0], skew: 0.72, answers: 14000 }, recent: { bins: [0, 0, 0.01, 0.02, 0.03, 0.04, 0.05, 0.07, 0.08, 0.08, 0.08, 0.08, 0.08, 0.08, 0.07, 0.07, 0.06, 0.05, 0.04, 0.01], skew: -0.05, answers: 1240 } },
  practice: null,
  watch: {
    signals: [{ signal: 'error_rate', value: 0.01, limit: 0.05, why_not: null, on: false }, { signal: 'latency', value: null, limit: null, why_not: 'not_yet', on: false }, { signal: 'drift', value: 0.271, limit: 0.25, why_not: null, on: true }],
    alarms: [{ signal: 'drift', practice: false, version_label: 'judge@0.1.7', limit: 0.25, on_at: '2026-12-29T05:20:00Z', on_value: 0.31, off_at: null, off_value: null }, { signal: 'error_rate', practice: false, version_label: 'judge@0.1.7', limit: 0.05, on_at: '2026-12-28T05:20:00Z', on_value: 0.2, off_at: '2026-12-28T05:31:00Z', off_value: 0.01 }],
  },
}
afterEach(() => vi.unstubAllGlobals())
const show = async (more: Partial<Whole>) => {
  vi.stubGlobal('fetch', async (asked: Request) => new Response(JSON.stringify(asked.url.endsWith('/ops/models') ? { versions: [] } : { ...good, ...more }), { headers: { 'content-type': 'application/json' } }))
  render(<QueryClientProvider client={new QueryClient()}><MemoryRouter><Drift /></MemoryRouter></QueryClientProvider>)
  return screen.findByRole('region', { name: '상태' })
}

test.each([['normal', '정상'], ['warning', '주의'], ['danger', '위험']] as const)('%s 는 %s 로 보인다', async (state, text) => {
  expect(within(await show({ state })).getByText(text)).toBeVisible()
})

test('쏠린 답: 상태, PSI, 비율, 날마다의 값을 보이고 시작하는 단추는 없다', async () => {
  const state = await show({})
  expect(state).toHaveTextContent('0.17')
  expect(screen.getByRole('row', { name: /^쓸모 있음/ })).toHaveTextContent('30.0%50.0%')
  const days = within(screen.getByRole('region', { name: '날마다 PSI' })).getAllByRole('listitem')
  expect(days).toHaveLength(7)
  expect(days[0]).toHaveTextContent('12/23 아직 모름')
  expect(days[6]).toHaveTextContent('0.17')
  expect(screen.getByRole('group', { name: '다른 신호' })).toHaveTextContent('처음 보는 낱말아직 모름')
  expect(screen.getAllByRole('button').map((one) => one.textContent)).toEqual(['평소 요청 보내기', '쏠린 요청 보내기']) // 학습이나 배포를 시작하는 단추는 없다
  expect(screen.getByRole('link', { name: '요즘 자료 골라 라벨 붙이기' })).toHaveAttribute('href', '/ops/training')
})

test.each([['few', { answers: 99 }, '답이 100건 모이면 알 수 있습니다. 지금 99건'], ['no_base', { base: null }, '이 모델로 잰 학습 때의 답이 없어 견줄 수 없습니다'], ['no_model', { version_label: null }, '배포된 판정 모델이 없습니다']] as const)(
  '아직 모름의 까닭: %s', async (why_unknown, more, says) => {
    const state = await show({ state: 'unknown', psi: null, why_unknown, ...more })
    expect(state).toHaveTextContent(why_unknown === 'no_base' ? '기준 없음' : '아직 모름')
    expect(state).toHaveTextContent('PSI 없음')
    expect(state).toHaveTextContent(says)
  })

test('세 신호: 켜진 것은 경보, 잴 수 없는 것은 까닭을 말하고 0으로 적지 않는다', async () => {
  await show({})
  const signals = within(screen.getByRole('region', { name: '세 신호' })).getAllByRole('listitem')
  expect(signals.map((one) => one.textContent)).toEqual(['정상에러율1.0%기준 5.0%', '모름지연아직 재지 않음', '경보드리프트(PSI)0.27기준 0.25'])
})

test('경보 기록: 켜진 때와 꺼진 때의 값, 모델이 바뀌어 끝난 것', async () => {
  await show({ watch: { signals: [], alarms: [...good.watch.alarms, { ...good.watch.alarms[1]!, on_at: '2026-12-27T00:00:00Z', off_value: null }] } })
  const rows = within(screen.getByRole('region', { name: '경보 기록' })).getAllByRole('row')
  expect(rows[1]).toHaveTextContent('켜져 있음')
  expect(rows[2]).toHaveTextContent(/20\.0% \(기준 5\.0%\).*1\.0%0\.1\.7/)
  expect(rows[3]).toHaveTextContent('모델이 바뀜')
})

test('점수의 분포: 화살표 키로 칸의 값을 읽고, 표에도 같은 값이 있다', async () => {
  await show({})
  const part = within(screen.getByRole('region', { name: '점수의 분포' }))
  expect(part.getByRole('status')).toHaveTextContent('점수의 평균 0.42 → 0.57, 중앙값 0.39 → 0.58. 학습 때보다 높은 쪽으로 옮겨 갔습니다')
  const curve = part.getByRole('img')
  for (let i = 0; i < 8; i++) fireEvent.keyDown(curve, { key: 'ArrowRight' })
  expect(part.getByRole('status')).toHaveTextContent('점수 0.35~0.40: 학습 때 23.0%, 요즘 7.0%')
  expect(part.getByRole('row', { name: /^0\.35~0\.40/, hidden: true })).toHaveTextContent('23.0%7.0%')
})

const spread = (at: Record<number, number>, skew = 0) => ({ bins: Array.from({ length: 20 }, (_, i) => at[i] ?? 0), skew, answers: 100 })

test('평균과 중앙값: 칸의 가운데와, 칸 안에서 절반이 되는 자리', () => {
  expect(middle(spread({ 0: 0.5, 19: 0.5 }).bins)).toEqual({ mean: 0.5, median: 0.05 })
  expect(middle(spread({ 10: 1 }).bins).median).toBeCloseTo(0.525)
})

test.each([
  ['둘 다 오름', { 4: 1 }, { 14: 1 }, '높은 쪽으로 옮겨 갔습니다'], ['둘 다 내림', { 14: 1 }, { 4: 1 }, '낮은 쪽으로 옮겨 갔습니다'], ['그대로', { 4: 1 }, { 4: 1 }, '비슷합니다'],
  ['평균만 오름', { 4: 1 }, { 4: 0.8, 19: 0.2 }, '말하기 어렵습니다'],
] as const)('점수의 이동은 평균과 중앙값이 함께 움직였을 때만: %s', (_, train, recent, says) => {
  // 왜도는 거꾸로 적어도 말이 바뀌지 않는다
  for (const skew of [-3, 0, 3]) expect(moved(spread(train), spread(recent, skew))).toContain(says)
})

test('왜도는 꼬리의 방향으로만 말한다', async () => {
  await show({})
  expect(screen.getByText(/^왜도/)).toHaveTextContent('0보다 크면 높은 점수 쪽으로, 작으면 낮은 점수 쪽으로 꼬리가 깁니다')
})

test('기준이나 답이 없으면 있는 것만 그리고 지어내지 않는다', async () => {
  await show({ scores: { train: null, recent: good.scores.recent } })
  const part = within(screen.getByRole('region', { name: '점수의 분포' }))
  expect(part.queryByText('학습 때', { selector: 'li' })).toBeNull()
  expect(part.getByRole('status')).toBeEmptyDOMElement()
})
const sent = (kind: 'calm' | 'leaning', state: 'normal' | 'danger', psi: number, recent: [number, number, number]): NonNullable<Whole['practice']> => ({
  kind, sent_at: '2026-12-29T08:00:00Z', sent_by: '누*', requests: 10, answers: 200, state, why_unknown: null, psi,
  shares: (['use', 'unclear', 'irrelevant'] as const).map((answer, i) => ({ answer, train: [0.061, 0.919, 0.02][i]!, recent: recent[i]! })), scores: good.scores,
})

test('실제 위험과 시험의 정상이 함께 보인다: 평소 요청을 보내도 실제 경보를 가리지 않는다', async () => {
  await show({ state: 'danger', psi: 0.271, practice: sent('calm', 'normal', 0.01, [0.06, 0.92, 0.02]) })
  expect(screen.getByRole('region', { name: '상태' })).toHaveTextContent('정상시험용')
  const [alarm, ...others] = screen.getAllByRole('alert')
  expect(alarm).toHaveTextContent('실제 요청의 경보: 들어온 요청이 학습 때와 많이 다릅니다. PSI 0.27, 기준 0.25')
  expect(others).toEqual([])
  const signals = () => within(screen.getByRole('region', { name: '세 신호' })).getAllByRole('listitem').map((one) => one.textContent)
  expect(signals().slice(2)).toEqual(['경보드리프트(PSI)0.27기준 0.25', '정상드리프트(PSI)시험용0.01기준 0.25'])
  fireEvent.click(screen.getByRole('button', { name: '실제 요청 보기' }))
  expect(screen.getByRole('region', { name: '상태' })).toHaveTextContent('위험')
  expect(screen.getByRole('region', { name: '상태' })).not.toHaveTextContent('시험용')
  expect(signals()).toHaveLength(3)
  expect(screen.getByRole('alert')).toHaveTextContent('경보')
})

test('실제 경보와 시험의 경보가 함께 켜지면 둘 다 보인다', async () => {
  await show({ state: 'danger', practice: sent('leaning', 'danger', 2.31, [0.8, 0.2, 0]), watch: { ...good.watch, alarms: [{ ...good.watch.alarms[0]!, practice: true, on_value: 2.31 }, ...good.watch.alarms] } })
  expect(screen.getAllByRole('alert').map((one) => one.textContent!.split(':')[0])).toEqual(['실제 요청의 경보', '시험용 요청으로 켜진 경보'])
})

test('경보가 켜진 채 답이 모자라 모르게 되면 없는 값을 적지 않는다', async () => {
  await show({ state: 'unknown', why_unknown: 'few', psi: null })
  expect(screen.getByRole('alert')).toHaveTextContent('많이 다릅니다. 기준 0.25')
})

test('웹을 바꾸는 동안 옛 서버의 답을 받아도 있는 것은 그대로 보인다', async () => {
  const { watch: _watch, scores: _scores, practice: _practice, ...old } = good
  vi.stubGlobal('fetch', async (asked: Request) => new Response(JSON.stringify(asked.url.endsWith('/ops/models') ? { versions: [] } : old), { headers: { 'content-type': 'application/json' } }))
  render(<QueryClientProvider client={new QueryClient()}><MemoryRouter><Drift /></MemoryRouter></QueryClientProvider>)
  expect(await screen.findByRole('region', { name: '상태' })).toHaveTextContent('주의')
  expect(screen.getByRole('region', { name: '상태' })).not.toHaveTextContent('시험용')
  expect(screen.getByRole('row', { name: /^쓸모 있음/ })).toHaveTextContent('30.0%50.0%')
  expect(screen.queryByRole('region', { name: '세 신호' })).toBeNull() // 모르는 것을 정상이라 하지 않는다
  expect(screen.queryByRole('alert')).toBeNull()
})

test('시험용 요청으로 본 모습은 시험용이라고 말하고, 실제 요청으로 돌아갈 수 있다', async () => {
  const alarm = { ...good.watch.alarms[0]!, practice: true, on_value: 2.3 }
  await show({ state: 'normal', psi: 0.01, practice: sent('leaning', 'danger', 2.31, [0.8, 0.2, 0]), watch: { signals: good.watch.signals.map((one) => ({ ...one, on: false, value: one.value && 0.01 })), alarms: [alarm] } })
  const state = () => screen.getByRole('region', { name: '상태' })
  expect(state()).toHaveTextContent('위험')
  expect(screen.getByRole('alert')).toHaveTextContent('시험용 요청으로 켜진 경보')
  expect(screen.getByRole('link', { name: '데이터 고치러 가기' })).toHaveAttribute('href', '/ops/training')
  expect(within(screen.getByRole('region', { name: '경보 기록' })).getAllByRole('row')[1]).toHaveTextContent('시험용')
  fireEvent.click(screen.getByRole('button', { name: '실제 요청 보기' }))
  expect(state()).toHaveTextContent('정상')
  expect(screen.queryByRole('alert')).toBeNull()
})
