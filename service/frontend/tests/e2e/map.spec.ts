import { expect, test, type Page } from '@playwright/test'
import type { CaseDetail, Shelf, ShelfItem } from '../../src/api/types'
import type { components } from '../../src/api/schema'
import { fakeServer, user, type Handlers } from './fake'

type Plan = components['schemas']['ScopePlan']
type Flow = components['schemas']['Flow']
const item = (candidate_id: number, name: string, slot: string, selected: boolean, more: Partial<ShelfItem> = {}): ShelfItem => ({
  candidate_id, name, slot, selected, generality: 'domain', reason: selected ? '목적에 맞음' : '덜 맞음', badge: 'verified', has_evidence: true, ...more,
})

/** 지금의 자리 열여덟(결정 096·132), 흐름 차례 */
const SLOTS: Shelf['slots'] = ([
  ['평가지표·기준선', 'goal'], ['꼭 알아야 할 개념', 'goal'], ['데이터', 'data'],
  ['일하는 방식', 'method'], ['알고리즘·모델·연구 방법', 'method'], ['다른 분야의 같은 원리·비AI 해결책', 'method'], ['표준과 파일 형식', 'method'],
  ['라이브러리', 'build'], ['사전학습 모델', 'build'], ['스킬·MCP', 'build'], ['아키텍처', 'build'],
  ['비슷한 서비스·선례', 'verify'], ['인프라', 'release'], ['도는 바탕', 'release'], ['바깥 서비스', 'release'], ['설정과 비밀값의 이름', 'release'], ['남겨 둘 곳', 'release'], ['라이선스·비용·보안', 'release'],
] as const).map(([slot, flow_stage]) => ({ slot, flow_stage }))
const UNDER = ['도는 바탕', '바깥 서비스', '설정과 비밀값의 이름', '남겨 둘 곳']
/** 끼우는 부품과 명령줄 도구를 골랐을 때 뒤에 붙는 자리(결정 138) */
const KINDS = ['붙는 프로그램', '끼워 넣는 법', '주고받는 방식', '명령과 선택지'].map((slot) => ({ slot, flow_stage: 'release' as const }))
/** 인프라의 아래 항목 넷이 생기기 전에 만든 조사 */
const FOURTEEN = SLOTS!.filter(({ slot }) => !UNDER.includes(slot!))

function server() {
  const detail: CaseDetail = { case_id: 7, status: 'shelf', rail: {} }
  const shelf: Shelf = {
    bundle_version: 1, read_only: false, stale_selection: false, slots: SLOTS,
    items: [item(1, '위성 자료 B', '데이터', true), item(3, '실험 자료 E', '데이터', false), item(2, '지수 도구 C', '라이브러리', false, { has_evidence: false, badge: 'model_memory' })],
  }
  const plan: Plan = { version_no: 1, status: 'fixed', items: [
    { item_no: 1, slot: '데이터', flow_stage: 'data', included: true, site_name: '열린 자료', reason: '무료' },
    { item_no: 2, slot: '스킬·MCP', flow_stage: 'build', included: true, site_name: '도구 목록', reason: '많음' },
  ] }
  const flow: Flow = { collected: 3, discarded: 0, not_selected: 2, selected: 1, reopened: 0, items: [], sources: [
    { source_no: 1, kind: 'search', text: 'crop', field: '데이터', site: 'example.org', blocked: [] },
    { source_no: 2, kind: 'search', text: 'license', field: '라이선스·비용·보안', site: 'example.org', blocked: [{ site: 'blocked.example.org', reason: 'robots 가 막음' }] },
  ] }
  const handlers: Handlers = {
    'GET /cases/7': () => [200, detail], 'GET /cases/7/shelf': () => [200, shelf], 'GET /cases/7/scope': () => [200, plan], 'GET /cases/7/flow': () => [200, flow],
    'GET /candidates/:id/trace': ({ params }) => [200, { site: 'example.org', page_url: `https://example.org/${params[0]}`, reason: '최근 고침' }],
    'PUT /cases/7/selection': () => [200, {}],
  }
  return { detail, shelf, plan, flow, handlers }
}
const isle = (page: Page, name: string | RegExp) => page.locator('button.isle').and(page.getByRole('button', { name }))
const panel = (page: Page, name: string) => page.getByRole('region', { name })
const overflow = (page: Page) => page.evaluate(() => document.documentElement.scrollWidth - innerWidth)
/** 실제로 칠해졌나: 읽은 칸은 켜진 색이고, 못 본 칸과 바탕은 그 색이 아니다 */
const painted = (page: Page) => page.waitForFunction(() => {
  const color = (each: Element) => getComputedStyle(each).backgroundColor
  const on = [...document.querySelectorAll('button.isle.is-clear')], off = [...document.querySelectorAll('button.isle.is-unseen')]
  const lit = on[0] && color(on[0])
  return !!lit && lit !== 'rgba(0, 0, 0, 0)' && lit !== color(document.body) && on.every((each) => color(each) === lit) && off.every((each) => color(each) !== lit)
})

