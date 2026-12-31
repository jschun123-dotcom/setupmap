import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { render, screen, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter } from 'react-router'
import { afterEach, beforeEach, expect, test, vi } from 'vitest'
import type { LearningTable as Learned, Training as Whole, TrainingDraft, TrainingRow, TrainingRun } from '../../src/api/types'
import Training from '../../src/pages/ops/Training'
import { RowState } from '../../src/pages/ops/WebRows'

const NAMES = [['allowed', '허락'], ['personal', '개인 정보'], ['duplicate', '중복'], ['conflict', '라벨 충돌'], ['form', '빈칸과 형식'], ['balance', '균형'], ['exam', '묶음']] as const
const row = (row_no: number, more: Partial<TrainingRow> = {}): TrainingRow => ({
  row_no, purpose: '상황\n하고 싶은 것\n결과', item_name: `도구${row_no}`, kind: '도구', opened_on: '2022-03', source: 'https://github.com/me/p', allowed: '예', removed: false, problems: [], state: 'added', was: null, augmented: null, rival: null, ...more })
const draftOf = (counts: Record<string, number>, why: string | null): TrainingDraft => ({
  draft_id: 1, from_version: null, created_at: '2026-12-28T00:00:00Z', kept: 2, removed: 0, why_not_save: why, stopped: Object.entries(counts).reduce((sum, [key, n]) => sum + (key === 'balance' ? 0 : n), 0), changes: { added: 2, edited: 0, removed: 0, augmented: 0 },
  lines: NAMES.map(([key, name]) => ({ key, name, stops: key !== 'balance', count: counts[key] ?? 0, reasons: counts[key] ? [{ why: '걸린 까닭', count: counts[key] }] : [] })) })
const version = { version_no: 1, from_version: null, base_version: '7daac9f5', exam_print: '80dda6fd', data_hash: 'abcdef0123456789', row_count: 2, added_count: 2, removed_count: 0, edited_count: 0, augmented_count: 0, note: null, saved_by: 'o**', saved_at: '2026-12-28T00:00:00Z' }

let state: Whole
let learned: Learned
let shown: TrainingRow[]
let asked: string[]
let client: QueryClient
let calls: { key: string; body: any }[]
let models: { serving: object; versions: object[]; more?: boolean }
let refuse: string | null
let skipped: { why: string; count: number }[]
let started: { started: boolean; why_not: string | null }

beforeEach(() => {
  calls = []
  shown = [row(1), row(2)]
  learned = { tables: [], table: null, features: [], total: 0, page: 1, size: 50, rows: [], groups: null, summary: null }
  asked = []
  refuse = null
  skipped = []
  models = { serving: { reachable: true, label: '0.1.7' }, versions: [], more: false }
  started = { started: true, why_not: null }
  state = { base: { version: '7daac9f5', exam_print: '80dda6fd', before: '2024-01', exam_repos: 412 }, limits: { request_bytes: 900, rows: 20000 }, draft: null, versions: [], erasures: [], retrain: { ready: false, message: '열쇠가 등록되지 않았습니다.', runs: [], versions: [] } }
  vi.stubGlobal('fetch', async (request: Request) => {
    const url = new URL(request.url)
    const path = url.pathname.replace('/api/v1', '')
    const body = request.method === 'GET' ? undefined : JSON.parse((await request.text()) || 'null')
    if (request.method !== 'GET') calls.push({ key: `${request.method} ${path}`, body })
    const answer = (json: unknown, status = 200) => new Response(JSON.stringify(json), { status, headers: { 'content-type': 'application/json' } })
    if (refuse && path.endsWith('/uploads')) return answer({ code: 'invalid', message: refuse, fields: [] }, 422)
    if (body?.parts > body?.part) return answer({ received: body.part, parts: body.parts }, 202)
    if (path === '/ops/training') return answer(state)
    if (path === '/ops/training/table') return answer(learned)
    if (path === '/ops/models') return answer(models)
    if (path === '/ops/training/versions' && request.method === 'POST') return answer({ ...version, version_no: 2, edits: [], training: started }, 201)
    if (path === '/ops/training/versions/1/draft') return answer({ ...draftOf({}, null), draft_id: 9 })
    if (refuse && path.endsWith('/rows/new')) return answer({ code: 'invalid', message: refuse, fields: [] }, 422)
    if (path === '/ops/training/augment') return answer({ ...draftOf({}, null), made: 3, skipped })
    if (path === '/ops/training/runs') return answer(state.retrain)
    if (path === '/ops/training/rows' && request.method === 'GET') {
      asked.push(url.search)
      const rows = url.searchParams.get('line') === 'stops' ? [row(1, { rival: null }), row(2, { problems: [{ line: 'conflict', why: '같은 출처인데 목적 글이 다름' }], rival: 1 })] : url.searchParams.get('line') ? [row(2, { problems: [{ line: 'form', why: '모르는 종류' }] })] : shown
      const page = Number(url.searchParams.get('page') ?? 1)
      return answer({ draft_id: 1, total: rows.length, page, size: 50, row_nos: rows.map((r) => r.row_no), hit_nos: rows.filter((r) => r.problems.length).map((r) => r.row_no), rows: rows.slice((page - 1) * 50, page * 50) })
    }
    if (path === '/ops/training/versions/1') return answer({ ...version, edits: [4, 5].map((row_no) => ({ row_no, action: 'remove', changed: null, reason: '중복', actor: 'o**', acted_at: '2026-12-28T00:00:00Z' })) })
    return answer(state.draft ?? {})
  })
})
afterEach(() => vi.unstubAllGlobals())

