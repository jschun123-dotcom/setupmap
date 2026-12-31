import { expect, test } from '@playwright/test'
import { fakeServer, user } from './fake'

/** 사람이 정함(12-30, 이슈 #690): '한 줄'을 내세우면 그것만 적게 된다. 짧아도 되지만 가진 것과 조건을 함께 적으면 더 맞게 고른다고 알린다 */
for (const [name, path, me] of [['첫 화면', '/', null], ['로그인', '/login', null], ['새 조사', '/', user]] as const) {
  test(`${name}: 한 줄을 내세우지 않고, 가진 것과 조건을 함께 적게 알린다`, async ({ page }, info) => {
    await fakeServer(page, me, { 'GET /cases': () => [200, []] })
    await page.goto(path)
    const main = page.getByRole('main')
    await expect(main).toContainText('가진 것과 조건을 함께 적으면 더 맞게 고')
    expect((await main.textContent())!.replaceAll('한 줄에 하나', '')).not.toMatch(/한 ?줄/) // 주소를 적는 칸의 '한 줄에 하나'는 적는 법이다
    await page.screenshot({ path: info.outputPath('wording.png') })
  })
}