for (const [width, count] of [[1280, 22], [390, 22], [1280, 21], [390, 21], [1280, 18], [390, 18], [1280, 14], [390, 14], [1280, 12], [390, 12]] as const) {
  test(`칸 ${count}개가 상태와 함께 보이고 가로로 넘치지 않는다. 퀴즈와 이유 확인은 없다 (${width})`, async ({ page }, info) => {
    await page.setViewportSize({ width, height: 900 })
    const { handlers, shelf } = server()
    if (count > 18) shelf.slots = [...SLOTS!, ...KINDS.slice(0, count - 18)]
    if (count === 14) shelf.slots = FOURTEEN
    if (count === 12) delete shelf.slots // 자리를 나누기 전의 조사
    const errors: string[] = []
    page.on('pageerror', (error) => errors.push(error.message))
    await fakeServer(page, user, handlers)
    await page.goto('/cases/7/shelf?tab=map')
    await expect(page.locator('button.isle')).toHaveCount(count)
    await expect(isle(page, '아키텍처, 못 본 곳')).toHaveCount(count >= 14 ? 1 : 0)
    await expect(isle(page, '설정과 비밀값의 이름, 못 본 곳')).toHaveCount(count >= 18 ? 1 : 0)
    await expect(isle(page, '붙는 프로그램, 못 본 곳')).toHaveCount(count > 18 ? 1 : 0)
    await expect(isle(page, '데이터, 읽은 원문 2, 고른 것 1')).toHaveClass(/is-clear/)
    await expect(isle(page, '라이선스·비용·보안, 읽은 원문 없음')).toHaveClass(/is-thin/)
    await expect(isle(page, '스킬·MCP, 못 본 곳')).toHaveClass(/is-unseen/) // 범위안에 있어도 조사가 끝났으면 조사 중이 아니다
    await expect(isle(page, '라이브러리, 못 본 곳')).toBeVisible()
    await painted(page)
    expect(await overflow(page)).toBeLessThanOrEqual(0)
    await page.locator('.isles-box').screenshot({ path: info.outputPath(`map-${count}-${width}.png`) })
    // 이름표끼리 덮지 않는다
    const boxes = await page.locator('button.isle').evaluateAll((all) => all.map((each) => { const { left, right, top, bottom } = each.getBoundingClientRect(); return { name: each.textContent, left, right, top, bottom } }))
    const covered = boxes.flatMap((a, i) => boxes.slice(i + 1).filter((b) => a.left < b.right && b.left < a.right && a.top < b.bottom && b.top < a.bottom).map((b) => `${a.name} / ${b.name}`))
    expect(covered).toEqual([])

    await isle(page, /^데이터/).click()
    await expect(panel(page, '데이터')).toContainText('조사가 고른 이유목적에 맞음')
    await expect(panel(page, '데이터')).toContainText('조사가 뺀 까닭덜 맞음')
    expect(await overflow(page)).toBeLessThanOrEqual(0)
    await page.waitForTimeout(500) // 다가가는 동안
    await page.screenshot({ path: info.outputPath(`panel-${count}-${width}.png`) })
    expect(await page.getByRole('main').innerText()).not.toMatch(/확인 문제|퀴즈|이유 확인/)
    expect(errors).toEqual([])
  })
}

