import { expect, test, type Page } from '@playwright/test'
import type { CaseDetail } from '../../src/api/types'
import type { components } from '../../src/api/schema'
import { fakeServer, user, type Handlers } from './fake'

type Plan = components['schemas']['ScopePlan']
const G1 = '범위안을 확인해야 조사를 시작합니다'
const G4 = '되돌릴 수 없는 일은 운영자 승인 뒤에만 진행합니다'
const stages = ['goal', 'data', 'method', 'build', 'verify', 'release'] as const

function server() {
  const detail: CaseDetail = { case_id: 7, status: 'scope_pending', awaiting_operator: false, clarify: [], inputs: [], rail: { scope: { state: '대기' } } }
  const plan: Plan = {
    version_no: 1, revision_no: 1, status: 'draft', confidence: 0.62, stop_rule: '새 후보가 더 나오지 않을 때', aliases: ['도구 추천'], diff: stages.map((_, index) => ({ item_no: index + 1, change: 'added' as const })),
    items: stages.map((flow_stage, index) => ({
      item_no: index + 1, slot: '데이터', flow_stage, included: index !== 5, site_name: `사이트${index + 1}`, link_url: `https://example.org/${index + 1}`, look_for: '볼 내용', reason: '이유',
    })),
  }
  const handlers: Handlers = {
    'POST /cases': ({ body }) => {
      detail.inputs = (['situation', 'want', 'outcome'] as const).map((field) => ({ field, value: body[field] ?? `${field} 짐작`, source: body[field] ? 'human' : 'guess' }))
      detail.clarify = [{ question_id: 1, question: '혼자 쓰나요?', suggested_answer: '가족과 함께', choices: [] }, { question_id: 2, question: '휴대폰에서도 보나요?', suggested_answer: '예', choices: [] }]
      return [201, detail]
    },
    'GET /cases/7': () => [200, detail],
    'PUT /cases/7/inputs/:field': ({ params, body }) => { Object.assign(detail.inputs!.find((each) => each.field === params[0])!, { value: body.value, source: 'human' }); return [200, {}] },
    'POST /cases/7/clarify/:q': ({ params }) => { detail.clarify = detail.clarify!.filter((each) => each.question_id !== Number(params[0])); return [200, {}] },
    'GET /cases/7/scope': () => [200, plan],
    'PATCH /cases/7/scope': ({ body }) => {
      plan.diff = plan.items!.map((item) => {
        const next = body.items.find((each: { item_no: number }) => each.item_no === item.item_no)
        const change = next.included !== item.included ? (next.included ? 'added' : 'removed') : next.site_name !== item.site_name ? 'changed' : 'kept'
        Object.assign(item, next)
        return { item_no: item.item_no, change }
      })
      plan.revision_no!++
      return [200, plan]
    },
    'POST /cases/7/scope/approve': () => { Object.assign(plan, { status: 'fixed', approved_by_kind: 'user', diff: [] }); Object.assign(detail, { status: 'researching', progress: { collected: 0, unseen: 0 } }); return [200, {}] },
  }
  return { detail, plan, handlers }
}
const start = (page: Page) => page.getByRole('button', { name: '조사 시작' })

test('Q1: 로그인 없이는 로그인 화면으로 간다', async ({ page }) => {
  await fakeServer(page, null)
  await page.goto('/cases/new')
  await expect(page).toHaveURL(/\/login$/)
})

