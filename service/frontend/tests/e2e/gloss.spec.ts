import { expect, test, type Page, type TestInfo } from '@playwright/test'
import type { CaseDetail, Shelf, ShelfItem } from '../../src/api/types'
import { fakeServer, user, type Handlers } from './fake'

const NOTE = '저절로 만든 풀이라 틀릴 수 있습니다'
const item = (candidate_id: number, name: string, slot: string, flow_stage: ShelfItem['flow_stage'], selected: boolean, gloss: string | null, reason: string, more: Partial<ShelfItem> = {}): ShelfItem => ({
  candidate_id, name, slot, flow_stage, selected, gloss, reason, generality: 'domain', badge: 'verified', has_evidence: true, ...more,
})
/** 예시 자료: 달 충돌구 조사. 아래 둘은 아직 풀이가 없다 */
const LATER: Record<number, string> = { 6: '고해상도 달 사진에서 작은 충돌구를 저절로 찾기', 8: '위성 사진을 다루는 파이썬 도구' }
function server(gloss_filling = false) {
  const detail: CaseDetail = { case_id: 7, status: 'shelf', title: '달 사진에서 충돌구 찾기', rail: { scope: { state: '고정', version_no: 1 }, research: { state: '완료' }, shelf: { state: '열람' }, setup: {} } }
  const shelf: Shelf = {
    bundle_version: 1, read_only: false, stale_selection: false, selection: { status: 'draft', candidate_ids: [1, 3, 5, 7] }, gloss_left: 2, gloss_filling,
    items: [
      item(1, 'LROC WAC Global Morphologic Map', '데이터', 'data', true, '달 전체의 지형을 보여 주는 사진 지도', '달 전체를 같은 밝기로 담은 사진이라 학습 자료로 맞음'),
      item(2, '달 궤도선 영상 자료실', '데이터', 'data', false, null, '내려받는 양이 많아 처음에는 쓰기 어려움'),
      item(3, 'Lunar Crater Identification via Deep Learning', '알고리즘·모델·연구 방법', 'method', true, '딥러닝으로 달 충돌구 알아내기', '충돌구의 자리와 크기를 함께 찾는 방법이라 목적과 가장 가까움'),
      item(4, 'A Machine Learning Approach to Crater Classification from Topographic Data', '알고리즘·모델·연구 방법', 'method', false, '땅 높이 자료로 충돌구를 나누는 기계 학습 방법', '높이 자료가 따로 있어야 함'),
      item(6, 'Automated Detection of Small Craters in High-Resolution Lunar Images', '알고리즘·모델·연구 방법', 'method', false, null, '읽지 않음 - 이 자리에서 읽을 몫 4개를 먼저 온 후보가 다 씀', { badge: 'unverified', has_evidence: false }),
      item(5, 'DeepMoon', '라이브러리·프레임워크', 'build', true, '달 충돌구를 찾는 딥러닝 코드 모음', '위 논문의 코드라 바로 돌려 볼 수 있음'),
      item(7, 'Astropy', '라이브러리·프레임워크', 'build', true, '천문 자료를 다루는 파이썬 도구', '좌표와 단위 바꾸기에 씀', { project_use: { seen: 5, used: 2 } }),
      item(8, 'rasterio', '라이브러리·프레임워크', 'build', false, null, '지금 자료는 보통 그림 파일이라 필요하지 않음'),
    ],
  }
  const handlers: Handlers = {
    'GET /cases/7': () => [200, detail], 'GET /cases/7/shelf': () => [200, shelf], 'GET /cases/7/concepts': () => [200, []],
    'GET /cases/7/proof': () => [200, { name_only: { count: 0, places: [] }, unseen: [], seen: 8, overlap: 3, outside: 5 }],
    'GET /cases/7/scope': () => [200, { version_no: 1, status: 'fixed', items: [{ item_no: 1, flow_stage: 'data', included: true, site_name: 'PDS Geosciences Node', link_url: 'https://pds.example.org/', look_for: '달 사진과 높이 자료', reason: '원래 자료가 여기 있음' }] }],
    'GET /cases/7/known': () => [200, { mode: 'all', drafted: false, label: '확인 안 함', items: [] }],
    'GET /candidates/:id/trace': () => [200, { field: '알고리즘·모델·연구 방법', query: 'lunar crater detection', site: 'openalex.org', page_url: 'https://openalex.org/W1', reason: '목적과 가장 가까움' }],
    'POST /cases/7/gloss': () => {
      const next = shelf.items!.find((each) => !each.gloss && LATER[each.candidate_id!])!
      next.gloss = LATER[next.candidate_id!]!
      shelf.gloss_left! -= 1
      return [200, { left: shelf.gloss_left }]
    },
  }
  return { shelf, handlers }
}
const row = (page: Page, name: string) => page.locator('tr[data-candidate]').filter({ hasText: name })
const shot = (page: Page, info: TestInfo, name: string) => page.screenshot({ path: process.env.FOGMAP_SHOTS ? `${process.env.FOGMAP_SHOTS}/${name}.png` : info.outputPath(`${name}.png`), fullPage: true })

