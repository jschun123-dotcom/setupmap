import { expect, test } from '@playwright/test'
import type { ModelScreens, ModelVersion } from '../../src/api/types'
import { fakeServer, operator, user, type Handlers } from './fake'

const model = (id: number, more: Partial<ModelVersion> = {}): ModelVersion => ({
  engine_version_id: id, label: `0.1.${id}`, release: null, hash: '4d4d4d4d', exam: '80dda6fd', made: { learner: 'LightGBM(순서 매기기)', features: ['이름 유사도', '유사 연구 사용률', '요즘 사용'], encoder: 'E5-small' }, changed: null, data: { version_no: null, hash: '7daac9f5', rows: 38094 }, score: 0.539, gate: 'pass', reasons: [], state: null, note: '앞서 서비스한 판',
  is_champion: false, back: { why_not: null }, ...more,
})
const calm = (): ModelScreens => ({
  serving: { reachable: true, label: '0.1.9' }, mismatch: null, previous_id: 7, more: false,
  versions: [
    model(9, { changed: '데이터만: D6, 웹에서 더한 줄 11', data: { version_no: 4, hash: 'aaaaaaaa', rows: 38105 }, score: 0.54, state: '서비스 중', note: null, is_champion: true, back: null }),
    model(8, { changed: 'R5a 일부러 고장: 준비되지 않는 판', data: { version_no: 3, hash: 'bbbbbbbb', rows: null }, score: null, gate: 'fail', reasons: ['현행 판과의 비교: 어김'], state: '탈락', note: null, back: null }),
    model(7, { release: 'R4' }),
    model(5, { score: 0.496 }),
    model(3, { back: { why_not: '이 판을 띄웠던 기록이 서버에 남아 있지 않아 되돌릴 수 없습니다.' } }),
  ],
  rollout: { kind: 'deploy', before: '0.1.7', after: '0.1.9', step: 4, checks: { count: 212, failed: 0 } },
  history: [
    { at: '2026-12-29T05:20:00Z', kind: 'deploy', before: '0.1.7', after: '0.1.9', who: '누*', why: null },
    { at: '2026-12-24T06:18:05Z', kind: 'rollback', before: '0.1.8', after: '0.1.7', who: null, why: '실패가 많음' },
  ],
})
const serve = (state: ModelScreens, more: Handlers = {}): Handlers => ({ 'GET /ops/models': () => [200, state], ...more })
const posts = (calls: { key: string; body: unknown }[]) => calls.filter((each) => each.key.startsWith('POST'))

test('네 걸음과 지금 답하는 모델: 새 판이 답해야 서비스 중', async ({ page }) => {
  const state = calm()
  state.serving.label = '0.1.7'
  state.rollout = { kind: 'deploy', before: '0.1.7', after: '0.1.9', step: 2, checks: { count: 12, failed: 0 } }
  await fakeServer(page, operator, serve(state))
  await page.goto('/ops/rollout')
  const steps = page.getByRole('list', { name: '진행' }).getByRole('listitem')
  await expect(steps).toHaveText(['1 대기완료', '2 새 Pod 준비진행 중', '3 새 판이 답함', '4 서비스 중'])
  await expect(page.getByRole('status')).toHaveText('지금 답하는 모델: 0.1.7 (4d4d4d4d) · R4확인 12번 · 실패 0')
  state.serving.label = '0.1.9'
  state.rollout = { ...state.rollout, step: 4, checks: { count: 41, failed: 0 } }
  await expect(steps.last()).toHaveText('4 서비스 중완료') // 다시 누르지 않아도 따라온다
  await expect(page.getByRole('status')).toContainText('지금 답하는 모델: 0.1.9')
  state.serving = { reachable: false, label: null }
  state.rollout = { ...state.rollout, step: null }
  await page.reload()
  await expect(page.getByRole('status')).toContainText('답이 없음')
  await expect(page.getByText('완료')).toHaveCount(0)
})

