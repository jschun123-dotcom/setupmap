import { expect, test, type Page } from '@playwright/test'
import type { CaseDetail, Setup, Shelf, ShelfItem } from '../../src/api/types'
import { fakeServer, user, type Handlers, type Reply } from './fake'

const item = (candidate_id: number, name: string, slot: string, selected: boolean, reason: string, more: Partial<ShelfItem> = {}): ShelfItem =>
  ({ candidate_id, name, slot, selected, reason, my_reason: null, generality: 'domain', badge: 'verified', has_evidence: true, ...more })

// 자리의 목록은 서버가 조사마다 준다. 여기서는 옛 조사의 열둘
const SLOTS: Shelf['slots'] = [
  { slot: '평가지표·기준선', flow_stage: 'goal' }, { slot: '꼭 알아야 할 개념', flow_stage: 'goal' }, { slot: '데이터', flow_stage: 'data' },
  { slot: '진행 방법론·표준', flow_stage: 'method' }, { slot: '알고리즘·모델·연구 방법', flow_stage: 'method' }, { slot: '다른 분야의 같은 원리·비AI 해결책', flow_stage: 'method' },
  { slot: '라이브러리', flow_stage: 'build' }, { slot: '사전학습 모델', flow_stage: 'build' }, { slot: '스킬·MCP', flow_stage: 'build' },
  { slot: '비슷한 서비스·선례', flow_stage: 'verify' }, { slot: '인프라', flow_stage: 'release' }, { slot: '라이선스·비용·보안', flow_stage: 'release' },
]

function server(status: CaseDetail['status'] = 'selected') {
  const detail: CaseDetail = { case_id: 7, status, title: '위성 고장 경보', rail: {} }
  const shelf: Shelf = {
    bundle_version: 1, slots: SLOTS, read_only: false, stale_selection: false, selection: { status: 'confirmed', candidate_ids: [1, 3, 5] },
    items: [
      item(1, '위성 자료', '데이터', true, '구간이 표시돼 있음'), item(2, '다른 자료', '데이터', false, '위성 기록이 아님'),
      item(3, '이상 찾기', '라이브러리', true, '정답 없이도 찾음'), item(5, '직접 고른 것', '라이브러리', false, '조사가 뺀 까닭', { has_evidence: false }),
    ],
  }
  const handlers: Handlers = {
    'GET /cases/7': () => [200, detail], 'GET /cases/7/shelf': () => [200, shelf],
    'GET /candidates/:id/trace': ({ params }) => [200, { site: 'example.org', page_url: `https://example.org/${params[0]}`, opened_at: '2026-12-18T01:41:00Z' }],
    'PUT /candidates/:id/my-reason': ({ params, body }) => { shelf.items!.find((each) => each.candidate_id === Number(params[0]))!.my_reason = body.reason; return [204] },
  }
  return { detail, shelf, handlers }
}
const row = (page: Page, id: number) => page.locator(`tr[data-candidate="${id}"]`)
const open = (page: Page) => page.goto('/cases/7/shelf?tab=reasons')

test('고른 것을 열두 항목의 차례로 놓고, 이유와 출처와 버린 것을 보인다', async ({ page }, info) => {
  const { handlers } = server()
  await fakeServer(page, user, handlers)
  await open(page)
  await expect(page.locator('.pick-reasons tbody')).toHaveCount(12)
  await expect(page.locator('.pick-reasons tbody th')).toHaveText([/평가지표·기준선/, /꼭 알아야 할 개념/, /데이터/, /진행 방법론·표준/, /알고리즘·모델·연구 방법/, /다른 분야/, /라이브러리/, /사전학습 모델/, /스킬·MCP/, /비슷한 서비스/, /인프라/, /라이선스/])
  await expect(row(page, 1)).toContainText('구간이 표시돼 있음')
  await expect(row(page, 1)).toContainText('AI 초안')
  await expect(row(page, 1)).toContainText('다른 자료 위성 기록이 아님')
  await expect(row(page, 1).getByRole('link', { name: 'example.org' })).toHaveAttribute('href', 'https://example.org/1')
  // 버린 것의 이름 아래에 까닭. 긴 까닭이 옆으로 눌리지 않게
  const dropped = row(page, 1).locator('.discards li').first()
  const [name, why] = [await dropped.locator('b').boundingBox(), await dropped.locator('.hint').boundingBox()]
  expect(why!.y).toBeGreaterThanOrEqual(name!.y + name!.height - 1)
  // 사람이 조사와 다르게 고른 것에 남은 까닭은 고른 이유가 아니다
  await expect(row(page, 5)).toContainText('아직 이유가 없음. 눌러서 적기')
  await expect(row(page, 5)).not.toContainText('조사가 뺀 까닭')
  await expect(row(page, 5)).not.toContainText('AI 초안')
  await expect(row(page, 5)).toContainText('아직 읽은 원문 없음')
  for (const width of [1280, 390]) {
    await page.setViewportSize({ width, height: 900 })
    expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(true)
    await page.screenshot({ path: info.outputPath(`reasons-${width}.png`), fullPage: true })
  }
})

