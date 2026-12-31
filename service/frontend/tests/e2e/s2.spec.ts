import { expect, test, type Page } from '@playwright/test'
import type { CaseDetail, Shelf, ShelfItem } from '../../src/api/types'
import type { components } from '../../src/api/schema'
import { fakeServer, user, type Handlers } from './fake'

const G2 = '근거 없는 항목이 선택에 섞여 있습니다'
const item = (candidate_id: number, name: string, slot: string, selected: boolean, more: Partial<ShelfItem> = {}): ShelfItem => ({
  candidate_id, name, slot, selected, generality: 'domain', reason: selected ? '목적에 맞음' : '덜 맞음', badge: 'verified', has_evidence: true, ...more,
})
// quickstart Q3 묶음 1 의 손 계산 정답: 본 수 3, 겹침 2, 어느 목록에도 없음 1, 못 찾았을 수 1(0~3)
const proof: components['schemas']['Proof'] = {
  seen: 3, overlap: 2, outside: 1, route_a: 3, route_b: 3, common_found: 2,
  estimate: { status: 'estimated', value: 1, low: 0, high: 3, formula: 'chapman', optimistic_note: '실제보다 적을 수 있습니다.', limit_note: '두 경로가 서로 기대면 적게 나올 수 있습니다.' },
  name_only: { count: 2, places: [{ site_name: '이름만 하나', reason: '주소 모름' }, { site_name: '이름만 둘', reason: '주소 모름' }] },
  unseen: [{ event_id: 1, site: 'blocked.example.org', reason: 'robots 가 막음' }, { event_id: 2, site: '낯선 곳', reason: '요청 속도 제한' }],
}

// 서버가 주는 새 조사의 열여덟 자리(contract/test_slots.py 의 NEW 와 같은 차례)
const SLOTS: Shelf['slots'] = [
  { slot: '평가지표·기준선', flow_stage: 'goal' }, { slot: '꼭 알아야 할 개념', flow_stage: 'goal' }, { slot: '데이터', flow_stage: 'data' },
  { slot: '일하는 방식', flow_stage: 'method' }, { slot: '알고리즘·모델·연구 방법', flow_stage: 'method' }, { slot: '다른 분야의 같은 원리·비AI 해결책', flow_stage: 'method' }, { slot: '표준과 파일 형식', flow_stage: 'method' },
  { slot: '라이브러리', flow_stage: 'build' }, { slot: '사전학습 모델', flow_stage: 'build' }, { slot: '스킬·MCP', flow_stage: 'build' }, { slot: '아키텍처', flow_stage: 'build' },
  { slot: '비슷한 서비스·선례', flow_stage: 'verify' }, { slot: '인프라', flow_stage: 'release' },
  { slot: '도는 바탕', flow_stage: 'release' }, { slot: '바깥 서비스', flow_stage: 'release' }, { slot: '설정과 비밀값의 이름', flow_stage: 'release' }, { slot: '남겨 둘 곳', flow_stage: 'release' }, { slot: '라이선스·비용·보안', flow_stage: 'release' },
]

function server() {
  const detail: CaseDetail = { case_id: 7, status: 'shelf', rail: { scope: { state: '고정', version_no: 1 }, research: { state: '완료', unseen: 2 }, shelf: { state: '열람', no_evidence: 1 }, setup: {} } }
  const shelf: Shelf = {
    bundle_version: 1, read_only: false, stale_selection: false, selection: { status: 'draft', candidate_ids: [1, 2] }, slots: SLOTS,
    items: [
      item(1, '위성 자료 B', '데이터', true), item(3, '실험 자료 E', '데이터', false, { badge: 'conflict', conflict: { a: { judge: 'judge_model', label: 'unknown' }, b: { judge: 'human', label: 'use' } } }),
      item(2, '지수 도구 C', '도구', false, { badge: 'model_memory', has_evidence: false }), item(4, '분할 모델 D', '도구', false, { badge: 'unverified', has_evidence: false }),
    ],
  }
  const handlers: Handlers = {
    'GET /cases/7': () => [200, detail], 'GET /cases/7/shelf': () => [200, shelf], 'GET /cases/7/proof': () => [200, proof], 'GET /cases/7/concepts': () => [200, []],
    'GET /cases/7/scope': () => [200, { version_no: 1, status: 'fixed', items: [
      { item_no: 1, flow_stage: 'data', included: true, site_name: '열린 자료', link_url: 'https://open.example.org/', look_for: '위성 자료', reason: '무료' },
      { item_no: 2, flow_stage: 'data', included: true, site_name: '막힌 자료', link_url: 'https://blocked.example.org/a', reason: '많음' },
      { item_no: 3, flow_stage: 'method', included: false, site_name: '안 볼 곳', link_url: 'https://no.example.org/', reason: '가입이 필요함' },
      { item_no: 4, flow_stage: 'method', included: true, site_name: '이름만 하나', reason: '주소 모름' },
    ] }],
    'GET /candidates/:id/trace': ({ params }) => [200, { field: '농업', query: 'crop index', site: 'example.org', page_url: `https://example.org/${params[0]}`, reason: '최근 고침' }],
    'PUT /cases/7/selection': () => [200, {}],
    'POST /cases/7/selection/confirm': () => { detail.status = 'selected'; detail.rail!.shelf = { state: '선택 확정', no_evidence: 0 }; return [200, {}] },
    'POST /cases/7/setups': () => [201, { setup_id: 2 }],
  }
  return { detail, shelf, handlers }
}
const confirm = (page: Page) => page.getByRole('button', { name: '선택 확정' })