test('되돌리지 못했으면 까닭을 보이고, 지금 답하는 모델은 그대로다', async ({ page }) => {
  const state = calm()
  state.history = [{ at: '2026-12-29T06:39:00Z', kind: 'rollback_failed', before: '0.1.9', after: '0.1.5', who: '누*', why: '돌아갈 판의 이미지가 서버에 없어 새 Pod가 뜨지 못함(ImagePullBackOff). 본래 판으로 두었습니다.' }, ...state.history]
  await fakeServer(page, operator, serve(state))
  await page.goto('/ops/rollout')
  await expect(page.getByRole('alert')).toContainText('0.1.5 판으로 되돌리지 못했습니다. 돌아갈 판의 이미지가 서버에 없어')
  await expect(page.getByRole('status')).toContainText('지금 답하는 모델: 0.1.9')
  await page.goto('/ops/models')
  await expect(page.getByRole('region', { name: '이력' }).getByRole('row').nth(1)).toContainText('되돌리기 실패0.1.9 (4d4d4d4d) → 0.1.5 (4d4d4d4d)')
})

test('되돌리기는 전과 뒤의 점수를 보인 뒤에만, 본 판의 번호와 함께 보낸다', async ({ page }) => {
  const state = calm()
  const calls = await fakeServer(page, operator, serve(state, {
    'POST /ops/versions/:id/rollback': () => {
      state.rollout = { kind: 'rollback', before: '0.1.9', after: '0.1.7', step: 1, checks: null }
      state.versions.forEach((each) => { if (each.back) each.back.why_not = '배포나 되돌리기가 진행 중입니다. 끝난 뒤에 누를 수 있습니다.' })
      return [202, {}]
    },
  }))
  await page.goto('/ops/rollout')
  await expect(page.getByRole('group', { name: '앞의 판' })).toContainText('앞의 판 0.1.7 (4d4d4d4d) · R4 점수 53.9')
  const back = page.getByRole('button', { name: '0.1.7 이 버전으로 되돌리기' })
  await back.click()
  await expect(page.getByText('54.0에서 53.9로 되돌립니다. 0.1.9 → 0.1.7')).toBeVisible()
  expect(posts(calls)).toEqual([])
  await page.getByRole('button', { name: '이 버전으로 되돌리기 확정' }).click()
  await expect(page.getByRole('heading', { name: '되돌리기 진행' })).toBeVisible()
  await expect(back).toHaveAttribute('aria-disabled', 'true')
  await back.click({ force: true })
  expect(posts(calls)).toEqual([{ key: 'POST /ops/versions/9/rollback', body: { to_version_id: 7 } }])
})

test('모델 관리: 표, 이력, 잠긴 되돌리기의 까닭', async ({ page }) => {
  const calls = await fakeServer(page, operator, serve(calm()))
  await page.goto('/ops/models')
  const row = (label: string) => page.getByRole('region', { name: '모델 버전' }).getByRole('row', { name: new RegExp(`^${label}`) })
  await expect(row('0.1.9').getByRole('cell')).toHaveText(['데이터만: D6, 웹에서 더한 줄 11', 'LightGBM(순서 매기기) · 피처 3개피처: 이름 유사도, 유사 연구 사용률, 요즘 사용. 글은 E5-small로 임베딩', 'D6 (aaaaaaaa) · 38,105줄', '54.0', '합격', '서비스 중 · champion'])
  await expect(row('0.1.7').getByRole('cell').nth(2)).toHaveText('D2 (7daac9f5) · 38,094줄')
  await expect(row('0.1.7').getByRole('cell').first()).toHaveText('기록 없음')
  await expect(row('0.1.8').getByRole('cell').first()).toHaveText('R5a 일부러 고장: 준비되지 않는 판')
  await expect(row('0.1.8')).toContainText('탈락')
  await row('0.1.8').getByText('기록 보기').click()
  await expect(row('0.1.8').getByText('현행 판과의 비교: 어김')).toBeVisible()
  const old = page.getByRole('button', { name: '0.1.3 되돌리기' })
  await expect(old).toHaveAccessibleDescription(/기록이 서버에 남아 있지 않아/)
  await old.click({ force: true })
  await expect(page.getByText('로 되돌립니다')).toHaveCount(0)
  await expect(page.getByRole('region', { name: '이력' }).getByRole('row').nth(1)).toHaveText(/2:20배포0\.1\.7 \(4d4d4d4d\) · R4 → 0\.1\.9 \(4d4d4d4d\)누\*/)
  await expect(page.getByRole('region', { name: '이력' }).getByRole('row').nth(2)).toContainText('저절로실패가 많음')
  expect(posts(calls)).toEqual([])
})