test('Q1·Q2: 한 줄 구상 → 되묻기 → 짐작 고치기 → 범위안 고치기 → 승인 → 조사 → 서가', async ({ page }) => {
  const { detail, handlers } = server()
  const calls = await fakeServer(page, user, handlers)
  await page.clock.install()
  await page.goto('/cases/new')
  const submit = page.getByRole('button', { name: /^(잠김 )?시작$/ })
  await expect(page).toHaveURL(/\/$/) // 옛 주소는 첫 화면으로
  // 비우고 누르면 잠그지 않고 어디에 적는지 알린다. 세 줄이 아닌 칸만 적은 것도 같다
  await submit.click()
  await expect(page.locator('.idea').getByRole('alert')).toHaveText('무엇을 만들고 싶은지 적어 주세요')
  await expect(submit).not.toHaveAttribute('aria-disabled', 'true')
  await expect(page.getByLabel('무엇을 만들고 싶으세요?')).toBeFocused()
  await page.getByText('더 자세히 적기').click()
  await page.getByLabel('이미 가진 것').fill('노트북')
  await submit.click()
  expect(calls.filter((each) => each.key === 'POST /cases')).toEqual([])
  await page.getByLabel('이미 가진 것').fill('')
  await page.getByLabel('무엇을 만들고 싶으세요?').fill('물 주는 날 알림')
  await submit.click()
  await expect(page).toHaveURL(/\/cases\/7\/scope$/)
  const sent = calls.find((each) => each.key === 'POST /cases')!.body
  expect(Object.keys(sent).sort()).toEqual(['form_opened_at', 'research_mode', 'want'])

  // 되묻기: 모두 추천 답이 있고, 하나는 받아들이고 하나는 직접 적는다
  await expect(page.getByRole('button', { name: /^추천 답/ })).toHaveCount(2)
  await page.getByRole('button', { name: '추천 답: 가족과 함께' }).click()
  const second = page.getByRole('form', { name: '휴대폰에서도 보나요?' })
  await second.getByLabel('직접 답하기').fill('아니요')
  await second.getByRole('button', { name: '이 답으로' }).click()
  await expect(page.getByRole('region', { name: '되묻는 질문' })).toHaveCount(0)
  expect(calls.filter((each) => each.key.includes('/clarify/')).map((each) => each.body)).toEqual([{ accept_suggested: true }, { answer: '아니요' }])

  // 짐작은 점선, 고치면 짐작 표시가 사라진다
  await expect(page.locator('.guess')).toHaveCount(2)
  expect(await page.locator('.guess').first().evaluate((element) => getComputedStyle(element).borderStyle)).toBe('dashed')
  await page.locator('.guess').first().click()
  await page.getByRole('textbox', { name: '어떤 상황인가' }).fill('텃밭을 가꿈')
  await page.getByRole('button', { name: '저장', exact: true }).click()
  await expect(page.locator('.guess')).toHaveCount(1)

  // 여섯 칸, 항목마다 사이트·링크·볼 내용·이유
  const card = page.getByRole('region', { name: '범위안' })
  await expect(card.getByRole('group')).toHaveCount(6)
  await expect(card.getByRole('link')).toHaveCount(6)
  await expect(card.getByText('안 봄')).toHaveCount(1)
  await expect(card.getByText('추가')).toHaveCount(0) // 첫 초안은 차이가 아니다
  await card.getByText('안 봄').scrollIntoViewIfNeeded()
  await expect(card.getByText('안 봄')).toBeInViewport() // 흐린 항목이 화면 밖으로 빠지지 않는다
  await expect(page.getByRole('region', { name: G1 })).toBeVisible()
  await expect(start(page)).toHaveAccessibleDescription(G1)

  // 고치기 두 번: 포함 여부, 사이트만
  await page.getByRole('button', { name: '고치기', exact: true }).click()
  await page.getByLabel('사이트6 보기').check()
  await page.getByRole('button', { name: '고친 범위안 저장' }).click()
  await expect(card.getByText('추가')).toBeVisible()
  await page.getByRole('button', { name: '고치기', exact: true }).click()
  await page.getByRole('group', { name: '2번' }).getByLabel('사이트', { exact: true }).fill('다른 사이트')
  await page.getByRole('button', { name: '고친 범위안 저장' }).click()
  await expect(card.getByRole('group', { name: '자료' })).toContainText('다른 사이트 바뀜')

  await page.getByRole('button', { name: '범위안 승인' }).click()
  await expect(card.getByText('고정 v1')).toBeVisible()
  await expect(page.getByRole('region', { name: G1 })).toHaveCount(0)
  await expect(page.getByRole('button', { name: '고치기', exact: true })).toHaveCount(0)
  await expect(page.locator('.guess')).toHaveCount(0)
  await start(page).click()
  await expect(page.getByText('조사하는 중입니다.')).toBeVisible()
  Object.assign(detail, { progress: { collected: 12, unseen: 3 } })
  await page.clock.fastForward(5_000)
  await expect(page.getByTestId('모은 수')).toHaveText('12')
  await expect(page.getByTestId('못 본 곳')).toHaveText('3')
  detail.status = 'shelf'
  await page.clock.fastForward(5_000)
  await page.getByRole('link', { name: '서가 열기' }).click()
  await expect(page).toHaveURL(/\/cases\/7\/shelf$/)
})

test('되돌릴 수 없는 일은 운영자가 승인하기 전에 범위 승인도 못 하고, 거절되면 중단된다', async ({ page }) => {
  const { detail, handlers } = server()
  detail.awaiting_operator = true
  detail.irreversible_because = '오래된 파일을 자동으로 삭제'
  await fakeServer(page, user, handlers)
  await page.clock.install()
  await page.goto('/cases/7/scope')
  const block = page.getByRole('region', { name: G4 })
  await expect(block).toContainText('서비스 운영자')
  await expect(block).toContainText('오래된 파일을 자동으로 삭제')
  await expect(block.getByRole('button')).toHaveCount(0)
  await expect(page.getByRole('button', { name: '범위안 승인' })).toHaveCount(0)
  await expect(start(page)).toHaveAccessibleDescription(G4)
  Object.assign(detail, { status: 'aborted', awaiting_operator: false })
  await page.clock.fastForward(5_000)
  await expect(page.getByText('이 조사 건은 중단되었습니다.')).toBeVisible()
  await expect(start(page)).toHaveCount(0)
})

