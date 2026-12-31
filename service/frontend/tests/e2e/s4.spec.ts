import { expect, test } from '@playwright/test'
import type { CaseDetail, Shelf } from '../../src/api/types'
import type { components } from '../../src/api/schema'
import { fakeServer, user, type Handlers } from './fake'

const G1 = '바뀐 범위안을 확인해야 추가 조사를 시작합니다'

function server() {
  const detail: CaseDetail = { case_id: 7, status: 'selected', rail: { shelf: { state: '선택 확정' } } }
  const kept = { item_no: 1, slot: '데이터', flow_stage: 'data' as const, included: true, site_name: '열린 자료', reason: 'v1과 같음' }
  let plan: components['schemas']['ScopePlan'] = { version_no: 1, status: 'fixed', items: [kept] }
  const shelf: Shelf = { bundle_version: 1, read_only: false, stale_selection: false, selection: { status: 'confirmed', candidate_ids: [1] },
    items: [{ candidate_id: 1, name: '자료 B', slot: '데이터', selected: true, has_evidence: true, badge: 'verified', reason: '맞음' }] }
  const handlers: Handlers = {
    'GET /cases/7': () => [200, detail], 'GET /cases/7/scope': () => [200, plan], 'GET /cases/7/shelf': () => [200, shelf],
    'POST /cases/7/extra-scope': ({ body }) => {
      detail.status = 'extra_scope_pending'
      plan = { version_no: 2, status: 'draft', items: [kept, { item_no: 2, slot: '데이터', flow_stage: 'data', included: true, site_name: body.targets[0], reason: '사용자 지정' }], diff: [{ item_no: 1, change: 'kept' }, { item_no: 2, change: 'added' }] }
      return [201, {}]
    },
    'POST /cases/7/extra-scope/cancel': () => { detail.status = 'selected'; plan = { version_no: 1, status: 'fixed', items: [kept] }; return [200, {}] },
    'POST /cases/7/extra-scope/approve': () => { detail.status = 'extra_researching'; plan.status = 'fixed'; shelf.read_only = true; return [200, {}] },
  }
  return { detail, shelf, handlers }
}

test('Q8: 확정한 뒤 볼 곳 추가 → 취소 → 추가 → 확인 → 읽기 전용 → 옛 판 표시와 다시 확정', async ({ page }) => {
  const { detail, shelf, handlers } = server()
  const calls = await fakeServer(page, user, handlers)
  await page.clock.install()
  await page.goto('/cases/7/shelf')
  await expect(page.getByText('선택 확정됨')).toBeVisible()
  const add = async () => {
    await page.getByRole('button', { name: '볼 곳 추가' }).click()
    await page.getByLabel('추가할 볼 곳').fill('농업 실험 저장소\n\n')
    await page.getByRole('button', { name: '바뀐 범위안 보기' }).click()
  }
  await add()
  const block = page.getByRole('region', { name: G1 })
  const start = page.getByRole('button', { name: '추가 조사 시작' })
  await expect(page.locator('tr[data-change]')).toHaveText([/유지열린 자료/, /추가농업 실험 저장소사용자 지정/])
  await expect(page.getByText('추가분만 조사 - 처음부터 다시 하지 않음')).toBeVisible()
  await expect(start).toHaveAccessibleDescription(G1)

  await block.getByRole('button', { name: '취소 - 기존 서가로' }).click()
  await expect(page).toHaveURL(/\/shelf$/)
  await expect(page.getByText('선택 확정됨')).toBeVisible()
  expect(calls.some((each) => each.key.endsWith('/approve'))).toBe(false)

  await add()
  await block.getByRole('button', { name: '바뀐 범위안 확인' }).click()
  await expect(block).toHaveCount(0)
  await start.click()
  await expect(page).toHaveURL(/\/shelf$/)
  await expect(page.locator('.hold')).toHaveText('추가 조사가 끝날 때까지 서가를 바꾸지 않습니다')
  await page.getByLabel('자료 B 선택').click({ force: true })
  await expect(page.getByLabel('자료 B 선택')).toBeChecked()

  Object.assign(detail, { status: 'shelf' })
  Object.assign(shelf, { bundle_version: 2, read_only: false, stale_selection: true })
  shelf.items!.push({ candidate_id: 2, name: '실험 자료 E', slot: '데이터', selected: false, has_evidence: true, badge: 'verified', reason: '덜 맞음', is_extra: true })
  await page.clock.fastForward(5_000)
  await expect(page.getByText('옛 판 - 바뀐 자리 1')).toBeVisible()
  await expect(page.getByRole('row', { name: /실험 자료 E/ })).toContainText('추가분')
  await expect(page.getByRole('button', { name: '셋업 구성' })).toHaveCount(0)
  await expect(page.getByRole('button', { name: '선택 확정' })).not.toHaveAttribute('aria-disabled')
  expect(calls.filter((each) => each.key === 'POST /cases/7/extra-scope').map((each) => each.body)).toEqual([{ targets: ['농업 실험 저장소'] }, { targets: ['농업 실험 저장소'] }])
})
