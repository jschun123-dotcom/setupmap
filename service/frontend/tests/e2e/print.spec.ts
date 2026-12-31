import { expect, test } from '@playwright/test'
import type { Shelf } from '../../src/api/types'
import { fakeServer, user, type Handlers } from './fake'

const shelf: Shelf = { bundle_version: 1, slots: [{ slot: '데이터', flow_stage: 'data' }, { slot: '라이브러리', flow_stage: 'build' }, { slot: '인프라', flow_stage: 'release' }], items: [
  { candidate_id: 1, name: '위성 자료', slot: '데이터', selected: true, has_evidence: true, badge: 'verified', reason: '무료로 받음' },
  { candidate_id: 2, name: '지수 도구', slot: '라이브러리', selected: false, has_evidence: true, badge: 'inferred', reason: '더 나은 것이 있음' },
] }
const handlers: Handlers = {
  'GET /cases/7': () => [200, { case_id: 7, title: '달 조사', status: 'shelf', rail: {} }], 'GET /cases/7/shelf': () => [200, shelf],
  'GET /candidates/:id/trace': () => [200, { site: 'example.org', page_url: 'https://example.org/1' }],
}

for (const look of ['dark', 'light']) {
  test(`인쇄하면 흰 종이에 검은 글이고 단추와 메뉴는 없다 (${look})`, async ({ page }, info) => {
    await page.addInitScript((value) => localStorage.setItem('fogmap.look', value), look)
    await fakeServer(page, user, handlers)
    for (const tab of ['', 'reasons', 'map']) {
      await page.goto(`/cases/7/shelf?tab=${tab}`)
      await expect(page.getByText('위성 자료').first()).toBeVisible()
      await page.emulateMedia({ media: 'print', reducedMotion: 'reduce' })
      const wrong = await page.evaluate(() => {
        const rgb = (color: string) => (color.match(/[\d.]+/g) ?? []).map(Number)
        const bad: string[] = []
        if (getComputedStyle(document.body).backgroundColor !== 'rgb(255, 255, 255)') bad.push('바탕')
        for (const each of document.querySelectorAll<HTMLElement>('#root *')) {
          if (!each.checkVisibility()) continue
          const { color, backgroundColor } = getComputedStyle(each)
          const [r = 255, g = 255, b = 255, a = 1] = rgb(backgroundColor)
          if (a > 0 && Math.min(r, g, b) < 250 && each.textContent?.trim()) bad.push(`면 ${each.className} ${backgroundColor}`)
          if ([...each.childNodes].some((node) => node.nodeType === 3 && node.textContent!.trim()) && Math.max(...rgb(color).slice(0, 3)) > 0x50) bad.push(`글 ${each.className} ${color}`)
        }
        return bad
      })
      expect(wrong, tab).toEqual([])
      await expect(page.getByRole('navigation', { name: '주 메뉴' })).toBeHidden()
      await expect(page.locator('.btn:visible')).toHaveCount(0)
      // 색이 없어도 읽은 칸이 구별된다
      if (tab === 'map') await expect(page.locator('.isle.is-clear').first()).toHaveCSS('border-top', '2px solid rgb(0, 0, 0)')
      if (tab) await page.screenshot({ path: info.outputPath(`print-${tab}.png`), fullPage: true })
      await page.emulateMedia({ media: 'screen' })
    }
  })
}

for (const width of [1280, 800]) {
  test(`상세 판을 연 채 인쇄해도 판이 종이의 폭을 다 쓴다 (${width})`, async ({ page }) => {
    await page.setViewportSize({ width, height: 900 })
    await fakeServer(page, user, handlers)
    await page.goto('/cases/7/shelf?tab=map')
    await page.locator('button.isle').first().click()
    await expect(page.locator('.isles-panel')).toBeVisible()
    await page.emulateMedia({ media: 'print' })
    await expect(page.locator('.isles-panel')).toBeHidden()
    const [board, box] = await Promise.all(['.isles', '.isles-box'].map((each) => page.locator(each).boundingBox()))
    expect(board!.width).toBe(box!.width)
    await expect(page.locator('.isles-stand')).toHaveCSS('margin-bottom', '0px')
  })
}