test('근거 배지와 특허 알림은 서버가 준 후보에만 보인다', async ({ page }) => {
  const { handlers, shelf } = server()
  Object.assign(shelf.items![0]!, { project_use: { seen: 5, used: 2 }, note: '참고: 특허로 보호될 수 있음. 그대로 쓰기 전에 확인이 필요합니다.' })
  Object.assign(shelf.items![1]!, { project_use: null, note: null })
  await fakeServer(page, user, handlers)
  await page.goto('/cases/7/shelf')
  const rows = page.locator('tr[data-candidate]')
  await expect(rows.nth(0)).toContainText('이번에 본 공개 프로젝트 5곳 가운데 2곳이 씀')
  await expect(rows.nth(0)).toContainText('참고: 특허로 보호될 수 있음')
  await expect(page.getByText('이번에 본 공개 프로젝트')).toHaveCount(1)
  await expect(page.getByText('특허로 보호될 수 있음')).toHaveCount(1)
})

test('근거 창에 판정 모델의 점수가 확신이나 퍼센트로 보이지 않는다', async ({ page }) => {
  const { handlers } = server()
  handlers['GET /candidates/:id/trace'] = () => [200, { site: 'example.org', page_url: 'https://example.org/1', reason: '최근 고침',
    judgements: [{ judge_kind: 'judge_model', label: 'use', confidence: 0.83 }] }]
  await fakeServer(page, user, handlers)
  await page.goto('/cases/7/shelf')
  await page.getByRole('button', { name: '위성 자료 B 근거' }).click()
  const drawer = page.getByRole('dialog', { name: '위성 자료 B' })
  await expect(drawer).toContainText('판정 모델: 쓸모 있음')
  await expect(drawer).not.toContainText(/확신|%|83/)
})

for (const width of [1280, 390]) {
  test(`고른 것이 없는 자리는 까닭과 함께 보이고, 그 자리만 더 찾아볼 수 있다 (${width})`, async ({ page }, info) => {
    await page.setViewportSize({ width, height: 900 })
    const { shelf, handlers } = server()
    shelf.items = [item(1, '위성 자료 B', '데이터', true), item(2, '분할 모델 D', '사전학습 모델', false)]
    shelf.selection = { status: 'draft', candidate_ids: [1] }
    handlers['GET /cases/7/scope'] = () => [200, { version_no: 1, status: 'fixed', items: [
      { item_no: 1, flow_stage: 'build', included: false, site_name: '스킬·MCP', reason: '도구를 AI에 붙이지 않음', is_guess: true },
    ] }]
    await fakeServer(page, user, handlers)
    await page.goto('/cases/7/shelf')
    const gaps = page.getByRole('region', { name: '고른 것이 없는 자리' })
    await expect(gaps.getByRole('listitem')).toHaveCount(17)
    await expect(gaps).not.toContainText('데이터')
    const row = (slot: string) => gaps.getByRole('listitem').filter({ hasText: slot })
    await expect(row('일하는 방식')).toContainText('찾은 것 없음')
    await expect(row('사전학습 모델')).toContainText('찾은 것 1개 가운데 고른 것 없음')
    await expect(row('스킬·MCP')).toContainText('범위안에서 안 보기로 함: 도구를 AI에 붙이지 않음')
    expect(await page.evaluate(() => document.documentElement.scrollWidth - innerWidth)).toBeLessThanOrEqual(0)
    await gaps.screenshot({ path: info.outputPath(`gaps-${width}.png`) })
    await page.getByLabel('분할 모델 D 선택').check()
    await expect(row('사전학습 모델')).toHaveCount(0)
    await gaps.getByRole('button', { name: '스킬·MCP 더 찾아보기' }).click()
    await expect(page.getByLabel('추가할 볼 곳(한 줄에 하나)')).toHaveValue('스킬·MCP: 이 목적에 쓸 만한 것')
  })
}

