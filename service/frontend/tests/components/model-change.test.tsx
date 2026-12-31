import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { render, screen, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter } from 'react-router'
import { afterEach, beforeEach, expect, test, vi } from 'vitest'
import type { EngineVersion, LearningTable, OpsVersions, Training, TrainingRun, VersionStatus } from '../../src/api/types'
import { MODEL_STATES, pairOf, stateOf } from '../../src/components/modelState'
import ModelChange from '../../src/pages/ops/ModelChange'
import { CELLS } from '../../src/pages/ops/OpsConsole'

const judge = (id: number, status: VersionStatus, miss10: number, more: Partial<EngineVersion> = {}): EngineVersion => ({
  engine_version_id: id, kind: 'judge_model', version_label: `judge@0.1.${id}`, status, is_current: false, base_version_id: 10, created_at: `2026-12-29T00:${id}:00Z`,
  gate: { verdict: 'passed', cells: Object.fromEntries(CELLS.judge_model.map(([cell]) => [cell, 'pass'])), reasons: [], miss10 }, blocked: null, release: { change_kind: 'data', data_hash: 'ab'.repeat(32), promote_requested: false, deployed: false }, ...more,
})
const saved = (version_no: number, saved_at: string): Training['versions'][number] => ({
  version_no, from_version: null, base_version: '7daac9f5', exam_print: '80dda6fd', data_hash: 'c'.repeat(64), row_count: 330, added_count: 1, removed_count: 0, edited_count: 1, augmented_count: 0, note: null, saved_by: '누*', saved_at })
const run = (state: TrainingRun['state'], deploy: Partial<TrainingRun['deploy']> = {}): TrainingRun => ({
  run_no: 1, version_no: 4, version_label: 'judge@0.1.11', release_name: 'R6', state, stage: null, reason: null, pipeline_id: 1, pipeline_url: null, data_hash: null, asked_by: '누*',
  asked_at: '2026-12-29T00:05:00Z', moved_at: '2026-12-29T00:05:00Z', engine_status: null, code_commit: null, mlflow_run_id: null, gate: null, deploy: { state: null, reason: null, url: null, why_not: null, ...deploy }, line: null })

let told: OpsVersions
let training: Training
let calls: string[]
let learned: Pick<LearningTable, 'tables'>
let models: { serving: object; versions: object[] }
let refuse: [number, unknown] | null
beforeEach(() => {
  calls = []
  refuse = null
  models = { serving: { reachable: true, label: '0.1.10' }, versions: [] }
  const table = { table_no: 2, hash: 'ffffffff', version_no: 4 as number | null, row_count: 38105, added_count: 2, made_at: '2026-12-29T01:00:00Z' }
  learned = { tables: [table, { ...table, table_no: 1, hash: 'abababab', version_no: null, row_count: 38000 }] }
  told = { current: { engine: null, judge_model: null }, deploying: null, versions: [judge(11, 'passed', 0.139), judge(10, 'promoted', 0.149, { is_current: true, base_version_id: null, created_at: '2026-12-28T00:00:00Z' })] }
  training = { base: { version: '7daac9f5', exam_print: '80dda6fd', before: '2024-01', exam_repos: 412 }, limits: { request_bytes: 900, rows: 9 }, draft: null, erasures: [], versions: [saved(4, '2026-12-29T00:04:00Z')],
    retrain: { ready: true, message: '', versions: [], runs: [run('passed')] } }
  vi.stubGlobal('fetch', async (request: Request) => {
    const path = new URL(request.url).pathname.replace('/api/v1', '')
    const answer = (json: unknown, status = 200) => new Response(JSON.stringify(json), { status, headers: { 'content-type': 'application/json' } })
    if (request.method === 'POST') {
      calls.push(path)
      return refuse ? answer(refuse[1], refuse[0]) : answer({})
    }
    if (path === '/ops/training/table') return answer(learned)
    if (path === '/ops/models') return answer(models)
    return answer(path === '/ops/versions' ? told : path === '/ops/training/runs' ? training.retrain : training)
  })
})
afterEach(() => vi.unstubAllGlobals())

const open = async () => {
  render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}><MemoryRouter><ModelChange /></MemoryRouter></QueryClientProvider>)
  return within(await screen.findByRole('region', { name: '지금 모델과 새 모델' }))
}
const row = (table: Awaited<ReturnType<typeof open>>, name: string) => within(table.getByRole('row', { name: new RegExp(`^${name}`) })).getAllByRole('cell').map((each) => each.textContent)