const show = async () => {
  client = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  render(<MemoryRouter><QueryClientProvider client={client}><Training /></QueryClientProvider></MemoryRouter>)
  await screen.findByRole('region', { name: '저장' })
}
const press = async (name: string) => userEvent.click(await screen.findByRole('button', { name }))
const openRows = () => press('웹에서 더한 줄(고칠 수 있음)')
const openFile = async () => { await press('새로 만들기'); await userEvent.click(screen.getByText('여러 줄을 파일로 올리기')) }
const file = (text: string) => new File([text], 'a.csv', { type: 'text/csv' })

test('목적 글을 고친 줄은 펴서 앞 값과 새 값을 견준다. 다른 칸만 고친 줄에는 펴는 것이 없다', async () => {
  state.draft = draftOf({}, null)
  shown = [row(1, { state: 'edited', was: { purpose: '옛 상황\n옛 바람\n옛 결과', kind: '방법' } }), row(2, { state: 'edited', was: { kind: '방법' } }), row(3, { state: 'edited', was: { purpose: '' } })]
  await show()
  await openRows()
  const [first, second, third] = within(await screen.findByRole('table', { name: '웹에서 더한 줄' })).getAllByRole('row').slice(1).map((each) => within(each).getAllByRole('cell')[3]!)
  expect(first).toHaveTextContent('바꿈 (목적 글, 방법 → 도구)')
  const was = within(first!).getByText(/옛 상황/)
  expect(was).not.toBeVisible()
  await userEvent.click(within(first!).getByText('목적 글의 앞 값과 새 값'))
  expect(was).toBeVisible()
  expect(within(first!).getAllByRole('definition').map((each) => each.textContent)).toEqual(['옛 상황\n옛 바람\n옛 결과', '상황\n하고 싶은 것\n결과'])
  expect(within(second!).queryByText('목적 글의 앞 값과 새 값')).toBeNull()
  expect(within(third!).getAllByRole('definition', { hidden: true })[0]).toHaveTextContent('빈칸')
})

test('강의안의 짜임: 제목과 두 단추, 글과 답과 상태의 표, 바뀐 것과 검사, 바꾼 까닭과 저장', async () => {
  state.draft = { ...draftOf({}, null), changes: { added: 3, edited: 1, removed: 0, augmented: 1 } }
  state.versions = [version]
  shown = [row(1, { state: 'edited', was: { kind: '방법' } }), row(2), row(3, { augmented: 'drop2', source: 'https://github.com/me/p#augment-drop2' }), row(4, { state: 'same' }), row(6, { augmented: 'line1' }),
    row(5, { problems: [{ line: 'exam', why: '시험 묶음과 이어진 저장소' }] })]
  await show()
  expect(await screen.findByRole('heading', { name: '학습 데이터' })).toBeVisible()
  for (const name of ['새로 만들기', '증강']) expect(screen.getByRole('button', { name })).toBeVisible()
  await openRows()
  const table = await screen.findByRole('table', { name: '웹에서 더한 줄' })
  expect(within(table).getAllByRole('columnheader').map((each) => each.textContent)).toEqual(['고름', '글(목적 글)', '답(쓴 것, 종류)', '상태'])
  const states = within(table).getAllByRole('row').slice(1).map((each) => within(each).getAllByRole('cell')[3]!.textContent)
  expect(states.map((each) => each!.replace('고치기', '').trim())).toEqual(['바꿈 (방법 → 도구)', '더함', '더함 (증강: 한 줄 빼기)', '그대로', '더함 (증강: 한 줄 의도)', '시험셋 (잠김)시험 묶음과 이어진 저장소', '시험셋 (잠김)'])
  expect(screen.queryByRole('button', { name: '5번 줄 고치기' })).toBeNull() // 잠긴 줄은 고칠 수 없다
  expect(screen.getByRole('region', { name: '저장' })).toHaveTextContent('바뀐 것: 더함 3(증강 1) · 바꿈 1 · 뺌 0검사: 문제 0')
})

