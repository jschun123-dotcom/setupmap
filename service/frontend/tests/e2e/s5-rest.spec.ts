import { mkdirSync, writeFileSync } from 'node:fs'
import { dirname, join } from 'node:path'
import { expect, test, type Page, type TestInfo } from '@playwright/test'
import type { Setup, SetupPart } from '../../src/api/types'
import type { components } from '../../src/api/schema'
import { fakeServer, user, type Handlers } from './fake'

const G5 = '띄워 보기 검사를 통과하지 못한 부품은 배포할 수 없습니다'
const part = (candidate_id: number, name: string, more: Partial<SetupPart> = {}): SetupPart => ({
  candidate_id, name, grade: 'required', included: true, badge_text: '근거', health: 8, score_with_health: 0.9, score_without_health: 0.7, scan: { state: 'passed' }, ...more,
})
const detail = { case_id: 7, status: 'setup', rail: {} }

type Card = components['schemas']['EnvCard']
/** 저장한 것을 기억하는 서버. suggest 가 돌려줄 값은 found */
const tools = (card: Card | null, found: Record<string, unknown> = {}): Handlers => ({
  'GET /env-card': () => (card ? [200, card] : [404, { message: '없음' }]), 'PUT /env-card': ({ body }) => { card = body; return [200, body] },
  'POST /env-card/suggest': ({ body }) => (body.url?.includes('gitlab') ? [422, { code: 'invalid', message: '깃허브 공개 저장소의 첫 화면 주소만 읽을 수 있습니다.' }]
    : [200, { language: 'Python 3.12', framework: null, dependencies: 'numpy', read: ['pyproject.toml'], broken: [], ...found }]),
})
/** 크롬의 폴더 고르기 창을 빼고 옛 방식(폴더째 고르는 파일 칸)으로. 창은 시험에서 누를 수 없다 */
const oldPicker = (page: Page) => page.addInitScript(() => { delete (window as { showDirectoryPicker?: unknown }).showDirectoryPicker })
function folder(info: TestInfo, files: Record<string, string>) {
  const root = info.outputPath('crater-finder')
  for (const [path, text] of Object.entries(files)) {
    mkdirSync(dirname(join(root, path)), { recursive: true })
    writeFileSync(join(root, path), text)
  }
  return root
}

test('폴더를 고르면 도구 목록 파일만 보내고, 알아낸 것에 맞아요를 누르면 저장까지 끝난다', async ({ page }, info) => {
  await oldPicker(page)
  const calls = await fakeServer(page, user, tools(null))
  await page.goto('/env-card')
  await page.getByLabel('프로젝트 폴더').setInputFiles(folder(info, {
    'pyproject.toml': '[project]', 'web/package.json': '{}', '.env': 'KEY=1', 'src/main.py': 'print(1)', 'node_modules/x/package.json': '{"no": 1}', '.venv/lib/requirements.txt': 'no',
    'private/requirements.txt': '--index-url https://me:hidden-pass@example.org/simple',
  }))
  const learned = page.getByRole('region', { name: '알아낸 내 도구' })
  await expect(learned.getByRole('heading')).toHaveText('이렇게 알아봤어요')
  await expect(learned).toContainText('읽은 파일: pyproject.toml, web/package.json')
  await expect(learned).toContainText('보내지 않은 파일: private/requirements.txt')
  const sent = calls.find((each) => each.key === 'POST /env-card/suggest')!.body
  expect(sent).toEqual({ files: [{ name: 'pyproject.toml', text: '[project]' }, { name: 'package.json', text: '{}' }] })
  expect(calls.some((each) => each.key.startsWith('PUT'))).toBe(false)
  await learned.getByRole('button', { name: '맞아요' }).click()
  await expect(page.getByText('저장했습니다.')).toBeVisible()
  expect(calls.find((each) => each.key.startsWith('PUT'))?.body).toEqual({ language: 'Python 3.12', framework: null, dependencies: 'numpy' })
  await page.reload()
  await expect(page.getByRole('region', { name: '지금 내 도구' })).toContainText('Python 3.12')
})

test('고치기를 눌러야 칸이 나오고, 읽지 못한 칸은 적어 둔 그대로이며, 저장 단추는 잠기지 않고 말로 알린다', async ({ page }) => {
  const calls = await fakeServer(page, user, tools({ language: 'Python', framework: '손으로 적음', dependencies: null }))
  await page.goto('/env-card')
  await page.getByText('GitHub 주소로 알아보기').click()
  const url = page.getByLabel('GitHub 공개 저장소 주소')
  await url.fill('https://gitlab.com/a/b')
  await url.press('Enter')
  await expect(page.getByRole('alert')).toContainText('깃허브 공개 저장소')
  await url.fill('https://github.com/a/b')
  await url.press('Enter')
  await expect(page.getByRole('region', { name: '알아낸 내 도구' })).toContainText('손으로 적음')
  await expect(page.getByLabel('언어')).toHaveCount(0)
  await page.getByRole('button', { name: '고치기' }).click()
  await page.getByLabel('언어').fill('')
  const save = page.getByRole('button', { name: '저장', exact: true })
  await expect(save).not.toHaveAttribute('aria-disabled')
  await save.click()
  await expect(page.getByRole('alert')).toHaveText('어떤 언어를 쓰는지 적어 주세요')
  expect(calls.some((each) => each.key.startsWith('PUT'))).toBe(false)
  await page.getByLabel('언어').fill('Python 3.13')
  await save.click()
  await expect(page.getByText('저장했습니다.')).toBeVisible()
  expect(calls.find((each) => each.key.startsWith('PUT'))?.body).toEqual({ language: 'Python 3.13', framework: '손으로 적음', dependencies: 'numpy' })
})

