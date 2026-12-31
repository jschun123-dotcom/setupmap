import { expect, test } from '@playwright/test'
import type { LearningTable, Training, TrainingDraft } from '../../src/api/types'
import { fakeServer, operator } from './fake'

const at = '2026-12-29T01:00:00Z'
const version = (version_no: number, data_hash: string) => ({ version_no, from_version: version_no - 1 || null, base_version: '7daac9f5', exam_print: '80dda6fd', data_hash, row_count: 2, added_count: 2, removed_count: 0, edited_count: 0, augmented_count: 0, note: '까닭', saved_by: 'o**', saved_at: at })
const draft: TrainingDraft = { draft_id: 3, from_version: 1, created_at: at, kept: 2, removed: 0, why_not_save: null, stopped: 0, changes: { added: 1, edited: 0, removed: 0, augmented: 0 }, lines: [] }
const head = { table_no: 1, hash: 'ffffffff', version_no: 1, row_count: 38105, added_count: 2, made_at: at }

test('데이터 변화: 저장하면 D번호가 붙고, 학습과 배포는 모델 변화로 가는 길만 있다', async ({ page }) => {
  const state: Training = {
    base: { version: '7daac9f5', exam_print: '80dda6fd', before: '2024-01', exam_repos: 412 }, limits: { request_bytes: 900000, rows: 20000 }, draft, versions: [version(1, 'ed287277aaaa')], erasures: [],
    retrain: { ready: true, message: '저절로 나가지 않습니다.', runs: [], versions: [{ version_no: 1, why_not: null }] },
  }
  const learned = { tables: [head], table: { ...head, exam_count: 561, study_count: 10, ones: 1, zeros: 1, record_only: 0, left_out: 0 }, features: [], total: 0, page: 1, size: 50, rows: [] } as unknown as LearningTable
  await fakeServer(page, operator, {
    'GET /ops/training': () => [200, state],
    'GET /ops/training/table': () => [200, learned],
    'GET /ops/training/runs': () => [200, state.retrain],
    'POST /ops/training/versions': () => {
      const made = version(2, 'bbbb2222cccc')
      Object.assign(state, { draft: null, versions: [made, ...state.versions] })
      return [201, { ...made, edits: [], training: { started: true, why_not: null } }]
    },
  })
  await page.goto('/ops/training')
  await expect(page.getByRole('heading', { name: '학습 데이터 D3 (ed287277) · 38,105줄' })).toBeVisible()
  await expect(page.getByRole('button', { name: /다시 학습|배포/ })).toHaveCount(0)
  await page.getByLabel('바꾼 까닭').fill('줄을 더함')
  await page.getByRole('button', { name: '저장', exact: true }).click()
  const said = page.getByRole('status').filter({ hasText: '저장됨' })
  await expect(said).toHaveText('D4 (bbbb2222) 저장됨. 학습은 모델 변화에서 봅니다.')
  await expect(said.getByRole('link', { name: '모델 변화' })).toHaveAttribute('href', '/ops/model')
  await expect(page.getByRole('region', { name: '저장한 데이터' }).getByRole('rowheader')).toHaveText([/^D4 \(bbbb2222\)D3에서/, /^D3 \(ed287277\) · 38,105줄/, /^D2 \(7daac9f5\) · 38,094줄/, /^D1 \(cf816155\) · 8,668줄/])
  if (process.env.SHOT) await page.screenshot({ path: process.env.SHOT, fullPage: true })
})