test('검사를 누르면 일곱 줄이 모두 보이고, 걸린 줄이 있으면 저장이 잠긴다', async () => {
  state.draft = draftOf({ form: 1, balance: 1 }, '점검에 걸린 줄이 1개 있습니다.')
  await show()
  expect(screen.queryByRole('table', { name: '점검표' })).toBeNull()
  await press('검사: 문제 1')
  const list = screen.getByRole('table', { name: '점검표' })
  expect(within(list).getAllByRole('rowheader').map((each) => each.textContent)).toEqual(NAMES.map(([, name]) => name))
  expect(within(list).getAllByRole('button').map((each) => each.getAttribute('aria-label'))).toEqual(['빈칸과 형식에 걸린 줄 보기']) // 균형은 알림이라 볼 줄이 없다
  const save = screen.getByRole('button', { name: '저장' })
  expect(save).toHaveAccessibleDescription('점검에 걸린 줄이 1개 있습니다.')
  await userEvent.click(save)
  expect(calls).toEqual([])
  await press('빈칸과 형식에 걸린 줄 보기') // 표가 그 줄만 보인다
  expect(await screen.findByLabelText('2번 줄 고르기')).toBeVisible()
  expect(screen.queryByLabelText('1번 줄 고르기')).toBeNull()
})

test('새로 만들기는 마지막 판에서 이어 여는 것을 서버에 맡기고, 거절되면 까닭을 보인다', async () => {
  await show()
  await press('새로 만들기')
  await userEvent.type(screen.getByLabelText('목적 글'), '하나{enter}둘{enter}셋')
  await userEvent.type(screen.getByLabelText('쓴 것'), 'numpy')
  refuse = '담지 않았습니다. 개인 정보: 전화번호 꼴.'
  await press('줄 더하기')
  expect(await screen.findByRole('alert')).toHaveTextContent(refuse)
  expect(screen.getByLabelText('쓴 것')).toHaveValue('numpy') // 적은 것은 남아 고칠 수 있다
  refuse = null
  await press('줄 더하기')
  await vi.waitFor(() => expect(screen.queryByRole('region', { name: '새로 만들기' })).toBeNull())
  expect(calls[1]).toEqual({ key: 'POST /ops/training/rows/new', body: { draft_id: null, purpose: '하나\n둘\n셋', item_name: 'numpy', kind: '도구', opened_on: '', source: '', allowed: '예' } })
})

test('증강은 고른 줄로만 하고, 고치던 것이 없으면 마지막 판을 먼저 연다', async () => {
  state.versions = [version]
  await show()
  await press('증강')
  const told = within(screen.getByRole('list', { name: '증강마다 잰 값' })).getAllByRole('listitem').map((each) => each.textContent)
  expect(told[0]).toMatch(/^한 줄 의도: 한 줄로 물으면 \+2\.2.*세 줄로 물으면 -1\.2.*확인되지 않음/) // 오른 값과 잃은 값을 함께
  expect(told[1]).toMatch(/^한 줄 빼기: .*\+0\.6.*-0\.7.*둘 다 확인되지 않음/)
  expect(told).toHaveLength(2)
  // 오른 것이 확인된 것만 켜 두고, 확인되지 않은 것은 끈 채로, 재지 못한 말투 바꾸기는 내렸다(#660)
  expect(within(screen.getByRole('region', { name: '증강' })).getAllByRole('checkbox')).toHaveLength(2)
  expect(screen.getByRole('checkbox', { name: /한 줄 빼기/ })).not.toBeChecked()
  expect(screen.getByRole('checkbox', { name: /한 줄 의도/ })).toBeChecked()
  expect(screen.getByRole('button', { name: '고른 0줄 증강' })).toHaveAttribute('aria-disabled', 'true')
  await userEvent.click(await screen.findByLabelText('2번 줄 고르기'))
  await userEvent.click(screen.getByRole('checkbox', { name: /한 줄 빼기/ }))
  await press('고른 1줄 증강')
  await vi.waitFor(() => expect(calls).toHaveLength(2))
  expect(calls).toEqual([{ key: 'POST /ops/training/versions/1/draft', body: null }, { key: 'POST /ops/training/augment', body: { draft_id: 9, row_nos: [2], ways: ['line', 'drop'] } }])
})