test('도구 목록 파일이 없는 폴더면 서버를 부르지 않고 직접 적게 한다', async ({ page }, info) => {
  await oldPicker(page)
  const calls = await fakeServer(page, user, tools(null))
  await page.goto('/env-card')
  await page.getByLabel('프로젝트 폴더').setInputFiles(folder(info, { 'memo.txt': '가', '.env': 'KEY=1' }))
  await expect(page.getByText('도구 이름이 적힌 파일을 찾지 못했습니다.')).toBeVisible()
  expect(calls.some((each) => each.key.startsWith('POST'))).toBe(false)
  await page.getByRole('button', { name: '직접 적기' }).click()
  await expect(page.getByLabel('언어')).toBeVisible()
})

test('체험 계정과 둘러보기에서는 까닭을 말로 보이고 고치는 단추가 없다', async ({ page }) => {
  for (const [me, why] of [[{ ...user, guest: true }, '체험 계정에서는 내 도구를 고칠 수 없습니다.'], [{ ...user, tour: true }, '둘러보기에서는 볼 수만 있습니다']] as const) {
    await page.unrouteAll()
    await fakeServer(page, me, tools({ language: 'Python', framework: null, dependencies: null }))
    await page.goto('/env-card')
    await expect(page.getByRole('main').getByText(why)).toBeVisible()
    await expect(page.getByRole('region', { name: '지금 내 도구' })).toContainText('Python')
    await expect(page.getByRole('main').getByRole('button')).toHaveCount(0)
  }
})

test('두 점수, 체험 중 부품 더하기는 검사 전이면 잠그고 부딪침은 경고만', async ({ page }) => {
  const setup: Setup = { setup_id: 2, status: 'draft', gate_g5: null, parts: [part(1, '가'), part(2, '나', { health: null, score_with_health: null, conflict_warning: '가와 같은 포트' })] }
  await fakeServer(page, user, {
    'GET /cases/7': () => [200, detail], 'GET /setups/2': () => [200, setup], 'GET /env-card': () => [200, { language: 'Python', framework: null, dependencies: null }],
    'GET /trials/9': () => [200, { trial_id: 9, status: 'pending', requested_at: '2026-12-26T00:00:00Z' }],
    'GET /cases/7/shelf': () => [200, { items: [{ candidate_id: 1, name: '가', has_evidence: true }, { candidate_id: 3, name: '다', has_evidence: true }, { candidate_id: 4, name: '근거 없음', has_evidence: false }] }],
    'PATCH /setups/2': ({ body }) => { expect(body).toEqual({ ops: [{ op: 'add', candidate_id: 3 }] }); setup.parts!.push(part(3, '다', { scan: { state: 'pending' } })); return [200, setup] },
  })
  await page.clock.install({ time: new Date('2026-12-26T00:00:10Z') })
  await page.goto('/cases/7/setup/2?trial=9')
  await expect(page.getByRole('region', { name: '내 도구' })).toContainText('언어 Python · 프레임워크 자료 없음 - 확인 필요')
  await expect(page.locator('tr[data-candidate="1"]')).toContainText('0.9 / 0.7')
  await expect(page.locator('tr[data-candidate="2"]')).toContainText('자료 없음 - 확인 필요 / 0.7')
  await expect(page.getByRole('note').filter({ hasText: '부딪침 경고' })).toContainText('가와 같은 포트')
  const download = page.getByRole('button', { name: '도커 컴포즈 내려받기' })
  await expect(download).not.toHaveAttribute('aria-disabled')
  await page.getByRole('button', { name: '부품 더하기' }).click()
  await expect(page.getByRole('group', { name: '더할 부품' }).getByRole('button')).toHaveText(['다', '그만두기'])
  await page.getByRole('button', { name: '다', exact: true }).click()
  await expect(download).toHaveAccessibleDescription(G5)
  setup.parts![2]!.scan = { state: 'passed' }
  await page.clock.fastForward(3_000)
  await expect(download).not.toHaveAttribute('aria-disabled')
})

test('갱신 제안은 바뀌는 자리만 보이고, 받아들이면 새 판으로 가며 앞 판은 그대로다', async ({ page }) => {
  const old: Setup = { setup_id: 2, version_no: 1, status: 'fixed', parts: [part(1, '옛 부품')], proposals: [{ proposal_id: 4, reason: '새 판에서 취약점이 고쳐짐', status: 'open', changes: [{ slot: '도구', old_name: '옛 부품', new_name: '새 부품' }] }] }
  await fakeServer(page, user, {
    'GET /cases/7': () => [200, detail], 'GET /setups/2': () => [200, old], 'GET /setups/3': () => [200, { setup_id: 3, version_no: 2, status: 'fixed', parts: [part(5, '새 부품')] }],
    'POST /setups/2/proposals/4/accept': () => { old.status = 'superseded'; old.proposals![0]!.status = 'accepted'; return [200, { setup_id: 3 }] },
  })
  await page.goto('/cases/7/setup/2')
  const proposal = page.getByRole('region', { name: /갱신 제안/ })
  await expect(proposal).toContainText('바뀐 자리 1')
  await expect(proposal).toContainText('옛 부품 → 새 부품')
  await proposal.getByRole('button', { name: '받아들이기' }).click()
  await expect(page).toHaveURL(/\/setup\/3$/)
  await expect(page.getByText('셋업 판 v2')).toBeVisible()
  await page.goto('/cases/7/setup/2')
  await expect(page.getByText('셋업 판 v1')).toBeVisible()
  await expect(page.locator('tr[data-candidate]')).toContainText('옛 부품')
  await expect(proposal).toHaveCount(0)
})
