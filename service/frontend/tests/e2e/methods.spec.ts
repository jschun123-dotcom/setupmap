import { expect, test } from '@playwright/test'
import type { MethodCompare } from '../../src/api/types'
import { fakeServer, user } from './fake'

type Stage = MethodCompare['stages'][number]
type Conditions = MethodCompare['conditions']
const conditions: Conditions = { people: 'solo', period: 'weeks', familiarity: 'new', ai_share: 'most', risk: 'none', outside: 'none', money: 'no', users: 'no', ask: 'no',
  complex: 'screen', size: 'small', hardware: 'no', data: 'no', existing: 'no', question: 'none', measure: 'no' }
const guessed = Object.fromEntries(Object.keys(conditions).map((name) => [name, 'guess'])) as MethodCompare['sources']
const cell = (group: 'method' | 'spec' | 'verify', level: number, cell_name: string) =>
  ({ group, level, of: group === 'method' ? '방법 가' : '낮음', cell_name, instruction: `${cell_name} 지시`, record_field: '기록', check_rule: '검사', measure: '측정', tool: '도구' })
const steps = (prefix: string) => ['낮음', '중간', '높음', '최고'].map((name, index) => ({ level: index + 1, name, effort: `품${index + 1}`, adds: [`${prefix}${index + 1}`] }))
const fit = (text: string, mine: boolean | null) => ({ name: 'people', text, why: '', basis: '추론' as const, mine })
const option = (key: string, name: string, more = {}) =>
  ({ key, name, name_en: name, form: '방법' as const, helper: false, summary: `${name} 요약`, source_url: `https://example.org/${key}`, direct: true, fits: [fit('인원: 한두 명', true)], unfits: [], score: 1, page_url: null, ...more })

/** 서버의 계산을 짧게 흉내 낸다. 올바른 계산은 백엔드 시험이 본다. */
function server() {
  const state = { conditions, sources: guessed, spec: null as number | null, verify: null as number | null, picked: {} as Record<string, string | null> }
  const view = (): MethodCompare => {
    const [spec, verify] = [state.spec ?? 1, state.verify ?? 2]
    const stage = (key: Stage['key'], title: string, names: [string, string][], needed = true): Stage => {
      const options = names.map(([id, name], index) => option(id, name, index ? { direct: false, form: '틀', score: 0, fits: [fit('인원: 한 팀', false)] } : {}))
      if (state.conditions.people === 'team') options.reverse()
      const best = options[0]!.key
      return { key, title, when: '언제', total: 5, matched: 2, needed, why_not_needed: needed ? '' : '이미 정해져 있음', needed_when: '바뀔 때', recommended: needed ? best : null, suggest: best,
        chosen: state.picked[key] ?? (needed ? best : null), picked: state.picked[key] != null, options, left_out: [{ why: '이럴 때는 맞지 않음 - 인원: 한두 명', names: ['뺀 하나', '뺀 둘', '뺀 셋'] }],
        otherwise: [{ when: '인원 한 팀', name: names[1]![1] }], lists: [{ title: '공개 목록', url: 'https://example.org/list' }] }
    }
    return {
      conditions: state.conditions, source: 'guess', sources: state.sources,
      asked: [{ name: 'people', label: '인원', stage: null, values: [{ value: 'solo', text: '한두 명' }, { value: 'team', text: '한 팀' }] },
        { name: 'money', label: '돈이 걸리나', stage: 'plan', values: [{ value: 'yes', text: '돈이 걸림' }, { value: 'no', text: '돈은 걸리지 않음' }] }],
      stages: [stage('plan', '정리하기', [['p1', '지도 가'], ['p2', '지도 나']], false), stage('design', '설계하기', [['d1', '설계 가'], ['d2', '설계 나']]),
        stage('run', '진행하기', [['a', '방법 가'], ['b', '방법 나']]), stage('study', '알아내기', [['s1', '연구 가'], ['s2', '연구 나']], false)],
      domain: { name: '우주', items: [option('x', '가리고 분석', { stage: '새로 알아내고 확인하기' }), option('y', '여럿이 견줌', { stage: '새로 알아내고 확인하기', score: -2, unfits: [fit('인원: 한두 명', true)] })] },
      found: [{ name: '찾은 방법', summary: '한 줄', page_url: 'https://example.org/f', fits: [fit('인원: 한두 명', null)], unfits: [] }],
      books: [{ name: '어떤 안내서', summary: '큰 책', page_url: 'https://example.org/book' }],
      spec: { level: spec, recommended: 1, why: ['명세 까닭'], steps: steps('명세칸') }, verify: { level: verify, recommended: 2, why: ['검증 까닭'], steps: steps('검증칸') },
      cells: [cell('method', 0, '방법의 칸'), ...[1, 2, 3, 4].filter((n) => n <= spec).map((n) => cell('spec', n, `명세칸${n}`)), ...[1, 2, 3, 4].filter((n) => n <= verify).map((n) => cell('verify', n, `검증칸${n}`))],
      disagreements: [{ topic: '갈리는 것', one: '이쪽', one_source: 'https://example.org/1', other: '저쪽', other_source: 'https://example.org/2' }],
    }
  }
  return {
    'GET /cases/7': () => [200, { case_id: 7, status: 'shelf', rail: {} }] as [number, unknown],
    'GET /cases/7/methods': () => [200, view()] as [number, unknown],
    'PUT /cases/7/methods': ({ body }: { body: any }) => {
      if (body.conditions) {
        state.conditions = { ...state.conditions, ...body.conditions }
        state.sources = { ...state.sources, ...Object.fromEntries(Object.keys(body.conditions).map((name) => [name, 'human'])) }
      }
      if ('spec_level' in body) state.spec = body.spec_level
      if ('verify_level' in body) state.verify = body.verify_level
      if (body.methods) Object.assign(state.picked, body.methods)
      return [200, view()] as [number, unknown]
    },
  }
}