for (const look of ['light', 'dark'] as const) {
  test(`세 구역은 띠와 옅은 면으로, 상태는 칸의 테두리로 갈린다 (${look})`, async ({ page }, info) => {
    await page.setViewportSize({ width: 1280, height: 900 })
    await page.addInitScript((value) => localStorage.setItem('fogmap.look', value), look)
    await fakeServer(page, user, server().handlers)
    await page.goto('/cases/7/shelf?tab=map')
    await painted(page)
    const color = (name: string) => page.evaluate((name) => { const at = document.body.appendChild(document.createElement('i')); at.style.color = `var(--${name})`; const got = getComputedStyle(at).color; at.remove(); return got }, name)
    for (const [n, name] of ['가져다 쓸 것', '실행 환경과 구조', '미리 확인할 것'].entries()) {
      const zone = page.getByRole('region', { name, exact: true })
      await expect(zone).toHaveCSS('border-left', `4px solid ${await color(`zone-${n + 1}`)}`)
      await expect(zone).toHaveCSS('background-color', await color(`zone-${n + 1}-2`))
    }
    await expect(isle(page, '데이터, 읽은 원문 2, 고른 것 1')).toHaveCSS('border', `2px solid ${await color('won')}`)
    await expect(isle(page, '라이선스·비용·보안, 읽은 원문 없음')).toHaveCSS('border-top', `3px solid ${await color('going')}`)
    await expect(isle(page, '스킬·MCP, 못 본 곳')).toHaveCSS('border', `1px dashed ${await color('left')}`)
    await page.locator('.isles-box').screenshot({ path: process.env.FOGMAP_SHOTS ? `${process.env.FOGMAP_SHOTS}/map-${look}.png` : info.outputPath('zones.png') })
  })
}

test('줄을 정해 두지 않은 새 자리도 빠지지 않고 칸이 생긴다', async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 900 })
  const { shelf, handlers } = server()
  shelf.slots = [...SLOTS!, { slot: '새 자리', flow_stage: 'release' }]
  await fakeServer(page, user, handlers)
  await page.goto('/cases/7/shelf?tab=map')
  await expect(page.locator('button.isle')).toHaveCount(19)
  expect(await overflow(page)).toBeLessThanOrEqual(0)
  await isle(page, '새 자리, 못 본 곳').click()
  await expect(panel(page, '새 자리')).toContainText('아직 찾아보지 않은 자리입니다')
})

test('범위 확인 때 종류를 고쳐 더해진 자리는 칸의 판, 순서도, 출처 경로에서 그렇다고 보인다', async ({ page }) => {
  const { shelf, flow, handlers } = server()
  const label = '범위 확인 때 종류를 고쳐 더해진 자리'
  shelf.slots = [...SLOTS!, ...KINDS.slice(0, 3)]
  shelf.late_slots = flow.late_slots = { label, slots: KINDS.slice(0, 3).map(({ slot }) => slot) }
  shelf.items!.push(item(9, '견본 부품', '붙는 프로그램', true))
  handlers['GET /candidates/:id/trace'] = () => [200, { field: '붙는 프로그램', field_note: label, site: 'example.org', page_url: 'https://example.org/9', reason: '맞음' }]
  await fakeServer(page, user, handlers)
  await page.goto('/cases/7/shelf?tab=map')
  await isle(page, /^붙는 프로그램/).click()
  await expect(panel(page, '붙는 프로그램')).toContainText(`${label}입니다`)
  await page.getByRole('button', { name: '견본 부품 근거' }).click()
  await expect(page.getByRole('dialog', { name: '견본 부품' })).toContainText(`붙는 프로그램 (${label})`)
  await page.getByRole('dialog', { name: '견본 부품' }).getByRole('button', { name: '닫기' }).click()
  await panel(page, '붙는 프로그램').getByRole('button', { name: '닫기' }).click()
  await isle(page, /^데이터/).click()
  await expect(panel(page, '데이터')).not.toContainText(label)
  await page.goto('/cases/7/shelf?tab=flow')
  await expect(page.getByText(`${label}: 붙는 프로그램, 끼워 넣는 법, 주고받는 방식`)).toBeVisible()
})

