import { expect, test } from '@playwright/test'
import { fakeServer, user } from './fake'

const item = (case_id: number, title: string, status: string, more = {}) => ({
  case_id, title, status, blocked_gates: [], awaiting_operator: false, updated_at: '2026-12-20T01:00:00Z', setup_id: null,
  rail: { scope: { state: '고정', version_no: 1 }, research: { state: '완료' }, shelf: { state: '열람' }, setup: { state: '미리보기' } }, ...more,
})
const cases = [
  item(101, '달 새 충돌구 탐지 서비스', 'setup', { setup_id: 2, rail: { setup: { state: '판 고정' } } }),
  item(102, '외계 행성 후보 선별 도구', 'researching'), item(103, '우주정거장 3D 지도', 'aborted'),
]

for (const [width, height, look] of [[1280, 900, 'light'], [390, 844, 'light'], [320, 700, 'light'], [1280, 900, 'dark']] as const) {
  test(`새 조사: 조사의 차례 한 줄, 고르기 두 카드, 카드의 색 띠 (${width}, ${look})`, async ({ page }, info) => {
    await page.setViewportSize({ width, height })
    await page.addInitScript((to) => localStorage.setItem('fogmap.look', to), look)
    await fakeServer(page, user, { 'GET /cases': () => [200, cases], 'POST /project-types/guess': () => [200, { types: ['web'] }] })
    await page.goto('/')
    const box = async (name: string) => (await page.getByRole('group', { name }).boundingBox())!

    // 차례는 입력창 바로 위 한 줄이고, 지금은 첫 걸음이다
    const steps = page.getByRole('list', { name: '조사의 차례' })
    await expect(steps.getByRole('listitem')).toHaveText(['1 입력', '2 범위 확인', '3 탐색', '4 선택', '5 셋업'])
    await expect(steps.locator('[aria-current="step"]')).toHaveText('1 입력')
    expect(new Set(await steps.getByRole('listitem').evaluateAll((all) => all.map((each) => Math.round(each.getBoundingClientRect().top)))).size).toBe(1)
    const line = (await steps.boundingBox())!, want = (await page.getByLabel('무엇을 만들고 싶으세요?').boundingBox())!
    expect(line.y + line.height).toBeLessThanOrEqual(want.y)

    // 고르기는 접지 않는다: 짐작해 골라 둔 종류가 펼치지 않아도 보인다. 넓으면 나란히, 좁으면 위아래
    await page.getByLabel('무엇을 만들고 싶으세요?').fill('달 탐사 로버의 경로를 짜는 웹 서비스')
    await expect(page.locator('.asks button[aria-pressed="true"]')).toHaveText(['웹 서비스'])
    const type = await box('무엇에 가까운가요?'), level = await box('어느 정도로 만들고 싶으세요?')
    if (width > 640) expect([type.y, type.x < level.x]).toEqual([level.y, true])
    else expect([type.x, type.y < level.y]).toEqual([level.x, true])

    // 띠의 색은 셋이 다르고, 뜻은 글로도 있다
    const cards = page.getByRole('list', { name: '최근 조사' }).locator('> li')
    await expect(cards).toContainText(['셋업이 준비되었습니다', '찾는 중입니다', '멈춘 조사입니다'])
    expect(await cards.evaluateAll((all) => all.map((each) => { const { borderTopColor, borderTopWidth } = getComputedStyle(each); return `${borderTopWidth} ${borderTopColor}` }))).toEqual(
      look === 'light' ? ['3px rgb(31, 157, 120)', '3px rgb(217, 119, 6)', '3px rgb(100, 116, 139)'] : ['3px rgb(63, 174, 140)', '3px rgb(217, 150, 63)', '3px rgb(131, 145, 165)'])
    expect(await page.evaluate(() => document.documentElement.scrollWidth - innerWidth)).toBeLessThanOrEqual(0)
    await page.screenshot({ path: info.outputPath('new-case.png'), fullPage: true })
  })
}
