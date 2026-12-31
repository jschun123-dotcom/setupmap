import { expect, test } from '@playwright/test'
import type { CaseDetail, LowConfidenceQuestion, Shelf } from '../../src/api/types'
import { fakeServer, user, type Handlers } from './fake'

const shelf = (more: Partial<Shelf> = {}): Shelf => ({
  bundle_version: 1, selection: { status: 'draft', candidate_ids: [] }, ...more,
  items: [
    { candidate_id: 1, name: '가 도구', slot: '도구', generality: 'general', selected: true, has_evidence: true, badge: 'verified', reason: '맞음', is_sample: true },
    { candidate_id: 2, name: '나 도구', slot: '도구', generality: 'domain', selected: false, has_evidence: false, badge: 'unverified', reason: '덜 맞음' },
    { candidate_id: 3, name: '다 자료', slot: '자료', generality: 'domain', selected: false, has_evidence: true, badge: 'verified', reason: '덜 맞음' },
  ],
})
const base = (detail: CaseDetail): Handlers => ({
  'GET /cases/7': () => [200, detail], 'GET /cases/7/concepts': () => [200, []],
  'GET /candidates/:id/trace': () => [200, { field: '우주', query: 'q', site: 's', page_url: 'https://example.org/', reason: '이유' }],
})

test('마우스 없이 서가 줄을 옮기고, 근거를 보고, 골라서 확정한다', async ({ page }) => {
  const detail: CaseDetail = { case_id: 7, status: 'shelf', rail: {} }
  const calls = await fakeServer(page, user, {
    ...base(detail), 'GET /cases/7/shelf': () => [200, shelf()], 'PUT /cases/7/selection': () => [200, {}],
    'POST /cases/7/selection/confirm': () => { detail.status = 'selected'; return [200, {}] },
  })
  await page.goto('/cases/7/shelf')
  const row = (name: string) => page.getByRole('row', { name })
  await expect(row('가 도구')).toBeVisible()
  for (let i = 0; i < 40 && !(await row('가 도구').evaluate((element) => element === document.activeElement)); i++) await page.keyboard.press('Tab')
  await expect(row('가 도구')).toBeFocused()
  await page.keyboard.press('Space')
  await page.keyboard.press('ArrowDown')
  await expect(row('나 도구')).toBeFocused()
  await page.keyboard.press('Space') // 근거가 없어 고를 수 없다
  await page.keyboard.press('ArrowDown')
  await page.keyboard.press('Enter')
  await expect(page.getByRole('dialog', { name: '다 자료' })).toBeVisible()
  await page.keyboard.press('Escape')
  await expect(row('다 자료')).toBeFocused()
  await page.keyboard.press('Space')
  await expect(page.getByText('고른 항목 2개')).toBeVisible()
  const confirm = page.getByRole('button', { name: '선택 확정' })
  for (let i = 0; i < 20 && !(await confirm.evaluate((element) => element === document.activeElement)); i++) await page.keyboard.press('Tab')
  await page.keyboard.press('Enter')
  await expect(page.getByText('선택 확정됨')).toBeVisible()
  expect(calls.filter((each) => each.key.startsWith('PUT')).at(-1)?.body).toEqual({ candidate_ids: [1, 3] })
})

test('범용과 분야 고유로 나눠 봐도 합이 전체와 같고 고른 것이 남으며, 표본을 확인한다', async ({ page }) => {
  let data = shelf({ sample_size: 1 })
  const calls = await fakeServer(page, user, {
    ...base({ case_id: 7, status: 'shelf', rail: {} }), 'GET /cases/7/shelf': () => [200, data], 'PUT /cases/7/selection': () => [200, {}], 'POST /cases/7/samples/:id': ({ body }) => { data.items![0]!.sample_answer = body.answer; return [204] },
  })
  await page.goto('/cases/7/shelf')
  const views = page.getByRole('group', { name: '보기' }).getByRole('button')
  await expect(views).toHaveText(['모두 3', '범용 1', '분야 고유 2'])
  await page.getByLabel('가 도구 선택').check()
  await views.nth(2).click()
  await expect(page.locator('tr[data-candidate]')).toHaveCount(2)
  await expect(page.getByText('고른 항목 1개')).toBeVisible()
  await page.getByRole('button', { name: '가 도구 아님' }).click()
  await expect(page.getByText('답함: 아님')).toBeVisible()
  expect(calls.find((each) => each.key.includes('/samples/'))).toEqual({ key: 'POST /cases/7/samples/1', body: { answer: 'incorrect' } })
  await page.reload()
  await expect(page.getByText('답함: 아님')).toBeVisible()
  data = shelf({ sample_size: null })
  await page.reload()
  await expect(page.getByRole('region', { name: '표본 확인' })).toHaveCount(0)
})

