import { expect, test, type Page } from '@playwright/test'
import type { CaseDetail, Setup, SetupPart, Trial } from '../../src/api/types'
import { fakeServer, user, type Handlers } from './fake'

const G5 = '띄워 보기 검사를 통과하지 못한 부품은 배포할 수 없습니다'
const part = (candidate_id: number, name: string, grade: SetupPart['grade'], state: 'pending' | 'passed' | 'failed', more: Partial<SetupPart> = {}): SetupPart => ({
  candidate_id, name, grade, included: true, badge_text: `공개 프로젝트 ${candidate_id}곳이 씀`, health: 7.5, score_with_health: 0.8, score_without_health: 0.7, scan: { state }, ...more,
})

function server() {
  const detail: CaseDetail = { case_id: 7, status: 'setup', setup_id: 2, rail: { setup: { state: '미리보기', scan_failed: 1 } } }
  const setup: Setup = {
    setup_id: 2, version_no: null, status: 'draft', gate_g5: null,
    parts: [part(1, '위성 자료 B', 'required', 'passed'), part(2, '분할 모델 D', 'recommended', 'passed', { health: null }), part(3, '처리 이미지 G', 'optional', 'failed', { scan: { state: 'failed', reason: '알려진 취약점 1개' } })],
  }
  const trial: Trial = { trial_id: 9, status: 'pending', requested_at: '2026-12-26T00:00:00Z', expires_at: '2026-12-26T00:10:00Z' }
  const handlers: Handlers = {
    'GET /cases/7': () => [200, detail], 'GET /setups/2': () => [200, setup],
    'GET /cases/7/shelf': () => [200, { items: [
      { candidate_id: 3, name: '처리 이미지 G', slot: '이미지', has_evidence: true }, { candidate_id: 5, name: '처리 이미지 H', slot: '이미지', has_evidence: true },
      { candidate_id: 6, name: '근거 없는 이미지', slot: '이미지', has_evidence: false }, { candidate_id: 8, name: '다른 자리', slot: '자료', has_evidence: true },
    ] }],
    'PATCH /setups/2': ({ body }) => {
      for (const op of body.ops) {
        const target = setup.parts!.find((each) => each.candidate_id === op.candidate_id)!
        if (op.op === 'replace') Object.assign(target, part(op.replace_with, '처리 이미지 H', 'optional', 'pending'))
        else target.included = op.op === 'include'
      }
      return [200, setup]
    },
    'POST /setups/2/download': () => { Object.assign(setup, { status: 'fixed', version_no: 1 }); return [200, Buffer.from('PK')] },
    'POST /setups/2/trials': () => [202, { trial_id: 9 }],
    'GET /trials/9': () => [200, trial],
    'DELETE /trials/9': () => { Object.assign(trial, { status: 'stopped', stopped_at: '2026-12-26T00:00:42Z', residual_count: 0 }); return [200, {}] },
  }
  return { setup, trial, handlers }
}
const run = (page: Page) => page.getByRole('button', { name: '체험 실행' })
const get = (page: Page) => page.getByRole('button', { name: '도커 컴포즈 내려받기' })