test('고른 근거의 수와 가까운 곳을 서가와 고른 이유에 같은 글로 보인다', async ({ page }, info) => {
  const { handlers, shelf } = server()
  const line = '비슷한 프로젝트 3곳 가운데 2곳이 씀 (읽지 못한 1곳은 뺌, 본 곳이 적어 참고만)'
  shelf.items![2]!.used_by = { seen: 3, used: 2, unread: 1, papers: 0, few: true, line, nearest: [{ name: 'near-one', url: 'https://github.com/demo/near-one' }, { name: 'bad', url: 'javascript:alert(1)' }] }
  shelf.items![2]!.project_use = { seen: 5, used: 2 }
  await fakeServer(page, user, handlers)
  for (const path of ['/cases/7/shelf?tab=reasons', '/cases/7/shelf']) {
    await page.goto(path)
    await expect(row(page, 3).locator('.used-by')).toHaveText(`${line}. 가까운 곳: near-one, bad`)
    await expect(row(page, 3).getByRole('link', { name: 'near-one' })).toHaveAttribute('href', 'https://github.com/demo/near-one')
    await expect(row(page, 3).getByRole('link', { name: 'bad' })).toHaveCount(0)
    await expect(row(page, 3)).not.toContainText('5곳') // 분모가 다른 옛 줄은 함께 보이지 않는다
    await expect(row(page, 1).locator('.used-by')).toHaveCount(0)
  }
  await page.goto('/cases/7/shelf?tab=reasons')
  await expect(row(page, 3)).toBeVisible()
  await page.screenshot({ path: info.outputPath('used-by.png'), fullPage: true })
})

test('키보드만으로 고치고, 그만두고, 되돌리고, 셋업에 넣는다', async ({ page }) => {
  const { handlers } = server()
  handlers['POST /cases/7/setups'] = () => [201, { setup_id: 2 }]
  const calls = await fakeServer(page, user, handlers)
  const sent = () => calls.filter(({ key }) => key.startsWith('PUT')).map(({ key, body }) => [key, body.reason])
  await open(page)
  const opener = page.getByRole('button', { name: /^위성 자료 고른 이유 고치기/ })
  const tabTo = async (name: RegExp) => {
    for (let n = 0; n < 60; n++) {
      if (name.test(await page.evaluate(() => document.activeElement?.getAttribute('aria-label') ?? document.activeElement?.textContent ?? ''))) return
      await page.keyboard.press('Tab')
    }
    throw new Error(`Tab 으로 닿지 않음: ${name}`)
  }
  await expect(opener).toBeVisible()
  await tabTo(/^위성 자료 고른 이유 고치기/)
  await page.keyboard.press('Enter')
  await expect(page.getByLabel('위성 자료 고른 이유', { exact: true })).toBeFocused()
  await page.keyboard.press('End')
  await page.keyboard.type(' 버릴 글')
  await page.keyboard.press('Escape')
  await expect(opener).toBeFocused()
  await expect(row(page, 1)).toContainText('AI 초안')
  expect(sent()).toEqual([])

  await page.keyboard.press('Enter')
  await page.keyboard.press('ControlOrMeta+A')
  await page.keyboard.type('우리 센서와 같음')
  await page.keyboard.press('Enter')
  await expect(opener).toBeFocused()
  await expect(row(page, 1)).toContainText('우리 센서와 같음')
  await expect(row(page, 1)).toContainText('직접 고침')
  await expect(row(page, 1)).not.toContainText('AI 초안직접')

  await tabTo(/AI 초안으로 되돌리기/)
  await page.keyboard.press('Enter')
  await expect(row(page, 1)).toContainText('구간이 표시돼 있음')
  await expect(opener).toBeFocused()
  expect(sent()).toEqual([['PUT /candidates/1/my-reason', '우리 센서와 같음'], ['PUT /candidates/1/my-reason', null]])

  await tabTo(/셋업에 문서로 넣기/)
  await page.keyboard.press('Enter')
  await expect(page).toHaveURL(/\/cases\/7\/setup\/2$/)
})