test('단계마다 하나를 추천하고, 다른 것으로 바꿨다가 되돌린다', async ({ page }) => {
  const calls = await fakeServer(page, user, server())
  await page.goto('/cases/7/method')
  const run = page.getByRole('region', { name: '진행하기' })
  await expect(run.getByRole('heading', { level: 3 })).toContainText('방법 가')
  await expect(run.getByText('목록 5개에서 내 조건에 맞는 2개, 그중 이것')).toBeVisible()
  await expect(run.getByText('인원 한 팀 → 방법 나')).toBeVisible()
  await run.getByText(/목록 5개에서/).click()
  await expect(run.getByRole('listitem').filter({ hasText: '방법 나 요약' })).toContainText('추론')
  await expect(run.getByRole('link', { name: '방법 나 모은 목록' })).toHaveAttribute('href', 'https://example.org/b')
  await run.getByText('뺀 3개와 까닭').click()
  await expect(run.getByText('뺀 하나, 뺀 둘, 뺀 셋')).toBeVisible()
  await run.getByRole('button', { name: '방법 나(으)로 바꾸기' }).click()
  await expect(run.getByRole('heading', { level: 3 })).toContainText('방법 나')
  await expect(run.getByRole('heading', { level: 3 })).toContainText('내가 고름')
  await expect(page.getByRole('region', { name: '설계하기' }).getByRole('heading', { level: 3 })).toContainText('설계 가')
  await run.getByRole('button', { name: '진행하기 추천으로 되돌리기' }).click()
  await expect(run.getByRole('heading', { level: 3 })).toContainText('추천')
  await expect(run.getByRole('heading', { level: 3 })).not.toContainText('내가 고름')
  expect(calls.filter((each) => each.key.startsWith('PUT')).map((each) => each.body)).toEqual([{ methods: { run: 'b' } }, { methods: { run: null } }])
})

test('조건을 바꾸면 추천이 바뀐다', async ({ page }) => {
  await fakeServer(page, user, server())
  await page.goto('/cases/7/method')
  await page.getByRole('region', { name: '내 조건' }).getByRole('button', { name: '바꾸기' }).click()
  await expect(page.getByRole('group', { name: '정리하기에 쓰는 것' }).getByLabel('돈이 걸리나')).toBeVisible()
  await page.getByLabel('인원').selectOption('team')
  await expect(page.getByRole('region', { name: '진행하기' }).getByRole('heading', { level: 3 })).toContainText('방법 나')
})

test('고른 방법이 추천과 같아져도 내가 고른 것으로 남고, 풀면 새 추천을 따른다', async ({ page }) => {
  await fakeServer(page, user, server())
  await page.goto('/cases/7/method')
  const run = page.getByRole('region', { name: '진행하기' })
  const title = run.getByRole('heading', { level: 3 })
  const undo = run.getByRole('button', { name: '진행하기 추천으로 되돌리기' })
  await expect(undo).toHaveCount(0)
  await run.getByText(/목록 5개에서/).click()
  await run.getByRole('button', { name: '방법 나(으)로 바꾸기' }).click()
  await expect(title).toContainText('내가 고름')
  await page.getByRole('region', { name: '내 조건' }).getByRole('button', { name: '바꾸기' }).click()
  await page.getByLabel('인원').selectOption('team') // 이제 추천도 방법 나
  await expect(title).toContainText('추천')
  await expect(title).toContainText('내가 고름')
  await expect(undo).toHaveText('고른 것을 풀고 추천 따르기')
  await undo.click()
  await expect(title).not.toContainText('내가 고름')
  await page.getByLabel('인원').selectOption('solo')
  await expect(title).toContainText('방법 가')
})