test('Q5: 불통과 → 다른 후보로 바꿈 → 검사 대기 동안 잠김 → 통과 → 체험 → 끝내기', async ({ page }) => {
  const { setup, trial, handlers } = server()
  const calls = await fakeServer(page, user, handlers)
  await page.clock.install({ time: new Date('2026-12-26T00:00:00Z') })
  await page.goto('/cases/7/setup/2')
  const rows = page.locator('tr[data-candidate]')
  await expect(rows.nth(0)).toContainText('꼭 필요공개 프로젝트 1곳이 씀')
  await expect(rows.nth(1)).toContainText('자료 없음 - 확인 필요')
  const block = page.getByRole('region', { name: G5 })
  await expect(block).toContainText('처리 이미지 G: 알려진 취약점 1개')
  // 취약점은 우회가 없다
  await expect(block.getByRole('button')).toHaveText(['이 부품 빼기'])
  for (const button of [run(page), get(page)]) await expect(button).toHaveAccessibleDescription(G5)

  await page.getByRole('button', { name: '처리 이미지 G 다른 후보로 바꾸기' }).click()
  await expect(page.getByRole('group', { name: '처리 이미지 G 대신 쓸 후보' }).getByRole('button')).toHaveText(['처리 이미지 H', '그만두기'])
  await page.getByRole('button', { name: '처리 이미지 H' }).click()
  await expect(block).toContainText('처리 이미지 H: 검사를 기다리는 중')
  for (const button of [run(page), get(page)]) await expect(button).toHaveAttribute('aria-disabled', 'true')
  setup.parts![2]!.scan = { state: 'passed' }
  await page.clock.fastForward(3_000)
  await expect(block).toHaveCount(0)

  await run(page).click()
  const panel = page.getByRole('region', { name: '체험 실행' })
  await expect(panel).toContainText('띄우는 중')
  await expect(panel).toContainText('목표 1분')
  await page.clock.fastForward(20_000)
  await expect(panel.getByTestId('경과')).toHaveText(/^0분 2\d초$/)
  await page.reload()
  await expect(panel).toContainText('띄우는 중')
  trial.result = '예제 통과'
  await page.clock.fastForward(2_000)
  await expect(panel).toContainText('예제 통과')
  await panel.getByRole('button', { name: '끝내기' }).click()
  await expect(panel).toContainText('남은 실행 자원이 없음을 확인했습니다.')
  await expect(panel.getByTestId('경과')).toHaveText('0분 42초')
  expect(calls.filter((each) => each.key.startsWith('PATCH')).map((each) => each.body)).toEqual([{ ops: [{ op: 'replace', candidate_id: 3, replace_with: 5 }] }])
})

for (const reason of ['자원 부족', '제한값 자료 없음']) {
  test(`Q7: ${reason}이면 체험만 막고 내려받기로 이어 주며, 받으면 판이 고정된다`, async ({ page }) => {
    const { handlers } = server()
    const G6 = `지금은 체험 실행을 띄울 수 없습니다 - ${reason}`
    handlers['POST /setups/2/trials'] = () => [409, { gate_id: 'G6', message: G6, release_subject: '의뢰한 사람', next_actions: [] }]
    await fakeServer(page, user, handlers)
    await page.goto('/cases/7/setup/2')
    await page.getByRole('button', { name: '처리 이미지 G 이 부품 빼기' }).click()
    await run(page).click()
    const block = page.getByRole('region', { name: G6 })
    await expect(run(page)).toHaveAccessibleDescription(G6)
    const downloading = page.waitForEvent('download')
    await block.getByRole('button', { name: '도커 컴포즈 내려받기' }).click()
    expect((await downloading).suggestedFilename()).toBe('fogmap-setup-2.zip')
    await expect(page.getByText('셋업 판 v1')).toBeVisible()
    await page.getByLabel('위성 자료 B 넣기').click({ force: true })
    await expect(page.getByLabel('위성 자료 B 넣기')).toBeChecked()
  })
}

test('내려받는 순간 서버가 G5 로 막으면 파일을 저장하지 않고 블록을 보인다', async ({ page }) => {
  const { setup, handlers } = server()
  setup.parts!.pop()
  handlers['POST /setups/2/download'] = () => {
    setup.gate_g5 = { gate_id: 'G5', message: G5, release_subject: '의뢰한 사람', next_actions: [] }
    setup.parts![0]!.scan = { state: 'failed', reason: '새 취약점' }
    return [409, setup.gate_g5]
  }
  await fakeServer(page, user, handlers)
  await page.goto('/cases/7/setup/2')
  let saved = false
  page.on('download', () => { saved = true })
  await get(page).click()
  // 409 뒤 최신 검사 결과를 다시 받아 어느 부품인지 보인다
  await expect(page.getByRole('region', { name: G5 })).toContainText('위성 자료 B: 새 취약점')
  expect(saved).toBe(false)
})

