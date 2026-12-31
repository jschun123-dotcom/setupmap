import { expect, test, type Page } from '@playwright/test'
import type { Overlay } from '../../src/api/types'
import { fakeServer, user, type Handlers } from './fake'

const G7 = '볼 권한이 없거나 보관 기간이 지난 서가가 있습니다'
const member = { ...user, orgs: [{ org_id: 5, member_role: 'member' as const }] }
type Cell = Overlay['slots'][number]['cells'][number]
/** 서버가 주는 차례(번호 차례에 가까움)라 흐름 차례와 다르다 */
const NAMES = ['일하는 방식', '알고리즘·모델·연구 방법', '다른 분야의 같은 원리·비AI 해결책', '데이터', '라이브러리', '사전학습 모델', '스킬·MCP', '인프라', '도는 바탕', '바깥 서비스', '설정과 비밀값의 이름', '남겨 둘 곳', '평가지표·기준선',
  '비슷한 서비스·선례', '라이선스·비용·보안', '꼭 알아야 할 개념', '아키텍처', '표준과 파일 형식']
const FLOW = ['평가지표·기준선', '꼭 알아야 할 개념', '데이터', '일하는 방식', '알고리즘·모델·연구 방법', '다른 분야의 같은 원리·비AI 해결책', '표준과 파일 형식',
  '라이브러리', '사전학습 모델', '스킬·MCP', '아키텍처', '비슷한 서비스·선례', '인프라', '도는 바탕', '바깥 서비스', '설정과 비밀값의 이름', '남겨 둘 곳', '라이선스·비용·보안']
/** 자리마다 세 사람의 칸: 수는 고른 수, h 는 가려짐, 0 은 빈 곳 */
const STATES: Record<string, (number | 'h')[]> = {
  데이터: [2, 1, 'h'], 라이브러리: [4, 0, 0], 인프라: [1, 0, 'h'], '라이선스·비용·보안': [0, 0, 'h'], '평가지표·기준선': [0, 1, 0], '알고리즘·모델·연구 방법': [1, 3, 2], '표준과 파일 형식': [0, 2, 0],
}
const overlay = (): Overlay => ({
  targets: [{ case_id: 7, title: '내 조사', into: 'shelf' }],
  members: [{ owner_id: 1, name: '김**' }, { owner_id: 2, name: '박**' }, { owner_id: 3, name: '이**' }],
  slots: NAMES.map((slot_name, index) => ({
    slot_id: index + 1, slot_name,
    cells: (STATES[slot_name] ?? [0, 0, 0]).map((one, seat): Cell => ({ owner_id: seat + 1, state: one === 'h' ? 'hidden' : one ? 'chosen' : 'empty', chosen_count: one === 'h' || !one ? null : one })),
    parts: slot_name === '데이터' ? [{ candidate_id: 11, name: '위성 자료', owner_id: 1 }] : [],
  })),
})
const handlers = (data = overlay()): Handlers => ({
  'GET /orgs/5/overlay': () => [200, data], 'POST /orgs/5/access-requests': () => [201, {}], 'POST /orgs/5/gaps': () => [201, { case_id: 8 }],
  'POST /orgs/5/reuse': ({ body }) => [201, { reuse_id: 1, case_id: body.case_id, into: 'shelf', setup_id: null }],
  'GET /cases/8': () => [200, { case_id: 8, status: 'scope_pending', rail: {} }], 'GET /cases/8/scope': () => [200, { version_no: 1, status: 'draft', items: [] }],
})
const room = (page: Page, name: string | RegExp) => page.locator('button.room').and(page.getByRole('button', { name }))
const panel = (page: Page, name: string) => page.getByRole('region', { name: `고른 자리 ${name}` })
const overflow = (page: Page) => page.evaluate(() => document.documentElement.scrollWidth - innerWidth)

