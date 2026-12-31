import { expect, test } from '@playwright/test'
import type { EngineVersion, OpsVersions } from '../../src/api/types'
import { fakeServer, operator } from './fake'

const judge = (id: number, miss10: number, more: Partial<EngineVersion>): EngineVersion => ({
  engine_version_id: id, kind: 'judge_model', version_label: `judge@0.1.${id}`, status: 'passed', is_current: false, base_version_id: 10, created_at: `2026-12-29T00:${id}:00Z`, blocked: null,
  gate: { verdict: 'passed', cells: Object.fromEntries(['random', 'champion', 'domain_values', 'domain_champion', 'slices', 'unseen', 'recall', 'p95', 'rank200', 'memory', 'image', 'train_seconds', 'leak'].map((cell) => [cell, 'pass'])), reasons: [], miss10 }, release: { change_kind: 'data', data_hash: '7daac9f5'.repeat(8), promote_requested: false, deployed: false }, ...more,
})

/** 서버가 배포를 받아 적고, 배포 작업이 현행 판을 바꾸고, 확인을 마치는 차례 */
function server() {
  const now = judge(10, 0.149, { status: 'promoted', is_current: true, base_version_id: null, created_at: '2026-12-28T00:00:00Z' })
  const next = judge(11, 0.139, {})
  const told: OpsVersions = { current: { engine: null, judge_model: now }, versions: [next, now], deploying: null }
  const deploy = { state: null as string | null, reason: null, url: null, why_not: null }
  const run = { run_no: 1, version_no: 4, version_label: 'judge@0.1.11', release_name: 'R6', state: 'passed', stage: 'record', reason: null, pipeline_id: 1, pipeline_url: null, data_hash: null, asked_by: '누*',
    asked_at: '2026-12-29T00:05:00Z', moved_at: '2026-12-29T00:10:00Z', engine_status: 'passed', code_commit: null, mlflow_run_id: null, gate: null, deploy, line: null }
  const retrain = { ready: true, message: '', versions: [], runs: [run] }
  const saved = { version_no: 4, from_version: 3, base_version: '7daac9f5', exam_print: '80dda6fd', data_hash: 'c'.repeat(64), row_count: 330, added_count: 1, removed_count: 0, edited_count: 1, note: null, saved_by: '누*', saved_at: '2026-12-29T00:04:00Z' }
  const training = { base: { version: '7daac9f5', exam_print: '80dda6fd', before: '2024-01' }, limits: { request_bytes: 900, rows: 9 }, draft: null, erasures: [], versions: [saved], retrain }
  return {
    handlers: {
      'GET /ops/versions': () => [200, told] as [number, unknown], 'GET /ops/training': () => [200, training] as [number, unknown], 'GET /ops/training/runs': () => [200, retrain] as [number, unknown],
      'POST /ops/versions/:id/:action': () => { deploy.state = 'running'; return [200, {}] as [number, unknown] },
    },
    finish: () => { deploy.state = 'done'; next.status = 'promoted'; next.is_current = true; now.is_current = false },
  }
}

test('점수를 보고 [배포]를 누르면 배포 중을 지나 서비스 중이 된다', async ({ page }) => {
  const { handlers, finish } = server()
  const calls = await fakeServer(page, operator, handlers)
  await page.goto('/ops/model')
  const state = page.getByRole('region', { name: '지금 모델과 새 모델' }).getByRole('status')
  await expect(state).toHaveText('상태: 배포 대기')
  await expect(page.getByRole('row', { name: /recall@3/ })).toContainText('0.861 (+0.010)')
  await page.getByRole('button', { name: '배포' }).click()
  await expect(page.getByText('0.851에서 0.861로')).toBeVisible()
  await page.getByRole('button', { name: '배포 확정' }).click()
  await expect(state).toHaveText('상태: 배포 중')
  await expect(page.getByRole('button', { name: '배포' })).toHaveAttribute('aria-disabled', 'true')
  expect(calls.filter((each) => each.key.startsWith('POST'))).toEqual([{ key: 'POST /ops/versions/11/promote', body: {} }])
  finish()
  await expect(state).toHaveText('상태: 서비스 중', { timeout: 10_000 }) // 5초마다 다시 묻는다
})