test('저장하지 못하면 적던 글이 남고 까닭이 보인다', async ({ page }) => {
  const { handlers } = server()
  handlers['PUT /candidates/:id/my-reason'] = () => [409, { code: 'conflict', message: '이유를 고칠 수 없습니다.' }]
  await fakeServer(page, user, handlers)
  await open(page)
  await page.getByRole('button', { name: /^위성 자료 고른 이유 고치기/ }).click()
  await page.getByLabel('위성 자료 고른 이유', { exact: true }).fill('새 이유')
  await page.getByRole('button', { name: '저장', exact: true }).click()
  await expect(page.getByRole('alert')).toHaveText('이유를 고칠 수 없습니다.')
  await expect(page.getByLabel('위성 자료 고른 이유', { exact: true })).toHaveValue('새 이유')
})

test('늦게 오는 저장이 그사이의 편집을 닫지 않는다', async ({ page }) => {
  const { handlers } = server()
  await fakeServer(page, user, handlers)
  let answer = () => {}
  const hold = () => new Promise<void>((resolve) => { answer = resolve })
  let wait = hold()
  await page.route('**/my-reason', async (route) => { await wait; await route.fallback() })
  await open(page)
  const opener = page.getByRole('button', { name: /^위성 자료 고른 이유 고치기/ })
  const box = page.getByLabel('위성 자료 고른 이유', { exact: true })
  await opener.click()
  await box.fill('첫 글')
  await box.press('Enter')
  // 저장하는 동안에는 그만두지도, 글을 더 바꾸지도 못한다. 그래서 답이 닫을 것은 방금 보낸 글뿐이다
  await expect(page.getByRole('button', { name: '그만두기' })).toHaveAttribute('aria-disabled', 'true')
  await page.getByRole('button', { name: '그만두기' }).click({ force: true }) // 잠긴 단추도 누를 수는 있다
  await box.press('Escape')
  await box.press('End')
  await page.keyboard.type(' 덧붙임')
  await expect(box).toHaveValue('첫 글')
  answer()
  await expect(opener).toBeFocused()
  await expect(row(page, 1)).toContainText('첫 글')

  // 되돌리는 동안에는 새로 고치기를 열지 못한다
  wait = hold()
  await page.getByRole('button', { name: /AI 초안으로 되돌리기/ }).click()
  await expect(opener).toHaveAttribute('aria-disabled', 'true')
  await opener.click({ force: true })
  await expect(box).toHaveCount(0)
  answer()
  await expect(row(page, 1)).toContainText('구간이 표시돼 있음')
  await opener.click()
  await box.fill('둘째 글')
  await expect(box).toHaveValue('둘째 글')
})

const setup = (status: Setup['status']): Reply => [200, { setup_id: 4, version_no: 2, status, parts: [] }]
for (const [name, status, fixed, says, posts] of [
  ['확정하지 않은 선택은 넣지 못한다', 'shelf', false, '선택을 확정하면', null],
  ['초안 셋업이 있으면 새로 만들지 않는다', 'setup', false, '함께 들어갑니다', 0],
  ['내려받은 셋업은 두고 새 판을 만든다', 'setup', true, '셋업 2판은 그대로 두고', 1],
] as const) {
  test(name, async ({ page }) => {
    const { detail, handlers } = server(status)
    if (status === 'setup') detail.setup_id = 4
    handlers['GET /setups/4'] = () => setup(fixed ? 'fixed' as Setup['status'] : 'draft')
    handlers['POST /cases/7/setups'] = () => [201, { setup_id: 5 }]
    const calls = await fakeServer(page, user, handlers)
    await open(page)
    await expect(page.locator('.reasons-foot')).toContainText(says)
    const go = page.getByRole('button', { name: '셋업에 문서로 넣기' })
    if (posts === null) return expect(go).toHaveAttribute('aria-disabled', 'true')
    await expect(go).not.toHaveAttribute('aria-disabled', 'true')
    await go.click()
    await expect(page).toHaveURL(new RegExp(`/setup/${posts ? 5 : 4}$`))
    expect(calls.filter(({ key }) => key === 'POST /cases/7/setups')).toHaveLength(posts)
  })
}