test('증강이 건너뛴 줄의 수와 까닭을 알리고, 건너뛴 것이 없으면 더한 수만 알린다', async () => {
  state.draft = draftOf({}, null)
  skipped = [{ why: '점검에 걸린 출처의 줄', count: 25 }, { why: '이미 증강한 줄', count: 1 }]
  await show()
  const grow = async () => { await press('증강'); await userEvent.click(await screen.findByLabelText('2번 줄 고르기')); await press('고른 1줄 증강') }
  await grow()
  expect(await screen.findByText(/증강한 줄 3개를 더했습니다/)).toBeVisible()
  expect(screen.getByText(/건너뛰었습니다/)).toHaveTextContent('고른 줄 가운데 26줄은 건너뛰었습니다: 점검에 걸린 출처의 줄 25, 이미 증강한 줄 1.')
  skipped = []
  await grow()
  expect(await screen.findByText(/증강한 줄 3개를 더했습니다/)).toBeVisible()
  expect(screen.queryByText(/건너뛰었습니다/)).toBeNull()
})

test('쪽마다 고른 것이 쌓이고, 모두 고르기와 풀기는 따로 있다', async () => {
  state.draft = draftOf({}, null)
  shown = Array.from({ length: 60 }, (_, n) => row(n + 1))
  await show()
  await openRows()
  await press('이 쪽의 50줄 모두 고르기')
  expect(screen.getByRole('button', { name: '고른 50줄을 데이터에서 빼기' })).toBeVisible()
  await press('뒤쪽')
  expect(await screen.findByLabelText('51번 줄 고르기')).not.toBeChecked()
  await press('이 쪽의 10줄 모두 고르기')
  expect(screen.getByRole('button', { name: '고른 60줄을 데이터에서 빼기' })).toBeVisible()
  await press('고른 것 풀기')
  expect(screen.getByRole('button', { name: '고른 0줄을 데이터에서 빼기' })).toHaveAttribute('aria-disabled', 'true')
  expect(screen.queryByRole('button', { name: '고른 것 풀기' })).toBeNull()
  await press('60줄 모두 고르기')
  expect(screen.getByRole('button', { name: '고른 60줄을 데이터에서 빼기' })).toBeVisible()
  expect(calls).toEqual([])
})

test('데이터에서 빼기는 한 번 더 묻고, 그만두면 아무것도 보내지 않는다', async () => {
  state.draft = draftOf({}, null)
  await show()
  await openRows()
  await userEvent.click(await screen.findByLabelText('1번 줄 고르기'))
  await press('고른 1줄을 데이터에서 빼기')
  expect(screen.getByRole('group', { name: '고른 1줄을 데이터에서 빼기 확인' })).toHaveTextContent('[고치던 것 버리기]')
  await press('그만두기')
  expect(calls).toEqual([])
  expect(screen.getByLabelText('1번 줄 고르기')).toBeChecked()
  await press('고른 1줄을 데이터에서 빼기')
  await press('고른 1줄을 데이터에서 빼기 확정')
  expect(calls).toMatchObject([{ key: 'POST /ops/training/rows', body: { row_nos: [1], removed: true, erase: false } }])
})

test('걸린 줄이 있으면 어느 표에서든 위에 알리고, 걸린 줄만 고를 때 견줄 상대 줄은 빠진다', async () => {
  state.draft = draftOf({ conflict: 1, balance: 1 }, '점검에 걸린 줄이 1개 있습니다.')
  await show()
  expect(screen.getByText('점검에 걸린 줄 1개')).toBeVisible()
  await press('걸린 줄 보기')
  expect(await screen.findByLabelText('1번 줄 고르기')).toBeVisible() // 견줄 상대 줄
  expect(asked.at(-1)).toContain('line=stops')
  await press('걸린 1줄만 고르기')
  expect(screen.getByLabelText('1번 줄 고르기')).not.toBeChecked()
  expect(screen.getByLabelText('2번 줄 고르기')).toBeChecked()
})

test('걸린 줄이 없으면 알리지 않는다', async () => {
  state.draft = draftOf({ balance: 1 }, null)
  await show()
  expect(screen.queryByText(/점검에 걸린 줄/)).toBeNull()
})

test('말투를 바꿔 이미 만든 줄은 단추를 내린 뒤에도 무엇인지 보인다', () => {
  render(<RowState row={row(1, { augmented: 'polite' })} />)
  expect(screen.getByText('더함 (증강: 말투 바꾸기)')).toBeVisible()
})

