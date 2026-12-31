import { expect, test, type Page, type TestInfo } from '@playwright/test'
import type { CaseDetail, CaseLevel, Level, Shelf, ShelfItem } from '../../src/api/types'
import { fakeServer, user, type Handlers } from './fake'

type Load = NonNullable<ShelfItem['load']>
const load = (size_mb: number | null, part_count: number | null, gpu: Load['gpu'], access_need: Load['access_need'], over: Load['over'] = []): Load => ({ size_mb, part_count, gpu, access_need, over })
const WHY = "'체험·발표용'과 안 맞음: 설치가 크고 그래픽카드가 꼭 필요함"

/** 예시 자료. 크기와 부품 수는 모양을 보이려고 지어낸 것 */
function server(level: CaseLevel, status: CaseDetail['status'] = 'shelf') {
  const detail: CaseDetail = { case_id: 7, status, level, clarify: [], title: '달 궤도 사진을 견줘 새 충돌구를 찾아 주는 서비스', inputs: [{ field: 'want', value: '달 궤도 사진을 견줘 새 충돌구를 찾아 주는 서비스', source: 'human' }], rail: { scope: { state: '대기' } } }
  const row = (candidate_id: number, name: string, gloss: string, selected: boolean, reason: string, has: Load | null): ShelfItem => ({
    candidate_id, name, gloss, selected, reason, load: has, slot: '라이브러리', flow_stage: 'build', generality: 'domain', badge: 'verified', has_evidence: true, against: null, put_back: false })
  const shelf = (): Shelf => {
    const light = detail.level?.level === 'light'
    const heavy = row(1, 'DeepMoon', '신경망으로 달 충돌구를 세는 코드', !light, '목적에는 가장 가까움', detail.level ? load(3100, 78, 'needed', 'none', light ? ['size', 'gpu'] : []) : null)
    const rest = [
      row(2, 'Crater YOLO', '사진에서 충돌구를 찾는 학습된 모델', true, '이미 배운 모델이라 바로 돌려 볼 수 있음', detail.level ? load(100, null, null, 'none') : null),
      row(3, 'rasterio', '지도 격자 자료를 읽고 쓰는 도구', false, '지금 자료는 보통 그림 파일이라 필요하지 않음', detail.level ? load(43, 4, 'none', 'none') : null),
      row(4, 'Moon crater survey', '달 충돌구 조사 논문', false, '점수만 참고함', detail.level ? load(null, null, null, null) : null)]
    return { bundle_version: 1, read_only: false, stale_selection: false, selection: null, gloss_left: 0, gloss_filling: false, load_filling: false, level: detail.level,
      items: light ? [...rest, { ...heavy, against: WHY, put_back: true }] : [heavy, ...rest] }
  }
  const handlers: Handlers = {
    'POST /cases': ({ body }) => { detail.level = body.level ? { level: body.level, source: 'human' } : { level: 'light', source: 'guess' }; return [201, detail] },
    'GET /cases/7': () => [200, detail], 'GET /cases/7/shelf': () => [200, shelf()], 'GET /cases/7/concepts': () => [200, []],
    'GET /cases/7/known': () => [200, { mode: 'all', drafted: false, label: '확인 안 함', items: [] }],
    'GET /cases/7/scope': () => [200, { version_no: 1, status: 'draft', items: [{ item_no: 1, flow_stage: 'data', included: true, site_name: 'PDS', link_url: 'https://pds.example.org/', look_for: '달 사진', reason: '원래 자료가 여기 있음' }] }],
    'PUT /cases/7/level': ({ body }: { body: { level: Level } }) => { detail.level = { level: body.level, source: 'human' }; return [200, detail.level] },
    'PUT /cases/7/selection': ({ body }) => [200, { selection_id: 1, status: 'draft', bundle_version: 1, candidate_ids: body.candidate_ids, gate_g2: null }],
  }
  return handlers
}
const names = (page: Page) => page.locator('tr[data-candidate]').evaluateAll((rows) => rows.map((row) => row.getAttribute('aria-label')))
const row = (page: Page, name: string) => page.locator('tr[data-candidate]').filter({ hasText: name })
const shot = (page: Page, info: TestInfo, name: string) => page.screenshot({ path: process.env.FOGMAP_SHOTS ? `${process.env.FOGMAP_SHOTS}/${name}.png` : info.outputPath(`${name}.png`), fullPage: true })
const noSideScroll = async (page: Page) => expect(await page.evaluate(() => document.documentElement.scrollWidth - innerWidth)).toBeLessThanOrEqual(0)