test('어떤 모델인지 나란히 보이고, 짜임이 바뀌면 바뀐 것에 함께 적는다. 기록이 없으면 지어내지 않는다', async () => {
  const made = (learner: string, features: string[]) => ({ learner, features, encoder: 'E5-small' })
  const known = (id: number, more: object) => ({ engine_version_id: id, label: `0.1.${id}`, hash: `${id}aaaaaa`, release: 'R7', data: null, ...more })
  models.versions = [known(11, { made: made('LightGBM(순서 매기기)', ['가', '나', '다']) }), known(10, { made: made('로지스틱 회귀', ['가', '나']) })]
  const table = await open()
  await vi.waitFor(() => expect(row(table, '판')).toEqual(['0.1.10 (10aaaaaa) · R7', '0.1.11 (11aaaaaa) · R7']))
  expect(row(table, '모델')).toEqual(['로지스틱 회귀 · 피처 2개피처: 가, 나. 글은 E5-small로 임베딩', 'LightGBM(순서 매기기) · 피처 3개피처: 가, 나, 다. 글은 E5-small로 임베딩'])
  expect(table.getByText(/^바뀐 것:/)).toHaveTextContent('바뀐 것: 데이터(더함 1 · 바꿈 1) · 모델의 짜임(로지스틱 회귀 → LightGBM(순서 매기기), 피처 2개 → 3개)')
  expect(table.getByRole('link', { name: /0\.1\.11/ })).toHaveAttribute('href', '/ops/models#v0.1.11')
  expect(table.getByRole('link', { name: /^D6/ })).toHaveAttribute('href', '/ops/training#D6')
})

test('지금 모델과 새 모델이 나란히, 차이와 바뀐 것과 상태가 보인다', async () => {
  const table = await open()
  expect(table.getAllByRole('columnheader').map((each) => each.textContent)).toEqual(['지금 모델', '새 모델'])
  expect(row(table, '판')).toEqual(['0.1.10', '0.1.11'])
  expect(row(table, '모델')).toEqual(['기록 없음', '기록 없음'])
  await vi.waitFor(() => expect(row(table, '데이터')).not.toContain('읽는 중'))
  expect(row(table, '데이터')).toEqual(['바탕 (abababab) · 38,000줄', 'D6 (cccccccc) · 38,105줄'])
  expect(row(table, 'recall@3')).toEqual(['0.851', '0.861 (+0.010)'])
  expect(table.getByText('바뀐 것: 데이터(더함 1 · 바꿈 1)')).toBeVisible()
  expect(table.getByRole('status')).toHaveTextContent('상태: 배포 대기')
})

test('웹의 데이터로 배운 모델을 코드만 바꿔 올린 판도, 서버가 찾아 준 저장 판의 이름으로 보인다', async () => {
  // 이 판에 이어진 학습은 없고, 릴리스에는 합친 해시(abababab)만 있다
  Object.assign(told.versions[0]!, { release: { ...told.versions[0]!.release!, change_kind: 'code' } })
  training.retrain.runs = []
  training.versions = []
  const data = { version_no: 4, hash: 'cccccccc', rows: 38105 }
  models.versions = [{ engine_version_id: 11, label: '0.1.11', data }, { engine_version_id: 10, label: '0.1.10', data }]
  const table = await open()
  await vi.waitFor(() => expect(row(table, '데이터')).toEqual(['D6 (cccccccc) · 38,105줄', 'D6 (cccccccc) · 38,105줄']))
  table.getAllByRole('link', { name: /^D6/ }).forEach((each) => expect(each).toHaveAttribute('href', '/ops/training#D6'))
})

test('게이트를 누르면 칸마다의 결과가 펴진다', async () => {
  Object.assign(told.versions[0]!.gate!, { verdict: 'failed', cells: { recall: 'pass', champion: 'fail' } })
  told.versions[0]!.status = 'failed'
  const table = await open()
  const what = table.getAllByText('현행 판보다 나음')[1]!
  expect(what).not.toBeVisible()
  await userEvent.click(table.getByLabelText('새 모델의 게이트: 탈락'))
  expect(what).toBeVisible()
  expect(what.parentElement).toHaveTextContent('불통과')
})