test('저장은 바꾼 까닭이 있어야 하고, 저장한 뒤에는 데이터의 이름과 모델 변화로 가는 길만 보인다', async () => {
  state.draft = draftOf({}, null)
  await show()
  expect(screen.getByRole('button', { name: '저장' })).toHaveAccessibleDescription('바꾼 까닭을 적어 주세요')
  await userEvent.type(screen.getByLabelText('바꾼 까닭'), ' 라벨이 틀린 줄을 고침 ')
  await press('저장')
  expect(calls).toEqual([{ key: 'POST /ops/training/versions', body: { draft_id: 1, note: '라벨이 틀린 줄을 고침' } }])
  const said = await screen.findByText(/저장됨/)
  expect(said).toHaveTextContent('D4 (abcdef01) 저장됨. 학습은 모델 변화에서 봅니다.')
  expect(within(said).getByRole('link', { name: '모델 변화' })).toHaveAttribute('href', '/ops/model')
  started = { started: false, why_not: '열쇠가 없습니다.' }
  await userEvent.type(screen.getByLabelText('바꾼 까닭'), '또')
  await press('저장')
  expect(await screen.findByText(/학습은 시작하지 못했습니다. 열쇠가 없습니다/)).toHaveTextContent('모델 변화에서 다시 할 수 있습니다.')
})

test('저장하면 고른 줄과 고치던 줄이 비워진다. 번호가 다시 매겨져 다른 줄이 되기 때문이다', async () => {
  state.draft = { ...draftOf({}, null), from_version: 1 }
  state.versions = [version]
  shown = [row(1), row(2), row(3)]
  await show()
  await openRows()
  await userEvent.click(await screen.findByLabelText('2번 줄 고르기'))
  await press('3번 줄 고치기')
  await userEvent.type(screen.getByLabelText('바꾼 까닭'), '까닭')
  state = { ...state, draft: null, versions: [{ ...version, version_no: 2 }, version] } // 저장한 뒤의 모습
  shown = [row(1, { item_name: '새 차례의 첫 줄' }), row(2, { item_name: '다른 줄' }), row(3)]
  await press('저장')
  expect(await screen.findByText('다른 줄')).toBeVisible()
  expect(screen.getByLabelText('2번 줄 고르기')).not.toBeChecked()
  expect(screen.queryByRole('form')).toBeNull()
  expect(screen.getByRole('button', { name: '고른 0줄을 데이터에서 빼기' })).toHaveAttribute('aria-disabled', 'true')
})

test.each([['버림', null, 1], ['다른 화면이 새로 엶', 8, 1], ['더 앞의 판에서 이어 엶', 8, 0]])('임시 자리가 바뀌어도 비워진다: %s', async (_, draft_id, from_version) => {
  state.draft = { ...draftOf({}, null), from_version: 1 }
  state.versions = [version]
  await show()
  await openRows()
  await userEvent.click(await screen.findByLabelText('2번 줄 고르기'))
  state = { ...state, draft: draft_id ? { ...draftOf({}, null), draft_id, from_version } : null }
  client.invalidateQueries()
  await vi.waitFor(() => expect(screen.getByRole('button', { name: '고른 0줄을 데이터에서 빼기' })).toBeVisible())
  expect(await screen.findByLabelText('2번 줄 고르기')).not.toBeChecked()
})

test('마지막 판을 처음 손대며 이어 열 때는 번호가 같아 고른 줄이 남는다', async () => {
  state.versions = [version]
  await show()
  await openRows()
  await userEvent.click(await screen.findByLabelText('2번 줄 고르기'))
  state = { ...state, draft: { ...draftOf({}, null), draft_id: 9, from_version: 1 } }
  client.invalidateQueries()
  await screen.findByRole('button', { name: '바뀐 줄만' })
  expect(await screen.findByLabelText('2번 줄 고르기')).toBeChecked()
})

test('2쪽을 보다가 검사 결과로 바꾸면 첫 쪽을 묻는다', async () => {
  state.draft = draftOf({ form: 1 }, '점검에 걸린 줄이 1개 있습니다.')
  shown = Array.from({ length: 60 }, (_, n) => row(n + 1))
  await show()
  await openRows()
  await press('뒤쪽')
  await vi.waitFor(() => expect(asked.at(-1)).toContain('page=2'))
  await press('검사: 문제 1')
  await press('빈칸과 형식에 걸린 줄 보기')
  await vi.waitFor(() => expect(asked.at(-1)).toContain('line=form'))
  expect(asked.filter((each) => each.includes('line=form')).every((each) => /page=1(&|$)/.test(each))).toBe(true)
  expect(await screen.findByLabelText('2번 줄 고르기')).toBeVisible()
})