test('두 판 앞으로 바로 되돌리기: 전과 뒤의 점수를 보고 고른 판을 보낸다', async ({ page }) => {
  const calls = await fakeServer(page, operator, serve(calm(), { 'POST /ops/versions/:id/rollback': () => [202, {}] }))
  await page.goto('/ops/models')
  await page.getByRole('button', { name: '0.1.5 되돌리기' }).click()
  await expect(page.getByText('54.0에서 49.6로 되돌립니다. 0.1.9 → 0.1.5')).toBeVisible()
  await page.getByRole('textbox', { name: '이유(적지 않아도 됨)' }).fill('느려짐')
  expect(posts(calls)).toEqual([])
  await page.getByRole('button', { name: '되돌리기 확정' }).click()
  await expect.poll(() => posts(calls)).toEqual([{ key: 'POST /ops/versions/9/rollback', body: { reason: '느려짐', to_version_id: 5 } }])
})

test('현행 판이 다르면 다시 맞추기', async ({ page }) => {
  const state = calm()
  state.serving.label = '0.1.7'
  state.mismatch = { champion: '0.1.9', serving: '0.1.7', why_not: null }
  const calls = await fakeServer(page, operator, serve(state, { 'POST /ops/models/realign': () => { state.mismatch = null; return [200, {}] } }))
  await page.goto('/ops/models')
  await expect(page.getByRole('alert')).toContainText('현행 판이 다릅니다')
  await page.getByRole('button', { name: '다시 맞추기' }).click()
  await expect(page.getByText('이름표(champion)를 0.1.9에서 0.1.7로 옮깁니다. 지금 답하는 모델은 그대로입니다.')).toBeVisible()
  expect(posts(calls)).toEqual([]) // 전과 뒤를 보인 뒤에만
  await page.getByRole('button', { name: '다시 맞추기 확정' }).click()
  await expect(page.getByRole('alert')).toHaveCount(0)
  expect(posts(calls)).toEqual([{ key: 'POST /ops/models/realign', body: { serving: '0.1.7' } }])
})

test('운영자가 아니면 권한 없음', async ({ page }) => {
  await fakeServer(page, user, serve(calm()))
  for (const path of ['/ops/rollout', '/ops/models']) {
    await page.goto(path)
    await expect(page.getByRole('heading', { name: '권한 없음' })).toBeVisible()
  }
})

for (const look of ['dark', 'light'] as const) {
  for (const width of [1280, 390]) {
    test(`화면이 옆으로 넘치지 않는다: ${look} ${width}`, async ({ page }) => {
      await page.setViewportSize({ width, height: 900 })
      await page.addInitScript((value) => localStorage.setItem('fogmap.look', value), look)
      const state = calm()
      state.rollout = { ...state.rollout!, step: 2 }
      await fakeServer(page, operator, serve(state))
      for (const [path, name] of [['/ops/rollout', '배포 진행'], ['/ops/models', '이력']] as const) {
        await page.goto(path)
        await expect(page.getByRole('region', { name })).toBeVisible()
        expect(await page.evaluate(() => document.documentElement.scrollWidth - innerWidth)).toBeLessThanOrEqual(0)
        if (process.env.FOGMAP_SHOTS) await page.screenshot({ path: `${process.env.FOGMAP_SHOTS}/${path.split('/').pop()}-${look}-${width}.png`, fullPage: true })
      }
    })
  }
}

