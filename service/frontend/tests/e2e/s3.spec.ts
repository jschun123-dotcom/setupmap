import { expect, test } from '@playwright/test'
import type { Concept } from '../../src/api/types'
import { fakeServer, user } from './fake'

const card: Concept = {
  concept_id: 3, title: '궤도 전파', level: null, passed: false, used_in: [{ candidate_id: 1, name: '궤도 계산 도구' }],
  paragraphs: [
    { seq: 1, level: 'first', body: '첫 문단', confidence_label: 'verified', evidence: { field: '우주', query: 'orbit', site: 'example.org', page_url: 'https://example.org/orbit', reason: '원전' } },
    { seq: 2, level: 'heard', body: '둘째 문단', confidence_label: 'verified', evidence: null },
    { seq: 3, level: 'used', body: '셋째 문단', confidence_label: 'inferred', evidence: null },
  ],
  quiz: { quiz_id: 1, question: '무엇을 계산하나?', choices: ['색', '위치'] },
}

test('근거 없는 문단은 미확인이고, 틀리면 관련 문단을 강조해 다시 풀고, 맞으면 해설이 보인다', async ({ page }) => {
  const calls = await fakeServer(page, user, {
    'GET /cases/7': () => [200, { case_id: 7, status: 'shelf', rail: {} }],
    'GET /cases/7/shelf': () => [200, { bundle_version: 1, items: [] }],
    'GET /cases/7/concepts': () => [200, [{ concept_id: 3, title: '궤도 전파', level: null, passed: false }]],
    'GET /concepts/3': () => [200, card],
    'POST /concepts/3/attempts': ({ body }) => [200, body.chosen === '위치' ? { correct: true, explanation: '시간마다의 위치입니다.', highlight: [] } : { correct: false, explanation: '색은 아닙니다.', highlight: [2] }],
  })
  await page.goto('/cases/7/shelf')
  await page.getByRole('link', { name: '궤도 전파' }).click()
  await expect(page.getByText('쓰인 곳: 궤도 계산 도구')).toBeVisible()
  const paragraph = (seq: number) => page.locator(`[data-paragraph="${seq}"]`)
  await expect(paragraph(1).locator('.b')).toHaveText('확인')
  await expect(paragraph(2).locator('.b')).toHaveText('미확인')
  await expect(paragraph(3).locator('.b')).toHaveText('추론')
  await page.getByRole('button', { name: '1번 문단 근거' }).click()
  await expect(page.getByRole('dialog')).toContainText('https://example.org/orbit')
  await page.keyboard.press('Escape')

  const submit = page.getByRole('button', { name: '답 내기' })
  await expect(submit).toHaveAccessibleDescription('답을 골라 주세요')
  await page.getByLabel('색').check()
  await submit.click()
  await expect(page.getByText('색은 아닙니다.')).toBeVisible()
  await expect(page.locator('.marked')).toHaveCount(1)
  await expect(paragraph(2)).toContainText('다시 볼 문단')
  await page.getByLabel('위치').check()
  await submit.click()
  await expect(page.getByText('시간마다의 위치입니다.')).toBeVisible()
  await expect(submit).toHaveCount(0)
  await expect(page.locator('.marked')).toHaveCount(0)
  expect(calls.filter((each) => each.key.startsWith('POST')).map((each) => each.body)).toEqual([{ chosen: '색' }, { chosen: '위치' }])
  await page.getByRole('link', { name: '서가로 돌아가기' }).click()
  await expect(page).toHaveURL(/\/cases\/7\/shelf$/)
})

test('아는 만큼 앞 문단을 건너뛰고, 고른 단계가 남고, 틀리면 건너뛴 문단도 다시 보인다', async ({ page }) => {
  let level: Concept['level'] = null
  const calls = await fakeServer(page, user, {
    'GET /cases/7': () => [200, { case_id: 7, status: 'shelf', rail: {} }], 'GET /cases/7/shelf': () => [200, { bundle_version: 1, items: [] }],
    'GET /cases/7/concepts': () => [200, [{ concept_id: 3, title: '궤도 전파', level, passed: false }]],
    'GET /concepts/3': () => [200, { ...card, level }], 'PUT /concepts/3/level': ({ body }) => { level = body.level; return [204] },
    'POST /concepts/3/attempts': () => [200, { correct: false, explanation: '아닙니다.', highlight: [1] }],
  })
  await page.goto('/cases/7/concepts/3')
  const seen = page.locator('[data-paragraph]:visible')
  await expect(seen).toHaveCount(3)
  await page.getByRole('radio', { name: /들어 봄/ }).click()
  await expect(seen).toHaveCount(2)
  await expect(page.getByText('첫 문단')).toBeHidden()
  await page.getByRole('radio', { name: /써 봄/ }).click() // 보내는 동안 잠겨 check() 의 바로 확인과 엇갈린다
  await expect(page.getByRole('radio', { name: /써 봄/ })).toBeChecked()
  await expect(seen).toHaveText([/셋째 문단/])
  await page.getByText('아는 것으로 보고 건너뛴 문단 2').click()
  await expect(seen).toHaveCount(3)
  await page.reload()
  await expect(page.getByRole('radio', { name: /써 봄/ })).toBeChecked()
  await page.getByLabel('색').check()
  await page.getByRole('button', { name: '답 내기' }).click()
  await expect(seen).toHaveText([/다시 볼 문단첫 문단/, /셋째 문단/])
  expect(calls.filter((each) => each.key.startsWith('PUT')).map((each) => each.body.level)).toEqual(['heard', 'used'])
  await page.getByRole('link', { name: '서가로 돌아가기' }).click()
  await expect(page.getByRole('navigation', { name: '개념 카드' })).toContainText('궤도 전파 써 봄')
})