test('추가 조사 중이거나 묶음이 아직 없으면 빈 자리를 더 찾지 않는다', async ({ page }) => {
  const { shelf, handlers } = server()
  shelf.read_only = true
  await fakeServer(page, user, handlers)
  await page.goto('/cases/7/shelf')
  const more = page.getByRole('button', { name: '일하는 방식 더 찾아보기' })
  await expect(more).toHaveAttribute('aria-disabled', 'true')
  delete shelf.bundle_version
  await page.reload()
  await expect(page.getByText('위성 자료 B', { exact: true })).toBeVisible()
  await expect(page.getByRole('region', { name: '고른 것이 없는 자리' })).toHaveCount(0)
})

test('Q4: 모든 후보가 자리 차례로 보이고, 근거 없는 선택은 확정을 막고, 빼면 열린다', async ({ page }) => {
  const { handlers } = server()
  const calls = await fakeServer(page, user, handlers)
  await page.goto('/cases/7/shelf')
  const rows = page.locator('tr[data-candidate]')
  await expect(rows).toHaveCount(4)
  expect(await rows.evaluateAll((all) => all.map((row) => row.getAttribute('data-candidate')))).toEqual(['1', '3', '2', '4'])
  await expect(rows.nth(0)).toContainText('고름')
  await expect(rows.nth(1)).toContainText('탈락덜 맞음')
  await expect(rows.nth(1)).toContainText('판정 모델: 모름 / 사람: 쓸모 있음')
  const color = (index: number) => rows.nth(index).evaluate((row) => getComputedStyle(row).color)
  expect(await color(0)).not.toBe(await color(1))

  await expect(page.getByRole('region', { name: G2 })).toContainText('지수 도구 C')
  await expect(confirm(page)).toHaveAccessibleDescription(G2)
  await page.getByLabel('분할 모델 D 선택').click({ force: true })
  await expect(page.getByLabel('분할 모델 D 선택')).not.toBeChecked()

  await page.getByRole('button', { name: '이 항목들 빼기' }).click()
  await expect(page.getByRole('region', { name: G2 })).toHaveCount(0)
  await page.getByLabel('실험 자료 E 선택').check()
  await confirm(page).click()
  await expect(page.getByText('선택 확정됨')).toBeVisible()
  await expect(page.getByRole('navigation', { name: '조사 진행' })).toContainText('선택 확정')
  expect(calls.filter((each) => each.key === 'PUT /cases/7/selection').map((each) => each.body.candidate_ids)).toEqual([[1], [1, 3], [1, 3]])
  await page.getByLabel('위성 자료 B 선택').click({ force: true })
  await expect(page.getByLabel('위성 자료 B 선택')).toBeChecked()
  await page.getByRole('button', { name: '셋업 구성' }).click()
  await expect(page).toHaveURL(/\/cases\/7\/setup\/2$/)
})

test('서버가 확정 순간에 막으면 서버가 짚은 항목을 보이고 빼게 한다', async ({ page }) => {
  const { shelf, handlers } = server()
  shelf.selection = { status: 'draft', candidate_ids: [1, 3] }
  handlers['POST /cases/7/selection/confirm'] = () => [409, { gate_id: 'G2', message: G2, release_subject: '의뢰한 사람', next_actions: [{ action: '이 항목 빼기', kind: 'self' }, { action: '더 가져오기', kind: 'self' }], targets: [3] }]
  await fakeServer(page, user, handlers)
  await page.goto('/cases/7/shelf')
  await confirm(page).click()
  await expect(page.getByRole('region', { name: G2 })).toContainText('실험 자료 E')
  await page.getByRole('button', { name: '이 항목들 빼기' }).click()
  await expect(page.getByLabel('실험 자료 E 선택')).not.toBeChecked()
  await expect(confirm(page)).not.toHaveAttribute('aria-disabled')
})