test('승인하는 순간 서버가 막으면 서버의 차단 블록을 그대로 그린다', async ({ page }) => {
  const { handlers } = server()
  handlers['POST /cases/7/scope/approve'] = () => [409, { gate_id: 'G4', message: G4, release_subject: '서비스 운영자', next_actions: [{ action: '운영자 승인 요청', kind: 'request' }] }]
  await fakeServer(page, user, handlers)
  await page.goto('/cases/7/scope')
  await page.getByRole('button', { name: '범위안 승인' }).click()
  await expect(page.getByRole('region', { name: G4 })).toBeVisible()
  await expect(page.getByRole('region', { name: G4 }).getByRole('button')).toHaveCount(0)
  await expect(start(page)).toHaveAccessibleDescription(G4)
})

test('예시 서비스 주소를 주면 읽은 사실과 못 연 까닭이 범위안에 보인다', async ({ page }) => {
  const { detail, handlers } = server()
  detail.examples = [
    { url: 'https://github.com/demo/plants', opened: true, note: 'demo/plants - 한 줄', does: '물 줄 날을 알려 준다', uses: [{ name: 'astropy', slot: '라이브러리' }] },
    { url: 'https://closed.example.org/', opened: false, note: '사이트가 자동 수집을 막음(robots)', does: null, uses: [] },
  ]
  const calls = await fakeServer(page, user, handlers)
  await page.goto('/cases/new')
  const submit = page.getByRole('button', { name: /^(잠김 )?시작$/ })
  await page.getByLabel('무엇을 만들고 싶으세요?').fill('물 주는 날 알림')
  await page.getByText('더 자세히 적기').click()
  const like = page.getByLabel('이런 것처럼')
  await like.fill('달멍')
  await expect(submit).toHaveAccessibleDescription('예시는 http 로 시작하는 주소 셋까지 적습니다')
  await like.fill('https://github.com/demo/plants\nhttps://closed.example.org/')
  await submit.click()
  const examples = page.getByRole('region', { name: '예시에서 읽은 것' })
  await expect(examples.getByRole('listitem')).toHaveText([/demo\/plants - 한 줄물 줄 날을 알려 준다쓰는 것: astropy\(라이브러리\)/, /closed.example.org.*열지 못함 - 사이트가 자동 수집을 막음/])
  expect(calls.find((each) => each.key === 'POST /cases')?.body.examples).toEqual(['https://github.com/demo/plants', 'https://closed.example.org/'])
})

test('써 둔 질문은 보기에서 누르고, 마지막 답 뒤에는 무엇을 기다리는지 보인다', async ({ page }) => {
  const { detail, handlers } = server()
  detail.clarify = [
    { question_id: 1, question: '누가 쓰나요?', suggested_answer: '나 혼자', choices: ['나 혼자', '우리 팀이나 모임', '누구나', '아직 모름'] },
    { question_id: 2, question: '지금 가진 것이 있나요?', suggested_answer: '아직 모름', choices: ['쓸 자료가 있음', '아직 모름'] },
  ]
  const calls = await fakeServer(page, user, handlers)
  let release = () => {}
  await page.route('**/cases/7/clarify/2', async (route) => { await new Promise<void>((done) => { release = done }); await route.fallback() })
  await page.goto('/cases/7/scope')
  const who = page.getByRole('form', { name: '누가 쓰나요?' })
  await expect(who.locator('.opts').getByRole('button')).toHaveText(['추천 답: 나 혼자', '우리 팀이나 모임', '누구나', '아직 모름'])
  await expect(page.getByText('1분 남짓')).toHaveCount(0)
  await who.getByRole('button', { name: '우리 팀이나 모임' }).click()
  const have = page.getByRole('form', { name: '지금 가진 것이 있나요?' })
  await expect(page.getByText('이 답을 보내면 어디를 찾아볼지 고릅니다')).toBeVisible()
  await expect(have.getByRole('button', { name: /추천 답/ })).toHaveCount(0) // 모르는 것을 권하지 않는다
  await have.getByRole('button', { name: '아직 모름' }).click()
  await expect(page.getByText('어디를 찾아볼지 고르고 있습니다')).toBeVisible()
  release()
  await expect(page.getByRole('region', { name: '되묻는 질문' })).toHaveCount(0)
  expect(calls.filter((each) => each.key.includes('/clarify/')).map((each) => each.body)).toEqual([{ answer: '우리 팀이나 모임' }, { accept_suggested: true }])
})
