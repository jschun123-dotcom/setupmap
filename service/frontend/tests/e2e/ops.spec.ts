import { expect, test } from '@playwright/test'
import type { Approval, EngineVersion, JudgeAnswers, OpsVersions } from '../../src/api/types'
import { blockedOf, fakeServer, operator, user } from './fake'

const version = (id: number, status: EngineVersion['status'], more: Partial<EngineVersion> = {}): EngineVersion => ({
  engine_version_id: id, is_current: false, kind: 'judge_model', version_label: `judge@${id}`, status, blocked: blockedOf(status), created_at: '2026-12-22T00:00:00Z', ...more,
})

test('통과한 판만 승격이 열리고, 멈춤은 모든 판에서 열려 있다', async ({ page }) => {
  const state: OpsVersions = {
    current: { engine: null, judge_model: null },
    versions: [version(1, 'promoted', { is_current: true }), version(2, 'held'), version(3, 'awaiting_approval', { irreversible: true }), version(4, 'failed'), version(5, 'passed', { promote_at: '2026-12-22T00:10:00Z' })],
  }
  const setCurrent = (id: number) => state.versions.forEach((each) => { each.is_current = each.engine_version_id === id })
  const calls = await fakeServer(page, operator, {
    'GET /ops/versions': () => [200, state],
    'POST /ops/versions/:id/:action': ({ params: [id, action] }) => {
      if (action === 'promote') setCurrent(Number(id))
      if (action === 'stop') state.versions.find((each) => each.engine_version_id === Number(id))!.status = 'stopped'
      if (action === 'rollback') setCurrent(1)
      return [200, {}]
    },
  })
  await page.goto('/ops')
  const promote = (id: number) => page.getByRole('button', { name: `judge@${id} 승격 진행` })
  for (const [id, reason] of [[1, '지금 쓰는 판입니다'], [2, '재지 못한 관문이 있어 승격을 보류합니다'], [3, '되돌릴 수 없는 일은 운영자 승인 뒤에만 진행합니다'], [4, '관문을 통과하지 못해 배포하지 않았습니다 - 현행 판 유지']] as const) {
    await expect(promote(id)).toHaveAttribute('aria-disabled', 'true')
    await expect(promote(id)).toHaveAccessibleDescription(reason)
  }
  await expect(page.getByText('에 저절로 올라감')).toHaveCount(1)
  await expect(page.getByRole('row', { name: /judge@5/ })).toContainText(/\d{1,2}:10.*에 저절로 올라감/)
  for (const id of [1, 2, 3, 4, 5]) await expect(page.getByRole('button', { name: `judge@${id} 승격 멈춤` })).not.toHaveAttribute('aria-disabled')

  const current = page.getByRole('region', { name: '판정 모델' }).locator('.ver')
  await promote(5).click()
  expect(calls.filter((each) => each.key.startsWith('POST'))).toEqual([])
  await page.getByRole('button', { name: '승격 진행 확정' }).click()
  await expect(current).toHaveText(/judge@5/)

  await page.getByRole('button', { name: 'judge@2 승격 멈춤' }).click()
  await page.getByLabel('이유').fill('자료 다시 봄')
  await page.getByRole('button', { name: '승격 멈춤 확정' }).click()
  await expect(page.getByRole('row', { name: /judge@2/ })).toContainText('멈춤')
  await expect(current).toHaveText(/judge@5/)

  await page.getByRole('button', { name: '이전 판으로 되돌리기' }).click()
  await page.getByRole('button', { name: '되돌리기 확정' }).click()
  await expect(current).toHaveText(/judge@1/)
  expect(calls.filter((each) => each.key.startsWith('POST'))).toEqual([
    { key: 'POST /ops/versions/5/promote', body: {} },
    { key: 'POST /ops/versions/2/stop', body: { reason: '자료 다시 봄' } },
    { key: 'POST /ops/versions/5/rollback', body: {} },
  ])
})