test('바뀐 것이 없으면 저장할 수 없다', async () => {
  await show()
  expect(screen.getByRole('button', { name: '저장' })).toHaveAccessibleDescription('바뀐 것이 없습니다')
})

test('줄을 고칠 때는 바뀐 칸만 보내고, 바꾼 까닭을 적어 두었으면 함께 보낸다', async () => {
  state.draft = draftOf({}, null)
  await show()
  await openRows()
  await userEvent.type(screen.getByLabelText('바꾼 까닭'), '종류가 틀림')
  await userEvent.click(await screen.findByRole('button', { name: '1번 줄 고치기' }))
  const form = screen.getByRole('form', { name: '1번 줄 고치기' })
  expect(within(form).getByRole('button', { name: '고치기' })).toHaveAttribute('aria-disabled', 'true')
  await userEvent.selectOptions(within(form).getByLabelText('종류'), '방법')
  await userEvent.click(within(form).getByRole('button', { name: '고치기' }))
  expect(calls).toEqual([{ key: 'PATCH /ops/training/rows/1', body: { kind: '방법', draft_id: 1, reason: '종류가 틀림' } }])
})

const BIG = `머리\n${'가'.repeat(150)}\n${'나'.repeat(150)}\n`

test('큰 파일은 한 열쇠로 이은 조각으로 차례대로 보낸다', async () => {
  await show()
  await openFile()
  await userEvent.upload(screen.getByLabelText('파일'), file(BIG))
  await vi.waitFor(() => expect(calls).toHaveLength(2))
  expect(calls.map(({ body }) => [body.part, body.parts, body.line_offset])).toEqual([[1, 2, 0], [2, 2, 1]])
  expect(new Set(calls.map(({ body }) => body.upload_key)).size).toBe(1)
})

test('조각 하나가 거절되면 거기서 멈추고, 담긴 줄이 없다고 알린다', async () => {
  refuse = '한 판에 20,000줄까지 담을 수 있습니다.'
  await show()
  await openFile()
  await userEvent.upload(screen.getByLabelText('파일'), file(BIG))
  expect(await screen.findByRole('alert')).toHaveTextContent(refuse)
  expect(screen.getByText(/담긴 줄이 없습니다/)).toBeVisible()
  expect(calls).toHaveLength(1)
})

test('지워 달라는 요청은 따로 표시해 보내고, 적힌 요청이 화면에 남는다', async () => {
  state.draft = draftOf({}, null)
  state.erasures = [{ erasure_no: 1, source_key: '0123456789abcdef', reason: '본인 요청', asked_by: 'o**', asked_at: '2026-12-28T00:00:00Z' }]
  await show()
  expect(within(screen.getByRole('region', { name: '지워 달라는 요청' })).getByText(/본인 요청/)).toHaveTextContent('01234567')
  await openRows()
  await userEvent.click(await screen.findByLabelText('1번 줄 고르기'))
  await userEvent.click(screen.getByRole('checkbox', { name: /지워 달라는 요청/ }))
  await userEvent.type(screen.getByLabelText('바꾼 까닭'), '본인 요청')
  await press('고른 1줄을 데이터에서 빼기')
  expect(screen.getByRole('group', { name: '고른 1줄을 데이터에서 빼기 확인' })).toHaveTextContent('저장한 뒤에는 거둘 수 없습니다')
  await press('고른 1줄을 데이터에서 빼기 확정')
  expect(calls).toEqual([{ key: 'POST /ops/training/rows', body: { draft_id: 1, row_nos: [1], removed: true, reason: '본인 요청', erase: true } }])
})

test('저장한 판의 고친 기록은 한 번에 한 일끼리 묶이고, 고치는 중에는 다른 판을 열 수 없다', async () => {
  state.versions = [version]
  state.draft = draftOf({}, null)
  await show()
  await userEvent.click(screen.getByRole('button', { name: 'D3 고친 기록' }))
  expect(await screen.findByText(/2줄 뺌\. 중복/)).toHaveTextContent('(4, 5번)')
  expect(screen.getByRole('button', { name: 'D3에서 이어 고치기' })).toHaveAttribute('aria-disabled', 'true')
})

