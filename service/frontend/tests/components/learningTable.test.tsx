import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { fireEvent, render, screen, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, beforeEach, expect, test, vi } from 'vitest'
import type { LearningTable as Whole } from '../../src/api/types'
import LearningTable from '../../src/pages/ops/LearningTable'

const head = { table_no: 2, hash: 'ed287277', version_no: 1, row_count: 52341, added_count: 13163, made_at: '2026-12-29T01:00:00Z' }
const row = { row_no: 1, purpose: '별을 본다\n값을 얻는다\n믿을 만하다', item_name: 'corner', kind: 'package', label: 1, role: 'taught' as const, fold: 3, state: 'base' as const, domain: 'space', month: '2023-12', repo: 'a/b', values: [0.8123, null], score: 0.9132, doubts: [] as Whole['rows'][number]['doubts'] }
let state: Whole
let asked: string[]

beforeEach(() => {
  asked = []
  state = {
    tables: [head], table: { ...head, exam_count: 561, study_count: 2907, ones: 13000, zeros: 39341, record_only: 1084, left_out: 0, tools: true }, total: 120,
    summary: { kinds: [{ key: 'package', ones: 20, zeros: 60 }, { key: 'method', ones: 10, zeros: 30 }], domains: [{ key: 'space', ones: 30, zeros: 60 }, { key: 'other', ones: 0, zeros: 30 }], blank_rate: 0.336, doubts: { high0: 7, low1: 3, split: 0, short: 12 } }, page: 1, size: 50, groups: null,
    features: [{ key: 'name', name: '이름 유사도', meaning: '얼마나 가까운가' }, { key: 'desc', name: '설명 유사도', meaning: '설명과 가까운가' }],
    rows: [row, { ...row, row_no: 2, label: 0, state: 'added', item_name: 'joblib', month: '', doubts: ['high0'] }],
  }
  vi.stubGlobal('fetch', async (request: Request) => {
    asked.push(new URL(request.url).search)
    return new Response(JSON.stringify(state), { status: 200, headers: { 'content-type': 'application/json' } })
  })
})
afterEach(() => vi.unstubAllGlobals())
const show = () => render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}><LearningTable /></QueryClientProvider>)

test('진짜 줄 수와 라벨과 피처의 값이 행과 열로 보이고, 시험셋은 수만 보인다', async () => {
  show()
  expect(await screen.findByRole('heading', { name: '학습 데이터 D3 · 52,341줄' })).toBeVisible()
  expect(screen.getByText(/시험셋 561문제\(잠김\)/)).toBeVisible()
  expect(screen.getAllByRole('columnheader').map((each) => each.textContent)).toEqual(['줄', '목적 글', '쓴 것', '종류', '라벨', '모델의 점수 ↕', '나눔', '상태', '공개된 달 ↕', '이름 유사도 ↕얼마나 가까운가', '설명 유사도 ↕설명과 가까운가'])
  const [, first, second] = screen.getAllByRole('row') as [HTMLElement, HTMLElement, HTMLElement]
  expect(within(first).getAllByRole('cell').slice(1).map((each) => each.textContent)).toEqual(['corner', '도구', '1', '0.913', '학습 4묶음', '바탕', '2023-12', '0.812', '모름'])
  expect(within(second).getAllByRole('cell')[3]).toHaveTextContent('0')
  expect(within(second).getAllByRole('cell')[4]).toHaveTextContent('0.913점수는 높은데 라벨 0')
  expect(within(second).getAllByRole('cell')[6]).toHaveTextContent('더함')
})