for (const width of [1280, 390]) {
  test(`방 열여덟이 흐름 차례로 상태와 함께 보이고, 넘치거나 겹치지 않는다 (${width})`, async ({ page }, info) => {
    await page.setViewportSize({ width, height: 900 })
    await fakeServer(page, member, handlers())
    await page.goto('/orgs/5/overlay')
    await expect(page.locator('button.room')).toHaveCount(18)
    expect(await page.locator('button.room').evaluateAll((all) => all.map((each) => each.getAttribute('aria-label')!.split(', ')[0]))).toEqual(FLOW)
    await expect(room(page, '데이터, 조사됨, 김** 조사가 고른 것 2, 박** 조사가 고른 것 1, 이** 가려짐')).toHaveClass(/is-chosen/)
    await expect(room(page, '라이선스·비용·보안, 가려진 서가 있음, 이** 가려짐')).toHaveClass(/is-hidden/)
    await expect(room(page, '아키텍처, 빈 곳')).toHaveClass(/is-empty/)
    await expect(room(page, /^알고리즘/)).toContainText('외 1명')
    await expect(page.getByRole('list', { name: '방 그림 읽는 법' })).toContainText('깃발: 조사가 고른 것')
    expect(await overflow(page)).toBeLessThanOrEqual(0)
    // 이름표와 사람 이름표가 방 밖으로 나가거나 서로 덮지 않는다
    const wrong = await page.locator('button.room').evaluateAll((all) => all.flatMap((each) => {
      const out = each.getBoundingClientRect()
      const boxes = [...each.querySelectorAll('.room-name, .room-tags em')].map((one) => one.getBoundingClientRect())
      return boxes.some((a, i) => a.left < out.left || a.right > out.right || a.bottom > out.bottom || boxes.slice(i + 1).some((b) => a.top < b.bottom - .5 && b.top < a.bottom - .5)) ? [each.textContent] : []
    }))
    expect(wrong).toEqual([])
    await page.locator('.rooms-box').screenshot({ path: info.outputPath(`rooms-${width}.png`) })

    await room(page, /^데이터/).click()
    await expect(panel(page, '데이터')).toContainText('위성 자료')
    await expect(page.getByRole('heading', { name: '데이터', exact: true })).toBeInViewport()
    expect(await overflow(page)).toBeLessThanOrEqual(0)
    await page.screenshot({ path: info.outputPath(`panel-${width}.png`) })
  })
}

test('가려진 방은 수, 깃발, 사람, 부품 이름이 그림 어디에도 없고, 맡기기는 잠기며 열람 요청은 그대로다', async ({ page }) => {
  // 서버가 실수로 가려진 것의 수를 보내도 그림은 읽지 않는다
  const data = overlay()
  const slot = data.slots.find(({ slot_name }) => slot_name === '라이선스·비용·보안')!
  Object.assign(slot.cells[2]!, { chosen_count: 98765 })
  slot.parts = [{ candidate_id: 12, name: '비밀 부품', owner_id: 3 }]
  const calls = await fakeServer(page, member, handlers(data))
  await page.goto('/orgs/5/overlay')
  const locked = room(page, /^라이선스/)
  await expect(locked).toHaveAccessibleName('라이선스·비용·보안, 가려진 서가 있음, 이** 가려짐')
  const html = (await page.locator('.rooms-box').innerHTML()).replace(/url\([^)]*\)/g, '') // 그림 파일의 글자는 뺀다
  expect(html).not.toMatch(/98765|비밀 부품/)
  // 가구 그림, 셔터, 아이콘 윤곽, 자물쇠뿐이다. 사람과 깃발의 조각이 없다
  await expect(locked.locator('.room-art > *')).toHaveCount(4)
  await expect(locked.locator('.room-art > span:not(.room-shade)')).toHaveCount(0)
  await locked.click()
  await expect(panel(page, '라이선스·비용·보안').getByRole('button', { name: '이 자리만 조사 맡기기' })).toHaveAccessibleDescription(G7)
  await page.getByRole('region', { name: G7 }).getByRole('button', { name: '이** 서가 열람 요청 보내기' }).click()
  await expect(page.getByRole('region', { name: G7 })).toContainText('요청 보냄: 이**')
  expect(calls.filter(({ key }) => key.startsWith('POST'))).toEqual([{ key: 'POST /orgs/5/access-requests', body: { owner_id: 3 } }])
})

