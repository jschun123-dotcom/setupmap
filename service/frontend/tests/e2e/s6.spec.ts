import { expect, test } from '@playwright/test'
import type { AccessRequest, Overlay, PolicyChange } from '../../src/api/types'
import { fakeServer, user } from './fake'

const G7 = '볼 권한이 없거나 보관 기간이 지난 서가가 있습니다'
const member = { ...user, orgs: [{ org_id: 5, member_role: 'member' as const }] }
const admin = { ...user, orgs: [{ org_id: 5, member_role: 'admin' as const }] }
const cells = (...states: Overlay['slots'][number]['cells'][number]['state'][]) => states.map((state, index) => ({ owner_id: index + 1, state, chosen_count: state === 'chosen' ? 1 : null }))
const overlay = (): Overlay => ({
  targets: [{ case_id: 7, title: '내 조사', into: 'shelf' }, { case_id: 9, title: '고치는 셋업', into: 'setup' }],
  members: [{ owner_id: 1, name: '김**' }, { owner_id: 2, name: '박**' }],
  slots: [
    { slot_id: 1, slot_name: '데이터', cells: cells('chosen', 'hidden'), parts: [{ candidate_id: 11, name: '위성 자료', owner_id: 1 }] },
    { slot_id: 2, slot_name: '라이선스', cells: cells('empty', 'hidden'), parts: [] },
    { slot_id: 3, slot_name: '비AI 해결책', cells: cells('empty', 'empty'), parts: [{ candidate_id: 12, name: '표 계산', owner_id: 1 }] },
  ],
})

test('Q16: 가려진 자리는 맡기기가 잠기고, 빈 자리 하나만 맡겨 범위안으로 간다', async ({ page }) => {
  const calls = await fakeServer(page, member, {
    'GET /orgs/5/overlay': () => [200, overlay()], 'POST /orgs/5/access-requests': () => [201, {}],
    'POST /orgs/5/gaps': () => [201, { case_id: 8 }], 'POST /orgs/5/reuse': ({ body }) => [201, { reuse_id: 1, case_id: body.case_id, into: body.case_id === 7 ? 'shelf' : 'setup', setup_id: body.case_id === 7 ? null : 4 }],
    'GET /cases/8': () => [200, { case_id: 8, status: 'scope_pending', rail: {} }], 'GET /cases/8/scope': () => [200, { version_no: 1, status: 'draft', items: [] }],
  })
  await page.goto('/orgs/5/overlay')
  await expect(page.getByRole('row', { name: /^데이터/ }).getByRole('cell')).toHaveText(['조사함', '가려짐', '조사됨', '고르기'])
  await expect(page.getByRole('row', { name: /^라이선스/ }).getByRole('cell')).toHaveText(['빈 곳', '가려짐', '가려진 서가 있음', '고르기'])
  await expect(page.getByRole('row', { name: /^비AI/ }).getByRole('cell')).toHaveText(['빈 곳', '빈 곳', '빈 곳', '고르기'])

  const hand = page.getByRole('button', { name: '이 자리만 조사 맡기기' })
  await page.getByRole('button', { name: '라이선스 고르기' }).click()
  await expect(hand).toHaveAccessibleDescription(G7)
  const block = page.getByRole('region', { name: G7 })
  await expect(block).toContainText('서가의 주인')
  await expect(block.getByRole('button')).toHaveText(['박** 서가 열람 요청 보내기'])
  await block.getByRole('button').click()
  await expect(block).toContainText('요청 보냄: 박**')
  await expect(block.getByRole('button')).toHaveCount(0)

  await page.getByRole('button', { name: '데이터 고르기' }).click()
  await expect(hand).toHaveCount(0)
  await page.getByRole('button', { name: '비AI 해결책 고르기' }).click()
  await page.getByRole('button', { name: '표 계산 부품만 가져다 쓰기' }).click()
  await expect(page.getByRole('link', { name: '서가에서 보기' })).toHaveAttribute('href', '/cases/7/shelf')
  await hand.click()
  await expect(page).toHaveURL(/\/cases\/8\/scope$/)
  expect(calls.filter((each) => each.key.startsWith('POST'))).toEqual([
    { key: 'POST /orgs/5/access-requests', body: { owner_id: 2 } }, { key: 'POST /orgs/5/reuse', body: { slot_id: 3, candidate_id: 12, case_id: 7 } }, { key: 'POST /orgs/5/gaps', body: { slot_id: 3 } },
  ])
})