test('칸의 어디를 눌러도 열리고, 찾아본 곳과 못 본 곳을 다르게 말한다', async ({ page }) => {
  const { handlers } = server()
  await fakeServer(page, user, handlers)
  await page.goto('/cases/7/shelf?tab=map')
  await isle(page, /^인프라/).scrollIntoViewIfNeeded()
  const box = (await isle(page, /^인프라/).boundingBox())!
  await page.mouse.click(box.x + box.width - 5, box.y + box.height - 5)
  await expect(panel(page, '인프라')).toContainText('아직 찾아보지 않은 자리입니다')
  await panel(page, '인프라').getByRole('button', { name: '닫기' }).click()
  await isle(page, /^라이선스/).click()
  await expect(panel(page, '라이선스·비용·보안')).toContainText('찾아봤지만 읽은 원문이 없습니다.')
  await expect(panel(page, '라이선스·비용·보안')).toContainText('blocked.example.org: robots 가 막음')
})

test('휴대폰에서 맨 아래 칸을 눌러도 그 칸이 판에 가리지 않는다', async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 })
  const { handlers } = server()
  await fakeServer(page, user, handlers)
  await page.goto('/cases/7/shelf?tab=map')
  await isle(page, /^라이선스/).click()
  const top = (await panel(page, '라이선스·비용·보안').boundingBox())!.y
  await expect.poll(async () => { const box = (await isle(page, /^라이선스/).boundingBox())!; return box.y > 0 && box.y + box.height <= top }).toBe(true)
})

test('키보드만으로 칸을 열고, 고르고, 근거를 보고, 닫고, 조사를 맡긴다', async ({ page }) => {
  const { handlers } = server()
  const calls = await fakeServer(page, user, handlers)
  await page.goto('/cases/7/shelf?tab=map')
  await expect(page.locator('button.isle')).toHaveCount(18)
  const tabTo = async (name: string) => {
    for (let n = 0; n < 60; n++) {
      if (await page.evaluate((want) => (document.activeElement?.getAttribute('aria-label') ?? document.activeElement?.textContent) === want, name)) return
      await page.keyboard.press('Tab')
    }
    throw new Error(`Tab 으로 닿지 않음: ${name}`)
  }
  await tabTo('데이터, 읽은 원문 2, 고른 것 1')
  await page.keyboard.press('Enter')
  await expect(page.getByRole('heading', { name: '데이터' })).toBeFocused()
  await tabTo('실험 자료 E 고르기')
  await page.keyboard.press('Enter')
  await expect(page.getByRole('button', { name: '실험 자료 E 고르기 취소' })).toBeFocused()
  await expect(panel(page, '데이터')).toContainText('저장했습니다')
  expect(calls.filter(({ key }) => key === 'PUT /cases/7/selection').map(({ body }) => body.candidate_ids)).toEqual([[1, 3]])
  await tabTo('실험 자료 E 근거')
  await page.keyboard.press('Enter')
  await expect(page.getByRole('dialog', { name: '실험 자료 E' })).toContainText('https://example.org/3')
  await page.keyboard.press('Escape') // 서랍만 닫힌다
  await expect(page.getByRole('dialog')).toHaveCount(0)
  await expect(panel(page, '데이터')).toBeVisible()
  await expect(page.getByRole('button', { name: '실험 자료 E 근거' })).toBeFocused()
  await page.keyboard.press('Escape')
  await expect(panel(page, '데이터')).toHaveCount(0)
  await expect(isle(page, '데이터, 읽은 원문 2, 고른 것 2')).toBeFocused()

  await tabTo('인프라, 못 본 곳')
  await page.keyboard.press('Enter')
  await tabTo('여기 조사 맡기기')
  await page.keyboard.press('Enter')
  await expect(page.getByLabel('추가할 볼 곳(한 줄에 하나)')).toHaveValue('인프라: 이 목적에 쓸 만한 것')
})