test.each([
  ['못 잰 칸이 있으면 합격이 아니다', { verdict: 'passed', cells: { recall: 'pass' } }, `못 잰 칸 ${CELLS.judge_model.length - 1}`],
  ['서버가 보류한 판', { verdict: 'held' }, '보류'],
  ['칸이 모두 통과여도 서버가 떨어뜨린 판', { verdict: 'failed' }, '탈락'],
  ['모두 재고 통과한 판', {}, '합격'],
])('게이트의 요약은 서버의 판정이다: %s', async (_, gate, text) => {
  Object.assign(told.versions[0]!.gate!, gate)
  expect((await open()).getByLabelText(`새 모델의 게이트: ${text}`)).toBeVisible()
})

test('[배포]는 전과 뒤의 점수를 보이고 한 번 더 누른 뒤에만 보낸다', async () => {
  const table = await open()
  await userEvent.click(table.getByRole('button', { name: '배포' }))
  expect(table.getByText('recall@3이 0.851에서 0.861로 바뀝니다. 판 0.1.10 → 0.1.11')).toBeVisible()
  expect(calls).toEqual([])
  await userEvent.click(table.getByRole('button', { name: '배포 확정' }))
  expect(calls).toEqual(['/ops/versions/11/promote'])
})

test.each([
  ['배포를 이미 누름', () => { training.retrain.runs = [run('passed', { state: 'running' })] }, '배포 중', '배포하는 중입니다'],
  ['다른 판의 배포가 도는 중', () => { training.retrain.runs = [{ ...run('passed', { state: 'called' }), version_label: 'judge@0.1.9' }]; training.versions = [] }, '배포 대기', '배포나 되돌리기가 진행 중입니다'],
  ['저장소의 앞 판이 배포를 기다림', () => { told.waiting = [9]; training.retrain.runs = []; training.versions = [] }, '배포 대기', '배포나 되돌리기가 진행 중입니다'],
  ['저장소의 이 판이 배포를 기다림', () => { told.waiting = [11]; training.retrain.runs = []; training.versions = [] }, '배포 중', '배포하는 중입니다'],
  ['저장소의 이 판을 눌렀지만 실패로 끝남', () => { told.versions[0]!.release!.promote_requested = true; training.retrain.runs = []; training.versions = [] }, '배포 대기', 'GitLab에서 배포 작업을 다시 돌려야 합니다'],
  ['탈락', () => { told.versions[0]!.status = 'failed' }, '탈락', '게이트를 지난 뒤에 배포할 수 있습니다'],
  ['학습 중', () => { told.versions.shift(); training.retrain.runs = [run('running')] }, '학습 중', '게이트를 지난 뒤에 배포할 수 있습니다'],
  ['저장만 함', () => { told.versions.shift(); training.retrain.runs = [] }, '저장됨', '게이트를 지난 뒤에 배포할 수 있습니다'],
  ['지워 달라는 요청이 옴', () => { training.retrain.runs = [run('passed', { why_not: '지워 달라는 요청이 왔습니다' })] }, '배포 대기', '지워 달라는 요청이 왔습니다'],
])('%s: 단추가 잠기고 누르지 못한다', async (_, change, state, why) => {
  change()
  const table = await open()
  expect(table.getByRole('status')).toHaveTextContent(`상태: ${state}`)
  const button = table.getByRole('button', { name: '배포' })
  expect(button).toHaveAccessibleDescription(why)
  await userEvent.click(button)
  expect(calls).toEqual([])
})

test('서버의 게이트가 거절하면 그 까닭이 보인다', async () => {
  refuse = [409, { gate_id: 'G8', message: '재지 못한 관문이 있습니다', release_subject: '서비스 운영자', next_actions: [] }]
  const table = await open()
  await userEvent.click(table.getByRole('button', { name: '배포' }))
  await userEvent.click(table.getByRole('button', { name: '배포 확정' }))
  expect(await table.findByRole('alert')).toHaveTextContent('재지 못한 관문이 있습니다')
})