test('근거 서랍은 서가를 그대로 두고 열리고 Esc 로 닫힌다', async ({ page }) => {
  const { handlers } = server()
  await fakeServer(page, user, handlers)
  await page.goto('/cases/7/shelf')
  await page.getByRole('button', { name: '실험 자료 E 근거' }).click()
  const drawer = page.getByRole('dialog', { name: '실험 자료 E' })
  await expect(drawer.getByRole('listitem')).toHaveText(['분야농업', '검색어crop index', '사이트example.org', '페이지https://example.org/3'])
  await expect(drawer).toContainText('고르지 않은 이유')
  await expect(page.getByLabel('위성 자료 B 선택')).toBeChecked()
  await page.keyboard.press('Escape')
  await expect(drawer).toHaveCount(0)
  await expect(page.getByRole('button', { name: '실험 자료 E 근거' })).toBeFocused()
})

test('Q3: 숫자 증명 네 칸이 손 계산과 같고 한계 문구가 접히지 않으며, 못 본 곳을 이유와 함께 보인다', async ({ page }) => {
  const { handlers } = server()
  await fakeServer(page, user, handlers)
  await page.goto('/cases/7/shelf?tab=proof')
  for (const [name, value] of [['본 수', '3'], ['다른 목록과 겹침', '2'], ['어느 목록에도 없는 곳', '1'], ['못 찾았을 수 추정', '약 1 범위 0~3']] as const) await expect(page.getByTestId(name)).toHaveText(value)
  await expect(page.getByText('낙관적일 수 있음')).toBeVisible()
  await expect(page.getByText('두 경로가 서로 기대면 적게 나올 수 있습니다.')).toBeVisible()
  await expect(page.getByRole('region', { name: '못 본 곳' }).locator('.unseen > li:visible')).toHaveCount(2)
  await expect(page.getByText('이름만 아는 곳 2')).toBeVisible()
})

test('함께 찾은 것이 없으면 추정 불가와 이유가 보인다', async ({ page }) => {
  const { handlers } = server()
  handlers['GET /cases/7/proof'] = () => [200, { ...proof, common_found: 0, estimate: { ...proof.estimate, status: 'not_estimable', value: null, low: null, high: null } }]
  await fakeServer(page, user, handlers)
  await page.goto('/cases/7/shelf?tab=proof')
  await expect(page.getByTestId('못 찾았을 수 추정')).toHaveText('추정 불가')
  await expect(page.getByText('우리 조사와 다른 목록이 함께 찾은 것이 없어 추정하지 않았습니다.')).toBeVisible()
})

test('놓친 정도는 확신과 가르는 말과 함께 보이고, 견줄 목록이 없으면 0이라고 하지 않는다', async ({ page }) => {
  const { handlers } = server()
  const note = '확신은 찾은 것 하나가 맞을 가능성이고, 이것은 있는 것 가운데 얼마나 찾았는지입니다.'
  const line = '다른 목록의 3개 가운데 2개(67%)를 우리 검색도 찾음. 1개는 우리에게 없던 것'
  let missed: components['schemas']['Proof']['missed'] = { status: 'compared', listed: 3, found: 2, not_found: 1, percent: 67, line, note, slots: null, slot_unknown: null }
  handlers['GET /cases/7/proof'] = () => [200, { ...proof, missed }]
  await fakeServer(page, user, handlers)
  const box = page.getByRole('region', { name: '조사가 놓쳤을 정도' })
  await page.goto('/cases/7/shelf?tab=proof')
  await expect(box).toContainText(line)
  await expect(box.getByText(note)).toBeVisible()
  await page.goto('/cases/7/shelf?tab=map')
  await expect(box).toContainText(line)
  missed = { status: 'no_list', listed: null, found: null, not_found: null, percent: null, line: '견줄 목록 없음', note, slots: null, slot_unknown: null }
  await page.reload()
  await expect(box).toContainText('견줄 목록 없음')
  await expect(box).not.toContainText('0')
})

test('안개 지도는 자리마다 본 곳, 못 본 곳, 안 본 곳과 이유를 놓고, 자리를 모르는 것도 빠뜨리지 않는다', async ({ page }) => {
  const { handlers } = server()
  await fakeServer(page, user, handlers)
  await page.goto('/cases/7/shelf?tab=map')
  await page.getByText('글로 보기', { exact: false }).click()
  await expect(page.getByRole('group', { name: '자료' }).locator('.site')).toHaveText([/열린 자료.*본 곳: 위성 자료.*무료/, /막힌 자료.*못 본 곳.*robots 가 막음/])
  await expect(page.getByRole('group', { name: '방법' }).locator('.site')).toHaveText([/안 볼 곳.*안 본 곳.*가입이 필요함/, /이름만 하나.*이름만 아는 곳.*주소 모름/])
  await expect(page.getByRole('region', { name: '자리를 모르는 못 본 곳' })).toContainText('낯선 곳 요청 속도 제한')
})

