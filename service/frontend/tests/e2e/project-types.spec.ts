import { expect, test, type Page } from '@playwright/test'
import type { components } from '../../src/api/schema'
import { fakeServer, user, watchMotion, type Handlers } from './fake'

type Plan = components['schemas']['ScopePlan']
const NAMES = [['web', '웹 서비스'], ['desktop', '설치형 프로그램'], ['mobile', '휴대전화 앱'], ['library', '라이브러리'], ['research', '연구 코드'], ['data', '자료 처리'],
  ['cli', 'CLI 도구'], ['plugin', '플러그인·MCP'], ['server', '서버와 API'], ['notebook', '분석 노트북']] as const

const MORE = '고르면 더 찾는 자리가 있는 종류: CLI 도구(붙는 프로그램, 끼워 넣는 법, 명령과 선택지), 플러그인·MCP(붙는 프로그램, 끼워 넣는 법, 주고받는 방식)'

for (const width of [1280, 390]) {
  test(`짐작한 종류와 보통 필요 없는 자리를 보이고, 사람이 고치고 끄고 켠다 (${width})`, async ({ page }) => {
    await page.setViewportSize({ width, height: 900 })
    const plan: Plan = {
      version_no: 1, status: 'draft',
      project_types: { source: 'guess', types: NAMES.map(([key, name]) => ({ key, name, chosen: key === 'web' })), more: MORE },
      advice: [{ slot: '스킬·MCP', why: '공개된 웹 서비스 60곳 가운데 7곳에서만 보임' }],
      items: [{ item_no: 1, slot: '데이터', flow_stage: 'data', included: true, site_name: '열린 자료', reason: '무료' }, { item_no: 2, slot: '스킬·MCP', flow_stage: 'build', included: true, site_name: '스킬 모음', reason: '있으면 빠름' }],
    }
    const handlers: Handlers = {
      'GET /cases/7': () => [200, { case_id: 7, status: 'scope_pending', clarify: [], rail: { scope: { state: '대기' } } }], 'GET /cases/7/scope': () => [200, plan],
      'PATCH /cases/7/scope': ({ body }) => { for (const { item_no, included } of body.items) plan.items!.find((item) => item.item_no === item_no)!.included = included; return [200, plan] },
      'PUT /cases/7/project-types': ({ body }) => { plan.project_types = { source: 'human', types: NAMES.map(([key, name]) => ({ key, name, chosen: body.types.includes(key) })) }; plan.advice = []; return [200, plan] },
    }
    const calls = await fakeServer(page, user, handlers)
    await page.goto('/cases/7/scope')
    const box = page.getByRole('region', { name: '프로젝트의 종류' })
    await expect(box).toContainText('맞춰 미리 선택했습니다')
    await expect(box).toContainText(MORE)
    await expect(box.getByRole('button', { name: '웹 서비스' })).toHaveAttribute('aria-pressed', 'true')
    await expect(box).toContainText('7곳에서만 보임. 지금은 조사함') // 저절로 끄지 않는다
    await box.getByRole('button', { name: '스킬·MCP 조사하지 않기' }).click()
    await expect(box.getByRole('button', { name: '스킬·MCP 다시 조사하기' })).toBeVisible()
    expect(calls.find((each) => each.key === 'PATCH /cases/7/scope')!.body).toEqual({ items: [{ item_no: 2, included: false }] })
    await box.getByRole('button', { name: '연구 코드' }).click()
    await expect(box).toContainText('직접 선택했습니다')
    expect(calls.find((each) => each.key === 'PUT /cases/7/project-types')!.body).toEqual({ types: ['web', 'research'] })
    await expect(box).not.toContainText('보통 필요 없는 자리')
    expect(await page.evaluate(() => document.documentElement.scrollWidth - innerWidth)).toBeLessThanOrEqual(0)
  })
}

