import { expect, test, type Page } from '@playwright/test'
import type { ModelScreens, ModelVersion, Training } from '../../src/api/types'
import { fakeServer, operator, user, type Handlers } from './fake'

/** 데이터 → 모델 → 교체의 이음과 지금 상태 한 줄(이슈 #657) */
const model = (label: string, more: Partial<ModelVersion>): ModelVersion => ({
  engine_version_id: Number(label.split('.')[2]), label, release: null, hash: '4d4d4d4d', exam: '80dda6fd', made: { learner: 'LightGBM(순서 매기기)', features: ['이름 유사도', '요즘 사용'], encoder: 'E5-small' },
  changed: null, data: { version_no: null, hash: '7daac9f5', rows: null }, score: 0.539, gate: 'pass', reasons: [], state: null, note: '앞서 서비스한 판', is_champion: false, back: null, ...more,
})
const world = () => {
  const models: ModelScreens = {
    serving: { reachable: true, label: '0.1.10' }, mismatch: null, previous_id: 7, more: false,
    versions: [
      model('0.1.10', { release: 'R6', hash: 'aa11bb22', data: { version_no: 1, hash: 'ed287277', rows: 38105 }, state: '서비스 중', note: null, is_champion: true }),
      ...Array.from({ length: 20 }, (_, i) => model(`0.2.${30 + i}`, { hash: null, state: '탈락', note: null, data: null })), // 줄이 많아 찾아가야 보이게
      model('0.1.7', { release: 'R4' }),
    ],
    rollout: { kind: 'deploy', before: '0.1.7', after: '0.1.10', step: 4, checks: { count: 212, failed: 0 } }, history: [],
  }
  const saved = { version_no: 1, from_version: null, base_version: '7daac9f5', exam_print: '80dda6fd', data_hash: 'ed287277aaaa', row_count: 2, added_count: 2, removed_count: 0, edited_count: 0, augmented_count: 0, note: null, saved_by: 'o**', saved_at: '2026-12-29T01:00:00Z' }
  const retrain = { ready: true, message: '', runs: [], versions: [] }
  const training = { base: { version: '7daac9f5', exam_print: '80dda6fd', before: '2024-01', exam_repos: 412 }, limits: { request_bytes: 900000, rows: 20000 }, draft: null, versions: [saved], erasures: [], retrain } as unknown as Training
  const handlers: Handlers = {
    'GET /ops/models': () => [200, models], 'GET /ops/training': () => [200, training], 'GET /ops/training/runs': () => [200, retrain],
    'GET /ops/training/table': () => [200, { tables: [], table: null, features: [], total: 0, page: 1, size: 50, rows: [], summary: null }],
    'GET /ops/versions': () => [200, { current: { engine: null, judge_model: null }, versions: [], deploying: null }],
  }
  return { models, handlers }
}
const now = (page: Page) => page.getByLabel('지금 상태')
const FIVE = ['training', 'model', 'rollout', 'models', 'drift']

test('다섯 화면의 위에 같은 한 줄: 지금 답하는 모델, 배운 데이터, 시험 묶음', async ({ page }) => {
  await fakeServer(page, operator, world().handlers)
  for (const path of FIVE) {
    await page.goto(`/ops/${path}`)
    await expect(now(page)).toHaveText('지금 답하는 모델0.1.10 (aa11bb22) · R6배운 데이터D3 (ed287277)시험 묶음80dda6fd')
  }
  await page.goto('/ops/settings')
  await expect(page.getByRole('heading', { level: 1 })).toBeVisible()
  await expect(now(page)).toHaveCount(0)
})

test('이름표가 아니라 답하는 모델을 말한다. 교체 중이면 앞과 뒤를, 답이 없으면 없다고, 읽지 못하면 못 읽었다고', async ({ page }) => {
  const { models, handlers } = world()
  let down = false
  await fakeServer(page, operator, { ...handlers, 'GET /ops/models': () => (down ? [500, { code: 'x', message: 'x' }] : [200, models]) })
  models.serving.label = '0.1.7' // 이름표는 0.1.10
  models.rollout!.step = 2
  await page.goto('/ops/drift')
  await expect(now(page)).toContainText('지금 답하는 모델0.1.7 (4d4d4d4d) · R4 (교체 중: 0.1.7 → 0.1.10)배운 데이터D2 (7daac9f5)')
  models.serving = { reachable: false, label: null }
  models.rollout!.step = null
  await page.reload()
  await expect(now(page)).toContainText('답이 없음. 이름표의 모델0.1.10 (aa11bb22) · R6')
  down = true
  await page.reload()
  await expect(now(page)).toHaveText('지금 상태를 읽지 못했습니다.', { timeout: 15_000 })
})