for (const [size, width] of [['컴퓨터', 1280], ['휴대폰', 390]] as const) {
  test(`고르지 않고 시작하면 짐작으로 보이고, 눌러서 바꾼다 (${width})`, async ({ page }, info) => {
    await page.setViewportSize({ width, height: 900 })
    const calls = await fakeServer(page, user, server(null, 'scope_pending'))
    await page.goto('/')
    const asked = page.getByRole('group', { name: '어느 정도로 만들고 싶으세요?' })
    await expect(asked.getByRole('radio')).toHaveCount(3)
    await expect(asked.getByRole('radio', { checked: true })).toHaveCount(0) // 미리 눌러 두지 않는다
    await expect(asked.getByText('모르면 이것')).toHaveCount(1)
    await noSideScroll(page)
    await shot(page, info, `1_묻기_${size}`)
    await page.getByLabel('무엇을 만들고 싶으세요?').fill('달 새 충돌구 찾기')
    await page.getByRole('button', { name: '시작', exact: true }).click()
    const guess = page.getByRole('button', { name: '어느 정도로 고치기: 체험·발표용' })
    await expect(guess).toHaveClass('guess')
    expect(calls.find((each) => each.key === 'POST /cases')!.body).not.toHaveProperty('level')
    await shot(page, info, `2_고르지않고_시작한뒤_${size}`)
    await guess.click()
    await page.getByRole('radio', { name: /전문가·연구용/ }).click()
    await expect(page.getByRole('button', { name: '어느 정도로 고치기: 전문가·연구용' })).not.toHaveClass('guess')
    expect(calls.find((each) => each.key === 'PUT /cases/7/level')!.body).toEqual({ level: 'expert' })
  })

  test(`서가는 걸린 것을 뒤에 놓고 까닭과 난이도를 보인다 (${width})`, async ({ page }, info) => {
    await page.setViewportSize({ width, height: 900 })
    const calls = await fakeServer(page, user, server({ level: 'light', source: 'human' }))
    await page.goto('/cases/7/shelf')
    const bar = page.getByRole('region', { name: '사용 난이도의 차례' })
    await expect(bar).toContainText('뒤로 미룬 것 1개, 뺀 것 없음')
    expect(await names(page)).toEqual(['Crater YOLO', 'rasterio', 'Moon crater survey', 'DeepMoon'])
    const heavy = row(page, 'DeepMoon')
    await expect(heavy).toContainText('뒤로 미룸')
    await expect(heavy).toContainText(WHY)
    await expect(heavy.locator('.over')).toHaveText(['▲ 설치 3.1GB', '▲ 그래픽카드 꼭 필요'])
    await expect(heavy.getByRole('checkbox')).not.toBeChecked()
    await expect(row(page, 'Crater YOLO').locator('.load')).toHaveText('내려받기 100MB그래픽카드 모름함께 까는 부품 모름가입과 돈 필요 없음')
    await expect(row(page, 'Moon crater survey').locator('.load')).toHaveText('사용 난이도 모름')
    await noSideScroll(page)
    await shot(page, info, `3_서가_가볍게_${size}`)
    // 손대기 전에 수준을 바꾸면 고른 것도 따라 바뀐다
    await bar.getByRole('button', { name: '수준 바꾸기' }).click()
    await bar.getByRole('radio', { name: /전문가·연구용/ }).click()
    await expect(bar).toContainText('어려운 것도 앞에 올 수 있습니다')
    expect((await names(page))[0]).toBe('DeepMoon')
    await expect(heavy.getByRole('checkbox')).toBeChecked()
    await expect(heavy.locator('.over')).toHaveCount(0)
    await shot(page, info, `4_서가_연구수준_같은목적_${size}`)
    // 손댄 뒤에는 사람이 고른 것이 그대로 남는다
    await row(page, 'rasterio').getByRole('checkbox').check()
    await bar.getByRole('button', { name: '수준 바꾸기' }).click()
    await bar.getByRole('radio', { name: /체험·발표용/ }).click()
    await expect(heavy).toContainText('뒤로 미룸')
    await expect(heavy.getByRole('checkbox')).toBeChecked()
    expect(calls.filter((each) => each.key === 'PUT /cases/7/selection').at(-1)!.body.candidate_ids.sort()).toEqual([1, 2, 3])
  })

  test(`옛 조사는 예전 차례 그대로이고 [수준 정하기]가 있다 (${width})`, async ({ page }, info) => {
    await page.setViewportSize({ width, height: 900 })
    await fakeServer(page, user, server(null))
    await page.goto('/cases/7/shelf')
    const bar = page.getByRole('region', { name: '사용 난이도의 차례' })
    await expect(bar).toContainText('수준을 정하지 않은 조사')
    expect((await names(page))[0]).toBe('DeepMoon')
    await expect(page.locator('.load')).toHaveCount(0)
    await bar.getByRole('button', { name: '수준 정하기' }).click()
    await expect(bar).toContainText('정해도 다시 조사하지 않습니다')
    await shot(page, info, `5_옛조사_${size}`)
    await bar.getByRole('radio', { name: /체험·발표용/ }).click()
    await expect(row(page, 'DeepMoon')).toContainText('뒤로 미룸')
  })
}
