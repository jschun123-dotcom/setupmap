import { expect, test, type Page } from '@playwright/test'
import type { components } from '../../src/api/schema'
import { fakeServer, user, type Handlers } from './fake'

const SEEN = '적은 내용은 다른 사람도 볼 수 있습니다'
const guest: components['schemas']['Me'] = { user_id: 7, display_name: '체험 계정', user_role: 'user', orgs: [], guest: true }
const account = { login_id: 'guest', password: 'shown-to-all' }

/** 로그인 전에는 401 인 가짜 서버. 로그인 단추가 보낸 본문은 sent 에 남는다. */
async function door(page: Page, open: boolean) {
  const sent: unknown[] = []
  let inside = false
  await page.route('**/api/v1/**', (route) => {
    const path = new URL(route.request().url()).pathname.replace('/api/v1', '')
    if (path === '/health') return route.fulfill({ json: { db: 'ok', judge: { status: 'none' }, worker: {} } })
    if (path === '/auth/tour') return route.fulfill({ json: { open: false } })
    if (path === '/auth/guest') return route.fulfill({ json: open ? { open, ...account } : { open } })
    if (path === '/auth/login') { sent.push(route.request().postDataJSON()); inside = true; return route.fulfill({ status: 204 }) }
    if (!inside) return route.fulfill({ status: 401, json: { code: 'unauthenticated', message: '로그인이 필요합니다.' } })
    return path === '/me' ? route.fulfill({ json: guest }) : route.fulfill({ json: [] })
  })
  return sent
}

for (const width of [1280, 390]) {
  test(`로그인 화면에 적힌 체험 계정으로 한 번에 들어간다 (${width})`, async ({ page }, info) => {
    await page.setViewportSize({ width, height: 900 })
    const sent = await door(page, true)
    await page.goto('/login')
    const box = page.getByRole('region', { name: '수업용 체험 계정' })
    for (const text of [account.login_id, account.password, SEEN, '지우는 단추는 아직 없습니다. 발표 뒤에 넣을 예정입니다']) await expect(box.getByText(text)).toBeVisible()
    expect((await box.boundingBox())!.y).toBeGreaterThan((await page.getByLabel('비밀번호', { exact: true }).boundingBox())!.y) // 로그인 칸 아래
    expect(await page.evaluate(() => document.documentElement.scrollWidth - innerWidth)).toBeLessThanOrEqual(0)
    await page.screenshot({ path: info.outputPath('guest-login.png'), fullPage: true })
    await box.getByRole('button', { name: '체험 계정으로 시작' }).click()
    await expect(page).toHaveURL(/\/$/)
    await expect(page.getByRole('banner').getByText('체험 계정')).toBeVisible()
    expect(sent).toEqual([account])
  })
}

test('켜 두지 않았으면 로그인 화면에 아무것도 없다', async ({ page }) => {
  await door(page, false)
  await page.goto('/login')
  await expect(page.getByLabel('아이디')).toBeVisible()
  await expect(page.getByText('체험 계정')).toHaveCount(0)
})

test('새 조사 화면이 다른 사람도 본다고 알리고, 다 쓴 날에는 언제 되는지 보인다', async ({ page }, info) => {
  const message = '오늘 체험 계정으로 할 수 있는 조사 10건을 모두 썼습니다. 내일 0시(한국 시간)부터 다시 할 수 있습니다.'
  await fakeServer(page, guest, { 'POST /cases': () => [429, { code: 'guest_limit', message }] })
  await page.goto('/')
  await expect(page.getByText(SEEN)).toBeVisible()
  await page.getByLabel('무엇을 만들고 싶으세요?').fill('화분에 물 줄 날 알리기')
  await page.getByRole('button', { name: '시작', exact: true }).click()
  await expect(page.getByText(message)).toBeVisible()
  await expect(page.getByLabel('무엇을 만들고 싶으세요?')).toHaveValue('화분에 물 줄 날 알리기')
  await page.screenshot({ path: info.outputPath('guest-new.png'), fullPage: true })
})