for (const reducedMotion of ['no-preference', 'reduce'] as const) {
  test(`종류를 고치면 더해진 줄과 수가 바뀌고, 빠진 줄은 남지 않는다 (${reducedMotion})`, async ({ page }) => {
    await page.emulateMedia({ reducedMotion })
    const row = (item_no: number, site_name: string) => ({ item_no, slot: '인프라', flow_stage: 'release' as const, included: true, site_name, reason: '이유' })
    const plan: Plan = { version_no: 1, status: 'draft', items: [row(1, '처음 것')], project_types: { source: 'guess', types: NAMES.map(([key, name]) => ({ key, name, chosen: key === 'web' })) } }
    await fakeServer(page, user, {
      'GET /cases/7': () => [200, { case_id: 7, status: 'scope_pending', clarify: [], rail: {} }], 'GET /cases/7/scope': () => [200, plan],
      'PUT /cases/7/project-types': ({ body }) => { const cli = body.types.includes('cli'); plan.project_types!.types = NAMES.map(([key, name]) => ({ key, name, chosen: body.types.includes(key) })); plan.items = cli ? [row(1, '처음 것'), row(2, '더해진 것')] : [row(1, '처음 것')]; return [200, plan] },
    })
    const motion = await watchMotion(page)
    await page.goto('/cases/7/scope')
    const cell = page.getByRole('group', { name: '내놓기' })
    await expect(cell.locator('b')).toHaveText('내놓기1')
    expect(await motion.read()).toEqual([]) // 처음에는 움직이지 않는다
    const cli = page.getByRole('button', { name: 'CLI 도구' })
    const moved = reducedMotion !== 'reduce'
    /** 보통 설정이면 끝까지 돌기를 기다려 수를 견주고, 줄이기 설정이면 그만큼 기다려도 아무것도 없다 */
    const check = async (ends: Record<string, number>) => {
      if (moved) for (const [what, times] of Object.entries(ends)) await expect.poll(() => motion.count(what), what).toBe(times)
      else { await page.waitForTimeout(1500); expect(await motion.read()).toEqual([]) }
      await motion.clear()
    }
    await cli.click()
    await expect(cell.getByText('더해진 것')).toBeVisible()
    // 더해진 줄만 펴지고 한 번 칠해진다. 숫자는 옛 것과 새 것이 엇갈린다
    await check({ 'grid-template-rows end': 1, 't-subtle-in end': 1, 't-subtle-out start': 1, 't-row-flash start': 1, 't-row-flash end': 1 })
    await expect(cell.locator('b')).toHaveText('내놓기2')
    await expect(cell.locator('b small *')).toHaveCount(0)
    await cli.click()
    // 빠진 줄은 끝까지 접힌 뒤에 없어진다
    await check({ 'grid-template-rows end': 1, 'grid-template-rows cancel': 0, 't-subtle-in end': 1, 't-row-flash start': 0 })
    await expect(cell.locator('b')).toHaveText('내놓기1')
    await expect(cell.locator('.t-row')).toHaveCount(1)
    await expect(cell).not.toContainText('더해진 것')
  })
}

test('수가 바뀌는 동안에도 낭독에는 지금 숫자만 있다', async ({ page }) => {
  const row = (item_no: number) => ({ item_no, slot: '인프라', flow_stage: 'release' as const, included: true, site_name: `것 ${item_no}`, reason: '이유' })
  const types = (cli: boolean) => ({ source: 'human' as const, types: NAMES.map(([key, name]) => ({ key, name, chosen: key === 'web' || (cli && key === 'cli') })) })
  const plan: Plan = { version_no: 1, status: 'draft', items: [row(1)], project_types: types(false) }
  await fakeServer(page, user, {
    'GET /cases/7': () => [200, { case_id: 7, status: 'scope_pending', clarify: [], rail: {} }], 'GET /cases/7/scope': () => [200, plan],
    'PUT /cases/7/project-types': () => [200, { ...plan, items: [row(1), row(2)], project_types: types(true) }],
  })
  await page.goto('/cases/7/scope')
  await page.addStyleTag({ content: ':root { --subtle-dur: 60s !important }' }) // 가운데에 멈춘 것처럼 늦춘다
  const count = page.getByRole('group', { name: '내놓기' }).locator('b')
  await page.getByRole('button', { name: 'CLI 도구' }).click()
  await expect(count.locator('.t-subtle-old')).toHaveText('1')
  expect(await count.ariaSnapshot()).toMatch(/내놓기\s*2/)
  expect(await count.ariaSnapshot()).not.toContain('1')
  await count.locator('.t-subtle-new').evaluate((digit) => digit.getAnimations().forEach((each) => each.finish()))
  await expect(count).toHaveText('내놓기2')
})

// 첫 화면에서 고르기 (결정 110). 짐작하는 규칙은 서버의 시험이 보고, 여기서는 준 답을 어떻게 보이고 보내는지 본다
const WANT = '무엇을 만들고 싶으세요?'
function first(extra: Handlers = {}): Handlers {
  return {
    'POST /project-types/guess': ({ body }) => [200, { types: body.want?.includes('웹') ? ['web'] : body.want?.includes('앱') ? ['mobile'] : [] }],
    'POST /cases': () => [201, { case_id: 7, status: 'scope_pending', clarify: [{ question_id: 1, question: '혼자 쓰나요?', suggested_answer: '예' }], rail: {} }], ...extra,
  }
}
const ask = (page: Page) => page.getByRole('group', { name: '무엇에 가까운가요?' })
const pressed = (page: Page) => ask(page).locator('button[aria-pressed="true"]')
const sent = (calls: { key: string; body: any }[]) => calls.find((each) => each.key === 'POST /cases')!.body
async function begin(page: Page) {
  await page.getByRole('button', { name: '시작', exact: true }).click()
  await expect(page).toHaveURL(/\/cases\/7\/scope$/)
}

