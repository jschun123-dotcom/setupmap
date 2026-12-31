import { expect, test, type Page } from '@playwright/test'

// 서버의 로그인(I-15)이 없어 계약(contracts/openapi.yaml)대로 흉내 낸다
async function fakeServer(page: Page, healthy = true) {
  let signedIn = false
  await page.route('**/api/v1/**', async (route) => {
    const path = new URL(route.request().url()).pathname.replace('/api/v1', '')
    const json = (status: number, body: unknown) => route.fulfill({ status, json: body })
    if (path === '/health') return json(healthy ? 200 : 503, { db: healthy ? 'ok' : 'down', judge: { status: 'none' }, worker: {} })
    if (path === '/auth/login') {
      signedIn = route.request().postDataJSON().password === 'right'
      return signedIn ? route.fulfill({ status: 204 }) : json(401, { code: 'unauthenticated', message: '로그인이 필요합니다.' })
    }
    if (!signedIn) return json(401, { code: 'unauthenticated', message: '로그인이 필요합니다.' })
    if (path === '/auth/logout') { signedIn = false; return route.fulfill({ status: 204 }) }
    if (path === '/me') return json(200, { user_id: 2, display_name: '박운영', user_role: 'operator', orgs: [{ org_id: 5, member_role: 'admin' }] })
    if (path === '/agent/tokens') return json(200, [])
    return json(404, { code: 'not_found', message: '찾을 수 없습니다.' })
  })
}

/** 우측 상단인가: 오른쪽 끝에서 32px 안, 위에서 60px 안 */
async function expectTopRight(page: Page, name: string, role: 'link' | 'button') {
  const box = await page.getByRole('banner').getByRole(role, { name, exact: true }).boundingBox()
  const width = page.viewportSize()!.width
  expect(box).not.toBeNull()
  expect(width - (box!.x + box!.width)).toBeGreaterThanOrEqual(0)
  expect(width - (box!.x + box!.width)).toBeLessThanOrEqual(32)
  expect(box!.y + box!.height).toBeLessThanOrEqual(60)
  return box!.x + box!.width
}

for (const [name, viewport] of [['넓은 화면', { width: 1280, height: 800 }], ['좁은 화면', { width: 390, height: 800 }]] as const) {
  test(`${name}: 우측 상단이 로그인 전에는 [로그인], 뒤에는 계정과 [로그아웃]`, async ({ page }, info) => {
    await page.setViewportSize(viewport)
    await fakeServer(page)
    await page.goto('/settings/tokens')
    await expect(page).toHaveURL(/\/login$/)
    const before = await expectTopRight(page, '로그인', 'link')
    await page.screenshot({ path: info.outputPath('login.png') })

    await page.getByLabel('아이디').fill('park')
    await page.getByLabel('비밀번호').fill('right')
    await page.keyboard.press('Enter')
    await expect(page).toHaveURL(/\/settings\/tokens$/)
    await expect(page.getByRole('banner').getByText('박운영')).toBeVisible()
    await expect(page.getByRole('banner').getByRole('link', { name: '로그인', exact: true })).toHaveCount(0)
    expect(await expectTopRight(page, '로그아웃', 'button')).toBeCloseTo(before, 0)
    expect(await page.evaluate(() => document.documentElement.scrollWidth - innerWidth)).toBeLessThanOrEqual(0)
    await page.screenshot({ path: info.outputPath('tokens.png') })

    await page.getByRole('button', { name: '로그아웃' }).click()
    await expect(page).toHaveURL(/\/login$/)
    await expectTopRight(page, '로그인', 'link')
    await page.goto('/settings/tokens')
    await expect(page).toHaveURL(/\/login$/)
    await expect(page.getByRole('heading', { name: '로그인' })).toBeVisible()
  })
}

test('잠긴 단추의 까닭은 포커스를 두어야 보이고, 엔진 블록은 내려도 위에 남는다', async ({ page }, info) => {
  await fakeServer(page, false)
  await page.goto('/login')
  await page.getByLabel('아이디').fill('park')
  await page.getByLabel('비밀번호').fill('right')
  await page.keyboard.press('Enter')
  await expect(page.getByRole('button', { name: '로그아웃' })).toBeVisible()
  await page.getByRole('link', { name: '에이전트 토큰' }).click()

  const why = page.getByRole('tooltip', { includeHidden: true })
  await expect(why).toBeHidden()
  await page.getByLabel('이름').focus()
  for (let i = 0; i < 4 && !(await why.isVisible()); i++) await page.keyboard.press('Tab')
  await expect(why).toHaveText('이름을 적어야 발급합니다')
  await expect(page.getByRole('button', { name: '토큰 발급' })).toBeFocused()

  await page.evaluate(() => { document.querySelector('main')!.style.minHeight = '3000px'; scrollTo(0, 1500) })
  await expect(page.getByText('지금은 조사 엔진에 닿지 않습니다 - 기록은 보존됨')).toBeInViewport()
  await expect(page.getByRole('button', { name: '다시 시도' })).toBeInViewport()
  await page.screenshot({ path: info.outputPath('engine-down.png') })
})
