import { expect, test, type Page } from '@playwright/test'
import type { CaseDetail, Shelf } from '../../src/api/types'
import type { components } from '../../src/api/schema'

const ONLY_LOOK = '둘러보기에서는 볼 수만 있습니다. 로그인하면 할 수 있습니다'
const id = 900000003
const me: components['schemas']['Me'] = { user_id: 900000001, display_name: '둘러보기', user_role: 'operator', tour: true, orgs: [{ org_id: 900000001, org_name: '모임', member_role: 'admin' }] }
const detail: CaseDetail = { case_id: id, status: 'shelf', rail: { scope: { state: '고정', version_no: 1 }, research: { state: '완료' }, shelf: { state: '열람' }, setup: {} } }
const shelf: Shelf = { bundle_version: 1, read_only: false, stale_selection: false, selection: null,
  items: [{ candidate_id: 1, name: '예시 자료', slot: '데이터', selected: true, generality: 'domain', reason: '목적에 맞음', badge: 'verified', has_evidence: true }] }

/** 둘러보기를 아는 가짜 서버. 읽기 말고 부른 것은 writes 에 남는다. */
async function server(page: Page, open = true) {
  let touring = false
  const writes: string[] = []
  await page.route('**/api/v1/**', async (route) => {
    const method = route.request().method()
    const path = new URL(route.request().url()).pathname.replace('/api/v1', '')
    const json = (status: number, body: unknown) => route.fulfill({ status, json: body })
    if (method !== 'GET') writes.push(`${method} ${path}`)
    if (path === '/health') return json(200, { db: 'ok', judge: { status: 'none' }, worker: {} })
    if (path === '/auth/tour') {
      if (method === 'GET') return json(200, { open })
      touring = true
      return route.fulfill({ status: 204 })
    }
    if (!touring) return json(401, { code: 'unauthenticated', message: '로그인이 필요합니다.' })
    const found: Record<string, unknown> = { '/me': me, '/cases': [{ case_id: id, title: '회의록', status: 'shelf', rail: detail.rail }], [`/cases/${id}`]: detail, [`/cases/${id}/shelf`]: shelf, [`/cases/${id}/concepts`]: [] }
    return path in found ? json(200, found[path]) : json(403, { code: 'forbidden', message: ONLY_LOOK })
  })
  return writes
}

test('로그인 없이 예시를 보고, 할 수 없는 단추는 까닭과 함께 잠긴다', async ({ page }, info) => {
  const writes = await server(page)
  await page.goto('/')
  await page.getByRole('link', { name: '로그인하고 해 보기' }).click()
  await page.getByRole('button', { name: '로그인 없이 둘러보기' }).click()
  await expect(page).toHaveURL(/\/$/)
  const bar = page.getByRole('status').filter({ hasText: '예시 자료를 둘러보는 중' })
  await expect(bar.getByRole('link', { name: '로그인' })).toBeVisible()
  await expect(page.getByRole('banner').getByRole('button', { name: '로그아웃' })).toHaveCount(0)
  const locked = page.getByRole('banner').getByRole('button', { name: '에이전트 토큰' })
  await expect(locked).toHaveAttribute('aria-disabled', 'true')
  await expect(locked).toHaveAccessibleDescription(ONLY_LOOK)
  // 적을 수 없는 글 칸 대신 소개와 로그인, 그리고 예시 조사
  await expect(page.getByRole('textbox')).toHaveCount(0)
  await expect(page.getByRole('link', { name: '로그인하고 시작' })).toHaveAttribute('href', '/login')
  await page.getByRole('banner').getByRole('link', { name: '예시 조사' }).click()
  await expect(page.getByRole('heading', { name: '예시 조사' })).toBeVisible()
  await expect(page.getByRole('region', { name: '한눈에' })).toHaveCount(0)
  await page.screenshot({ path: info.outputPath('tour-home.png') })

  await page.getByRole('link', { name: '회의록', exact: true }).click()
  await expect(bar).toBeVisible()
  await expect(page.getByRole('button', { name: '선택 확정' })).toHaveAccessibleDescription(ONLY_LOOK)
  await page.getByRole('button', { name: '선택 확정' }).click({ force: true })
  await expect(page.getByRole('button', { name: '설계 파일 내려받기' })).toHaveAccessibleDescription(ONLY_LOOK)
  const box = page.getByLabel('예시 자료 선택')
  await box.click({ force: true })
  await expect(box).toBeChecked()
  await page.screenshot({ path: info.outputPath('tour-shelf.png') })
  expect(writes).toEqual(['POST /auth/tour'])

  await page.goto('/settings/tokens')
  await expect(page.getByRole('heading', { name: '둘러보기에 없는 화면' })).toBeVisible()
  await bar.getByRole('link', { name: '로그인' }).click()
  await expect(page.getByLabel('아이디')).toBeVisible() // 둘러보는 중에도 로그인 화면이 열린다
  await expect(page.getByRole('main').getByRole('button', { name: '로그인' })).not.toHaveAttribute('aria-disabled', 'true')
})

test('꺼져 있으면 단추가 없다', async ({ page }) => {
  await server(page, false)
  await page.goto('/login')
  await expect(page.getByLabel('아이디')).toBeVisible()
  await expect(page.getByRole('button', { name: '로그인 없이 둘러보기' })).toHaveCount(0)
})