test('막힌 단추는 까닭을 보이고 서버를 부르지 않는다', async ({ page }) => {
  const setup = { setup_id: 5, case_id: 3, version_no: 1, status: 'draft', parts: [{ candidate_id: 1, name: '부품', slot: '도구', grade: 'required', included: true, scan: { state: 'passed' } }], proposals: [] }
  const handlers: Handlers = {
    'GET /agent/tokens': () => [200, []],
    'GET /env-card': () => [200, { language: 'Python', framework: null, dependencies: null }],
    'GET /setups/5': () => [200, setup],
    'GET /cases/3': () => [200, { case_id: 3, status: 'setup', rail: { scope: {}, research: {}, shelf: {}, setup: {} } }],
  }
  const calls = await fakeServer(page, guest, handlers)
  for (const [url, button, why] of [['/settings/tokens', '토큰 발급', /토큰을 만들 수 없습니다/], ['/cases/3/setup/5', '체험 실행', /셋업을 띄울 수 없습니다/]] as const) {
    await page.goto(url)
    const locked = page.getByRole('button', { name: button })
    await expect(locked).toHaveAttribute('aria-disabled', 'true')
    await expect(locked).toHaveAccessibleDescription(why)
    await locked.click({ force: true })
  }
  await expect(page.getByRole('button', { name: '도커 컴포즈 내려받기' })).not.toHaveAttribute('aria-disabled', 'true')
  // 내 도구는 단추를 두지 않고 까닭을 글로 보인다. 지금 값은 그대로 볼 수 있다
  await page.goto('/env-card')
  await expect(page.getByRole('note')).toContainText('체험 계정에서는 내 도구를 고칠 수 없습니다. 함께 쓰는 다른 사람의 셋업까지 바뀌기 때문입니다.')
  await expect(page.getByRole('region', { name: '지금 내 도구' })).toContainText('Python')
  await expect(page.getByRole('main').getByRole('button')).toHaveCount(0)
  expect(calls.filter(({ key }) => !key.startsWith('GET'))).toEqual([])
})

test('체험 계정으로 들어오면 메인에서 바로 적고 시작해 탐색 범위 확인으로 간다', async ({ page }) => {
  const calls = await fakeServer(page, guest, {
    'GET /cases': () => [200, []],
    'POST /cases': () => [201, { case_id: 3, status: 'scope_pending' }],
    'GET /cases/3': () => [200, { case_id: 3, status: 'scope_pending', clarify: [{ question_id: 1, question: '작은 것까지 찾을까요?', suggested_answer: '아니요' }], rail: {} }],
  })
  await page.goto('/')
  await expect(page.getByRole('main').getByRole('note').filter({ hasText: SEEN })).toBeVisible()
  await expect(page.getByRole('navigation', { name: '주 메뉴' }).getByRole('link', { name: '내 도구' })).toBeVisible()
  await expect(page.getByText('환경 카드')).toHaveCount(0)
  await page.getByRole('button', { name: '달 새 충돌구 탐지 서비스' }).click()
  await page.getByRole('button', { name: '시작', exact: true }).click()
  await expect(page).toHaveURL(/\/cases\/3\/scope$/)
  await expect(page.getByText('작은 것까지 찾을까요?')).toBeVisible()
  expect(calls.find(({ key }) => key === 'POST /cases')?.body.want).toBe('달 새 충돌구 탐지 서비스')
})

test('다른 계정에는 안내가 없다', async ({ page }) => {
  await fakeServer(page, user)
  await page.goto('/')
  await expect(page.getByRole('heading', { name: '무엇을 만들고 싶으세요?' })).toBeVisible()
  await expect(page.getByText(SEEN)).toHaveCount(0)
})

for (const width of [1280, 390]) {
  test(`적기 전에 무엇이 저장되고 누가 보는지 알린다 (${width})`, async ({ page }, info) => {
    await page.setViewportSize({ width, height: 900 })
    for (const [name, me, sees, never] of [['mine', user, '화면에서 나만 볼 수 있습니다', '누구나 볼 수 있습니다'], ['guest', guest, '체험 계정으로 들어온 누구나 볼 수 있습니다', '나만 볼 수 있습니다']] as const) {
      await page.unrouteAll()
      await fakeServer(page, me, { 'GET /cases': () => [200, []] })
      await page.goto('/')
      const more = page.locator('.kept')
      await expect(more.getByText('저장하는 것과 지우는 법')).toBeVisible()
      await page.screenshot({ path: info.outputPath(`${name}-closed.png`) })
      await more.getByText('저장하는 것과 지우는 법').click()
      for (const text of [sees, '언어 모델과 판정 모델이 적은 글을 읽습니다', '두는 기간은 운영 설정에 따릅니다. 정하지 않으면 계속 둡니다. 기간이 지나도 고른 것과 조사 기록의 일부는 남습니다', '지우는 단추는 아직 없습니다. 발표 뒤에 넣을 예정입니다']) await expect(more).toContainText(text)
      await expect(more).not.toContainText(never)
      expect(await page.evaluate(() => document.documentElement.scrollWidth - innerWidth)).toBeLessThanOrEqual(0)
      await page.screenshot({ path: info.outputPath(`${name}-open.png`) })
    }
  })
}