test('목적 글별로 묶으면 글마다 하나이고, 펴면 거른 채로 그 글의 후보를 받는다', async () => {
  show()
  expect(await screen.findByText(/같은 목적 글이 후보 수만큼 되풀이됩니다/)).not.toHaveTextContent('진짜 중복')
  await userEvent.selectOptions(screen.getByLabelText('종류'), 'package')
  const goal = 'a'.repeat(16)
  const one = { goal, count: 60, ones: 12, purpose: row.purpose, domain: 'space', month: '2023-12', repo: 'a/b' }
  const flat = state
  state = { ...flat, rows: [], groups: { total: 51, repeats: 0, list: [one, { ...one, goal: 'b'.repeat(16), purpose: '소리를 듣는다', count: 1, ones: 0, month: '' }] } }
  await userEvent.click(screen.getByRole('button', { name: '목적 글별로 묶어 보기' }))
  expect(await screen.findByText(/진짜 중복은 0줄입니다/)).toBeVisible()
  expect(screen.queryByRole('table')).toBeNull()
  const list = within(screen.getByRole('list', { name: '목적 글마다의 후보' }))
  expect(list.getAllByRole('button').map((each) => each.textContent)).toEqual(['별을 본다후보 60 · 라벨 1 12 · 라벨 0 48', '소리를 듣는다후보 1 · 라벨 1 0 · 라벨 0 1'])
  expect(screen.getByText('1/2쪽 · 목적 글 51 · 120줄')).toBeVisible()
  state = { ...flat, total: 60 }
  await userEvent.click(list.getByRole('button', { name: /별을 본다/ }))
  const inside = within(await list.findByRole('table'))
  expect(inside.getAllByRole('columnheader').slice(0, 3).map((each) => each.textContent)).toEqual(['줄', '쓴 것', '종류']) // 같은 글을 줄마다 되풀이하지 않는다
  expect(inside.queryByText('별을 본다')).toBeNull()
  expect(list.getByText('1/2쪽 · 후보 60')).toBeVisible()
  await userEvent.click(within(list.getByRole('group', { name: '후보의 쪽' })).getByRole('button', { name: '뒤쪽' }))
  await vi.waitFor(() => expect(asked.slice(-3).map((each) => decodeURIComponent(each))).toEqual(['?kind=package&group=true&page=1', `?table_no=2&kind=package&goal=${goal}&page=1`, `?table_no=2&kind=package&goal=${goal}&page=2`]))
  state = flat
  await userEvent.click(screen.getByRole('button', { name: '한 줄씩' }))
  expect(await screen.findByRole('group', { name: /학습 데이터의 표/ })).toBeVisible()
})