test('빈 곳이 없으면 맡기기 없이 부품만 가져다 쓴다', async ({ page }) => {
  const data = overlay()
  data.slots = data.slots.slice(0, 1)
  await fakeServer(page, member, { 'GET /orgs/5/overlay': () => [200, data], 'POST /orgs/5/reuse': ({ body }) => [201, { reuse_id: 1, case_id: body.case_id, into: body.case_id === 7 ? 'shelf' : 'setup', setup_id: body.case_id === 7 ? null : 4 }] })
  await page.goto('/orgs/5/overlay')
  await page.getByRole('button', { name: '데이터 고르기' }).click()
  await expect(page.getByRole('button', { name: '이 자리만 조사 맡기기' })).toHaveCount(0)
  await page.getByRole('button', { name: '위성 자료 부품만 가져다 쓰기' }).click()
  await expect(page.getByRole('link', { name: '서가에서 보기' })).toBeVisible()
  await page.getByLabel('가져갈 내 조사').selectOption('고치는 셋업 (셋업에 넣기)')
  await page.getByRole('button', { name: '위성 자료 부품만 가져다 쓰기' }).click()
  await expect(page.getByRole('link', { name: '셋업에서 보기' })).toHaveAttribute('href', '/cases/9/setup/4')
  data.targets = []
  await page.reload()
  await page.getByRole('button', { name: '데이터 고르기' }).click()
  await expect(page.getByRole('button', { name: '위성 자료 부품만 가져다 쓰기' })).toHaveAccessibleDescription('가져갈 내 조사가 없습니다')
  await expect(page.getByRole('link', { name: '새 조사 시작' })).toBeVisible()
})

test('조직 관리자: 정책 저장과 이력, 열람 요청 허용·거절', async ({ page }) => {
  const history: PolicyChange[] = [{ hist_id: 1, target_kind: 'shelf', before_viewer: null, before_retention: null, after_viewer: 'org', after_retention: null, changed_by_name: '김**', changed_at: '2026-12-20T00:00:00Z' }]
  const requests: AccessRequest[] = [1, 2].map((request_id) => ({ request_id, requester_name: `이${request_id}`, owner_name: '김**', status: 'pending', requested_at: '2026-12-21T00:00:00Z', can_grant: true, can_reject: true }))
  const policy = (kind: 'shelf' | 'env_card') => { const last = history.filter((each) => each.target_kind === kind).at(-1); return { target_kind: kind, viewer_scope: last?.after_viewer ?? null, retention_days: last?.after_retention ?? null } }
  const calls = await fakeServer(page, admin, {
    'GET /orgs/5/policies': () => [200, [policy('shelf'), policy('env_card')]],
    'GET /orgs/5/policies/history': () => [200, history], 'GET /orgs/5/access-requests': () => [200, requests],
    'PUT /orgs/5/policies/:kind': ({ params, body }) => {
      history.push({ hist_id: 2, target_kind: params[0] as 'shelf', before_viewer: 'org', before_retention: null, after_viewer: body.viewer_scope, after_retention: body.retention_days, changed_by_name: '김**', changed_at: '2026-12-22T00:00:00Z' })
      return [200, {}]
    },
    'POST /orgs/5/access-requests/:id': ({ params, body }) => { Object.assign(requests[Number(params[0]) - 1]!, { status: body.decision, decided_at: '2026-12-22T00:00:00Z' }); return [200, {}] },
  })
  await page.goto('/orgs/5/admin')
  const shelf = page.getByRole('form', { name: '구성원 서가 정책' })
  const save = shelf.getByRole('button', { name: '정책 저장' })
  await expect(shelf.getByText('자료 없음 - 확인 필요')).toHaveCount(1)
  await expect(page.getByRole('form', { name: '내 도구 정책' }).getByText('자료 없음 - 확인 필요')).toHaveCount(2)
  await expect(save).toHaveAccessibleDescription('바뀐 값이 없습니다')
  await shelf.getByLabel('보관 기간').fill('0')
  await expect(save).toHaveAccessibleDescription('보관 기간은 1 이상의 날수입니다')
  await shelf.getByLabel('본인만').check()
  await shelf.getByLabel('보관 기간').fill('30')
  await save.click()
  await page.getByText('정책 변경 이력 2').click()
  await expect(page.getByText('볼 수 있는 사람 조직 전체 → 본인만, 보관 기간 정하지 않음 → 30일')).toBeVisible()
  await expect(shelf.getByLabel('본인만')).toBeChecked()

  await page.getByRole('row', { name: /이1/ }).getByRole('button', { name: '허용' }).click()
  await expect(page.getByRole('row', { name: /이1/ })).toContainText('허용함')
  await page.getByRole('row', { name: /이2/ }).getByRole('button', { name: '거절' }).click()
  await expect(page.getByRole('row', { name: /이2/ })).toContainText('거절함')
  expect(calls.find((each) => each.key.startsWith('PUT'))).toEqual({ key: 'PUT /orgs/5/policies/shelf', body: { viewer_scope: 'self', retention_days: 30 } })
})

