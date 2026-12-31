import { expect, test } from '@playwright/test'
import type { CaseDetail, Shelf } from '../../src/api/types'
import type { components } from '../../src/api/schema'
import { fakeServer, user, type Handlers } from './fake'

type Split = components['schemas']['Split']
const detail: CaseDetail = { case_id: 7, status: 'shelf', rail: { scope: { state: '고정', version_no: 1 }, research: { state: '완료' }, shelf: { state: '열람' }, setup: {} } }
const shelf: Shelf = {
  bundle_version: 1, read_only: false, stale_selection: false, selection: null,
  items: [{ candidate_id: 3, name: '실험 자료 E', slot: '데이터', selected: false, generality: 'domain', reason: '정답이 붙어 있음', badge: 'conflict', has_evidence: true, conflict: { a: { judge: 'judge_model', label: 'irrelevant' }, b: { judge: 'llm', label: 'use' } } }],
}
const splitItem: Split['items'][number] = { candidate_id: 3, name: '실험 자료 E', slot: '데이터', reason: '정답이 붙어 있음', answer: null, conflict: { a: { judge: 'judge_model', label: 'irrelevant' }, b: { judge: 'llm', label: 'use' } } }

function server(split: Split) {
  const consent = { agreed: false, answers: 0 }
  const handlers: Handlers = {
    'GET /cases/7': () => [200, detail], 'GET /cases/7/shelf': () => [200, shelf], 'GET /cases/7/concepts': () => [200, []],
    'GET /cases/7/split': () => [200, split],
    'POST /cases/7/questions/3': ({ body }) => { split.items[0]!.answer = body.answer; consent.answers = 1; return [204] },
    'GET /cases/7/training-consent': () => [200, consent],
    'PUT /cases/7/training-consent': ({ body }) => { consent.agreed = body.agreed; return [204] },
  }
  return handlers
}

test('엇갈린 후보를 따로 보이고, 답하면 남고, 학습 동의는 처음에 꺼져 있다', async ({ page }) => {
  const calls = await fakeServer(page, user, server({ state: 'done', asked: 8, said: 5, items: [splitItem] }))
  await page.goto('/cases/7/shelf')
  const box = page.getByRole('region', { name: '판정이 엇갈린 후보' })
  await expect(box).toContainText('판정 모델: 무관 / 언어 모델: 쓸모 있음')
  await expect(box).toContainText('8개를 판정 모델에게도 물었습니다')
  const consent = page.getByRole('checkbox', { name: '내 답을 판정 모델 학습에 써도 됩니다' })
  await expect(consent).toHaveCount(0)
  await box.getByRole('button', { name: '실험 자료 E 쓸모 있음' }).click()
  await expect(box.getByRole('button', { name: '실험 자료 E 쓸모 있음' })).toHaveAttribute('aria-pressed', 'true')
  await expect(consent).not.toBeChecked()
  await consent.click()
  await expect(consent).toBeChecked()
  expect(calls.filter((c) => c.key.startsWith('PUT')).map((c) => [c.key, c.body])).toEqual([['PUT /cases/7/training-consent', { agreed: true }]])
})

test('판정 모델이 없으면 판정 하나로만 봤다고 밝힌다', async ({ page }) => {
  await fakeServer(page, user, server({ state: 'no_model', asked: 8, said: 0, items: [] }))
  await page.goto('/cases/7/shelf')
  await expect(page.getByText('아직 배포된 판정 모델이 없어 언어 모델의 판정 하나로만 봤습니다. 엇갈린 후보는 없습니다.')).toBeVisible()
})

for (const [asked, text] of [['same', '같은 AI에게 따로 물은 목록입니다'], ['both', '다른 AI에게 따로 물은 목록을 합친 것입니다'], ['other', '다른 AI에게 물은 목록입니다']] as const) {
  test(`견준 목록을 누구에게 물었는지 적는다: ${asked}`, async ({ page }) => {
    const proof: components['schemas']['Proof'] = { seen: 3, overlap: 2, outside: 1, route_a: 3, route_b: 3, common_found: 2, compared_with: asked, unseen: [],
      estimate: { status: 'estimated', value: 1, low: 0, high: 3, formula: 'chapman', optimistic_note: '낙관적일 수 있음', limit_note: '' } }
    await fakeServer(page, user, { 'GET /cases/7': () => [200, detail], 'GET /cases/7/proof': () => [200, proof] })
    await page.goto('/cases/7/shelf?tab=proof')
    await expect(page.getByText(text)).toBeVisible()
  })
}