test('배포를 마치면 앞 모델과 나란히 서비스 중으로 남는다', async () => {
  told.versions = [judge(11, 'promoted', 0.139, { is_current: true }), judge(10, 'promoted', 0.149)]
  training.retrain.runs = [run('passed', { state: 'done' })]
  const table = await open()
  expect(table.getAllByRole('columnheader')[0]).toHaveTextContent('앞 모델')
  expect(row(table, '판')).toEqual(['0.1.10', '0.1.11'])
  expect(table.getByRole('status')).toHaveTextContent('상태: 서비스 중')
})

test('현행 판이 바뀐 뒤 확인하는 동안은 아직 배포 중이다', () => {
  const versions = [judge(11, 'promoted', 0.139, { is_current: true }), judge(10, 'promoted', 0.149)]
  const { before, next } = pairOf({ ...told, versions, deploying: { version_id: 11, step: 'deploying' } }, [], [])
  expect([before?.version?.engine_version_id, next?.state]).toEqual([10, '배포 중'])
})

test('상태 말은 여섯 밖으로 나오지 않는다', () => {
  const statuses: VersionStatus[] = ['scored', 'held', 'failed', 'passed', 'awaiting_approval', 'promoted', 'stopped', 'rolled_back', 'aborted']
  const states: TrainingRun['state'][] = ['asked', 'called', 'running', 'passed', 'failed', 'lost']
  const deploys: TrainingRun['deploy']['state'][] = [null, 'asked', 'called', 'running', 'done', 'failed', 'lost']
  const runs = [null, ...states.flatMap((state) => deploys.map((deploy) => run(state, { state: deploy })))]
  const seen = new Set<string>()
  for (const version of [null, ...statuses.map((status) => judge(11, status, 0.1))]) {
    for (const one of runs) for (const deploying of [null, { version_id: 11 }, { version_id: 11, step: 'rolling_back' }, { version_id: 9 }]) for (const waiting of [false, true]) seen.add(stateOf(version, one, deploying, waiting).state)
  }
  expect([...seen].sort()).toEqual([...MODEL_STATES].sort())
})

test('표가 없는 데이터는 줄 수를 지어내지 않는다', async () => {
  learned = { tables: [] }
  expect(row(await open(), '데이터')).toEqual(['바탕 (abababab)', 'D6 (cccccccc)'])
})

/** 저장한 데이터의 학습이 게이트 앞에서 멈춤 */
const stopped = (why_not: string | null) => {
  told.versions = [told.versions[1]!]
  training.retrain = { ready: true, message: '', runs: [{ ...run('failed'), reason: '자료를 받지 못함' }], versions: [{ version_no: 4, why_not }] }
}

test('실패한 학습을 이 화면에서 다시 돌린다', async () => {
  stopped(null)
  const table = await open()
  expect(table.getByRole('status')).toHaveTextContent('상태: 탈락')
  await userEvent.click(table.getByRole('button', { name: 'D6 다시 학습' }))
  expect(calls).toEqual(['/ops/training/versions/4/retrain'])
})

test('저장만 되고 배우지 않은 데이터도 학습을 부를 수 있다', async () => {
  stopped(null)
  training.retrain.runs = []
  const table = await open()
  expect(table.getByRole('status')).toHaveTextContent('상태: 저장됨')
  await userEvent.click(table.getByRole('button', { name: 'D6 다시 학습' }))
  expect(calls).toEqual(['/ops/training/versions/4/retrain'])
})

test('다시 돌릴 수 없으면 서버의 까닭을 보이고, 거절되면 그 글을 보인다', async () => {
  stopped('학습하는 중입니다. 끝난 뒤에 누를 수 있습니다.')
  const table = await open()
  const again = table.getByRole('button', { name: 'D6 다시 학습' })
  expect(again).toHaveAccessibleDescription('학습하는 중입니다. 끝난 뒤에 누를 수 있습니다.')
  await userEvent.click(again)
  expect(calls).toEqual([])
})

test('배포를 기다리는 새 모델에는 다시 학습이 없고, 학습의 기록은 접혀 있다', async () => {
  const table = await open()
  expect(table.queryByRole('button', { name: /다시 학습/ })).toBeNull()
  expect(screen.getByText('학습의 기록')).toBeVisible()
  const list = screen.getByRole('region', { name: '학습의 기록', hidden: true })
  expect(list).not.toBeVisible()
  await userEvent.click(screen.getByText('학습의 기록'))
  expect(within(list).getByText('R6')).toBeVisible() // 릴리스 이름, 도는 걸음, GitLab 으로 가는 길
})
