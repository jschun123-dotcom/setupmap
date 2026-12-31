import { expect, test } from '@playwright/test'
import type { CaseDetail, KnownItems, Shelf } from '../../src/api/types'
import { fakeServer, user, type Handlers } from './fake'

const LABEL = '모델이 아는 것, 확인 안 함'
function server(status: CaseDetail['status'] = 'shelf') {
  const detail: CaseDetail = { case_id: 7, status, rail: {}, progress: { collected: 0, unseen: 0 } }
  const known: KnownItems = {
    mode: 'needed', drafted: true, label: LABEL,
    items: [
      { known_no: 1, slot: '라이브러리', name: '도구 A', note: '설명 A', state: 'opened', needs_check: true, why: '셋업에 들어갈 수 있는 도구', page_url: 'https://example.org/a' },
      { known_no: 2, slot: '라이브러리', name: '도구 B', note: '설명 B', state: 'searched', needs_check: true, why: '셋업에 들어갈 수 있는 도구', page_url: null },
      { known_no: 3, slot: '평가지표·기준선', name: '교차 검증', note: '설명 C', state: 'unchecked', needs_check: false, why: '널리 알려진 개념', page_url: null },
      { known_no: 4, slot: '배경지식', name: '물 주기', note: '설명 D', state: 'unchecked', needs_check: false, why: '널리 알려진 개념', page_url: null },
    ],
  }
  const shelf: Shelf = { bundle_version: 1, read_only: false, stale_selection: false, selection: null, items: [] }
  const handlers: Handlers = {
    'GET /cases/7': () => [200, detail], 'GET /cases/7/shelf': () => [200, shelf], 'GET /cases/7/concepts': () => [200, []],
    'GET /cases/7/known': () => [200, known],
    'POST /cases/7/known/check': ({ body }) => {
      for (const item of known.items) if (body.known_nos.includes(item.known_no)) item.state = 'queued'
      Object.assign(detail, { status: 'extra_researching' })
      shelf.read_only = true
      return [202, { case_id: 7, status: 'extra_researching' }]
    },
  }
  return handlers
}

test('확인하지 않은 것은 표시가 붙고, 이것도 확인을 누르면 그것만 조사로 넘어간다', async ({ page }) => {
  const calls = await fakeServer(page, user, server())
  await page.goto('/cases/7/shelf')
  const box = page.getByRole('region', { name: '모델이 아는 것' })
  await expect(box.getByText(LABEL)).toHaveCount(2)
  await expect(box.getByRole('link', { name: '도구 A 열어 본 쪽' })).toHaveAttribute('href', 'https://example.org/a')
  await expect(box.getByRole('row', { name: /도구 B/ })).toContainText('찾아봄. 열어 본 쪽은 없음') // looked 를 모르는 옛 서버의 답
  await expect(box.getByRole('button', { name: /도구/ })).toHaveCount(0)
  await box.getByRole('button', { name: '교차 검증 이것도 확인' }).click()
  await expect(box.getByRole('row', { name: /교차 검증/ })).toContainText('확인할 차례를 기다림')
  await expect(box.getByRole('button', { name: '물 주기 이것도 확인' })).toHaveAccessibleDescription(/조사가 끝난 뒤에/)
  expect(calls.filter((each) => each.key === 'POST /cases/7/known/check').map((each) => each.body)).toEqual([{ known_nos: [3] }])
})

test('확인 안 한 것을 한 번에 맡긴다', async ({ page }) => {
  const calls = await fakeServer(page, user, server())
  await page.goto('/cases/7/shelf')
  await page.getByRole('button', { name: '확인 안 한 것 모두 확인' }).click()
  await expect(page.getByText(LABEL)).toHaveCount(0)
  expect(calls.find((each) => each.key === 'POST /cases/7/known/check')!.body).toEqual({ known_nos: [3, 4] })
})

test('조사 방식을 골라 보내고, 처음 값은 확인이 필요한 것만이다', async ({ page }) => {
  const calls = await fakeServer(page, user, { 'POST /cases': () => [201, { case_id: 7, status: 'scope_pending' }] })
  await page.goto('/')
  await page.getByText('더 자세히 적기').click()
  await expect(page.getByRole('radio', { name: /^확인이 필요한 것만 조사/ })).toBeChecked()
  await page.getByRole('radio', { name: /^전부 조사/ }).check()
  await page.getByLabel('무엇을 만들고 싶으세요?').fill('물 주는 날 알림')
  await page.getByRole('button', { name: '시작', exact: true }).click()
  await expect.poll(() => calls.find((each) => each.key === 'POST /cases')?.body.research_mode).toBe('all')
})

test('자리만 찾은 것, 사이트가 막은 것, 이름으로 찾은 것을 가르고 비슷한 이름은 같다고 하지 않는다', async ({ page }) => {
  const handlers = server()
  const why = { slot: '라이브러리', note: '설명', state: 'searched' as const, needs_check: true, why: '도구', page_url: null, limited_why: null, similar: [] }
  const items: KnownItems['items'] = [
    { ...why, known_no: 1, name: 'SPICE', looked: 'by_place', similar: [
      { name: 'NAIF SPICE', url: 'https://naif.example.org/', official: true, same_name: false }] },
    { ...why, known_no: 2, name: 'Zebra', looked: 'limited', limited_why: '하루 몫을 다 써서 못 봄' },
    { ...why, known_no: 3, name: 'Yak', looked: 'by_name' },
  ]
  const calls = await fakeServer(page, user, { ...handlers, 'GET /cases/7/known': () => [200, { mode: 'needed', drafted: true, label: LABEL, items }],
    'POST /cases/7/known/check': () => [202, { case_id: 7, status: 'extra_researching' }] })
  await page.goto('/cases/7/shelf')
  const box = page.getByRole('region', { name: '모델이 아는 것' })
  const row = (name: RegExp) => box.getByRole('row', { name })
  await expect(row(/^라이브러리 SPICE/)).toContainText('이 이름으로는 아직 찾지 않음')
  await expect(row(/^라이브러리 SPICE/)).toContainText('이름이 비슷함(같은 것인지는 모름)')
  await expect(box.getByRole('link', { name: 'NAIF SPICE' })).toHaveAttribute('href', 'https://naif.example.org/')
  await expect(row(/Zebra/)).toContainText('하루 몫을 다 써서 못 봄')
  await expect(row(/Yak/)).toContainText('같은 이름이 없음')
  await expect(row(/Yak/).getByRole('button')).toHaveCount(0)
  await page.getByRole('button', { name: '확인 안 한 것 모두 확인' }).click()
  await expect.poll(() => calls.find((each) => each.key === 'POST /cases/7/known/check')?.body).toEqual({ known_nos: [1, 2] })
})