test('순서도 수와 재수집 요청: 직접 푸는 단추가 없고 보내면 요청 보냄이 된다', async ({ page }) => {
  const calls = await fakeServer(page, user, {
    ...base({ case_id: 7, status: 'shelf', rail: {} }), 'GET /cases/7/flow': () => [200, { collected: 44, discarded: 20, not_selected: 9, selected: 15, reopened: 2, sources: [], items: [{ candidate_id: 1, name: '가', slot: '데이터', badge: 'unverified', outcome: 'waiting', source_no: null }] }],
    'GET /cases/7/proof': () => [200, { seen: 1, unseen: [{ event_id: 4, site: 'a.example.org', reason: 'robots' }] }], 'POST /unseen/4/recrawl-request': () => [202, {}],
  })
  await page.goto('/cases/7/shelf?tab=flow')
  for (const [name, value] of [['들어옴', '44'], ['버림', '20'], ['고르지 않음', '9'], ['골라짐', '15'], ['다시 엶', '2']] as const) await expect(page.getByTestId(name)).toHaveText(value)
  await page.getByRole('link', { name: '숫자 증명' }).click()
  const unseen = page.getByRole('region', { name: '못 본 곳' })
  await expect(unseen.getByRole('button', { name: '원문 열기' })).toHaveAccessibleDescription('수집하지 않음 - robots')
  await unseen.getByRole('button', { name: '재수집 요청' }).click()
  await expect(unseen).toContainText('요청 보냄. 푸는 쪽: 수집기')
  expect(calls.some((each) => each.key === 'POST /unseen/4/recrawl-request')).toBe(true)
  await unseen.getByRole('link', { name: '다시 볼 곳으로 지정' }).click()
  await expect(page.getByLabel('추가할 볼 곳')).toHaveValue('a.example.org')
})

test('순서도에서 검색어, 들어온 것, 빠진 이유, 고른 것을 한 줄로 따라간다', async ({ page }) => {
  const item = (candidate_id: number, outcome: string, source_no: number | null, reason?: string, slot = '데이터') => ({ candidate_id, name: `후보 ${candidate_id}`, slot, badge: 'verified', outcome, source_no, reason })
  const source = (source_no: number, text: string, more = {}) => ({ source_no, kind: 'search', text, field: '데이터', site: 'github.com', blocked: [], ...more })
  await fakeServer(page, user, {
    ...base({ case_id: 7, status: 'shelf', rail: {} }),
    'GET /cases/7/flow': () => [200, {
      collected: 8, discarded: 5, not_selected: 1, selected: 2, reopened: 1,
      sources: [source(1, '회의록 자료'), source(2, '할 일 자료', { blocked: [{ site: 'busy.example.org', reason: '요청 속도 제한' }] }), source(3, '문장 도구', { field: '라이브러리' }), source(4, '', { kind: 'reopen', field: '', site: '' })],
      items: [item(1, 'discarded', 1, '몫을 다 씀'), item(2, 'selected', 1, '바로 견줄 수 있음'), item(3, 'not_selected', 1, '말투가 다름'),
        ...[4, 5, 6, 7].map((n) => item(n, 'discarded', 1, '몫을 다 씀')), item(8, 'selected', 3, '설치가 쉬움', '라이브러리'), item(9, 'waiting', 4)],
    }],
    'GET /candidates/:id/trace': () => [200, { query: '회의록 자료', reason: '말투가 다름' }],
  })
  await page.goto('/cases/7/shelf?tab=flow')
  const groups = page.locator('.follow tbody')
  await expect(groups).toHaveCount(4)
  await expect(groups.nth(0).getByRole('rowheader')).toContainText('회의록 자료')
  // 고른 것 먼저, 이유가 같은 다섯은 한 줄
  await expect(groups.nth(0).getByRole('row')).toHaveText([/후보 2.*고름 바로 견줄 수 있음/, /후보 3.*고르지 않음 말투가 다름/, /후보 1후보 4후보 5같은 이유 2개 더.*버림 5 몫을 다 씀/])
  await expect(groups.nth(1)).toContainText('못 본 곳 busy.example.org: 요청 속도 제한')
  await expect(groups.nth(1)).toContainText('새로 들어온 것 없음')
  await expect(groups.nth(3)).toContainText('따로 들어온 것')
  await page.getByRole('button', { name: '후보 3' }).click()
  await expect(page.getByRole('dialog', { name: '후보 3' })).toContainText('말투가 다름')
  await page.keyboard.press('Escape')
  await page.getByLabel('자리').selectOption('라이브러리')
  await expect(groups).toHaveCount(1)
  await expect(groups).toContainText('문장 도구')
})