for (const tab of ['proof', 'map']) {
  test(`특허 직접 찾아보기는 못 본 곳이 없거나 증명이 아직 없어도 보이고, 구상과 검색어를 주소에 담지 않는다 (${tab})`, async ({ page }) => {
    const { handlers } = server()
    const outside: string[] = []
    page.on('request', (request) => { if (/google|keywert/.test(new URL(request.url()).host)) outside.push(request.url()) })
    for (const answer of [[200, { ...proof, unseen: [] }], [404, {}]] as [number, unknown][]) {
      handlers['GET /cases/7/proof'] = () => answer
      await fakeServer(page, user, handlers)
      await page.goto(`/cases/7/shelf?tab=${tab}`)
      const part = page.getByRole('region', { name: '특허 직접 찾아보기' })
      for (const [name, url] of [['Google Patents', 'https://patents.google.com/'], ['키워트', 'https://www.keywert.com/']] as const) {
        const link = part.getByRole('link', { name })
        await expect(link).toHaveAttribute('href', url)
        await expect(link).toHaveAttribute('target', '_blank')
        await expect(link).toHaveAttribute('rel', 'noopener noreferrer')
      }
      await expect(part).toContainText('가입이 필요함')
      await expect(part).toContainText('그곳에서 넣은 검색어는 그 회사로 갑니다')
    }
    expect(outside).toEqual([])
  })
}

test('볼 곳을 더해 다시 확정하면 옛 셋업이 아니라 새로 구성하는 길이 열린다', async ({ page }) => {
  const { detail, handlers } = server()
  Object.assign(detail, { status: 'selected', setup_id: 1 }) // 1 은 옛 선택으로 만든 셋업
  await fakeServer(page, user, handlers)
  await page.goto('/cases/7/shelf')
  await page.getByRole('button', { name: '셋업 구성' }).click()
  await expect(page).toHaveURL(/\/cases\/7\/setup\/2$/)
})

for (const width of [1280, 390]) {
  test(`설계로 이어 가기: 방금 고른 것까지 저장한 뒤 파일을 받는다 (${width})`, async ({ page }, info) => {
    await page.setViewportSize({ width, height: 900 })
    const { shelf, handlers } = server()
    shelf.selection!.candidate_ids = [1]
    handlers['GET /cases/7/handoff'] = () => [200, Buffer.from('PK')]
    const calls = await fakeServer(page, user, handlers)
    await page.goto('/cases/7/shelf')
    const panel = page.getByRole('region', { name: '설계로 이어 가기' })
    const button = panel.getByRole('button', { name: '설계 파일 내려받기' })
    await page.getByLabel('실험 자료 E 선택').check()
    const downloading = page.waitForEvent('download')
    await button.click()
    expect((await downloading).suggestedFilename()).toBe('design-7.zip')
    expect(calls.map(({ key }) => key).filter((key) => /selection|handoff/.test(key))).toEqual(['PUT /cases/7/selection', 'GET /cases/7/handoff'])
    expect(await page.evaluate(() => document.documentElement.scrollWidth - innerWidth)).toBeLessThanOrEqual(0)
    await page.screenshot({ path: info.outputPath(`shelf-${width}.png`), fullPage: true })
    await panel.screenshot({ path: info.outputPath(`panel-${width}.png`) })

    await page.getByLabel('실험 자료 E 선택').uncheck()
    await page.getByLabel('위성 자료 B 선택').uncheck()
    await expect(button).toHaveAccessibleDescription('고른 항목이 없습니다')
  })
}

test('설계로 이어 가기: 서버가 거절하면 까닭을 보이고 파일을 저장하지 않는다', async ({ page }) => {
  const { handlers } = server()
  const message = '조사가 끝난 뒤에 설계로 이어 갈 수 있습니다.'
  handlers['GET /cases/7/handoff'] = () => [409, { code: 'conflict', message }]
  await fakeServer(page, user, handlers)
  await page.goto('/cases/7/shelf')
  let saved = false
  page.on('download', () => { saved = true })
  const panel = page.getByRole('region', { name: '설계로 이어 가기' })
  await panel.getByRole('button', { name: '설계 파일 내려받기' }).click()
  await expect(panel).toContainText(message)
  expect(saved).toBe(false)
})