test('버리기에도 보고 있던 임시 자리의 번호를 싣는다', async () => {
  state.draft = { ...draftOf({}, null), draft_id: 7 }
  const asked: string[] = []
  const inner = globalThis.fetch
  vi.stubGlobal('fetch', async (request: Request) => { if (request.method === 'DELETE') { asked.push(new URL(request.url).search); return new Response(null, { status: 204 }) } return inner(request) })
  await show()
  await userEvent.click(screen.getByRole('button', { name: '고치던 것 버리기' }))
  await userEvent.click(screen.getByRole('button', { name: '고치던 것 버리기 확정' }))
  await vi.waitFor(() => expect(asked).toEqual(['?draft_id=7']))
})

const runOf = (more: Partial<TrainingRun> = {}): TrainingRun => ({
  run_no: 1, version_no: 1, version_label: 'judge@0.1.10', release_name: 'R6', state: 'passed', stage: 'record', reason: null, pipeline_id: 7, pipeline_url: 'https://gitlab.example/p/7',
  data_hash: 'ab'.repeat(32), asked_by: 'o**', asked_at: '2026-12-28T00:00:00Z', moved_at: '2026-12-28T00:00:00Z', engine_status: 'passed', code_commit: 'c0', mlflow_run_id: 'run',
  gate: { score: 0.545, lo: 0.51, hi: 0.57, champion: 0.539, p95_ms: 27, leaks: 0, cells: [{ name: 'recall', state: 'pass' }, { name: 'p95', state: 'pass' }] },
  deploy: { state: null, reason: null, url: null, why_not: null }, line: '| R6 | 자료만 |', ...more })
test('앞의 판이 학습하는 중이면 저장이 잠기고, 학습이 끝나면 저절로 풀린다', async () => {
  vi.useFakeTimers({ shouldAdvanceTime: true })
  try {
    state.draft = draftOf({}, '앞의 판이 학습하는 중입니다. 학습이 끝난 뒤 저장할 수 있습니다.')
    state.retrain = { ...state.retrain, ready: true, runs: [runOf({ state: 'running' })] }
    await show()
    const save = () => screen.getByRole('button', { name: '저장' })
    expect(save()).toHaveAttribute('aria-disabled', 'true')
    expect(save()).toHaveAccessibleDescription(/학습이 끝난 뒤 저장할 수 있습니다/)
    state = { ...state, draft: draftOf({}, null), retrain: { ...state.retrain, runs: [runOf()] } }
    await vi.advanceTimersByTimeAsync(5100)
    await vi.waitFor(() => expect(save()).toHaveAccessibleDescription('바꾼 까닭을 적어 주세요'))
    expect(calls).toEqual([])
  } finally {
    vi.useRealTimers()
  }
})

test.each([['게이트를 지남', 'passed'], ['게이트에서 멈춤', 'failed']] as const)('화면을 열어 둔 채 학습이 끝나면 새 표와 줄 수가 저절로 보인다: %s', async (_, ended) => {
  vi.useFakeTimers({ shouldAdvanceTime: true })
  try {
    const tableOf = (version_no: number, row_count: number): Learned => {
      const head = { table_no: version_no, hash: 'ed287277', version_no, row_count, added_count: 0, made_at: '2026-12-29T01:00:00Z' }
      return { ...learned, tables: [head], table: { ...head, exam_count: 561, study_count: 10, ones: 1, zeros: 1, record_only: 0, left_out: 0, tools: true } }
    }
    learned = tableOf(1, 52341)
    state.retrain = { ...state.retrain, ready: true, runs: [runOf({ state: 'running' })] }
    state.versions = [{ ...version, version_no: 2, data_hash: '22222222ffff' }, version]
    await show()
    expect(await screen.findByRole('heading', { name: '학습 데이터 D3 (abcdef01) · 52,341줄' })).toBeVisible()
    learned = tableOf(2, 52400)
    state = { ...state, retrain: { ...state.retrain, runs: [runOf({ state: ended })] } }
    await vi.advanceTimersByTimeAsync(5100)
    expect(await screen.findByRole('heading', { name: '학습 데이터 D4 (22222222) · 52,400줄' })).toBeVisible()
  } finally {
    vi.useRealTimers()
  }
})

test('이 화면에는 데이터만 있다: 학습과 배포와 모델의 판이 보이지 않는다', async () => {
  state.versions = [version]
  state.retrain = { ready: true, message: '저절로 나가지 않습니다.', runs: [runOf(), runOf({ run_no: 2, state: 'failed', reason: '최소 점수보다 낮음' })], versions: [{ version_no: 1, why_not: null }] }
  await show()
  for (const name of [/다시 학습/, /배포/]) expect(screen.queryByRole('button', { name })).toBeNull()
  expect(document.body).not.toHaveTextContent(/R6|judge@|0\.1\.10|게이트|배포|저절로 나가지|최소 점수보다/)
  expect(calls).toEqual([])
})