test('고정한 셋업에서도 지금 내 도구로 새 판을 만들고, 끝난 체험은 닫고 다시 띄운다', async ({ page }) => {
  const { setup, trial, handlers } = server()
  Object.assign(setup, { status: 'fixed', version_no: 1, parts: [part(1, '위성 자료 B', 'required', 'passed')] })
  Object.assign(trial, { status: 'stopped', stopped_at: '2026-12-26T00:00:42Z', residual_count: 0 })
  let next = 2
  handlers['POST /cases/7/setups'] = () => [201, { setup_id: next }]
  handlers['GET /setups/3'] = () => [200, { ...setup, setup_id: 3, status: 'draft', version_no: 2 }]
  await fakeServer(page, user, handlers)
  await page.goto('/cases/7/setup/2?trial=9')
  await expect(run(page)).toHaveAttribute('aria-disabled', 'true')
  await page.getByRole('button', { name: '체험 닫기' }).click()
  await expect(run(page)).not.toHaveAttribute('aria-disabled')
  await page.getByRole('button', { name: '지금 내 도구로 다시 구성' }).click()
  await expect(page.getByText('바뀐 것이 없어 이 구성 그대로입니다.')).toBeVisible()
  next = 3
  await page.getByRole('button', { name: '지금 내 도구로 다시 구성' }).click()
  await expect(page).toHaveURL(/\/cases\/7\/setup\/3$/)
})

test('셋업의 세 층과, 부품마다 어느 층이고 왜 그 층인지 보인다', async ({ page }) => {
  const { setup, handlers } = server()
  const [first, second] = setup.parts!
  Object.assign(first!, { layer: { layer: 'space', title: '우주', why: '천문 계산과 자료 형식' } })
  Object.assign(second!, { layer: { layer: 'project', title: '프로젝트', why: '범용과 분야 층에 없어 이 조사의 몫으로 더함' } })
  setup.layers = [
    { layer: 'general', title: '범용', explain: '어느 프로젝트에나 쓰는 것', also: [{ name: 'numpy', does: '수 배열 계산', why: '71곳 중 63곳이 씀' }] },
    { layer: 'space', title: '우주', explain: '우주 프로젝트에 거의 늘 쓰는 것', also: [] }, { layer: 'project', title: '프로젝트', explain: '이 조사에서 고른 것', also: [] },
  ]
  await fakeServer(page, user, handlers)
  await page.goto('/cases/7/setup/2')
  const layers = page.getByRole('region', { name: '셋업의 층' })
  await expect(layers.locator('ol > li > b')).toHaveText(['프로젝트', '우주', '범용']) // 위에서부터
  await expect(layers.locator('ol > li').nth(1)).toContainText(first!.name!)
  await layers.getByText('함께 들어 있는 것 1').click()
  await expect(layers).toContainText('numpy 수 배열 계산. 71곳 중 63곳이 씀')
  await expect(page.getByRole('row', { name: new RegExp(first!.name!) })).toContainText('우주 천문 계산과 자료 형식')
  setup.layers = []
  await page.reload()
  await expect(page.getByRole('heading', { name: '구성 미리보기' })).toBeVisible()
  await expect(layers).toHaveCount(0)
})

test('꾸러미가 아닌 부품은 명령 한 번으로 받는 것과 직접 받아야 하는 것(까닭)이 갈려 보인다', async ({ page }) => {
  const { setup, handlers } = server()
  Object.assign(setup.parts![0]!, { installable: false, layer: { layer: 'none', title: '명령 한 번으로 받음', why: '내려받은 묶음의 fetch.py 가 받음. 라이선스 MIT' } })
  Object.assign(setup.parts![1]!, { installable: false, layer: { layer: 'none', title: '직접 받아야 함', why: '크기가 3,776MB 라 한 항목의 상한 500MB 를 넘음' } })
  await fakeServer(page, user, handlers)
  await page.goto('/cases/7/setup/2')
  await expect(page.getByRole('row', { name: /위성 자료 B/ })).toContainText('명령 한 번으로 받음 내려받은 묶음의 fetch.py 가 받음')
  await expect(page.getByRole('row', { name: /분할 모델 D/ })).toContainText('직접 받아야 함 크기가 3,776MB 라')
})