test('승인 대기: 승인과 거절이 따로 있고 한 번 더 물은 뒤 보낸다', async ({ page }) => {
  const rows: Approval[] = [
    { approval_id: 1, target_kind: 'engine_version', engine_version_id: 3, case_id: null, version_label: 'judge@3', status: 'pending', requested_at: '2026-12-20T06:10:00Z' },
    { approval_id: 2, target_kind: 'research_case', engine_version_id: null, case_id: 9, status: 'pending', requested_at: '2026-12-21T01:06:00Z' },
  ]
  const calls = await fakeServer(page, operator, {
    'GET /ops/approvals': () => [200, rows],
    'POST /ops/approvals/:id': ({ params, body }) => {
      rows.find((row) => row.approval_id === Number(params[0]))!.status = body.decision
      return [200, {}]
    },
  })
  await page.goto('/ops/approvals')
  const first = page.getByRole('region', { name: '판 승격 judge@3' })
  await first.getByRole('button', { name: '승인' }).click()
  await first.getByRole('button', { name: '승인 확정' }).click()
  await expect(page.getByText('판 승격 judge@3: 승인함')).toBeVisible()
  const second = page.getByRole('region', { name: '조사 건 9번' })
  await second.getByRole('button', { name: '거절' }).click()
  await second.getByRole('button', { name: '거절 확정' }).click()
  await expect(page.getByText('기다리는 승인이 없습니다.')).toBeVisible()
  expect(calls.filter((each) => each.key.startsWith('POST')).map((each) => [each.key, each.body])).toEqual([
    ['POST /ops/approvals/1', { decision: 'approved' }], ['POST /ops/approvals/2', { decision: 'rejected' }],
  ])
})

test('설정: 빈 값은 자료 없음으로 보이고, 숫자가 아니면 잠기고, 바꾼 것만 보낸다', async ({ page }) => {
  const saved: Record<string, string | null> = { 'trial.max_concurrent': null, 'trial.expire_seconds': '600', 'trial.cpu': null, 'trial.memory': null, 'crawl.min_interval_ms': '1000' }
  const calls = await fakeServer(page, operator, {
    'GET /admin/settings': () => [200, saved],
    'PUT /admin/settings': ({ body }) => { Object.assign(saved, body); return [200, saved] },
  })
  await page.goto('/ops/settings')
  const trial = page.getByRole('region', { name: '체험 제한값' })
  await expect(trial.getByText('자료 없음 - 확인 필요')).toHaveCount(3)
  const save = page.getByRole('button', { name: '설정 저장' })
  await expect(save).toHaveAccessibleDescription('바뀐 값이 없습니다')
  await trial.getByLabel('동시에 띄우는 수').fill('둘')
  await expect(save).toHaveAccessibleDescription('숫자만 넣을 수 있습니다')
  await trial.getByLabel('동시에 띄우는 수').fill('2')
  await page.getByLabel('같은 사이트에 다시 묻는 간격').fill('')
  await save.click()
  await expect(trial.getByText('자료 없음 - 확인 필요')).toHaveCount(2)
  expect(calls.find((each) => each.key === 'PUT /admin/settings')?.body).toEqual({ 'trial.max_concurrent': '2', 'crawl.min_interval_ms': null })
})

test('기기 토큰: 수를 보고 많이 묻는 기기를 폐기한다', async ({ page }) => {
  const most_used = [{ device_id: 7, created_at: '2026-12-29T00:00:00Z', used_today: 90, used_total: 120 }]
  const limits = { 'device.per_day': 200, 'device.per_address': 50, 'device.calls_each': 100, 'device.calls_all': 2000 }
  const calls = await fakeServer(page, operator, {
    'GET /admin/settings': () => [200, { 'device.per_day': '200' }],
    'GET /ops/devices': () => [200, { devices: 3, made_today: 1, used_today: 2, calls_today: 95, limits, most_used }],
    'DELETE /ops/devices/7': () => [204],
  })
  await page.goto('/ops/settings')
  await expect(page.getByText('이어진 기기 3대. 오늘 새로 이은 것 1대, 물은 기기 2대, 물은 수 95번(한도 2000번).')).toBeVisible()
  await expect(page.getByLabel('하루에 새로 잇는 기기 수')).toHaveValue('200')
  await page.getByRole('button', { name: '7번 기기 폐기' }).click()
  await page.getByRole('button', { name: '폐기 확정' }).click()
  await expect.poll(() => calls.some((each) => each.key === 'DELETE /ops/devices/7')).toBe(true)
})