test('폭 390에서 키보드만으로 방을 열고, 부품을 가져오고, 닫고, 빈 방의 조사를 맡긴다', async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 })
  const calls = await fakeServer(page, member, handlers())
  await page.goto('/orgs/5/overlay')
  await expect(page.locator('button.room')).toHaveCount(18)
  const tabTo = async (name: string) => {
    for (let n = 0; n < 60; n++) {
      if (await page.evaluate((want) => (document.activeElement?.getAttribute('aria-label') ?? document.activeElement?.textContent) === want, name)) return
      await page.keyboard.press('Tab')
    }
    throw new Error(`Tab 으로 닿지 않음: ${name}`)
  }
  await tabTo('데이터, 조사됨, 김** 조사가 고른 것 2, 박** 조사가 고른 것 1, 이** 가려짐')
  await page.keyboard.press('Enter')
  await expect(page.getByRole('heading', { name: '데이터', exact: true })).toBeFocused()
  await expect(room(page, /^데이터/)).toHaveAttribute('aria-expanded', 'true')
  await tabTo('위성 자료 부품만 가져다 쓰기')
  await page.keyboard.press('Enter')
  await expect(page.getByRole('link', { name: '서가에서 보기' })).toHaveAttribute('href', '/cases/7/shelf')
  await expect(page.getByRole('button', { name: '위성 자료 부품만 가져다 쓰기' })).toBeFocused() // 도는 동안 잠겼다 풀려도 초점을 잃지 않는다
  await page.keyboard.press('Escape')
  await expect(panel(page, '데이터')).toHaveCount(0)
  await expect(room(page, /^데이터/)).toBeFocused()
  await tabTo('아키텍처, 빈 곳')
  await page.keyboard.press('Enter')
  await expect(page.getByRole('heading', { name: '아키텍처', exact: true })).toBeFocused()
  await tabTo('이 자리만 조사 맡기기')
  await page.keyboard.press('Enter')
  await expect(page).toHaveURL(/\/cases\/8\/scope$/)
  expect(calls.filter(({ key }) => key.startsWith('POST'))).toEqual([
    { key: 'POST /orgs/5/reuse', body: { slot_id: 4, candidate_id: 11, case_id: 7 } }, { key: 'POST /orgs/5/gaps', body: { slot_id: 17 } },
  ])
})

test('판은 하나뿐이다: 방에서 열면 그림 아래, 표에서 고르면 지금처럼 표 아래에 열리고 초점은 단추에 남는다', async ({ page }) => {
  await fakeServer(page, member, handlers())
  await page.goto('/orgs/5/overlay')
  const all = page.getByRole('region', { name: /^고른 자리/ })
  const table = async () => (await page.locator('.grid-org').boundingBox())!.y
  await room(page, /^라이브러리/).click()
  await expect(all).toHaveCount(1)
  expect((await all.boundingBox())!.y).toBeLessThan(await table())
  await page.getByRole('button', { name: '인프라 고르기' }).click()
  await expect(all).toHaveCount(1)
  await expect(panel(page, '인프라')).toBeVisible()
  expect((await all.boundingBox())!.y).toBeGreaterThan(await table())
  await expect(page.getByRole('button', { name: '인프라 고르기' })).toBeFocused()
  await expect(page.locator('button.room[aria-expanded="true"]')).toHaveCount(0)
})

test('이름을 모르는 자리와 옛 자리가 덧붙어도 방이 모두 있다', async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 })
  const data = overlay()
  data.slots.push({ slot_id: 1, slot_name: '진행 방법론·표준', cells: [{ owner_id: 1, state: 'chosen', chosen_count: 1 }], parts: [] }, { slot_id: 99, slot_name: '새 자리', cells: [], parts: [] })
  data.slots[0]!.slot_id = 14
  data.slots[17]!.slot_id = 15
  await fakeServer(page, member, handlers(data))
  await page.goto('/orgs/5/overlay')
  await expect(page.locator('button.room')).toHaveCount(20)
  await expect(page.locator('button.room').last()).toHaveAccessibleName('새 자리, 빈 곳')
  expect(await overflow(page)).toBeLessThanOrEqual(0)
  await room(page, /^새 자리/).click()
  await expect(panel(page, '새 자리')).toBeVisible()
})
