import { expect, test, type Locator } from '@playwright/test'
import type { Account, EngineVersion, OpsVersions, Org, Retention } from '../../src/api/types'
import { blockedOf, fakeServer, operator, user } from './fake'

const row = (engine_version_id: number, kind: EngineVersion['kind'], version_label: string, status: EngineVersion['status'], more: Partial<EngineVersion> = {}): EngineVersion => ({ engine_version_id, is_current: false, kind, version_label, status, blocked: blockedOf(status), created_at: '2026-12-22T00:00:00Z', ...more })

const cellRow = (card: Locator, name: string) => card.locator('tbody tr').filter({ has: card.page().getByRole('rowheader', { name, exact: true }) })

/** 채점표를 줄의 수가 아니라 이름과 판정으로 본다. 적은 줄이 빠지면 실패하고, 새 줄은 판정이 '못 잼' 하나이기만 하면 통과한다. */
async function expectCells(card: Locator, measured: Record<string, string>, notMeasured: string[]) {
  for (const name of [...Object.keys(measured), ...notMeasured]) await expect(cellRow(card, name), name).toHaveCount(1)
  // 줄마다 판정 칸은 하나. 서버가 보내지 않은 칸은 여기 이름이 없는 줄까지 모두 '못 잼'(FR-091)
  for (const line of await card.locator('tbody tr').all()) {
    const name = await line.getByRole('rowheader').innerText()
    await expect(line.locator('.stt'), name).toHaveText([measured[name] ?? '못 잼'])
  }
}

test('Q14·Q15: 못 잰 칸은 못 잼으로 보이고, 보류는 재측정만, 되돌림은 고정 블록으로 남는다', async ({ page }) => {
  const state: OpsVersions = {
    current: { engine: null, judge_model: null },
    notifications: [{ note_id: 1, engine_version_id: 5, kind: 'rolled_back', message: 'judge@0.2 를 되돌림', created_at: '2026-12-22T00:00:00Z' }],
    versions: [
      row(1, 'engine', 'sd@기준', 'promoted', { is_current: true }), row(2, 'engine', 'sd@새판', 'held', { gate: { cells: { general_acc: 'pass', domain_acc: 'not_measured', domains: 'not_measured' }, reasons: ['고유 정답률: 못 잼'] }, scorecard: { general_acc: 0.71, domain_acc: null, domains_measured: 1, domains_total: 2 } }),
      row(4, 'judge_model', 'judge@0.1', 'promoted', { is_current: true }), row(5, 'judge_model', 'judge@0.2', 'rolled_back', { gate: { cells: { champion: 'not_applicable', recall: 'pass', p95: 'fail' }, reasons: ['오류율 증가'], miss10: 0.09, p95_ms: 320 } }),
    ],
  }
  const calls = await fakeServer(page, operator, {
    'GET /ops/versions': () => [200, state], 'POST /ops/versions/:id/:action': () => [202, {}],
    'GET /ops/releases': () => [200, [{ release_id: 1, release_name: 'R1', change_kind: 'baseline', model_version: '1', code_commit: 'abcdef1234567', deployed: true, created_at: '2026-12-22T00:00:00Z' }]],
  })
  await page.goto('/ops')
  const engine = page.getByRole('region', { name: '조사 엔진' })
  await engine.getByText('sd@새판 채점표').click()
  const card = page.getByRole('table', { name: 'sd@새판 채점표' })
  await expectCells(card, { '범용 정답률': '통과' }, [
    '고유 정답률', '도메인마다 낮지 않음', '과정 여섯 칸', '쓴 양', '조사당 사람에게 물은 횟수', '사람이 다시 시킨 횟수', '물어야 했는데 묻지 않은 실수',
  ])
  await expect(card.getByRole('row', { name: /범용 정답률/ })).toContainText('0.71통과')
  await expect(card.getByRole('row', { name: /쓴 양/ })).toContainText('못 잼못 잼')
  await expect(card.getByRole('row', { name: /도메인마다/ })).toContainText('1 / 2못 잼')

  const held = engine.getByRole('region', { name: '재지 못한 관문이 있어 승격을 보류합니다' })
  await expect(engine.getByRole('button', { name: 'sd@새판 승격 진행' })).toHaveAttribute('aria-disabled', 'true')
  await held.getByRole('button', { name: 'sd@새판 재측정 지시' }).click()
  await expect(page.getByText('재측정을 지시했습니다.')).toBeVisible()
  expect(calls.filter((each) => each.key.startsWith('POST'))).toEqual([{ key: 'POST /ops/versions/2/remeasure', body: {} }])

  const judge = page.getByRole('region', { name: '판정 모델' })
  const rolled = judge.getByRole('region', { name: '배포 뒤 문제로 이전 판으로 되돌렸습니다' })
  await expect(rolled).toContainText('judge@0.2 · 오류율 증가')
  await expect(rolled.getByRole('button')).toHaveCount(0)
  await judge.getByText('judge@0.2 채점표').click()
  const model = page.getByRole('table', { name: 'judge@0.2 채점표' })
  await expectCells(model, { '현행 판보다 나음': '해당 없음', '위에서 고른 것 안에서 찾은 비율': '통과', '응답 시간': '불통과' }, [
    '단순 규칙보다 나음', '분야별 값', '분야별 현행 판 대비', '부분마다 현행 판 대비', '후보 200개를 한 번에 물은 응답 시간',
    '메모리', '이미지 크기', '학습 시간', '시험 자료 새어 듦',
  ])
  await expect(cellRow(model, '위에서 고른 것 안에서 찾은 비율')).toContainText('0.91통과')
  await expect(cellRow(model, '응답 시간')).toContainText('320ms불통과')
  await expect(judge.locator('.ver')).toContainText('judge@0.1')
  await expect(page.getByRole('region', { name: '알림' })).toContainText('judge@0.2 를 되돌림')
  await expect(page.getByRole('region', { name: '릴리스 기록' }).getByRole('row', { name: /R1/ })).toContainText('abcdef12배포함')
})