for (const width of [1280, 390]) {
  test(`막히던 길: 걸린 줄을 보고 빼고, 쪽으로 골라 증강하면 못 하는 줄만 건너뛴다 (${width})`, async ({ page }, info) => {
    await page.setViewportSize({ width, height: 900 })
    const base: Training = {
      base: { version: '7daac9f5', exam_print: '80dda6fd', before: '2024-01', exam_repos: 412 }, limits: { request_bytes: 900000, rows: 20000 }, versions: [version(1, 'ed287277aaaa')], erasures: [],
      draft: { ...draft, kept: 120, stopped: 1, why_not_save: '점검에 걸린 줄이 1개 있습니다.' }, retrain: { ready: true, message: '', runs: [], versions: [] },
    }
    const learned = { tables: [head], table: { ...head, exam_count: 561, study_count: 10, ones: 1, zeros: 1, record_only: 0, left_out: 0 }, features: [], total: 0, page: 1, size: 50, rows: [] } as unknown as LearningTable
    const row = (row_no: number, stuck = false) => ({ row_no, purpose: `상황 ${row_no}\n하고 싶은 것\n결과`, item_name: `도구${row_no}`, kind: '도구', opened_on: '2022-03', source: `https://github.com/me/p${row_no}`, allowed: '예', removed: false, state: 'added', was: null, augmented: null,
      problems: stuck ? [{ line: 'conflict', why: '같은 출처인데 목적 글이 다름' }] : [], rival: stuck ? 7 : null })
    let gone = false
    const sent: { path: string; body: unknown }[] = []
    await fakeServer(page, operator, {
      'GET /ops/training': () => [200, base],
      'GET /ops/training/table': () => [200, learned],
      'GET /ops/training/runs': () => [200, base.retrain],
      'GET /ops/training/rows': ({ query }) => {
        const at = Number(query.get('page') ?? 1), stops = query.get('line') === 'stops'
        const all = stops ? (gone ? [] : [row(7), row(8, true)]) : Array.from({ length: 120 }, (_, n) => row(n + 1, n === 7 && !gone)).filter((each) => !(gone && each.row_no === 8))
        return [200, { draft_id: 3, total: all.length, page: at, size: 50, row_nos: all.map((each) => each.row_no), hit_nos: stops && !gone ? [8] : [], rows: all.slice((at - 1) * 50, at * 50) }]
      },
      'POST /ops/training/rows': ({ body }) => { sent.push({ path: 'rows', body }); gone = true; base.draft = { ...base.draft!, stopped: 0, why_not_save: null }; return [200, base.draft] },
      'POST /ops/training/augment': ({ body }) => { sent.push({ path: 'augment', body }); return [200, { ...base.draft, made: 97, skipped: [{ why: '이미 증강한 줄', count: 3 }] }] },
    })
    const wide = () => page.evaluate(() => document.documentElement.scrollWidth - innerWidth)
    await page.goto('/ops/training')
    await expect(page.getByText('점검에 걸린 줄 1개')).toBeVisible()
    await page.getByRole('button', { name: '걸린 줄 보기' }).click()
    await page.getByRole('button', { name: '걸린 1줄만 고르기' }).click()
    await expect(page.getByLabel('7번 줄 고르기')).not.toBeChecked()
    await page.getByRole('button', { name: '고른 1줄을 데이터에서 빼기' }).click()
    expect(sent).toEqual([]) // 한 번 더 묻는 동안에는 아무것도 바뀌지 않는다
    await page.screenshot({ path: info.outputPath('stuck.png'), fullPage: true })
    await page.getByRole('button', { name: '고른 1줄을 데이터에서 빼기 확정' }).click()
    await expect(page.getByText('걸린 줄이 없습니다.')).toBeVisible()
    await expect(page.getByText(/점검에 걸린 줄 \d/)).toHaveCount(0)
    expect(sent).toMatchObject([{ path: 'rows', body: { row_nos: [8], removed: true } }])

    await page.getByRole('button', { name: '모든 줄', exact: true }).click()
    await page.getByRole('button', { name: '이 쪽의 50줄 모두 고르기' }).click()
    await page.getByRole('button', { name: '뒤쪽' }).click()
    await expect(page.getByLabel('52번 줄 고르기')).not.toBeChecked()
    await page.getByRole('button', { name: '이 쪽의 50줄 모두 고르기' }).click()
    await page.getByRole('button', { name: '증강', exact: true }).click()
    await page.getByRole('button', { name: '고른 100줄 증강' }).click()
    await expect(page.getByRole('status').filter({ hasText: '증강한 줄 97개를 더했습니다.' })).toContainText('고른 줄 가운데 3줄은 건너뛰었습니다: 이미 증강한 줄 3.')
    expect((sent[1]!.body as { row_nos: number[] }).row_nos).toHaveLength(100)
    expect(await wide()).toBeLessThanOrEqual(0)
    await page.screenshot({ path: info.outputPath('grown.png'), fullPage: true })
  })
}