test('서비스 상태: 12-29의 멈춘 되돌리기가 맨 위에 보이고, 롤백 화면에서도 알린다', async ({ page }) => {
  const at = '2026-12-29T06:37:00Z'
  const pod = { name: 'fogmap-web-7c9d-abcde', app: 'fogmap-web', phase: 'Running', ready: 3, want: 3, boxes: ['front', 'api', 'worker'], restarts: 0, started_at: '2026-12-29T06:08:00Z', images: ['fogmap-web-front:0.1.49', 'fogmap-web:0.1.49'], check: false, trouble: null }
  const message = '이미지 받기를 미룸'
  const state = { read_at: at, is_old: false, why_not: null,
    pods: [{ ...pod, name: 'fogmap-judge-5f6b-xk2lp', app: 'fogmap-judge', phase: 'Pending', ready: 0, want: 1, boxes: ['judge'], images: ['fogmap-judge:0.1.6'], trouble: { box: 'judge', reason: 'ImagePullBackOff', message } }, pod, { ...pod, name: 'fogmap-door-6d8f-q9z7m', app: 'fogmap-door', ready: 1, want: 1, boxes: ['door'], images: ['nginx:1.29'], started_at: '2026-12-23T00:00:00Z' }],
    deployments: [{ name: 'fogmap-judge', want: 1, ready: 1, updated: 1, moving: true, stuck: null, images: ['fogmap-judge:0.1.6'] }, { name: 'fogmap-web', want: 1, ready: 1, updated: 1, moving: false, stuck: null, images: ['fogmap-web:0.1.49'] }],
    events: [{ warning: true, reason: 'Failed', about: 'Pod fogmap-judge-5f6b-xk2lp', message, count: 7, last_at: at }, { warning: false, reason: 'Scheduled', about: 'Pod fogmap-judge-5f6b-xk2lp', message: '', count: 1, last_at: at }],
    uses: ['api', 'worker'].map((box_name, n) => ({ pod_name: pod.name, box_name, measured_at: at, cpu_milli: 40 + n * 80, cpu_limit: 500, mem_mib: 180 + n * 60, mem_limit: 512 })),
    requests: { since: '2026-12-29T06:08:00Z', entries: { mcp: null, agent: null, web: { count: 1840, failed: 0, avg_s: 0.041, max_s: 0.9 } } } }
  const roll = { key: 'web-2', target: 'web', kind: 'deploy', before_label: '0.1.48', after_label: '0.1.49', result: 'deployed', began_at: '2026-12-29T06:08:00Z', ended_at: '2026-12-29T06:09:00Z',
    total: 100, failed: 0, over_1s: 3, back_s: null, cases: { went_on: 2, finished: 1, stuck: 0, unsure: 0 } }
  const uptime = { since: '2026-12-29T00:00:00Z', last_at: '2026-12-29T06:30:00Z', total: 780, failed: 0, over_1s: 4, gap_s: 95, last_failed_at: null, rolls: 2 }
  await fakeServer(page, operator, serve(calm(), { 'GET /ops/state': () => [200, state], 'GET /ops/rolls': () => [200, { uptime, rolls: [roll] }] }))
  await page.goto('/ops/rollout')
  await expect(page.getByRole('alert')).toContainText('fogmap-judge-5f6b-xk2lp: 이미지를 받지 못해 다시 시도하는 중')
  await page.getByRole('alert').getByRole('link', { name: '서비스 상태' }).click()
  await expect(page.getByRole('list', { name: '고장 난 것' })).toContainText('이미지 받기를 미룸')
  await expect(page.getByRole('table', { name: 'CPU와 메모리' }).getByRole('row', { name: /front/ })).toContainText('재지 못함')
  await expect(page.getByRole('region', { name: '교체의 기록' }).getByRole('status')).toContainText('780번 불러 실패 0, 1초를 넘긴 것 4. 그 사이 교체 2번. 재지 못한 시간 1분 35초.')
  const tabs = page.getByRole('navigation').filter({ hasText: '서비스 상태' }).last() // 메뉴가 두 줄로 밀리지 않는다
  const tops = await tabs.getByRole('link').evaluateAll((links) => links.map((link) => Math.round(link.getBoundingClientRect().bottom)))
  expect(Math.max(...tops) - Math.min(...tops)).toBeLessThan(10)
  if (process.env.SHOT) await page.screenshot({ path: process.env.SHOT, fullPage: true })
  await page.setViewportSize({ width: 390, height: 844 })
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(390)
})