test('계정 발급: 임시 비밀번호는 한 번만 보이고, 조직을 만들어 관리자를 지정하고, 보관 기간을 저장한다', async ({ page }) => {
  const users: Account[] = [{ user_id: 2, display_name: '누리', user_role: 'operator' }]
  const orgs: Org[] = []
  const keep: Retention = { idea_text: null, env_card: 90, shelf: null }
  const calls = await fakeServer(page, operator, {
    'GET /admin/users': () => [200, users], 'GET /admin/retention': () => [200, keep],
    'POST /admin/users': ({ body }) => { users.push({ user_id: 3, display_name: body.display_name, user_role: body.user_role }); return [201, { user_id: 3, temp_password: 'fake-temp-once' }] },
    'GET /admin/orgs': () => [200, orgs], 'POST /admin/orgs': ({ body }) => { orgs.push({ org_id: 5, org_name: body.org_name, member_count: 0 }); return [201, orgs[0]] },
    'PUT /admin/orgs/5/members': ({ body }) => { users.find((each) => each.user_id === body.user_id)!.orgs = [{ org_id: 5, org_name: '텃밭 모임', member_role: body.member_role }]; return [200, {}] },
    'PUT /admin/retention': ({ body }) => { Object.assign(keep, body); return [200, keep] },
  })
  await page.goto('/ops/admin')
  const issue = page.getByRole('form', { name: '계정 발급' })
  await issue.getByLabel('아이디').fill('gaon')
  await issue.getByLabel('이름').fill('가온')
  await issue.getByRole('button', { name: '발급' }).click()
  await expect(page.getByText('fake-temp-once')).toBeVisible()
  await expect(page.getByRole('row', { name: /가온/ })).toBeVisible()
  await page.reload()
  await expect(page.getByRole('row', { name: /가온/ })).toBeVisible()
  await expect(page.getByText('fake-temp-once')).toHaveCount(0)

  await page.getByLabel('조직 이름').fill('텃밭 모임')
  await page.getByRole('button', { name: '조직 만들기' }).click()
  await expect(page.getByLabel('조직', { exact: true })).toHaveValue('5')
  await page.getByLabel('계정', { exact: true }).selectOption('3')
  await page.getByLabel('조직 관리자').check()
  await page.getByRole('button', { name: '반영', exact: true }).click()
  await expect(page.getByRole('row', { name: /가온/ })).toContainText('텃밭 모임 조직 관리자')

  const form = page.getByRole('form', { name: '보관 기간' })
  await expect(form.getByText('자료 없음 - 확인 필요')).toHaveCount(2)
  await form.getByLabel('구상 원문').fill('30')
  await form.getByLabel('내 도구').fill('')
  await form.getByRole('button').click()
  await expect(form.getByText('자료 없음 - 확인 필요')).toHaveCount(2)
  await expect(form.getByLabel('구상 원문')).toHaveValue('30')
  expect(calls.find((each) => each.key === 'PUT /admin/retention')?.body).toEqual({ idea_text: 30, env_card: null })
})

test('조직 관리자도 계정 화면에는 들어갈 수 없다', async ({ page }) => {
  const calls = await fakeServer(page, { ...user, orgs: [{ org_id: 5, member_role: 'admin' }] })
  await page.goto('/ops/admin')
  await expect(page.getByRole('heading', { name: '권한 없음' })).toBeVisible()
  expect(calls.some((each) => each.key.includes('/admin/'))).toBe(false)
})