for (const [size, width] of [['컴퓨터', 1280], ['휴대폰', 390]] as const) {
  test(`영어 이름 바로 밑에 우리말 한 줄이 있고, 옛 조사의 나머지는 눌러서 만든다 (${width})`, async ({ page }, info) => {
    await page.setViewportSize({ width, height: 900 })
    const { handlers } = server()
    const calls = await fakeServer(page, user, handlers)
    await page.goto('/cases/7/shelf')
    const paper = row(page, 'Lunar Crater Identification via Deep Learning')
    await expect(paper.locator('.gloss')).toHaveText('딥러닝으로 달 충돌구 알아내기')
    // 원래 이름이 위에 더 크게, 풀이는 바로 밑에
    const [name, gloss] = [paper.locator('b').first(), paper.locator('.gloss')]
    const [nameBox, glossBox] = [(await name.boundingBox())!, (await gloss.boundingBox())!]
    expect(glossBox.y).toBeGreaterThanOrEqual(nameBox.y + nameBox.height - 4)
    const px = (el: typeof name) => el.evaluate((node) => parseFloat(getComputedStyle(node).fontSize))
    expect(await px(gloss)).toBeLessThan(await px(name))
    // 이미 우리말인 이름에는 없고, 표시는 한 번
    await expect(row(page, '달 궤도선 영상 자료실').locator('.gloss')).toHaveCount(0)
    await expect(page.getByText(NOTE)).toHaveCount(1)
    await expect(page.getByText('풀이가 없는 영어 이름 2개')).toBeVisible()
    expect(await page.evaluate(() => document.documentElement.scrollWidth - innerWidth)).toBeLessThanOrEqual(0)
    await shot(page, info, `옛조사_${size}_1_처음`)
    await page.getByRole('button', { name: '우리말로 보기' }).click()
    await expect(row(page, 'rasterio').locator('.gloss')).toHaveText(LATER[8]!)
    await expect(page.getByRole('button', { name: '우리말로 보기' })).toHaveCount(0)
    expect(calls.filter((each) => each.key === 'POST /cases/7/gloss')).toHaveLength(2)
    await shot(page, info, `옛조사_${size}_2_누른뒤`)
    await paper.getByRole('button').first().click()
    await expect(page.getByRole('dialog')).toContainText('딥러닝으로 달 충돌구 알아내기')
    await page.goto('/cases/7/shelf?tab=map')
    await page.getByText('글로 보기', { exact: false }).click()
    await expect(page.getByText('딥러닝으로 달 충돌구 알아내기')).toBeVisible()
    await expect(page.getByText(NOTE)).toHaveCount(1)
    await shot(page, info, `안개지도_${size}`)
  })
}

for (const [size, width] of [['컴퓨터', 1280], ['휴대폰', 390]] as const) {
  test(`새 조사는 단추 없이 저절로 채워지고 그동안 고를 수 있다 (${width})`, async ({ page }, info) => {
    await page.clock.install()
    await page.setViewportSize({ width, height: 900 })
    const { shelf, handlers } = server(true)
    handlers['PUT /cases/7/selection'] = () => [200, {}]
    const calls = await fakeServer(page, user, handlers)
    await page.goto('/cases/7/shelf')
    await expect(page.getByText('나머지 이름의 우리말 풀이를 채우는 중입니다')).toBeVisible()
    await expect(page.getByRole('button', { name: '우리말로 보기' })).toHaveCount(0)
    await shot(page, info, `새조사_${size}_1_채우는중`)
    await page.getByLabel('rasterio 선택').check()
    for (const each of shelf.items!) each.gloss ??= LATER[each.candidate_id!] ?? null
    Object.assign(shelf, { gloss_left: 0, gloss_filling: false })
    await page.clock.runFor(11_000)
    await expect(row(page, 'rasterio').locator('.gloss')).toHaveText(LATER[8]!)
    await expect(page.getByLabel('rasterio 선택')).toBeChecked() // 채워져도 고른 것은 그대로
    await expect(page.getByText('채우는 중입니다')).toHaveCount(0)
    expect(calls.some((each) => each.key === 'POST /cases/7/gloss')).toBe(false)
    await shot(page, info, `새조사_${size}_2_채운뒤`)
  })
}

test('모델에 닿지 않으면 멈추고 까닭을 보인다', async ({ page }) => {
  const { handlers } = server()
  handlers['POST /cases/7/gloss'] = () => [503, { code: 'llm_unavailable', message: '지금은 언어 모델에 닿지 않습니다. 잠시 뒤 다시 해 주세요.' }]
  const calls = await fakeServer(page, user, handlers)
  await page.goto('/cases/7/shelf')
  await page.getByRole('button', { name: '우리말로 보기' }).click()
  await expect(page.getByText('지금은 언어 모델에 닿지 않습니다')).toBeVisible()
  await expect(page.getByRole('button', { name: '우리말로 보기' })).toBeVisible()
  expect(calls.filter((each) => each.key === 'POST /cases/7/gloss')).toHaveLength(1)
})

test('체험 계정에서는 단추가 잠기고 까닭이 보인다', async ({ page }) => {
  const { handlers } = server()
  await fakeServer(page, { ...user, guest: true }, handlers)
  await page.goto('/cases/7/shelf')
  await expect(page.getByRole('button', { name: '우리말로 보기' })).toHaveAttribute('aria-disabled', 'true')
})