test('결과 목차가 흐름 차례로 있고 누르면 그 자리로 간다', async ({ page }) => {
  const item = (candidate_id: number, slot: string, flow_stage: 'data' | 'build', selected: boolean) => ({ candidate_id, name: `후보 ${candidate_id}`, slot, flow_stage, selected, generality: 'domain', reason: '이유', badge: 'verified', has_evidence: true })
  await fakeServer(page, user, {
    ...base({ case_id: 7, status: 'shelf', rail: {} }),
    'GET /cases/7/shelf': () => [200, { bundle_version: 1, read_only: false, stale_selection: false, selection: null, items: [item(1, '데이터', 'data', true), item(2, '데이터', 'data', false), item(3, '라이브러리', 'build', true)] }],
  })
  await page.goto('/cases/7/shelf')
  const contents = page.getByRole('navigation', { name: '결과 목차' })
  await expect(contents.getByRole('listitem')).toHaveText(['목표나온 것 없음', '자료데이터 고름 1 / 2', '방법나온 것 없음', '만들기라이브러리 고름 1 / 1', '검증나온 것 없음', '내놓기나온 것 없음'])
  await expect(page.getByRole('rowheader', { name: '만들기 라이브러리' })).toBeVisible()
  await contents.getByRole('link', { name: /라이브러리/ }).click()
  await expect(page.locator('tr:target')).toContainText('라이브러리')
})

test('준비 차례는 고른 것만 먼저 있어야 하는 것부터 보이고, 고르기를 따라 바뀐다', async ({ page }) => {
  const item = (candidate_id: number, name: string, selected: boolean, needs: object[] = []) => ({ candidate_id, name, slot: '데이터', selected, needs, generality: 'domain', reason: '이유', badge: 'verified', has_evidence: true })
  await fakeServer(page, user, {
    ...base({ case_id: 7, status: 'shelf', rail: {} }), 'PUT /cases/7/selection': () => [200, {}],
    'GET /cases/7/shelf': () => [200, {
      bundle_version: 1, read_only: false, stale_selection: false, selection: null, prepare: [2, 1, 3],
      items: [item(1, '학습 방법', true, [{ needs_candidate_id: 2, name: '회의록 자료', why: '배울 것이 있어야 함' }]), item(2, '회의록 자료', true, [{ needs_candidate_id: null, name: '자료 신청 계정', why: '신청해야 받음' }]), item(3, '안 고른 것', false)],
    }],
  })
  await page.goto('/cases/7/shelf')
  const prepare = page.getByRole('region', { name: '준비 차례' })
  await expect(prepare.getByRole('listitem')).toHaveText(['회의록 자료먼저 자료 신청 계정 (직접 준비) 신청해야 받음', '학습 방법먼저 회의록 자료 배울 것이 있어야 함'])
  await page.getByLabel('회의록 자료 선택').uncheck()
  await expect(prepare.getByRole('listitem')).toHaveText(['학습 방법먼저 회의록 자료 고르지 않음 배울 것이 있어야 함'])
})

test('확신이 낮은 후보에 답하고, 방법론 화면에서 모델이 적은 틀을 펼쳐 본다', async ({ page }) => {
  const questions: LowConfidenceQuestion[] = [{ candidate_id: 1, name: '가 도구', purpose: '궤도 계산' }, { candidate_id: 2, name: '나 도구' }]
  const calls = await fakeServer(page, user, {
    ...base({ case_id: 7, status: 'researching', rail: {}, progress: { collected: 3, unseen: 0 } }), 'GET /cases/7/questions': () => [200, questions],
    'POST /cases/7/questions/:id': ({ params }) => { questions.splice(questions.findIndex((each) => each.candidate_id === Number(params[0])), 1); return [204] },
    'GET /cases/7/method-template': () => [200, { method_name: 'DDBM', spec_weight: '무겁게', verify_weight: '가볍게', cells: [{ cell_name: '목표', instruction: '지시', record_field: '기록', check_rule: '검사함', measure: '잼' }] }],
  })
  await page.goto('/cases/7/progress')
  const first = page.getByRole('group', { name: '가 도구' })
  await expect(first.getByRole('button')).toHaveText(['쓸모 있음', '무관', '모름'])
  await first.getByRole('button', { name: '무관' }).click()
  await expect(first).toHaveCount(0)
  await expect(page.getByRole('group', { name: '나 도구' })).toBeVisible()
  expect(calls.find((each) => each.key.startsWith('POST'))).toEqual({ key: 'POST /cases/7/questions/1', body: { answer: 'irrelevant' } })
  await page.getByRole('link', { name: '방법론 추천 보기' }).click()
  await page.getByText('조사 때 모델이 이 구상에 맞춰 적은 틀').click()
  await expect(page.getByRole('row', { name: /목표/ }).getByRole('cell')).toHaveText(['지시', '기록', '검사함', '잼'])
})