test('지도에서 고른 것이 서가 표에 그대로 보이고, 서가에서 뺀 것이 지도에 그대로 보인다', async ({ page }) => {
  const { shelf, handlers } = server()
  let down = false // 다시 받지 못해도 받아 둔 것만으로 맞아야 한다
  handlers['GET /cases/7/shelf'] = () => (down ? [500, {}] : [200, shelf])
  await fakeServer(page, user, handlers)
  await page.goto('/cases/7/shelf?tab=map')
  await isle(page, /^데이터/).click()
  down = true
  await page.getByRole('button', { name: '실험 자료 E 고르기' }).click()
  await expect(panel(page, '데이터')).toContainText('저장했습니다')
  await page.getByRole('navigation', { name: '서가 탭' }).getByRole('link', { name: '서가' }).click()
  await expect(page.getByLabel('실험 자료 E 선택')).toBeChecked()
  await page.getByLabel('위성 자료 B 선택').uncheck()
  await page.getByRole('link', { name: '셋업 지도' }).click()
  await expect(isle(page, '데이터, 읽은 원문 2, 고른 것 1')).toBeVisible()
})

test('저장이 실패하면 까닭을 보이고, 지도와 서가 표가 모두 저장된 선택으로 돌아간다', async ({ page }) => {
  const { handlers } = server()
  handlers['PUT /cases/7/selection'] = () => [500, { code: 'down', message: '저장하지 못했습니다.' }]
  await fakeServer(page, user, handlers)
  await page.goto('/cases/7/shelf?tab=map')
  await isle(page, /^데이터/).click()
  await page.getByRole('button', { name: '실험 자료 E 고르기' }).click()
  await expect(panel(page, '데이터').getByRole('alert')).toHaveText('저장하지 못했습니다.')
  await expect(page.getByRole('button', { name: '실험 자료 E 고르기', exact: true })).toBeVisible()
  await expect(isle(page, '데이터, 읽은 원문 2, 고른 것 1')).toBeVisible()
  await page.getByRole('navigation', { name: '서가 탭' }).getByRole('link', { name: '서가' }).click()
  await expect(page.getByLabel('위성 자료 B 선택')).toBeChecked()
  await expect(page.getByLabel('실험 자료 E 선택')).not.toBeChecked()
})

test('근거 없는 항목과 확정한 선택은 까닭과 함께 잠긴다', async ({ page }) => {
  const { detail, handlers } = server()
  const calls = await fakeServer(page, user, handlers)
  await page.goto('/cases/7/shelf?tab=map')
  await isle(page, /^라이브러리/).click()
  await expect(page.getByRole('button', { name: '지수 도구 C 고르기' })).toHaveAccessibleDescription('확인 페이지가 없어 고를 수 없습니다')
  detail.status = 'selected'
  await page.reload()
  await isle(page, /^데이터/).click()
  await page.getByRole('button', { name: '위성 자료 B 고르기 취소' }).click({ force: true })
  await expect(page.getByRole('button', { name: '위성 자료 B 고르기 취소' })).toHaveAccessibleDescription(/확정한 선택은 바꾸지 않습니다/)
  expect(calls.filter(({ key }) => key.startsWith('PUT'))).toEqual([])
})

