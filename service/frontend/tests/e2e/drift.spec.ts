import { expect, test } from '@playwright/test'
import type { Drift } from '../../src/api/types'
import { fakeServer, operator, user } from './fake'

const leaning: Drift = {
  version_label: 'judge@0.1.7', state: 'warning', why_unknown: null, psi: 0.171, limits: { warning: 0.1, danger: 0.25, least: 100, days: 7 },
  answers: 1240, requests: 31, base: { source: '게이트', answers: 14000 },
  shares: [{ answer: 'use', train: 0.053, recent: 0.182 }, { answer: 'unclear', train: 0.882, recent: 0.73 }, { answer: 'irrelevant', train: 0.065, recent: 0.088 }],
  daily: [null, 0.02, 0.05, 0.09, 0.12, 0.15, 0.171].map((psi, i) => ({ day: `2026-12-${23 + i}`, psi })),
  new_words: { train: 0.04, recent: 0.12 }, unsure: { train: 0.33, recent: 0.29 }, corrected: { answered: 12, changed: 2, rate: 0.1667 }, mean_chars: { purpose: 84, name: 22 },
  scores: { train: { bins: [0, 0.01, 0.02, 0.04, 0.06, 0.08, 0.12, 0.23, 0.12, 0.08, 0.06, 0.05, 0.03, 0.03, 0.02, 0.02, 0.01, 0.01, 0.01, 0], skew: 0.72, answers: 14000 }, recent: { bins: [0, 0, 0.01, 0.02, 0.03, 0.04, 0.05, 0.07, 0.08, 0.08, 0.08, 0.08, 0.08, 0.08, 0.07, 0.07, 0.06, 0.05, 0.04, 0.01], skew: -0.05, answers: 1240 } },
  practice: null,
  watch: {
    signals: [{ signal: 'error_rate', value: 0.01, limit: 0.05, why_not: null, on: false }, { signal: 'latency', value: null, limit: null, why_not: 'not_yet', on: false }, { signal: 'drift', value: 0.271, limit: 0.25, why_not: null, on: true }],
    alarms: [{ signal: 'drift', practice: false, version_label: 'judge@0.1.7', limit: 0.25, on_at: '2026-12-29T05:20:00Z', on_value: 0.31, off_at: null, off_value: null }, { signal: 'error_rate', practice: false, version_label: 'judge@0.1.7', limit: 0.05, on_at: '2026-12-28T05:20:00Z', on_value: 0.2, off_at: '2026-12-28T05:31:00Z', off_value: 0.01 }],
  },
}
const handlers = {
  'GET /ops/drift': () => [200, leaning] as [number, unknown],
  'GET /ops/versions': () => [200, { current: { engine: null, judge_model: null }, versions: [], notifications: [] }] as [number, unknown],
}

test('다섯 화면 메뉴가 고리의 차례이고, 드리프트 관제에서 주의가 보인다', async ({ page }) => {
  const calls = await fakeServer(page, operator, handlers)
  await page.goto('/ops/drift')
  await expect(page.getByRole('region', { name: '상태' })).toContainText('주의')
  const menu = page.getByRole('navigation', { name: '운영 메뉴' })
  expect((await menu.getByRole('link').allInnerTexts()).slice(0, 5)).toEqual(['1데이터 변화', '2모델 변화', '3롤백과 Pod 상태', '4모델 관리', '5드리프트 관제'])
  await expect(menu.locator('[aria-current="true"]')).toHaveText('5드리프트 관제')
  for (const [at, path, name] of [[1, 'training', '데이터 변화'], [2, 'model', '모델 변화'], [3, 'rollout', '롤백과 Pod 상태'], [4, 'models', '모델 관리'], [5, 'drift', '드리프트 관제']] as const) {
    await menu.getByRole('link', { name }).click()
    await expect(page).toHaveURL(new RegExp(`/ops/${path}$`))
    await expect(page.getByRole('heading', { level: 1, name })).toBeVisible()
    await expect(menu.locator('[aria-current="true"]')).toHaveText(`${at}${name}`)
  }
  expect(calls.filter((each) => !each.key.startsWith('GET'))).toEqual([]) // 보기만 한다
})

test('세 신호와 경보 기록을 보이고, 분포를 짚으면 두 값을 함께 말한다', async ({ page }) => {
  const calls = await fakeServer(page, operator, handlers)
  await page.goto('/ops/drift')
  await expect(page.getByRole('region', { name: '세 신호' }).getByRole('listitem').nth(2)).toHaveText('경보드리프트(PSI)0.27기준 0.25')
  await expect(page.getByRole('region', { name: '경보 기록' }).getByRole('row').nth(1)).toContainText('켜져 있음')
  const part = page.getByRole('region', { name: '점수의 분포' })
  await part.getByRole('img').scrollIntoViewIfNeeded()
  const box = (await part.getByRole('img').boundingBox())!
  await page.mouse.move(box.x + box.width * 0.375, box.y + box.height / 2)
  await expect(part.getByRole('status')).toHaveText('점수 0.35~0.40: 학습 때 23.0%, 요즘 7.0%')
  await page.mouse.move(box.x - 20, box.y + box.height / 2)
  await expect(part.getByRole('status')).toContainText('학습 때보다 높은 쪽으로 옮겨 갔습니다')
  expect(calls.filter((each) => !each.key.startsWith('GET'))).toEqual([]) // 경보가 켜져 있어도 보기만 한다
})