test('라벨 0은 안 썼다는 말이 아니라 쓴 기록이 없다는 말로 적는다', async () => {
  show()
  expect(await screen.findByText(/라벨 0\(쓴 기록 없음\) 39,341/)).toBeVisible()
  expect(within(screen.getByLabelText('라벨')).getAllByRole('option').map((each) => each.textContent)).toEqual(['라벨 모두', '1 실제로 씀', '0 쓴 기록 없음'])
  expect(screen.getByRole('region', { name: '학습 데이터' })).not.toHaveTextContent(/안 씀(?!'이 아니라)/)
})

test('거르고 찾고 넘기면 서버에 그대로 묻고, 거르면 첫 쪽으로 간다', async () => {
  show()
  await userEvent.click(await screen.findByRole('button', { name: '뒤쪽' }))
  await userEvent.selectOptions(screen.getByLabelText('라벨'), '0')
  await userEvent.selectOptions(screen.getByLabelText('종류'), 'method')
  await userEvent.type(screen.getByLabelText('글로 찾기'), ' 별 {Enter}')
  await vi.waitFor(() => expect(asked).toHaveLength(5))
  expect(asked.map((each) => decodeURIComponent(each))).toEqual(['?page=1', '?page=2', '?label=0&page=1', '?label=0&kind=method&page=1', '?label=0&kind=method&q=별&page=1'])
})

test('배우지 않는 줄은 두 까닭을 따로 말하고, 없는 까닭은 말하지 않는다', async () => {
  show()
  const how = await screen.findByText(/한 줄이 후보 하나입니다/)
  expect(how).toHaveTextContent('너무 흔한 것 1,084줄은')
  expect(how).not.toHaveTextContent('대안')
  state = { ...state, table: { ...state.table!, record_only: 0, left_out: 7 } }
  await userEvent.selectOptions(screen.getByLabelText('라벨'), '0')
  await vi.waitFor(() => expect(screen.getByText(/한 줄이 후보 하나입니다/)).toHaveTextContent('조건에 맞는 대안 7줄은 틀린 답으로 가르치지 않습니다'))
  expect(screen.getByText(/한 줄이 후보 하나입니다/)).not.toHaveTextContent('너무 흔한')
})

test('표가 아직 없으면 그렇다고 알린다', async () => {
  state = { ...state, tables: [], table: null, rows: [], features: [], total: 0, summary: null }
  show()
  expect(await screen.findByText(/아직 올라온 표가 없습니다/)).toBeVisible()
})

const last = () => Object.fromEntries(new URLSearchParams(asked.at(-1)))

test('도메인, 나눔, 공개된 달, 빈칸인 피처로 거르고 한 번에 지운다', async () => {
  show()
  await userEvent.click(await screen.findByRole('button', { name: '뒤쪽' }))
  await userEvent.selectOptions(screen.getByLabelText('도메인'), '우주')
  await userEvent.selectOptions(screen.getByLabelText('나눔'), '1묶음')
  await userEvent.selectOptions(screen.getByLabelText('빈칸인 피처'), '설명 유사도 빈칸')
  fireEvent.change(screen.getByLabelText('이 달부터'), { target: { value: '2022-01' } })
  fireEvent.change(screen.getByLabelText('이 달까지'), { target: { value: '2022-12' } })
  await vi.waitFor(() => expect(last()).toEqual({ domain: 'space', fold: '0', blank: 'desc', since: '2022-01', until: '2022-12', page: '1' }))
  await userEvent.click(screen.getByRole('button', { name: '거르기 지우기' }))
  await vi.waitFor(() => expect(screen.getByLabelText('도메인')).toHaveValue(''))
  expect(screen.queryByRole('button', { name: '거르기 지우기' })).toBeNull()
})

test('열 이름을 누르면 큰 것부터, 작은 것부터, 줄 차례로 돌아온다', async () => {
  show()
  const press = async () => userEvent.click(await screen.findByRole('button', { name: '이름 유사도' }))
  const way = () => screen.getByRole('columnheader', { name: /이름 유사도/ }).getAttribute('aria-sort')
  await press()
  await vi.waitFor(() => expect(last()).toEqual({ sort: 'name', down: 'true', page: '1' }))
  expect(way()).toBe('descending')
  await press()
  await vi.waitFor(() => expect(last()).toEqual({ sort: 'name', page: '1' }))
  expect(way()).toBe('ascending')
  await press()
  await vi.waitFor(() => expect(way()).toBeNull())
})

test('요약은 거른 줄의 수와 비율을 글로 보이고, 의심 줄은 눌러서 본다', async () => {
  show()
  const summary = await screen.findByRole('region', { name: '거른 줄의 요약' })
  expect(summary).toHaveTextContent('120줄 · 라벨 1 25.0% · 피처의 빈칸 33.6%')
  expect(within(screen.getByRole('list', { name: '종류마다의 줄 수' })).getAllByRole('listitem').map((each) => each.textContent)).toEqual(['도구80줄 (66.7%) · 라벨 1 25.0%', '방법40줄 (33.3%) · 라벨 1 25.0%'])
  expect(within(screen.getByRole('list', { name: '도메인마다의 줄 수' })).getAllByRole('listitem')[1]).toHaveTextContent('프로젝트30줄 (25.0%) · 라벨 1 0.0%')
  expect(screen.getByRole('button', { name: '같은 글에 라벨이 갈림: 0줄' })).toBeDisabled()
  await userEvent.click(screen.getByRole('button', { name: '점수는 높은데 라벨 0: 7줄' }))
  await vi.waitFor(() => expect(last()).toEqual({ doubt: 'high0', page: '1' }))
  expect(screen.getByRole('button', { name: '점수는 높은데 라벨 0: 7줄' })).toHaveAttribute('aria-pressed', 'true')
})

test('점수가 없는 옛 표에는 세우기와 의심 줄이 없고 까닭을 알린다', async () => {
  state = { ...state, table: { ...state.table!, tools: false }, rows: [{ ...row, score: null }] }
  show()
  expect(await screen.findByText(/이 표에는 모델의 점수가 없어/)).toBeVisible()
  expect(screen.getByRole('columnheader', { name: /이름 유사도/ })).toBeVisible()
  for (const name of [/이름 유사도/, /라벨 0: 7줄/]) expect(screen.queryByRole('button', { name })).toBeNull()
  expect(screen.queryByLabelText('빈칸인 피처')).toBeNull()
})