test('저장한 데이터는 D번호, 해시, 배우는 줄 수로 보이고, 줄 수를 모르면 지어내지 않는다', async () => {
  const head = { table_no: 5, hash: 'ffffffff', version_no: 1, row_count: 38105, added_count: 2, made_at: '2026-12-29T01:00:00Z' }
  learned = { ...learned, tables: [head, { ...head, table_no: 1, hash: '7daac9f5', version_no: null, row_count: 38000 }], table: { ...head, tools: false, exam_count: 561, study_count: 10, ones: 1, zeros: 1, record_only: 0, left_out: 0 } }
  state.versions = [{ ...version, version_no: 2, from_version: 1, data_hash: '22222222ffff' }, version]
  await show()
  const area = screen.getByRole('region', { name: '저장한 데이터' })
  await vi.waitFor(() => expect(within(area).getAllByRole('rowheader').map((each) => each.textContent)).toEqual([
    'D4 (22222222)D3에서 이어 고침, 바탕 D2 (7daac9f5), 시험 지문 80dda6fd', 'D3 (abcdef01) · 38,105줄바탕 D2 (7daac9f5), 시험 지문 80dda6fd', 'D2 (7daac9f5) · 38,094줄', 'D1 (cf816155) · 8,668줄']))
  // 웹에서 저장하기 전의 판: 무엇이 바뀌었나와, 표가 남아 있는지
  const [d2, d1] = within(area).getAllByRole('row').slice(-2)
  expect(d2).toHaveTextContent(/다섯 도메인.*R3, R4가 배움.*2026-12-23 23:54.*위의 표에서 볼 수 있음/)
  expect(d1).toHaveTextContent(/우주 논문 704편.*R1, R2가 배움.*2026-12-23 22:01.*표 없음/)
  // 그 데이터로 배운 모델. 모델 관리의 그 판으로 이어진다
  const learnedBy = () => within(area).getAllByRole('row').slice(1).map((each) => within(each).getAllByRole('cell')[0]!.textContent)
  expect(learnedBy()).toEqual(['아직 없음', '아직 없음', '아직 없음', '아직 없음'])
  const by = (label: string, version_no: number | null, hash: string, state: string | null = null) => ({ engine_version_id: Number(label.slice(4)), label, hash: '4d4d4d4d', release: null, data: { version_no, hash, rows: null }, state })
  models = { serving: { reachable: true, label: '0.1.7' }, more: false, versions: [by('0.1.11', 1, 'abcdef01', '탈락'), by('0.1.7', null, '7daac9f5'), by('0.1.5', null, '7daac9f5')] }
  await client.invalidateQueries({ queryKey: ['ops', 'models'] })
  await vi.waitFor(() => expect(learnedBy()).toEqual(['아직 없음', '0.1.11 (4d4d4d4d) 탈락', '0.1.7 (4d4d4d4d)0.1.5 (4d4d4d4d)', '아직 없음']))
  expect(within(area).getByRole('link', { name: '0.1.5 (4d4d4d4d)' })).toHaveAttribute('href', '/ops/models#v0.1.5')
  // 목록에 다 담기지 않았거나, 이 칸을 모르는 옛 서버면 '없음'이라고 하지 않는다
  for (const more of [true, undefined]) {
    models = { ...models, more }
    await client.invalidateQueries({ queryKey: ['ops', 'models'] })
    await vi.waitFor(() => expect(learnedBy()).toEqual(['최근 모델 목록에 없음', '최근 모델 목록에서0.1.11 (4d4d4d4d) 탈락', '최근 모델 목록에서0.1.7 (4d4d4d4d)0.1.5 (4d4d4d4d)', '최근 모델 목록에 없음']))
    models = { ...models, more: false }
    await client.invalidateQueries({ queryKey: ['ops', 'models'] })
    await vi.waitFor(() => expect(learnedBy()[0]).toBe('아직 없음'))
  }
  // 표를 고르는 자리와 제목도 같은 이름. 합친 뒤의 해시(ffffffff)는 보이지 않는다
  expect(within(screen.getByRole('combobox', { name: '자료 판' })).getAllByRole('option').map((each) => each.textContent!.split(' · ').slice(0, 2).join(' · '))).toEqual(['D3 (abcdef01) · 38,105줄', 'D2 (7daac9f5) · 38,000줄'])
  expect(document.body).not.toHaveTextContent('ffffffff')
})