test('데이터에서 배운 모델로, 모델에서 배운 데이터로, 교체에서 앞의 판으로 누르면 그 줄이 보인다', async ({ page }) => {
  await fakeServer(page, operator, world().handlers)
  await page.setViewportSize({ width: 1280, height: 700 })
  await page.goto('/ops/training')
  const saved = page.getByRole('region', { name: '저장한 데이터' })
  await saved.getByRole('link', { name: '0.1.7 (4d4d4d4d) · R4' }).click()
  const versions = page.getByRole('region', { name: '모델 버전' })
  const r4 = versions.getByRole('row', { name: /^0\.1\.7/ })
  await expect(page).toHaveURL(/\/ops\/models#v0\.1\.7$/)
  await expect(r4).toBeInViewport()
  await expect(r4).toBeFocused()
  await r4.getByRole('link', { name: 'D2 (7daac9f5)' }).click()
  await expect(page).toHaveURL(/\/ops\/training#D2$/)
  const d2 = saved.getByRole('row', { name: /^D2/ })
  await expect(d2).toBeInViewport()
  await expect(d2).toBeFocused()
  await page.goto('/ops/rollout')
  await page.getByRole('region', { name: '배포 진행' }).getByRole('link', { name: /^0\.1\.7/ }).first().click()
  await expect(r4).toBeInViewport()
  await expect(r4).toBeFocused()
})

test('웹의 데이터로 배운 뒤 코드만 바꿔 올린 판: 데이터, 모델 변화, 모델 관리에서 같은 이름이고 서로 이어진다', async ({ page }) => {
  const { models, handlers } = world()
  models.serving.label = '0.1.11'
  models.versions[0]!.is_champion = false
  models.versions.unshift(model('0.1.11', { hash: 'aa11bb22', data: { version_no: 1, hash: 'ed287277', rows: 38105 }, state: '서비스 중', note: null, is_champion: true }))
  const code = { engine_version_id: 11, kind: 'judge_model', version_label: 'judge@0.1.11', status: 'promoted', is_current: true, base_version_id: 10, created_at: '2026-12-29T03:00:00Z', blocked: null, gate: null,
    release: { change_kind: 'code', data_hash: 'ffffffff'.repeat(8), promote_requested: false, deployed: true } } // 릴리스에는 합친 해시만 있다
  await fakeServer(page, operator, { ...handlers, 'GET /ops/versions': () => [200, { current: { engine: null, judge_model: code }, versions: [code], deploying: null }] })
  const name = 'D3 (ed287277) · 38,105줄'
  await page.goto('/ops/model')
  await expect(page.getByRole('region', { name: '지금 모델과 새 모델' }).getByRole('link', { name })).toHaveAttribute('href', '/ops/training#D3')
  await page.goto('/ops/models')
  const link = page.getByRole('region', { name: '모델 버전' }).getByRole('row', { name: /^0\.1\.11/ }).getByRole('link', { name })
  await link.click()
  const d3 = page.getByRole('region', { name: '저장한 데이터' }).getByRole('row', { name: /^D3 \(ed287277\)/ })
  await expect(d3).toBeFocused()
  await expect(d3.getByRole('link', { name: '0.1.11 (aa11bb22)' })).toBeVisible()
})

test('운영자가 아니면 지금 상태를 묻지도 보이지도 않는다', async ({ page }) => {
  const calls = await fakeServer(page, user, world().handlers)
  await page.goto('/ops/models')
  await expect(page.getByRole('heading', { name: '권한 없음' })).toBeVisible()
  await expect(now(page)).toHaveCount(0)
  expect(calls.filter((each) => each.key.includes('/ops/'))).toEqual([])
})

for (const width of [1280, 390]) {
  test(`옆으로 넘치지 않는다: ${width}`, async ({ page }) => {
    await page.setViewportSize({ width, height: 900 })
    await fakeServer(page, operator, world().handlers)
    for (const path of FIVE) {
      await page.goto(`/ops/${path}`)
      await expect(now(page)).toContainText('0.1.10')
      expect(await page.evaluate(() => document.documentElement.scrollWidth - innerWidth)).toBeLessThanOrEqual(0)
      if (process.env.FOGMAP_SHOTS) await page.screenshot({ path: `${process.env.FOGMAP_SHOTS}/links-${path}-${width}.png` })
    }
  })
}