test('조건 하나를 고쳐도 나머지 짐작한 조건에는 추론이 남는다', async ({ page }) => {
  await fakeServer(page, user, server())
  await page.goto('/cases/7/method')
  const mine = page.getByRole('region', { name: '내 조건' })
  await mine.getByRole('button', { name: '바꾸기' }).click()
  const people = mine.locator('label').filter({ hasText: '인원' })
  const money = mine.locator('label').filter({ hasText: '돈이 걸리나' })
  await expect(people.getByText('추론', { exact: true })).toBeVisible()
  await mine.getByLabel('인원').selectOption('team')
  await expect(people.getByText('추론', { exact: true })).toHaveCount(0)
  await expect(money.getByText('추론', { exact: true })).toBeVisible()
  await expect(mine.locator('.mcond').filter({ hasText: '한 팀' })).not.toContainText('추론')
  await expect(mine.getByText("'추론'이 붙은 것은 내가 고르지 않고 구상에서 짐작한 값입니다. 틀리면 고쳐 주세요.")).toBeVisible()
})

test('필요 없는 단계는 까닭을 말하고, 그래도 써 볼 수 있다', async ({ page }) => {
  await fakeServer(page, user, server())
  await page.goto('/cases/7/method')
  const plan = page.getByRole('region', { name: '정리하기' })
  await expect(plan).toContainText('이번에는 필요 없음')
  await expect(plan).toContainText('이미 정해져 있음')
  await expect(page.getByRole('region', { name: '알아내기' })).toHaveCount(0)
  await plan.getByRole('button', { name: '그래도 써 보기: 지도 가' }).click()
  await expect(plan.getByRole('heading', { level: 3 })).toContainText('지도 가')
  await plan.getByRole('button', { name: '정리하기 추천으로 되돌리기' }).click()
  await expect(plan).toContainText('이번에는 필요 없음')
})

test('도메인의 방법, 찾은 방법, 책은 추천과 따로 보인다', async ({ page }) => {
  await fakeServer(page, user, server())
  await page.goto('/cases/7/method')
  const extra = page.getByRole('region', { name: '이 도메인의 방법' })
  await expect(extra).toContainText('우주에서는 이렇게도 함')
  await expect(extra.getByRole('listitem').filter({ hasText: '가리고 분석 요약' })).toBeVisible()
  await extra.getByText('그 밖에 우주에서 쓰는 방법 1개 보기').click()
  await expect(extra.getByRole('listitem').filter({ hasText: '여럿이 견줌 요약' })).toBeVisible()
  await expect(extra.getByRole('listitem').filter({ hasText: '찾은 방법' })).toContainText('모델이 짐작한 맞는 때')
  await expect(extra.getByRole('button')).toHaveCount(0)
  await expect(page.getByRole('region', { name: '참고할 책' })).toContainText('어떤 안내서')
})

test('손잡이 하나를 올리고 내리면 그 칸만 더해지고 빠지며, 추천으로 돌아간다', async ({ page }) => {
  const calls = await fakeServer(page, user, server())
  await page.goto('/cases/7/method')
  await page.getByText(/따라 할 칸과 지시문/).click()
  await page.getByText('얼마나 꼼꼼하게 할지 정하기').click()
  const rows = page.getByRole('table', { name: '따라 할 틀' }).getByRole('row')
  await expect(rows).toHaveCount(1 + 4)
  const spec = page.getByRole('region', { name: '명세와 설계의 무게' })
  await expect(spec).toContainText('올리면 더해지는 것: 명세칸2')
  await expect(spec.getByRole('button', { name: '명세와 설계 낮추기' })).toHaveAccessibleDescription('가장 낮은 무게입니다')
  await spec.getByRole('button', { name: '명세와 설계 올리기' }).click()
  await expect(rows).toHaveCount(1 + 5)
  await expect(page.getByRole('row', { name: /명세칸2/ }).getByRole('cell')).toHaveText(['명세칸2 지시', '기록', '검사', '측정', '도구'])
  await page.getByRole('button', { name: '검증 낮추기' }).click()
  await expect(page.getByRole('row', { name: /검증칸2/ })).toHaveCount(0)
  await spec.getByRole('button', { name: '명세와 설계 추천으로' }).click()
  await expect(page.getByRole('row', { name: /명세칸2/ })).toHaveCount(0)
  expect(calls.filter((each) => each.key.startsWith('PUT')).map((each) => each.body)).toEqual([{ spec_level: 2 }, { verify_level: 1 }, { spec_level: null }])
})
