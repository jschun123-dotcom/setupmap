import { expect, test, type Page } from '@playwright/test'
import type { CaseDetail, Shelf, ShelfItem } from '../../src/api/types'
import { fakeServer, user, watchMotion, type Handlers } from './fake'

const item = (candidate_id: number, name: string, slot: string, more: Partial<ShelfItem> = {}): ShelfItem => ({
  candidate_id, name, slot, selected: false, badge: 'unverified', has_evidence: false, is_extra: false, ...more,
})
const chosen = (reason: string): Partial<ShelfItem> => ({ selected: true, has_evidence: true, badge: 'verified', reason })
const SLOTS: Shelf['slots'] = [{ slot: '데이터', flow_stage: 'data' }, { slot: '라이브러리', flow_stage: 'build' }, { slot: '인프라', flow_stage: 'release' }]

function server(status: CaseDetail['status'] = 'researching') {
  const detail: CaseDetail = { case_id: 7, status, rail: {}, progress: { collected: 2, unseen: 1 } }
  const shelf: Shelf = { read_only: status === 'extra_researching', slots: SLOTS, items: [item(1, '위성 자료', '데이터'), item(2, '지수 도구', '라이브러리')] }
  const handlers: Handlers = {
    'GET /cases/7': () => [200, detail], 'GET /cases/7/shelf': () => [200, shelf],
    'GET /candidates/:id/trace': () => [200, { site: 'example.org', page_url: 'https://example.org/2', reason: '최근 고침' }],
  }
  return { detail, shelf, handlers }
}
const feed = (page: Page) => page.getByRole('region', { name: '먼저 나온 것' })
const names = (page: Page) => feed(page).getByRole('heading', { level: 3 })
const overflow = (page: Page) => page.evaluate(() => document.documentElement.scrollWidth - innerWidth)

test('조사하는 동안 고른 것과 까닭이 나온 차례로 쌓이고, 끝나도 그대로 남는다', async ({ page }) => {
  const { detail, shelf, handlers } = server()
  await fakeServer(page, user, handlers)
  await page.clock.install()
  await page.goto('/cases/7/progress')
  await expect(feed(page)).toContainText('아직 이름을 모으는 중입니다')
  await expect(names(page)).toHaveCount(0)
  await expect(page.getByTestId('모은 수')).toHaveText('2')

  shelf.items![1] = item(2, '지수 도구', '라이브러리', chosen('설치가 쉬움'))
  await page.clock.runFor(6_000)
  await expect(names(page)).toHaveText(['지수 도구'])
  await expect(feed(page)).toContainText('설치가 쉬움')
  await expect(page.getByTestId('근거가 있는 후보')).toHaveText('1')
  await expect(page.getByRole('main')).not.toContainText('읽은 원문')

  // 서버의 차례로는 앞이지만 늦게 나왔으므로 아래에 쌓인다
  shelf.items![0] = item(1, '위성 자료', '데이터', chosen('무료로 받음'))
  await page.clock.runFor(6_000)
  await expect(names(page)).toHaveText(['지수 도구', '위성 자료'])
  await feed(page).getByRole('button', { name: '지수 도구 근거' }).click()
  await expect(page.getByText('최근 고침')).toBeVisible()

  // 다시 보니 뺀 것은 사라진다
  shelf.items![1] = item(2, '지수 도구', '라이브러리', { has_evidence: true, reason: '더 나은 것이 있음' })
  detail.status = 'shelf'
  await page.clock.runFor(6_000)
  await expect(page.getByRole('link', { name: '서가 열기' })).toBeVisible()
  await page.clock.runFor(2_000) // 접히는 동안
  await expect(names(page)).toHaveText(['위성 자료'])
})

for (const reducedMotion of ['no-preference', 'reduce'] as const) {
  test(`새로 나온 줄만 펴지고 칸이 켜진다. 열 때 이미 있던 것은 움직이지 않는다 (${reducedMotion})`, async ({ page }) => {
    await page.emulateMedia({ reducedMotion })
    const { shelf, handlers } = server()
    handlers['GET /cases/7/flow'] = () => [200, { collected: 2, discarded: 0, not_selected: 0, selected: 0, reopened: 0, items: [], sources: [] }]
    handlers['GET /cases/7/scope'] = () => [200, { version_no: 1, status: 'fixed', items: [] }]
    shelf.items![1] = item(2, '지수 도구', '라이브러리', chosen('설치가 쉬움'))
    await fakeServer(page, user, handlers)
    const motion = await watchMotion(page)
    await page.goto('/cases/7/progress')
    await expect(names(page)).toHaveCount(1)
    await expect(page.locator('.isles.small .is-clear')).toHaveCount(1)
    expect(await motion.read()).toEqual([])
    shelf.items![0] = item(1, '위성 자료', '데이터', chosen('무료로 받음'))
    await expect(names(page)).toHaveCount(2, { timeout: 8_000 })
    await expect(page.locator('.isles.small .is-clear')).toHaveCount(2)
    if (reducedMotion === 'reduce') {
      await page.waitForTimeout(1500)
      expect(await motion.read()).toEqual([])
    } else {
      for (const what of ['grid-template-rows end', 't-row-flash end', 'background-color end']) await expect.poll(() => motion.count(what), what).toBe(1)
      await expect.poll(() => motion.count('t-subtle-in end')).toBe(2) // 먼저 나온 것과 근거가 있는 후보의 수
    }
  })
}