test('조사가 도는 동안에도 보이고, 원문을 읽으면 칸이 켜지며 한 번 읽어 준다. 그동안 고르기와 맡기기는 잠긴다', async ({ page }) => {
  const { detail, shelf, handlers } = server()
  detail.status = 'researching'
  delete shelf.bundle_version
  await page.clock.install()
  await fakeServer(page, user, handlers)
  await page.goto('/cases/7/shelf?tab=map')
  await expect(isle(page, '스킬·MCP, 조사 중')).toHaveClass(/is-searching/)
  await isle(page, /^데이터/).click()
  await expect(page.getByRole('button', { name: '실험 자료 E 고르기' })).toHaveAccessibleDescription('조사가 끝나면 고를 수 있습니다')
  await isle(page, /^인프라/).click()
  await expect(page.getByRole('button', { name: '여기 조사 맡기기' })).toHaveAccessibleDescription('조사가 끝나면 이 자리를 더 맡길 수 있습니다')
  shelf.items!.push(item(5, '새 도구', '스킬·MCP', true))
  await page.clock.runFor(5_500)
  await expect(isle(page, '스킬·MCP, 읽은 원문 1, 고른 것 1')).toHaveClass(/is-clear/)
  await expect(page.getByRole('status').filter({ hasText: '스킬·MCP, 읽은 원문 1' })).toHaveCount(1)
  // 끝나면 묶음까지 받아 고를 수 있다
  detail.status = 'shelf'
  shelf.bundle_version = 1
  await page.clock.runFor(6_000)
  await isle(page, /^데이터/).click()
  await expect(page.getByRole('button', { name: '실험 자료 E 고르기' })).not.toHaveAttribute('aria-disabled')
})

test('켜진 칸에서도 그 자리의 조사를 더 맡길 수 있고, 조사가 도는 동안에는 까닭과 함께 잠긴다', async ({ page }) => {
  const { detail, shelf, plan, handlers } = server()
  await fakeServer(page, user, handlers)
  await page.goto('/cases/7/shelf?tab=map')
  const ask = page.getByRole('button', { name: '여기 조사 맡기기' })
  await isle(page, /^데이터/).click()
  await expect(isle(page, /^데이터/)).toHaveClass(/is-clear/)
  await ask.click()
  await expect(page.getByLabel('추가할 볼 곳(한 줄에 하나)')).toHaveValue('데이터: 이 목적에 쓸 만한 것')

  detail.status = 'extra_researching'
  shelf.read_only = true
  plan.items!.push({ item_no: 3, slot: '데이터', flow_stage: 'data', included: true, reason: '더 맡김' }, { item_no: 4, slot: '인프라', flow_stage: 'release', included: true, reason: '더 맡김' })
  plan.diff = [{ item_no: 1, change: 'kept' }, { item_no: 2, change: 'kept' }, { item_no: 3, change: 'added' }, { item_no: 4, change: 'added' }]
  await page.goto('/cases/7/shelf?tab=map')
  for (const [name, look] of [[/^데이터/, /is-clear/], [/^인프라/, /is-searching/]] as const) {
    await isle(page, name).click()
    await expect(isle(page, name)).toHaveClass(look)
    await expect(ask).toHaveAccessibleDescription('추가 조사가 끝날 때까지 서가를 바꾸지 않습니다')
    await ask.click({ force: true })
    await expect(page).toHaveURL(/tab=map/)
  }
})

test('받지 못한 것이 있으면 못 본 곳이라고 하지 않는다', async ({ page }) => {
  const { handlers } = server()
  handlers['GET /cases/7/flow'] = () => [403, { code: 'forbidden', message: '볼 수 없습니다.' }]
  await fakeServer(page, user, handlers)
  await page.goto('/cases/7/shelf?tab=map')
  await expect(page.getByRole('alert')).toHaveText('볼 수 없습니다.')
  await expect(page.locator('button.isle')).toHaveCount(0)
})