test('실패한 학습을 다시 돌려, 끝나면 이 화면에서 배포한다', async ({ page }) => {
  const { handlers, finish } = server()
  const told = handlers['GET /ops/versions']()[1] as OpsVersions
  const retrain = handlers['GET /ops/training/runs']()[1] as { versions: object[]; runs: Record<string, unknown>[] }
  const [next] = told.versions
  told.versions = told.versions.slice(1) // 게이트 앞에서 멈춰 아직 판이 없다
  Object.assign(retrain.runs[0]!, { state: 'failed', stage: 'train', reason: '학습 상자가 메모리 부족으로 멈춤' })
  retrain.versions = [{ version_no: 4, why_not: null }]
  const calls = await fakeServer(page, operator, {
    ...handlers,
    'GET /ops/training/table': () => [200, { tables: [{ table_no: 1, hash: 'ffffffff', version_no: 4, row_count: 38105, added_count: 2, made_at: '2026-12-29T00:10:00Z' }], table: null, features: [], total: 0, page: 1, size: 50, rows: [] }],
    'POST /ops/training/versions/:no/retrain': () => {
      Object.assign(retrain.runs[0]!, { state: 'running', reason: null })
      return [202, retrain]
    },
  })
  await page.goto('/ops/model')
  const area = page.getByRole('region', { name: '지금 모델과 새 모델' })
  const state = area.getByRole('status')
  await expect(state).toHaveText('상태: 탈락')
  await expect(area.getByText('학습 상자가 메모리 부족으로 멈춤')).toBeVisible()
  await expect(area.getByRole('row', { name: /^데이터/ })).toContainText('D6 (cccccccc) · 38,105줄')
  if (process.env.SHOT) await page.screenshot({ path: process.env.SHOT, fullPage: true })
  await area.getByRole('button', { name: 'D6 다시 학습' }).click()
  await expect(state).toContainText('상태: 학습 중')
  await expect(area.getByRole('button', { name: 'D6 다시 학습' })).toHaveCount(0)
  Object.assign(retrain.runs[0]!, { state: 'passed', stage: 'record' })
  told.versions = [next!, ...told.versions]
  await expect(state).toHaveText('상태: 배포 대기', { timeout: 10_000 })
  await area.getByRole('button', { name: '배포' }).click()
  await page.getByRole('button', { name: '배포 확정' }).click()
  await expect(state).toHaveText('상태: 배포 중')
  finish()
  await expect(state).toHaveText('상태: 서비스 중', { timeout: 10_000 })
  expect(calls.filter((each) => each.key.startsWith('POST')).map((each) => each.key)).toEqual(['POST /ops/training/versions/4/retrain', 'POST /ops/versions/11/promote'])
})

test('로그아웃한 채로 열면 표도 단추도 없다', async ({ page }) => {
  await fakeServer(page, null, server().handlers)
  await page.goto('/ops/model')
  await expect(page.getByRole('heading', { name: '모델 변화' })).toHaveCount(0)
  await expect(page.getByRole('button', { name: '배포' })).toHaveCount(0)
})

for (const look of ['dark', 'light'] as const) {
  test(`휴대폰 너비(${look})에서 옆으로 넘치지 않고 게이트가 펴진다`, async ({ page }, info) => {
    await fakeServer(page, operator, server().handlers)
    await page.goto('/ops/model')
    await page.evaluate((value) => document.documentElement.setAttribute('data-look', value), look)
    await expect(page.getByRole('button', { name: '배포' })).toBeVisible()
    await page.screenshot({ path: info.outputPath(`wide-${look}.png`) })
    await page.setViewportSize({ width: 390, height: 844 })
    await page.getByLabel('새 모델의 게이트: 합격').click()
    await expect(page.getByText('응답 시간', { exact: true }).last()).toBeVisible()
    expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(390)
    await page.screenshot({ path: info.outputPath(`phone-${look}.png`), fullPage: true })
  })
}
