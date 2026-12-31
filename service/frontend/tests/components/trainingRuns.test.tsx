import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { render, screen, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, beforeEach, expect, test, vi } from 'vitest'
import type { TrainingRetrain, TrainingRun } from '../../src/api/types'
import TrainingRuns from '../../src/pages/ops/TrainingRuns'

let state: TrainingRetrain
let calls: { key: string }[]
let refuse: string | null

beforeEach(() => {
  calls = []
  refuse = null
  vi.stubGlobal('fetch', async (request: Request) => {
    const path = new URL(request.url).pathname.replace('/api/v1', '')
    if (request.method !== 'GET') calls.push({ key: `${request.method} ${path}` })
    const refused = refuse && request.method !== 'GET'
    return new Response(JSON.stringify(refused ? { code: 'conflict', message: refuse } : state), { status: refused ? 409 : 200, headers: { 'content-type': 'application/json' } })
  })
})
afterEach(() => vi.unstubAllGlobals())

const show = () => render(<QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}><TrainingRuns first={state} /></QueryClientProvider>)
const runOf = (more: Partial<TrainingRun> = {}): TrainingRun => ({
  run_no: 1, version_no: 1, version_label: 'judge@0.1.10', release_name: 'R6', state: 'passed', stage: 'record', reason: null, pipeline_id: 7, pipeline_url: 'https://gitlab.example/p/7',
  data_hash: 'ab'.repeat(32), asked_by: 'o**', asked_at: '2026-12-28T00:00:00Z', moved_at: '2026-12-28T00:00:00Z', engine_status: 'passed', code_commit: 'c0', mlflow_run_id: 'run',
  gate: { score: 0.545, lo: 0.51, hi: 0.57, champion: 0.539, p95_ms: 27, leaks: 0, cells: [{ name: 'recall', state: 'pass' }, { name: 'p95', state: 'pass' }] },
  deploy: { state: null, reason: null, url: null, why_not: null }, line: '| R6 | 자료만 |', ...more })
const retrain = (runs: TrainingRun[], why_not: string | null = null) => ({ ready: true, message: '저절로 나가지 않습니다.', runs, versions: [{ version_no: 2, why_not }, { version_no: 1, why_not: null }] })
const again = () => screen.getByRole('button', { name: '다시 학습' })

test('열쇠가 없으면 다시 학습 단추가 그렇다고 알리고 아무것도 보내지 않는다', async () => {
  state = { ready: false, message: '열쇠가 등록되지 않았습니다.', runs: [], versions: [{ version_no: 1, why_not: '열쇠가 등록되지 않았습니다.' }] }
  show()
  expect(again()).toHaveAccessibleDescription('열쇠가 등록되지 않음')
  await userEvent.click(again())
  expect(calls).toEqual([])
})

test('고른 판으로 다시 학습을 부르고, 거절되면 까닭을 보인다', async () => {
  state = retrain([])
  show()
  await userEvent.selectOptions(screen.getByRole('combobox', { name: '학습할 데이터' }), '1')
  refuse = '학습하는 중입니다.'
  await userEvent.click(again())
  expect(calls.map((c) => c.key)).toEqual(['POST /ops/training/versions/1/retrain'])
  expect(await screen.findByRole('alert')).toHaveTextContent('학습하는 중입니다.')
})

test('게이트를 지난 판은 점수를 보이고, 한 번 더 물은 뒤에만 배포한다', async () => {
  state = retrain([runOf()], '게이트를 지나 배포를 기다립니다.')
  show()
  const area = screen.getByRole('region', { name: '학습의 기록' })
  expect(area).toHaveTextContent('recall@3 54.5 (51.0~57.0)')
  expect(area).toHaveTextContent('지금 판 53.9, 누수 0')
  expect(again()).toHaveAccessibleDescription('게이트를 지나 배포를 기다립니다.')
  await userEvent.click(screen.getByRole('button', { name: 'R6 배포' }))
  expect(calls).toEqual([])
  await userEvent.click(screen.getByRole('button', { name: '배포 확정' }))
  expect(calls.map((c) => c.key)).toEqual(['POST /ops/training/runs/1/deploy'])
})

test('멈춘 판은 까닭을 보이고 배포 단추가 없으며, 끝난 배포도 다시 누를 수 없다', async () => {
  state = retrain([
    runOf({ run_no: 3, state: 'failed', reason: '최소 점수보다 낮음', engine_status: 'failed' }),
    runOf({ run_no: 2, engine_status: 'promoted', deploy: { state: 'done', reason: null, url: null, why_not: '배포한 판입니다.' } })])
  show()
  const area = screen.getByRole('region', { name: '학습의 기록' })
  expect(area).toHaveTextContent('최소 점수보다 낮음')
  expect(area).toHaveTextContent('배포함')
  expect(within(area).queryByRole('button', { name: /배포/ })).toBeNull()
})