test('고른 것의 이름이 칸에 있고, 여럿이면 나머지는 수로 적는다', async ({ page }) => {
  const { shelf, handlers } = server()
  await fakeServer(page, user, handlers)
  await page.goto('/cases/7/shelf?tab=map')
  await expect(isle(page, /^데이터/).locator('.won')).toHaveText('위성 자료 B')
  await expect(isle(page, /^라이브러리/).locator('.won')).toHaveCount(0)
  shelf.selection = { status: 'draft', candidate_ids: [1, 3] }
  await page.reload()
  await expect(isle(page, /^데이터/).locator('.won')).toHaveText('위성 자료 B 외 1')
})

const NOTE = '확신은 찾은 것 하나가 맞을 가능성이고, 이것은 있는 것 가운데 얼마나 찾았는지입니다.'
type Missed = NonNullable<components['schemas']['Proof']['missed']>
/** 데이터에서 하나를 놓쳤고, 셋은 어느 자리의 것인지 모른다 */
const MISSED: Missed = {
  status: 'compared', listed: 7, found: 3, not_found: 4, percent: 43, line: '다른 목록의 7개 가운데 3개(43%)를 우리 검색도 찾음. 4개는 우리에게 없던 것', note: NOTE, slot_unknown: 3,
  slots: SLOTS!.map(({ slot }) => slot === '데이터' ? { slot, listed: 4, found: 3, not_found: 1, line: '알 수 있는 4개 가운데 3개를 우리 검색도 찾음' } : { slot, listed: 0, found: 0, not_found: 0, line: '이 자리의 것으로 알 수 있는 것이 없음' }),
}

for (const width of [1280, 390]) {
  test(`칸과 판에 그 자리에서 놓쳤을 정도가 확신과 다른 수라는 말과 함께 보인다 (${width})`, async ({ page }, info) => {
    await page.setViewportSize({ width, height: 900 })
    const { handlers } = server()
    handlers['GET /cases/7/proof'] = () => [200, { missed: MISSED }]
    await fakeServer(page, user, handlers)
    await page.goto('/cases/7/shelf?tab=map')
    await expect(isle(page, '데이터, 읽은 원문 2, 고른 것 1, 놓침 1')).toBeVisible()
    await expect(isle(page, '아키텍처, 못 본 곳')).toBeVisible()
    await painted(page)
    expect(await overflow(page)).toBeLessThanOrEqual(0)
    const boxes = await page.locator('button.isle').evaluateAll((all) => all.map((each) => { const { left, right, top, bottom } = each.getBoundingClientRect(); return { left, right, top, bottom } }))
    expect(boxes.flatMap((a, i) => boxes.slice(i + 1).filter((b) => a.left < b.right && b.left < a.right && a.top < b.bottom && b.top < a.bottom))).toEqual([])
    await page.locator('.isles-box').screenshot({ path: info.outputPath(`missed-map-${width}.png`) })
    await isle(page, /^데이터/).click()
    const box = panel(page, '데이터').getByRole('region', { name: '이 자리에서 놓쳤을 정도' })
    await expect(box).toContainText('알 수 있는 4개 가운데 3개를 우리 검색도 찾음')
    await expect(box).toContainText('3개는 어느 자리의 것인지 몰라')
    await expect(box).toContainText(NOTE)
    await box.scrollIntoViewIfNeeded()
    await page.waitForTimeout(500) // 다가가는 움직임이 끝난 그림
    await page.screenshot({ path: info.outputPath(`missed-panel-${width}.png`) })
  })
}