for (const width of [1280, 390]) {
  test(`첫 화면: 짐작이 미리 골라져 있고 한 번 눌러 고친다 (${width})`, async ({ page }, info) => {
    await page.setViewportSize({ width, height: 900 })
    const calls = await fakeServer(page, user, first())
    await page.goto('/')
    await expect(ask(page).getByRole('button')).toHaveText(NAMES.map(([, name]) => name))
    await expect(pressed(page)).toHaveCount(0)
    await page.getByLabel(WANT).fill('달 탐사 로버의 경로를 짜는 웹 서비스')
    await expect(pressed(page)).toHaveText(['웹 서비스'])
    await expect(ask(page)).toContainText('맞춰 미리 선택했습니다')
    await page.screenshot({ path: process.env.FOGMAP_SHOTS ? `${process.env.FOGMAP_SHOTS}/종류_${width}.png` : info.outputPath(`종류_${width}.png`), fullPage: true })
    expect(await page.evaluate(() => document.documentElement.scrollWidth - innerWidth)).toBeLessThanOrEqual(0)
    await ask(page).getByRole('button', { name: '라이브러리' }).click()
    await expect(pressed(page)).toHaveText(['라이브러리'])
    await expect(ask(page)).toContainText('직접 선택했습니다')
    // 고른 뒤에 글을 고쳐도 고른 것이 남는다
    await page.getByLabel(WANT).fill('달 탐사 로버의 경로를 짜는 휴대폰 앱')
    await page.waitForTimeout(700)
    await expect(pressed(page)).toHaveText(['라이브러리'])
    await begin(page)
    expect(sent(calls).project_types).toEqual(['library'])
  })
}

test('첫 화면: 맞는 낱말이 없으면 비어 있고, 글을 고치면 짐작도 따라 바뀐다. 손대지 않으면 보내지 않는다', async ({ page }) => {
  const calls = await fakeServer(page, user, first())
  await page.goto('/')
  await page.getByLabel(WANT).fill('화분에 물 줄 날 알리기')
  await expect.poll(() => calls.some((each) => each.key === 'POST /project-types/guess')).toBe(true)
  await expect(pressed(page)).toHaveCount(0)
  await page.getByLabel(WANT).fill('화분에 물 줄 날 알리는 앱')
  await expect(pressed(page)).toHaveText(['휴대전화 앱'])
  await page.getByLabel(WANT).fill('화분에 물 줄 날 알리는 웹사이트')
  await expect(pressed(page)).toHaveText(['웹 서비스'])
  await page.getByLabel(WANT).fill('')
  await expect(pressed(page)).toHaveCount(0)
  await page.getByLabel(WANT).fill('화분에 물 줄 날 알리는 앱')
  await expect(pressed(page)).toHaveText(['휴대전화 앱'])
  await begin(page)
  expect(sent(calls)).not.toHaveProperty('project_types') // 짐작은 서버가 짐작이라고 적는다
})

test('첫 화면: 맞는 것이 없으면 고른 것을 다시 눌러 비운다', async ({ page }) => {
  const calls = await fakeServer(page, user, first())
  await page.goto('/')
  await page.getByLabel(WANT).fill('손으로 만드는 웹 모양 장식')
  await pressed(page).click()
  await expect(pressed(page)).toHaveCount(0)
  await expect(ask(page)).toContainText('비워 두었습니다')
  await begin(page)
  expect(sent(calls).project_types).toEqual([])
})

test('첫 화면: 짐작을 못 받아도(배포하는 동안의 옛 서버) 고르고 시작할 수 있다', async ({ page }) => {
  const handlers = first()
  delete handlers['POST /project-types/guess']
  const calls = await fakeServer(page, user, handlers)
  await page.goto('/')
  await page.getByLabel(WANT).fill('달 지도를 보는 웹 서비스')
  await expect.poll(() => calls.some((each) => each.key === 'POST /project-types/guess')).toBe(true)
  await expect(pressed(page)).toHaveCount(0)
  await expect(page.locator('.idea').getByRole('alert')).toHaveCount(0)
  await ask(page).getByRole('button', { name: '웹 서비스' }).click()
  await begin(page)
  expect(sent(calls).project_types).toEqual(['web'])
})