test('서가의 주인: 내 서가에 온 요청을 허용하고, 허용한 것을 거둔다 (결정 139)', async ({ page }) => {
  const rows: AccessRequest[] = [
    { request_id: 1, requester_name: '이**', owner_name: '김**', status: 'pending', requested_at: '2026-12-21T00:00:00Z', self_granted: false },
    { request_id: 2, requester_name: '최**', owner_name: '김**', status: 'granted', requested_at: '2026-12-20T00:00:00Z', decided_at: '2026-12-20T01:00:00Z', self_granted: true },
  ]
  const calls = await fakeServer(page, member, {
    'GET /orgs/5/overlay': () => [200, overlay()], 'GET /orgs/5/access-requests/mine': () => [200, rows],
    'POST /orgs/5/access-requests/:id': ({ params, body }) => { Object.assign(rows[Number(params[0]) - 1]!, { status: body.decision, decided_at: '2026-12-22T00:00:00Z', self_granted: false }); return [200, {}] },
  })
  await page.goto('/orgs/5/overlay')
  const box = page.getByRole('region', { name: '내 서가의 열람' })
  const [asked, open] = [box.getByRole('row', { name: /이\*\*/ }), box.getByRole('row', { name: /최\*\*/ })]
  await expect(asked.getByRole('button')).toHaveText(['허용', '거절'])
  await expect(open).toContainText('요청한 관리자가 스스로 허용한 것')
  await asked.getByRole('button', { name: '허용' }).click()
  await expect(asked).toContainText('허용함')
  await open.getByRole('button', { name: '거두기' }).click()
  await expect(open).toContainText('거둠')
  await expect(open.getByRole('button')).toHaveCount(0)
  expect(calls.filter((each) => each.key.startsWith('POST'))).toEqual([
    { key: 'POST /orgs/5/access-requests/1', body: { decision: 'granted' } }, { key: 'POST /orgs/5/access-requests/2', body: { decision: 'revoked' } },
  ])
  expect(calls.filter((each) => each.key === 'GET /orgs/5/overlay')).toHaveLength(1) // 다시 받으면 열람 기록이 는다
})

test('조직 관리자: 남의 서가의 요청에는 허용 단추가 없고, 허용한 것은 거둔다', async ({ page }) => {
  const rows: AccessRequest[] = [
    { request_id: 1, requester_name: '김**', owner_name: '박**', status: 'pending', requested_at: '2026-12-21T00:00:00Z', can_grant: false, can_reject: true },
    { request_id: 2, requester_name: '이**', owner_name: '최**', status: 'granted', requested_at: '2026-12-20T00:00:00Z', decided_at: '2026-12-20T01:00:00Z', can_grant: false, can_reject: false },
    { request_id: 3, requester_name: '정**', owner_name: '한**', status: 'pending', requested_at: '2026-12-19T00:00:00Z', can_grant: false, can_reject: false },
  ]
  const calls = await fakeServer(page, admin, {
    'GET /orgs/5/policies': () => [200, []], 'GET /orgs/5/policies/history': () => [200, []], 'GET /orgs/5/access-requests': () => [200, rows],
    'POST /orgs/5/access-requests/:id': ({ params, body }) => { rows[Number(params[0]) - 1]!.status = body.decision; return [200, {}] },
  })
  await page.goto('/orgs/5/admin')
  const mine = page.getByRole('row', { name: /김\*\*/ })
  await expect(mine.getByRole('button')).toHaveText(['거절'])
  const others = page.getByRole('row', { name: /한\*\*/ })
  await expect(others).toContainText('주인의 답을 기다림')
  await expect(others.getByRole('button')).toHaveCount(0)
  const other = page.getByRole('row', { name: /최\*\*/ })
  await other.getByRole('button', { name: '거두기' }).click()
  await expect(other).toContainText('거둠')
  expect(calls.filter((each) => each.key.startsWith('POST'))).toEqual([{ key: 'POST /orgs/5/access-requests/2', body: { decision: 'revoked' } }])
  const warning = page.getByText('저장하면 지금까지 허용한 열람을 모두 거둡니다.')
  await expect(warning).toHaveCount(0)
  await page.getByRole('form', { name: '구성원 서가 정책' }).getByLabel('본인만').check()
  await expect(warning).toBeVisible()
})

test('구성원은 관리자 화면에, 다른 조직 관리자는 이 조직 화면에 들어갈 수 없다', async ({ page }) => {
  await fakeServer(page, member)
  await page.goto('/orgs/5/admin')
  await expect(page.getByRole('heading', { name: '권한 없음' })).toBeVisible()
  await page.goto('/orgs/6/overlay')
  await expect(page.getByRole('heading', { name: '권한 없음' })).toBeVisible()
})