test('첫 추가 조사에서는 이번에 나온 것만 쌓인다', async ({ page }) => {
  const { shelf, handlers } = server('extra_researching')
  shelf.items = [item(1, '위성 자료', '데이터', chosen('무료로 받음')), item(3, '새 도구', '라이브러리', { ...chosen('더 빠름'), is_extra: true })]
  handlers['GET /cases/7/scope'] = () => [200, { version_no: 2, status: 'fixed', items: [] }]
  await fakeServer(page, user, handlers)
  await page.goto('/cases/7/progress')
  await expect(names(page)).toHaveText(['새 도구'])
  await expect(page.getByText('앞서 한 추가 조사')).toHaveCount(0)
})

test('두 번째 추가 조사부터는 앞의 추가 조사 것이 섞여 있다고 알린다', async ({ page }) => {
  const { shelf, handlers } = server('extra_researching')
  const extra = (reason: string) => ({ ...chosen(reason), is_extra: true })
  shelf.items = [item(1, '위성 자료', '데이터', chosen('무료로 받음')), item(3, '앞에서 더 찾은 도구', '라이브러리', extra('더 빠름')), item(4, '이번에 더 찾은 서버', '인프라', extra('무료 구간이 있음'))]
  handlers['GET /cases/7/scope'] = () => [200, { version_no: 3, status: 'fixed', items: [] }]
  await fakeServer(page, user, handlers)
  await page.goto('/cases/7/progress')
  const found = page.getByRole('region', { name: '추가 조사에서 나온 것' })
  await expect(found.getByRole('heading', { level: 3 })).toHaveText(['앞에서 더 찾은 도구', '이번에 더 찾은 서버']) // 첫 조사의 것은 없다
  await expect(found).toContainText('앞서 한 추가 조사에서 나온 것도 함께 있습니다')
  await expect(feed(page)).toHaveCount(0) // 이번 것처럼 부르지 않는다
  await expect(page.getByRole('heading', { name: '조사하는 중' })).toBeVisible() // 앞의 근거로 단계를 짐작하지 않는다
})

test('끝난 조사를 열면 기다림 화면이 없다. 휴대폰에서 넘치지 않는다', async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 900 })
  const { detail, shelf, handlers } = server()
  shelf.items![0] = item(1, '아주아주긴이름의자료묶음-very-long-package-name-without-spaces-2026', '데이터', chosen('무료로 받음'))
  await fakeServer(page, user, handlers)
  await page.goto('/cases/7/progress')
  await expect(names(page)).toHaveCount(1)
  expect(await overflow(page)).toBeLessThanOrEqual(0)
  detail.status = 'shelf'
  await page.reload()
  await expect(page.getByRole('link', { name: '서가 열기' })).toBeVisible()
  await expect(feed(page)).toHaveCount(0)
})

test('결과 맨 위에 고른 수와 못 본 자리의 수가 있고, 받지 못한 것이 있으면 못 봤다고 하지 않는다', async ({ page }) => {
  const { shelf, handlers } = server('shelf')
  Object.assign(shelf, { bundle_version: 1, items: [item(1, '위성 자료', '데이터', chosen('무료로 받음')), item(2, '지수 도구', '라이브러리', chosen('설치가 쉬움'))] })
  await fakeServer(page, user, handlers)
  await page.goto('/cases/7/shelf')
  const answer = page.getByTestId('답 한 줄')
  await expect(answer).toHaveText('2가지를 골랐습니다. 찾을 자리 3곳 가운데 1곳은 못 봤습니다.')
  shelf.selection = { status: 'draft', bundle_version: 1, candidate_ids: [1] } // 사람이 고친 선택을 따른다
  await page.reload()
  await expect(answer).toContainText('1가지를 골랐습니다.')
  handlers['GET /cases/7/flow'] = () => [422, { code: 'broken', message: '읽지 못함' }]
  await fakeServer(page, user, handlers)
  await page.reload()
  await expect(answer).toHaveText('1가지를 골랐습니다.')
})

for (const what of ['flow', 'scope', 'shelf']) {
  test(`받아 둔 뒤 다시 받기가 실패하면 옛 기록으로 못 본 자리의 수를 말하지 않는다 (${what})`, async ({ page }) => {
    const { shelf, handlers } = server('shelf')
    Object.assign(shelf, { bundle_version: 1, items: [item(1, '위성 자료', '데이터', chosen('무료로 받음'))] })
    handlers['GET /cases/7/flow'] = () => [200, { collected: 1, discarded: 0, not_selected: 0, selected: 1, reopened: 0, items: [], sources: [] }]
    handlers['GET /cases/7/scope'] = () => [200, { version_no: 1, status: 'fixed', items: [] }]
    let down = false
    const key = `GET /cases/7/${what}`, answers = handlers[key]!
    handlers[key] = (call) => (down ? [422, { code: 'broken', message: '읽지 못함' }] : answers(call))
    await fakeServer(page, user, handlers)
    await page.goto('/cases/7/shelf')
    const answer = page.getByTestId('답 한 줄')
    await expect(answer).toHaveText('1가지를 골랐습니다. 찾을 자리 3곳 가운데 2곳은 못 봤습니다.')
    down = true
    await page.getByRole('link', { name: '셋업 지도' }).click() // 탭을 열면 다시 받는다
    await expect(answer).toHaveText('1가지를 골랐습니다.')
    down = false
    await page.getByRole('navigation', { name: '서가 탭' }).getByRole('link', { name: '서가' }).click()
    await page.getByRole('link', { name: '셋업 지도' }).click()
    await expect(answer).toContainText('2곳은 못 봤습니다') // 다시 받으면 돌아온다
  })
}