test('끝난 조사의 칸은 그대로이고 판에는 값 없음, 견줄 목록이 없으면 견줄 목록 없음이라고 한다', async ({ page }, info) => {
  const { handlers } = server()
  let missed: Partial<Missed> = { ...MISSED, slots: null, slot_unknown: null }
  handlers['GET /cases/7/proof'] = () => [200, { missed }]
  await fakeServer(page, user, handlers)
  const box = panel(page, '데이터').getByRole('region', { name: '이 자리에서 놓쳤을 정도' })
  const open = async () => {
    await page.goto('/cases/7/shelf?tab=map')
    await expect(page.getByRole('region', { name: '조사가 놓쳤을 정도' })).toBeVisible()
    await expect(page.getByText('놓침')).toHaveCount(0)
    await isle(page, '데이터, 읽은 원문 2, 고른 것 1').click()
  }
  await open()
  await expect(box).toContainText('값 없음')
  await expect(box).not.toContainText('0')
  await box.scrollIntoViewIfNeeded()
  await page.waitForTimeout(500)
  await page.screenshot({ path: info.outputPath('missed-none.png') })
  missed = { status: 'compared', listed: 7, found: 3, not_found: 4, percent: 43, line: MISSED.line, note: NOTE } // 자리 칸을 모르는 옛 서버
  await open()
  await expect(box).toContainText('값 없음')
  missed = { status: 'no_list', listed: null, found: null, not_found: null, percent: null, line: '견줄 목록 없음', note: NOTE, slots: null, slot_unknown: null }
  await open()
  await expect(box).toContainText('견줄 목록 없음')
  await expect(box).not.toContainText('값 없음')
})

/** 넓은 배치가 가장 좁아지는 폭(721)의 둘레와 좁은 배치의 양 끝 */
const WIDTHS = [360, 390, 520, 720, 721, 722, 730, 740, 760, 768, 800, 840, 880, 900, 920, 1000, 1100, 1280]
for (const count of [22, 21, 18, 14, 12]) {
  test(`이웃한 칸에 모두 놓침이 있고 이름이 길어도 어느 폭에서나 칸끼리 겹치지 않는다 (칸 ${count}개)`, async ({ page }, info) => {
    const { handlers, shelf } = server()
    if (count > 18) shelf.slots = [...SLOTS!, ...KINDS.slice(0, count - 18)]
    if (count === 14) shelf.slots = FOURTEEN
    if (count === 12) delete shelf.slots
    const names = [...(count >= 18 ? shelf.slots! : FOURTEEN).map(({ slot }) => slot!), ...(count === 12 ? ['진행 방법론·표준'] : [])]
    // 섬마다 원문 12, 고른 것 3
    shelf.items = names.flatMap((slot, at) => Array.from({ length: 12 }, (_, n) => item(at * 100 + n + 1, `${slot} ${n}`, slot, n < 3)))
    const slots = names.map((slot) => ({ slot, listed: 12, found: 0, not_found: 12, line: '' }))
    handlers['GET /cases/7/proof'] = () => [200, { missed: { ...MISSED, slots } }]
    await fakeServer(page, user, handlers)
    await page.goto('/cases/7/shelf?tab=map')
    await expect(page.locator('button.isle', { hasText: '원문 12 · 고른 것 3놓침 12' })).toHaveCount(count)
    const covered: string[] = []
    for (const width of WIDTHS) {
      await page.setViewportSize({ width, height: 900 })
      await painted(page)
      await page.waitForFunction(() => document.getAnimations().every(({ playState }) => playState !== 'running')) // 옮겨 가는 움직임이 끝난 뒤
      const boxes = await page.locator('button.isle').evaluateAll((all) => all.map((each) => { const { left, right, top, bottom } = each.getBoundingClientRect(); return { name: each.querySelector('b')!.textContent, left, right, top, bottom } }))
      covered.push(...boxes.flatMap((a, i) => boxes.slice(i + 1).filter((b) => a.left < b.right && b.left < a.right && a.top < b.bottom && b.top < a.bottom)
        .map((b) => `${width}: ${a.name} / ${b.name} ${(Math.min(a.right, b.right) - Math.max(a.left, b.left)).toFixed(1)}x${(Math.min(a.bottom, b.bottom) - Math.max(a.top, b.top)).toFixed(1)}`)))
      if (width === 721) await page.locator('.isles-box').screenshot({ path: info.outputPath(`missed-all-${count}-721.png`) })
    }
    expect(covered).toEqual([])
  })
}
