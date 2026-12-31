import { expect, test, type Page } from '@playwright/test'
import type { CaseDetail, Shelf } from '../../src/api/types'
import { fakeServer, operator, user, type Handlers } from './fake'

const focused = (page: Page) => page.evaluate(() => {
  const at = document.activeElement
  return at?.getAttribute('aria-label') ?? at?.textContent ?? ''
})
/** Tab 만으로 그 이름의 것까지 간다. 못 가면 실패 */
async function tabTo(page: Page, name: string) {
  for (let n = 0; n < 60; n++) {
    if ((await focused(page)) === name) return
    await page.keyboard.press('Tab')
  }
  throw new Error(`Tab 으로 닿지 않음: ${name}`)
}

test('키보드만으로 서가의 근거를 열어 보고, 고르고, 선택을 확정한다', async ({ page }) => {
  const detail: CaseDetail = { case_id: 7, status: 'shelf', title: '화분', rail: {} }
  const item = (candidate_id: number, name: string, has_evidence = true) => ({ candidate_id, name, slot: '도구', selected: candidate_id === 1, generality: 'general' as const, reason: '이유', badge: 'verified' as const, has_evidence })
  const shelf: Shelf = { bundle_version: 1, read_only: false, stale_selection: false, items: [item(1, '가'), item(2, '나'), item(3, '근거 없음', false)] }
  const calls = await fakeServer(page, user, {
    'GET /cases': () => [200, [{ case_id: 7, title: '화분', status: 'shelf', rail: {}, blocked_gates: [], updated_at: '2026-12-22T00:00:00Z' }]],
    'GET /cases/7': () => [200, detail], 'GET /cases/7/shelf': () => [200, shelf], 'GET /cases/7/concepts': () => [200, []],
    'GET /candidates/2/trace': () => [200, { name: '나', site: 'example.org', page_url: 'https://example.org/2' }],
    'PUT /cases/7/selection': () => [200, {}],
    'POST /cases/7/selection/confirm': () => { detail.status = 'selected'; return [200, {}] },
  })
  await page.goto('/')
  await expect(page.getByRole('link', { name: '화분', exact: true })).toBeVisible()
  await tabTo(page, '화분')
  await page.keyboard.press('Enter')
  await expect(page).toHaveURL(/\/cases\/7\/shelf$/)
  await expect(page.locator('tr[data-candidate]')).toHaveCount(3)

  await tabTo(page, '가')
  await page.keyboard.press('ArrowDown')
  expect(await focused(page)).toBe('나')
  await page.keyboard.press('Enter')
  await expect(page.getByRole('dialog', { name: '나' })).toContainText('https://example.org/2')
  await page.keyboard.press('Escape')
  await expect(page.getByRole('dialog')).toHaveCount(0)
  expect(await focused(page)).toBe('나') // 닫으면 보던 줄로 돌아온다
  await page.keyboard.press('Space')
  await expect(page.getByLabel('나 선택')).toBeChecked()
  await page.keyboard.press('ArrowDown')
  await page.keyboard.press('Space') // 근거 없는 줄은 고를 수 없다
  await expect(page.getByLabel('근거 없음 선택')).not.toBeChecked()

  await tabTo(page, '선택 확정')
  await page.keyboard.press('Enter')
  await expect(page.getByText('선택 확정됨')).toBeVisible()
  expect(calls.filter(({ key }) => key === 'PUT /cases/7/selection').at(-1)?.body.candidate_ids).toEqual([1, 2])
  await tabTo(page, '셋업 구성')
})

/** 화면마다 자료가 없을 때 받는 응답. 빈 화면이나 undefined·NaN 이 보이면 안 된다(FR-104) */
const EMPTY: [url: string, says: string, handlers: Handlers][] = [
  ['/', '무엇을 만들고 싶으세요?', { 'GET /cases': () => [200, []] }],
  ['/cases', '아직 맡긴 조사가 없습니다.', { 'GET /cases': () => [200, []] }],
  ['/cases/7/scope', '범위안이 아직 없습니다', {}],
  ['/cases/7/progress', '못 본 곳', {}],
  ['/cases/7/shelf', '아직 서가가 없습니다', {}],
  ['/cases/7/shelf?tab=reasons', '아직 서가가 없습니다', {}],
  ['/cases/7/shelf?tab=flow', '순서도', {}],
  ['/cases/7/shelf?tab=proof', '숫자 증명', {}],
  ['/cases/7/shelf?tab=map', '셋업 지도', {}],
  ['/cases/7/method', '방법론', {}],
  ['/cases/7/concepts/1', '개념 카드', {}],
  ['/cases/7/extra', '볼 곳', {}],
  ['/cases/7/setup/1', '셋업을 찾을 수 없습니다', {}],
  ['/env-card', '안 적어도 조사됩니다', {}],
  ['/settings/tokens', '발급한 토큰이 없습니다', { 'GET /agent/tokens': () => [200, []] }],
  ['/ops', '판과 채점표', { 'GET /ops/versions': () => [200, { champions: {}, versions: [] }], 'GET /ops/releases': () => [200, []], 'GET /ops/notifications': () => [200, []] }],
  ['/ops/approvals', '기다리는 승인이 없습니다', { 'GET /ops/approvals': () => [200, []] }],
  ['/ops/settings', '자료 없음 - 확인 필요', { 'GET /admin/settings': () => [200, {}] }],
]
for (const [url, says, handlers] of EMPTY) {
  test(`빈 값: ${url}`, async ({ page }) => {
    const errors: string[] = []
    page.on('pageerror', (error) => errors.push(error.message))
    await fakeServer(page, operator, { 'GET /cases/7': () => [200, { case_id: 7, status: 'shelf' }], ...handlers })
    await page.goto(url)
    await expect(page.getByRole('main').getByText(says).first()).toBeVisible()
    await page.waitForTimeout(300)
    expect(await page.getByRole('main').innerText()).not.toMatch(/undefined|NaN|null|\[object/)
    expect(errors).toEqual([])
  })
}