test('운영자가 아니면 세 화면 모두 권한 없음이고 운영 자료를 부르지 않는다', async ({ page }) => {
  const calls = await fakeServer(page, { ...user, orgs: [{ org_id: 5, member_role: 'admin' }] })
  for (const url of ['/ops', '/ops/approvals', '/ops/settings']) {
    await page.goto(url)
    await expect(page.getByRole('heading', { name: '권한 없음' })).toBeVisible()
  }
  await expect(page.getByRole('link', { name: '운영 콘솔' })).toHaveCount(0)
  expect(calls.some((each) => /\/(ops|admin)\//.test(each.key))).toBe(false)
})

test('설정: 서버가 단위를 붙여 돌려준 메모리를 틀렸다고 하지 않고, 토큰 상한을 넣을 수 있다', async ({ page }) => {
  const saved: Record<string, string | null> = { 'trial.memory': '512Mi', 'trial.cpu': '500m', 'llm.case_token_max': null }
  const calls = await fakeServer(page, operator, {
    'GET /admin/settings': () => [200, saved], 'PUT /admin/settings': ({ body }) => [200, Object.assign(saved, body)],
  })
  await page.goto('/ops/settings')
  for (const name of ['메모리 한도', 'CPU 한도']) await expect(page.getByLabel(name)).not.toHaveAttribute('aria-invalid')
  await page.getByLabel('조사 한 건의 토큰 상한').fill('200000')
  await page.getByRole('button', { name: '설정 저장' }).click()
  await expect(page.getByText('저장했습니다.')).toBeVisible()
  expect(calls.find((each) => each.key === 'PUT /admin/settings')?.body).toEqual({ 'llm.case_token_max': '200000' })
})

test('부분마다의 값과 경고가 채점표에 보이고, 재지 않은 판에는 표가 없다', async ({ page }) => {
  const row = { part: 'domain' as const, name: 'bio', state: 'warn' as const, questions: 101, groups: 69, recall: 0.399, lo: 0.34, hi: 0.461, champion_recall: 0.445, diff: { mean: -0.046, lo: -0.12, hi: 0.03 } }
  const gate = { reasons: [], cells: { slices: 'pass' as const, rank200: 'pass' as const }, parts: { interval: 0.994, rank200_p95_ms: 549.2, rows: [row, { ...row, part: 'kind' as const, name: 'task', state: 'pass' as const, lo: null, hi: null, diff: null, champion_recall: null }] } }
  const state: OpsVersions = { current: { engine: null, judge_model: null }, versions: [version(1, 'promoted', { is_current: true, gate: { reasons: [], cells: {} } }), version(2, 'passed', { gate })] }
  await fakeServer(page, operator, { 'GET /ops/versions': () => [200, state] })
  await page.goto('/ops')
  await page.getByText('judge@2 채점표').click()
  const parts = page.getByRole('table', { name: 'judge@2 부분마다의 값' })
  await expect(parts.getByRole('row', { name: /생명과학/ })).toContainText('-4.6 (-12.0~+3.0)')
  await expect(parts.getByRole('row', { name: /생명과학/ })).toContainText('경고')
  await expect(parts.getByRole('columnheader', { name: 'recall@3(%), 95% 구간' })).toBeVisible()
  await expect(parts.getByRole('row', { name: /생명과학/ }).getByRole('cell').nth(1)).toHaveText('39.9 (34.0~46.1)')
  await expect(parts.getByRole('row', { name: /과제/ }).getByRole('cell').nth(1)).toHaveText('39.9') // 구간을 재지 못한 부분은 값만
  await expect(parts.getByRole('row', { name: /과제/ })).toContainText('없음')
  await expect(page.getByRole('table', { name: 'judge@2 채점표' }).getByRole('row', { name: /후보 200개/ })).toContainText('549ms')
  await page.getByText('judge@1 채점표').click()
  await expect(page.getByRole('table', { name: 'judge@1 부분마다의 값' })).toHaveCount(0)
})

test('이해 재료의 비율은 값과 구간으로 보이고, 이 칸이 생기기 전의 판은 해당 없음이다', async ({ page }) => {
  const engine = (id: number, more: Partial<EngineVersion>) => version(id, 'passed', { kind: 'engine', version_label: `sd@${id}`, ...more })
  const warning = '이해 재료의 비율: 경고, 앞 판보다 -6.3%포인트(95% 구간 -29.5~+17.0, 가릴 수 없음)'
  const state: OpsVersions = { current: { engine: null, judge_model: null }, versions: [
    engine(1, { gate: { reasons: [], cells: { understanding: 'not_applicable' } }, scorecard: { understanding: null } }),
    engine(2, { gate: { reasons: [warning], cells: { understanding: 'pass' } }, scorecard: { understanding: { new: 0.15, base: 0.2125, diff: { mean: -0.0625, lo: -0.295, hi: 0.17 } } } }),
  ] }
  await fakeServer(page, operator, { 'GET /ops/versions': () => [200, state] })
  await page.goto('/ops')
  await expect(page.getByText(warning)).toBeVisible()
  for (const id of [1, 2]) await page.getByText(`sd@${id} 채점표`).click()
  const cell = (id: number) => page.getByRole('table', { name: `sd@${id} 채점표` }).getByRole('row', { name: /이해 재료의 비율/ })
  await expect(cell(2)).toContainText('차이 -6.3%포인트 (95% 구간 -29.5~+17.0)통과')
  await expect(cell(1)).toContainText('해당 없음해당 없음')
})

test('판마다의 답 분포: 비율과 센 수가 보이고, 물은 적이 없는 판은 0이 아니라 값 없음이다', async ({ page }) => {
  const rows: JudgeAnswers[] = [
    { engine_version_id: 3, version_label: 'judge@3', scopes: 0, asked: 0, said: 0, use: 0, said_rate: null, use_rate: null },
    { engine_version_id: 2, version_label: 'judge@2', scopes: 1, asked: 40, said: 0, use: 0, said_rate: 0, use_rate: 0 },
    { engine_version_id: 1, version_label: 'judge@1', scopes: 2, asked: 80, said: 30, use: 10, said_rate: 0.375, use_rate: 0.125 },
  ]
  await fakeServer(page, operator, {
    'GET /ops/versions': () => [200, { current: { engine: null, judge_model: null }, versions: [] }], 'GET /ops/judge-answers': () => [200, rows],
  })
  await page.goto('/ops')
  const cells = (id: number) => page.getByRole('table', { name: '판마다의 답 분포' }).getByRole('row', { name: new RegExp(`judge@${id}`) }).getByRole('cell')
  await expect(cells(1)).toHaveText(['80개', '37.5% (30개)', '12.5% (10개)'])
  await expect(cells(2)).toHaveText(['40개', '0.0% (0개)', '0.0% (0개)'])
  await expect(cells(3)).toHaveText(['0개', '값 없음', '값 없음'])
  await expect(page.getByRole('region', { name: '판마다의 답 분포' })).not.toContainText('확신')
})

test('답 분포를 받지 못해도(이 주소가 없는 옛 서버) 판 목록은 그대로 보인다', async ({ page }) => {
  await fakeServer(page, operator, { 'GET /ops/versions': () => [200, { current: { engine: null, judge_model: null }, versions: [version(1, 'passed')] }] })
  await page.goto('/ops')
  await expect(page.getByRole('region', { name: '판마다의 답 분포' }).getByRole('alert')).toBeVisible()
  await expect(page.getByRole('row', { name: /judge@1/ })).toBeVisible()
})

test('로그인 없이 둘러보는 사람에게는 답 분포를 부르지도 그리지도 않는다', async ({ page }) => {
  const calls = await fakeServer(page, { ...operator, tour: true }, { 'GET /ops/versions': () => [200, { current: { engine: null, judge_model: null }, versions: [] }], 'GET /ops/releases': () => [200, []] })
  await page.goto('/ops')
  await expect(page.getByText('릴리스 기록이 없습니다.')).toBeVisible()
  await expect(page.getByRole('heading', { name: '판마다의 답 분포' })).toHaveCount(0)
  expect(calls.some((each) => each.key === 'GET /ops/judge-answers')).toBe(false)
})