const sent = (kind: 'calm' | 'leaning', state: 'normal' | 'danger', psi: number, recent: [number, number, number]): NonNullable<Drift['practice']> => ({
  kind, sent_at: '2026-12-29T08:00:00Z', sent_by: '누*', requests: 10, answers: 200, state, why_unknown: null, psi,
  shares: (['use', 'unclear', 'irrelevant'] as const).map((answer, i) => ({ answer, train: [0.061, 0.919, 0.02][i]!, recent: recent[i]! })), scores: leaning.scores,
})

test('무대의 차례: 평소 요청은 정상, 쏠린 요청은 위험과 경보, 다시 평소 요청에 경보가 꺼진다', async ({ page }) => {
  const quiet = { ...leaning, state: 'unknown' as const, why_unknown: 'few' as const, psi: null, answers: 0, scores: { train: leaning.scores.train, recent: null }, watch: { signals: leaning.watch.signals.map((one) => ({ ...one, on: false })), alarms: [] } }
  const alarm = { signal: 'drift' as const, practice: true, version_label: 'judge@0.1.7', limit: 0.25, on_at: '2026-12-29T08:01:00Z', on_value: 2.31, off_at: null as string | null, off_value: null as number | null }
  let now: Drift = quiet
  const calls = await fakeServer(page, operator, { ...handlers, 'GET /ops/drift': () => [200, now],
    'POST /ops/drift/practice': ({ body }) => {
      if (body.kind === 'leaning') now = { ...quiet, practice: sent('leaning', 'danger', 2.31, [0.8, 0.2, 0]), watch: { ...quiet.watch, alarms: [alarm] } }
      else now = { ...quiet, practice: sent('calm', 'normal', 0.01, [0.06, 0.92, 0.02]), watch: { ...quiet.watch, alarms: now.watch.alarms.length ? [{ ...alarm, off_at: '2026-12-29T08:02:00Z', off_value: 0.01 }] : [] } }
      return [200, now]
    } })
  await page.goto('/ops/drift')
  const state = page.getByRole('region', { name: '상태' })
  await expect(state).toContainText('아직 모름')
  await page.getByRole('button', { name: '평소 요청 보내기' }).click()
  await expect(state).toContainText('정상')
  await page.getByRole('button', { name: '쏠린 요청 보내기' }).click()
  await expect(state).toContainText('위험')
  await expect(page.getByRole('alert')).toContainText('시험용 요청으로 켜진 경보')
  if (process.env.FOGMAP_SHOTS) await page.screenshot({ path: `${process.env.FOGMAP_SHOTS}/practice.png`, fullPage: true })
  await page.getByRole('button', { name: '평소 요청 보내기' }).click()
  await expect(state).toContainText('정상')
  await expect(page.getByRole('alert')).toHaveCount(0)
  await page.getByRole('button', { name: '실제 요청 보기' }).click()
  await expect(state).toContainText('아직 모름')
  expect(calls.filter((each) => !each.key.startsWith('GET')).map((each) => [each.key, each.body])).toEqual(['calm', 'leaning', 'calm'].map((kind) => ['POST /ops/drift/practice', { kind }])) // 학습도 배포도 시작하지 않는다
})

test('운영자가 아니면 권한 없음', async ({ page }) => {
  await fakeServer(page, user, handlers)
  await page.goto('/ops/drift')
  await expect(page.getByRole('heading', { name: '권한 없음' })).toBeVisible()
})

for (const look of ['dark', 'light'] as const) {
  for (const width of [1280, 390]) {
    test(`화면이 옆으로 넘치지 않는다: ${look} ${width}`, async ({ page }) => {
      await page.setViewportSize({ width, height: 900 })
      await page.addInitScript((value) => localStorage.setItem('fogmap.look', value), look)
      await fakeServer(page, operator, handlers)
      await page.goto('/ops/drift')
      await expect(page.getByRole('region', { name: '날마다 PSI' })).toBeVisible()
      expect(await page.evaluate(() => document.documentElement.dataset.look)).toBe(look)
      const psi = await page.locator('.drift-days b').last().boundingBox()
      expect(psi!.width).toBeGreaterThan(psi!.height) // 숫자가 세로로 꺾이지 않는다
      expect(await page.evaluate(() => document.documentElement.scrollWidth - innerWidth)).toBeLessThanOrEqual(0)
      if (process.env.FOGMAP_SHOTS) await page.screenshot({ path: `${process.env.FOGMAP_SHOTS}/drift-${look}-${width}.png`, fullPage: true })
    })
  }
}