test('설치할 도구가 없으면 알리고, 그 자리를 더 찾아보는 화면으로 보낸다', async ({ page }) => {
  const { setup, handlers } = server()
  Object.assign(setup, { no_tool: { message: '설치할 도구를 못 찾았습니다. 논문이나 설명만으로는 띄울 것이 없어 셋업을 만들지 않습니다.', slot: '라이브러리', blocks: true }, parts: [part(1, '달 충돌구 논문', 'required', 'passed', { installable: false })] })
  await fakeServer(page, user, handlers)
  await page.goto('/cases/7/setup/2')
  const alert = page.getByRole('alert', { name: '설치할 도구 없음' })
  await expect(alert).toContainText('설치할 도구를 못 찾았습니다')
  await expect(page.locator('tr[data-candidate]')).toContainText('설치하는 것이 아님')
  for (const button of [run(page), get(page)]) await expect(button).toHaveAccessibleDescription('설치할 도구가 없습니다')
  await alert.getByRole('link', { name: '이 자리를 더 찾아보기' }).click()
  await expect(page).toHaveURL(/\/cases\/7\/extra\?place=/)
  expect(new URL(page.url()).searchParams.get('place')).toBe('라이브러리: 설치해서 쓸 수 있는 것')

  // 저장소가 있으면 알리기만 하고 내려받게 둔다
  Object.assign(setup, { no_tool: { message: '저절로 깔리는 도구가 없습니다.', slot: '라이브러리', blocks: false } })
  await page.goto('/cases/7/setup/2')
  await expect(page.getByRole('status', { name: '설치할 도구 없음' })).toContainText('저절로 깔리는 도구가 없습니다')
  await expect(get(page)).not.toHaveAttribute('aria-disabled', 'true')
})

test('체험이 만든 화면이 준비되면 [열어 보기]가 새 창으로 열림', async ({ page }) => {
  const { trial, handlers } = server()
  await fakeServer(page, user, handlers)
  await page.goto('/cases/7/setup/2?trial=9')
  const panel = page.getByRole('region', { name: '체험 실행' })
  await expect(panel).toContainText('띄우는 중')
  await expect(panel.getByRole('link', { name: '열어 보기' })).toHaveCount(0)
  trial.view_ready = true
  const open = panel.getByRole('link', { name: '열어 보기' })
  await expect(open).toHaveAttribute('href', '/api/v1/trials/9/view')
  await expect(open).toHaveAttribute('target', '_blank')
  await expect(panel).toContainText('화면이 준비됨')
})

test('AI에게 할 말을 단추 하나로 복사하고, 막힌 브라우저에서는 직접 복사하라고 한다', async ({ page, context }) => {
  await context.grantPermissions(['clipboard-read', 'clipboard-write'])
  const { handlers } = server()
  await fakeServer(page, user, handlers)
  await page.goto('/cases/7/setup/2')
  await page.getByRole('button', { name: 'AI에게 할 말 복사' }).click()
  await expect(page.getByText('복사했습니다.')).toBeVisible()
  const text = await page.evaluate(() => navigator.clipboard.readText())
  expect(text).toMatch(/README\.md/)
  await expect(page.getByLabel('받은 폴더에서 쓰던 AI를 열고 붙여 넣기 줄')).toHaveText(text)
  await page.evaluate(() => Object.defineProperty(navigator.clipboard, 'writeText', { value: () => Promise.reject(new Error('막힘')) }))
  await page.getByRole('button', { name: 'AI에게 할 말 복사' }).click()
  await expect(page.getByText('직접 복사해 주세요')).toBeVisible()
})
