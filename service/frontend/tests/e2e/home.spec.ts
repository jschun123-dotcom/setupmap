import { expect, test } from '@playwright/test'
import type { components } from '../../src/api/schema'
import { BRAND } from '../../src/brand'
import board from '../../src/components/board.json' with { type: 'json' }
import data from '../../src/components/landing.json' with { type: 'json' }
import { fakeServer, operator, user } from './fake'

type CaseSummary = components['schemas']['CaseSummary']
const item = (case_id: number, title: string, status: string, unseen = 0, no_evidence = 0, scan_failed = 0, blocked_gates: string[] = []): CaseSummary => ({
  case_id, title, status, blocked_gates, awaiting_operator: blocked_gates.includes('G4'), updated_at: '2026-12-20T01:00:00Z',
  setup_id: status === 'setup' ? 2 : null,
  rail: { scope: { state: '고정', version_no: 1 }, research: { state: '완료', unseen }, shelf: { state: '열람', no_evidence }, setup: { state: '미리보기', scan_failed } },
})
// 시연 자료(db/seed/0004_demo.sql) '가온'의 아홉 건. 기대값은 그 파일 머리말의 손으로 센 값이다
const demo = [
  item(1, '동네 텃밭의 물 주는 날', 'scope_pending', 0, 0, 0, ['G1']), item(2, '가족 사진 묶어 보기', 'researching', 1),
  item(3, '회의록에서 할 일 뽑기', 'shelf', 3, 1, 0, ['G2']), item(4, '산책길 소음 지도', 'selected'), item(5, '도서관 반납 알림', 'setup', 1, 0, 1, ['G5']),
  item(6, '옛 게시판 옮기기', 'aborted'), item(7, '별자리 찾아 주기', 'extra_scope_pending', 0, 0, 0, ['G1']), item(8, '빵 굽는 온도 견주기', 'extra_researching'),
  item(9, '겹친 파일 지우기', 'scope_pending', 0, 0, 0, ['G4', 'G1']),
]
const health = () => [200, { db: 'ok', engine: { version_label: `sd@${'0123abcd'.repeat(5)}` }, judge: { status: 'none' }, worker: {} }] as [number, unknown]

// service/scripts/install_files.py 가 내는 install.json 꼴. 이름은 화면이 박아 두지 않고 여기서 읽는지 보려고 다르게 둔다
const install = {
  name: 'tool', former: 'old', catalog: 'list.json', version: '1.2.3', command: 'tool-mcp', module: 'tool.server',
  wheel: { path: 'aaaaaaaaaaaa/tool-1.2.3-py3-none-any.whl', sha256: 'a'.repeat(64), bytes: 133_274 },
  skill: { path: 'bbbbbbbbbbbb/tool-skill-1.2.3.zip', sha256: 'b'.repeat(64), bytes: 136_347 },
}

test('로그인 전에는 조사 자료를 하나도 부르지 않는다', async ({ page }) => {
  const calls = await fakeServer(page, null, { 'GET /cases': () => [200, demo] })
  await page.goto('/')
  await expect(page.getByRole('heading', { name: '동작 과정' })).toBeVisible()
  expect(calls.map((each) => each.key).filter((key) => !['GET /me', 'GET /health', 'GET /auth/tour', 'GET /auth/guest'].includes(key))).toEqual([])
  await expect(page.getByText('텃밭')).toHaveCount(0)
})

for (const width of [1280, 390]) {
  for (const look of ['dark', 'light']) {
    test(`로그인하지 않은 첫 화면: 스킬 소개, 설치 줄 복사, 수와 실행 카드, 웹으로 가는 길 (${width}, ${look})`, async ({ page, context, baseURL }, info) => {
      await page.setViewportSize({ width, height: 900 })
      await context.grantPermissions(['clipboard-read', 'clipboard-write'])
      await page.addInitScript((value) => localStorage.setItem('fogmap.look', value), look)
      await fakeServer(page, null)
      await page.route('**/install/install.json', (route) => route.fulfill({ json: install }))
      await page.goto('/')
      const line = `claude plugin marketplace add ${baseURL}/install/list.json\nclaude plugin install tool@tool`
      await expect(page.getByLabel('Claude Code 설치 줄', { exact: true })).toHaveText(line)
      await expect(page.getByRole('button', { name: 'Claude Code 설치 줄 복사' })).toBeInViewport({ ratio: 1 }) // 내리지 않아도 보인다
      await page.getByRole('button', { name: 'Claude Code 설치 줄 복사' }).click()
      await expect(page.getByText('복사했습니다.')).toBeVisible()
      expect((await page.evaluate(() => navigator.clipboard.readText())).replace(/\r\n/g, '\n')).toBe(line)
      const shown = () => page.locator('pre.told').evaluateAll((all) => all.filter((each) => each.checkVisibility()).length)
      expect(await shown()).toBe(2) // 처음 보이는 설치의 길은 하나. 맨 아래에서 같은 줄을 한 번 더
      await expect(page.getByLabel('Claude Code 설치, 한 번 더 줄', { exact: true })).toHaveText(line)

      await expect(page.getByRole('heading', { level: 1 })).toHaveText(`${BRAND} 만들고 싶은 것에서 셋업까지, 이유까지 보이는 지도`)
      await expect(page.getByRole('list', { name: '핵심 기능' }).locator('> li')).toHaveCount(6)
      await expect(page.getByRole('list', { name: '동작 과정' }).locator('> li')).toHaveCount(5)
      await expect(page.getByRole('list', { name: '동작 과정' }).locator('> li').first()).toContainText('함께 넣은 조건: 시간, 비용, 완료 조건 일곱') // 한 줄만 넣은 것처럼 보이지 않게
      // 화면의 수와 기록은 저장소에서 센 자료 그대로
      const numbers = await page.locator('.numbers dd').allTextContents()
      expect(numbers.map((each) => Number(each.replace(/,/g, ''))).sort((a, b) => a - b)).toEqual(Object.values(data.counts).sort((a, b) => a - b))

      const overflow = () => page.evaluate(() => document.documentElement.scrollWidth - innerWidth)
      expect(await overflow()).toBeLessThanOrEqual(0)
      await page.evaluate(() => scrollTo(0, 0))
      await page.screenshot({ path: info.outputPath('top.png') })
      await page.screenshot({ path: info.outputPath('intro.png'), fullPage: true })
      await page.getByRole('navigation', { name: '아래 띠' }).getByRole('link', { name: '탐색 기록' }).click()
      await expect(page.getByRole('heading', { name: '실제 탐색 기록', exact: true })).toBeInViewport()

      await page.getByRole('link', { name: 'uv 설치와 다른 AI에 설치하는 법' }).click()
      await expect(page.getByLabel('Windows 줄', { exact: true })).toBeInViewport()
      await expect(page.getByLabel('Claude Code 줄', { exact: true })).toHaveText(line) // 순서 안의 줄도 같은 것
      expect(await overflow()).toBeLessThanOrEqual(0)
      await page.getByRole('link', { name: '로그인하고 해 보기' }).click()
      await expect(page.getByLabel('아이디')).toBeVisible()
    })
  }
}

for (const width of [1280, 390]) {
  test(`첫 화면의 지도 보드: 이름이 잘리지 않고, 같은 줄의 칸은 높이가 같다 (${width})`, async ({ page }, info) => {
    await page.setViewportSize({ width, height: 900 })
    await fakeServer(page, null)
    await page.route('**/install/install.json', (route) => route.fulfill({ json: install }))
    await page.goto('/')
    const map = page.getByRole('region', { name: '셋업 지도' })
    await expect(map.getByRole('button')).toHaveCount(18)
    const { cut, uneven } = await map.evaluate((board) => {
      const cells = [...board.querySelectorAll<HTMLElement>('.area')]
      const outside = (cell: Element, part: Element) => { const [a, b] = [cell.getBoundingClientRect(), part.getBoundingClientRect()]; return b.bottom > a.bottom + 1 || b.right > a.right + 1 }
      const tops = new Map<string, Set<number>>()
      for (const cell of cells) { const { top, height } = cell.getBoundingClientRect(); tops.set(top.toFixed(), (tops.get(top.toFixed()) ?? new Set()).add(Math.round(height))) }
      return {
        cut: cells.flatMap((cell) => [...cell.children].filter((part) => part.scrollHeight > part.clientHeight + 1 && getComputedStyle(part).display !== 'inline' || outside(cell, part) || getComputedStyle(part).webkitLineClamp !== 'none').map((part) => part.textContent)),
        uneven: [...tops].filter(([, heights]) => heights.size > 1).length,
      }
    })
    expect(cut).toEqual([])
    expect(uneven).toBe(0)
    expect(await page.evaluate(() => document.documentElement.scrollWidth - innerWidth)).toBeLessThanOrEqual(0)
    await map.getByRole('button', { name: /라이브러리/ }).click()
    await expect(map.getByText('고르지 않음 2')).toBeInViewport() // 누른 자리에서 뺀 까닭까지 보인다
    await map.getByRole('button', { name: /데이터/ }).first().click()
    await expect(map.getByText('tle.ivanstanojevic.me TLE API')).toBeInViewport()
    await map.getByRole('button', { name: /라이브러리/ }).click()
    await map.screenshot({ path: process.env.FOGMAP_SHOTS ? `${process.env.FOGMAP_SHOTS}/board-after-${width}.png` : info.outputPath('board.png') })
  })
}

test('첫 화면의 지도 보드와 탐색 기록: 칸과 탭을 누르면 실제 기록의 글이 그대로 나온다', async ({ page }) => {
  await fakeServer(page, null)
  await page.route('**/install/install.json', (route) => route.fulfill({ json: install }))
  await page.goto('/')
  // 보드: 영역마다 한 칸. 누르면 기록에 적힌 이유가 그대로 나온다
  const cells = page.getByRole('region', { name: '셋업 지도' }).getByRole('button')
  await expect(cells).toHaveCount(18)
  await expect(cells.and(page.locator(':not(.is-won)'))).toHaveCount(board.slots.filter(({ items }) => !items.length).length)
  const why = page.locator('.board .why')
  await expect(why).toContainText('CelesTrak GP 궤도 요소') // 누르기 전에도 하나는 보인다
  const seen = new Set<string>()
  for (let at = 0; at < 18; at++) {
    await cells.nth(at).click()
    await expect(cells.and(page.locator('[aria-pressed=true]'))).toHaveCount(1)
    const text = (await why.textContent())!
    const area = board.slots.find(({ items, closed }) => (items.length ? items.every(({ name, reason }) => text.includes(name) && text.includes(reason)) : text.includes(closed!.split(': ').slice(1).join(': '))))
    expect(area, text).toBeTruthy()
    expect(text.split('원문 미확인').length - 1).toBe(area!.items.filter(({ quoted }) => !quoted).length)
    // 고르지 않은 것도 모두, 뺀 까닭과 함께. 읽지 않고 뺀 것은 그렇다고 적는다
    for (const { name, reason } of area!.lost) expect(text).toContain(`${name} ${reason}`)
    expect(text.includes(`고르지 않음 ${area!.lost.length}`)).toBe(area!.lost.length > 0)
    expect(text.split('읽지 않고 뺌').length - 1).toBe(area!.lost.filter(({ read }) => !read).length)
    // 칸에는 고른 것이 하나도 줄지 않고 보이고, 고른 수와 읽은 수가 있다
    await expect(cells.nth(at).locator('span')).toHaveCount(area!.items.length || 1)
    await expect(cells.nth(at).locator('small')).toHaveText(`고름 ${area!.items.length} · 읽음 ${area!.items.length + area!.lost.filter(({ read }) => read).length}`)
    seen.add(area!.slot)
  }
  expect(seen.size).toBe(18)

  // 기록: 탭으로 바꿔 본다
  const records = page.getByRole('region', { name: '실제 탐색 기록' })
  const tabs = records.getByRole('tab')
  await expect(tabs).toHaveText(data.runs.map(({ title }) => title))
  const record = records.getByRole('tabpanel')
  for (const [index, run] of data.runs.entries()) {
    await tabs.nth(index).click()
    await expect(record).toContainText(`${Math.round(run.seconds / 60)}분`)
    await expect(record).toContainText(`후보 ${run.found} → 읽음 ${run.read} → 선택 ${run.picked}`)
    for (const words of [run.date, run.model]) await expect(record).toContainText(words)
    // 고른 것은 모두 보이고, 제외한 것은 이유를 보인 것과 나머지의 수를 더하면 빠진 것이 없다
    const items = run.picks.flatMap((each) => each.items)
    expect(items).toHaveLength(run.picked)
    await expect(record.locator('.won summary')).toHaveText(items.map(({ name, quoted }) => (quoted ? name : `${name} 원문 미확인`)))
    await expect(record.locator('.won details p')).toHaveText(items.map(({ reason }) => reason))
    await expect(record.locator('.lost li p')).toHaveText(run.lost.map(({ reason }) => reason))
    const rest = (await record.locator('.lost dd').allTextContents()).map(Number)
    expect(rest.reduce((a, b) => a + b, run.lost.length + run.picked)).toBe(run.found)
    await record.locator('.won summary').last().click()
    await expect(record.locator('.won details p').last()).toBeVisible()
    await expect(record.locator('blockquote')).toBeHidden()
  }
  await tabs.last().focus()
  await page.keyboard.press('ArrowRight') // 자판으로는 끝에서 처음으로 돈다
  await expect(tabs.first()).toBeFocused()
  await expect(tabs.first()).toHaveAttribute('aria-selected', 'true')
  await record.getByText('입력한 글 보기').click()
  await expect(record.locator('blockquote')).toHaveText(data.runs[0]!.asked)
  await record.getByText('입력한 글 보기').click()
  await cells.first().click()
})

for (const width of [1280, 390]) {
  test(`처음 열면 화이트와 네이비이고 장식이 없다. 글씨 크기는 주소로 골라 본다 (${width})`, async ({ page }, info) => {
    await page.setViewportSize({ width, height: 900 })
    await fakeServer(page, null)
    await page.route('**/install/install.json', (route) => route.fulfill({ json: install }))
    const back = () => page.evaluate(() => getComputedStyle(document.body).backgroundColor)
    const lead = () => page.locator('.lead').evaluate((each) => parseFloat(getComputedStyle(each).fontSize))
    for (const path of ['/', '/?color=ink', '/?color=constructor']) { // 앞서 색을 골라 보던 주소도 같은 화면
      await page.goto(path)
      await expect(page.locator('.numbers')).toBeVisible()
      expect(await back()).toBe('rgb(246, 248, 250)')
    }
    const decorated = await page.evaluate(() => [...document.querySelectorAll('.landing, .landing *, .top, .top *')].flatMap((each) => [null, '::before', '::after'].flatMap((part) => {
      const style = getComputedStyle(each, part)
      return (part && style.content === 'none') || (style.backgroundImage === 'none' && style.backdropFilter === 'none') ? [] : [`${each.className}${part ?? ''}`]
    })))
    expect(decorated).toEqual([])
    const sizes: number[] = []
    for (const size of ['1', '2', '3']) {
      await page.goto(`/?size=${size}`)
      await expect(page.locator('.numbers')).toBeVisible()
      sizes.push(await lead())
      expect(await page.evaluate(() => document.documentElement.scrollWidth - innerWidth)).toBeLessThanOrEqual(0)
      await page.screenshot({ path: info.outputPath(`size${size}.png`) })
    }
    expect(sizes[0]).toBeLessThan(sizes[1]!)
    expect(sizes[1]).toBeLessThan(sizes[2]!)
    await page.getByRole('link', { name: '로그인', exact: true }).click()
    await expect(page.getByLabel('아이디')).toBeVisible()
    await expect(page.locator('html')).not.toHaveAttribute('data-size') // 첫 화면에만 걸린다
  })
}

test('다크 모드는 첫 누름부터 바뀌고, 이 브라우저에 남아 다른 화면에서도 같다', async ({ page }) => {
  await fakeServer(page, null)
  await page.route('**/install/install.json', (route) => route.fulfill({ json: install }))
  await page.goto('/')
  await page.getByRole('button', { name: '다크 모드' }).click()
  await expect(page.locator('html')).toHaveAttribute('data-look', 'dark')
  await page.reload()
  await expect(page.getByRole('button', { name: '라이트 모드' })).toBeVisible()
  await page.getByRole('link', { name: '로그인', exact: true }).click()
  await expect(page.getByLabel('아이디')).toBeVisible()
  await expect(page.locator('html')).toHaveAttribute('data-look', 'dark')
  await page.getByRole('button', { name: '라이트 모드' }).click()
  await expect(page.locator('html')).toHaveAttribute('data-look', 'light')
  expect(await page.evaluate(() => localStorage.getItem('fogmap.look'))).toBe('light')
})

test('설치 방법 셋: 누르거나 화살표로 옮기고, 맨 위와 맨 아래는 따로 움직인다', async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 900 })
  await fakeServer(page, null)
  await page.route('**/install/install.json', (route) => route.fulfill({ json: install }))
  await page.goto('/')
  const [top, end] = [page.getByRole('tablist', { name: '설치 방법' }).first(), page.getByRole('tablist', { name: '설치 방법' }).nth(1)]
  await expect(top.getByRole('tab')).toHaveText(['Claude Code', 'uv', 'pip']) // 되는 것을 본 방법만. init 은 아직 없는 명령이다
  await top.getByRole('tab', { name: 'Claude Code' }).focus()
  await page.keyboard.press('ArrowLeft')
  await expect(top.getByRole('tab', { name: 'pip' })).toBeFocused()
  await expect(page.getByRole('tabpanel', { name: 'pip' })).toContainText(/uv는 없어도 됩니다.*macOS에서는 아직/)
  await expect(page.getByRole('button', { name: 'Codex (pip, Windows PowerShell) 설치 줄 복사' })).toBeInViewport({ ratio: 1 })
  await expect(end.getByRole('tab', { name: 'Claude Code' })).toHaveAttribute('aria-selected', 'true')
  const ids = await page.locator('[role=tabpanel]').evaluateAll((all) => all.map((each) => each.id))
  expect(new Set(ids).size).toBe(ids.length)
  expect(await page.evaluate(() => document.documentElement.scrollWidth - innerWidth)).toBeLessThanOrEqual(0)
  if (process.env.FOGMAP_SHOTS) { await page.evaluate(() => scrollTo(0, 0)); await page.screenshot({ path: `${process.env.FOGMAP_SHOTS}/ways-390.png` }); await page.setViewportSize({ width: 1280, height: 900 }); await page.screenshot({ path: `${process.env.FOGMAP_SHOTS}/ways-1280.png` }) }
})

test('설치 파일의 주소를 받지 못해도 소개는 보이고, 다시 불러올 수 있다', async ({ page }) => {
  await fakeServer(page, null)
  await page.route('**/install/install.json', (route) => route.fulfill({ status: 404 }))
  await page.goto('/')
  await expect(page.getByRole('button', { name: '다시 불러오기' })).toHaveCount(2) // 맨 위와 맨 아래의 설치 줄
  await expect(page.getByRole('heading', { name: '동작 과정' })).toBeVisible()
})

test('첫 화면: 한 줄 적는 칸과 최근 조사 셋, 모두 보기', async ({ page }) => {
  await fakeServer(page, user, { 'GET /cases': () => [200, demo], 'GET /health': health })
  await page.goto('/')
  await expect(page.getByRole('heading', { name: '무엇을 만들고 싶으세요?' })).toBeVisible()
  await expect(page.getByRole('list', { name: '최근 조사' }).locator('> li')).toHaveCount(3)
  await expect(page.getByRole('list', { name: '쓰는 차례' })).toHaveCount(0)
  await page.getByRole('group', { name: '눌러서 채우는 예' }).getByRole('button').nth(1).click()
  await expect(page.getByLabel('무엇을 만들고 싶으세요?')).toHaveValue('외계 행성 후보 선별 도구')
  await page.getByRole('link', { name: '모두 보기 (9)' }).click()
  await expect(page).toHaveURL(/\/cases$/)
})

test('처음 온 사람은 세 단계와 쓰던 AI에서 쓰는 길을 본다', async ({ page }) => {
  await fakeServer(page, user, { 'GET /cases': () => [200, []], 'GET /health': health })
  await page.goto('/')
  await expect(page.getByRole('list', { name: '쓰는 차례' }).getByRole('listitem')).toHaveCount(3)
  await expect(page.getByRole('heading', { name: '최근 조사' })).toHaveCount(0)
  await page.getByText('쓰던 AI에서 바로 쓰기').click()
  await expect(page.getByRole('button', { name: '다시 불러오기' })).toBeVisible() // 설치 파일 없이 띄운 서버
  await page.route('**/install/install.json', (route) => route.fulfill({ json: install }))
  await page.getByRole('button', { name: '다시 불러오기' }).click()
  await expect(page.getByLabel('Claude Code 줄', { exact: true })).toContainText('claude plugin install tool@tool')
})

for (const [where, me] of [['로그인 화면', null], ['첫 화면', user]] as const) {
  test(`${where}: 까는 길은 하나이고, 나머지는 펼쳐야 보인다`, async ({ page, baseURL }) => {
    await fakeServer(page, me, { 'GET /cases': () => [200, []], 'GET /health': health })
    await page.route('**/install/install.json', (route) => route.fulfill({ json: install }))
    await page.goto(me ? '/' : '/login')
    await page.getByText('쓰던 AI에서 바로 쓰기').click()
    const wheel = `${baseURL}/install/${install.wheel.path}`
    await expect(page.getByLabel('Claude Code 줄', { exact: true })).toHaveText(`claude plugin marketplace add ${baseURL}/install/list.json\nclaude plugin install tool@tool`)
    const shown = () => page.locator('.in-ai pre.told').evaluateAll((all) => all.filter((each) => each.checkVisibility()).map((each) => each.getAttribute('aria-label')))
    expect(await shown()).toEqual(['Windows 줄', 'macOS, Linux 줄', 'Claude Code 줄'])
    await expect(page.locator('.in-ai')).not.toContainText(/claude mcp add --|--plugin-url/) // 앞의 길은 안내하지 않는다
    // "--" 의 따옴표가 빠지면 npm 으로 깐 codex 가 PowerShell 에서 등록되지 않는다
    const ways = page.locator('.in-ai').getByRole('tablist', { name: '설치 방법' })
    await ways.getByRole('tab', { name: 'uv' }).click()
    await expect(page.getByLabel('Codex (uv) 줄', { exact: true })).toHaveText(`codex mcp add tool "--" uvx --from ${wheel} tool-mcp`)
    await ways.getByRole('tab', { name: 'pip' }).click()
    // 그 파이썬의 온전한 자리가 적혀야 한다. 그냥 python 이면 가상환경 밖에서 연 AI 에서 뜨지 않는다
    await expect(page.getByLabel('Codex (pip, Windows PowerShell) 줄', { exact: true })).toHaveText(`python -m pip install ${wheel}\ncodex mcp add tool "--" "$(python -c 'import sys;print(sys.executable)')" -m tool.server`)
    // python3 만 있고 시스템의 파이썬이 막혀 있어도, 가상환경을 켜지 않고도 되는 줄(실제로 돌려 본 그대로)
    await expect(page.getByLabel('Codex (pip, macOS와 Linux) 줄', { exact: true })).toHaveText(`python3 -m venv ~/.tool-python && ~/.tool-python/bin/python -m pip install ${wheel}\ncodex mcp add tool "--" ~/.tool-python/bin/python -m tool.server`)
    expect(await shown()).toEqual(['Windows 줄', 'macOS, Linux 줄', 'Codex (pip, Windows PowerShell) 줄', 'Codex (pip, macOS와 Linux) 줄']) // 고른 방법의 줄만
    await page.getByText('다른 AI에 설치').click()
    expect(JSON.parse((await page.getByLabel('MCP 설정 줄', { exact: true }).textContent())!)).toEqual({ mcpServers: { tool: { command: 'uvx', args: ['--from', wheel, 'tool-mcp'] } } })
    await page.getByText('문제 해결과 업데이트').click()
    await expect(page.getByLabel('이전 설치 제거 줄', { exact: true })).toHaveText('claude mcp remove --scope user old')
    await expect(page.getByLabel('이전 이름으로 업데이트 줄', { exact: true })).toHaveText('claude plugin marketplace update old\nclaude plugin update old@old')
    await expect(page.getByLabel('새 이름으로 변경 줄', { exact: true })).toHaveText(`claude plugin uninstall old@old\nclaude plugin marketplace remove old\nclaude plugin marketplace add ${baseURL}/install/list.json\nclaude plugin install tool@tool`)
    await expect(page.getByLabel('Claude Code 업데이트 줄', { exact: true })).toHaveText('claude plugin marketplace update tool\nclaude plugin update tool@tool')
    await expect(page.getByText(install.skill.sha256)).toBeVisible()
  })
}

test('내 조사: 카드마다 지금 할 일 하나, 기다리는 조사에는 단추가 없다', async ({ page }) => {
  await fakeServer(page, user, { 'GET /cases': () => [200, demo], 'GET /health': health })
  await page.goto('/cases')
  await expect(page.getByRole('region', { name: '한눈에' })).toHaveCount(0) // 숫자 줄은 운영자에게만
  const cards = page.getByRole('list', { name: '조사 목록' }).locator('> li')
  await expect(cards).toHaveCount(9)
  for (const [index, label, href] of [[0, '탐색 범위 확인하기', '/cases/1/scope'], [2, '고른 것 고치기', '/cases/3/shelf'], [4, '부품 바꾸기', '/cases/5/setup/2'], [6, '추가 범위 확인하기', '/cases/7/extra']] as const) {
    await expect(cards.nth(index).locator('.btn')).toHaveText([label])
    await expect(cards.nth(index).locator('.btn')).toHaveAttribute('href', href)
  }
  for (const waiting of [1, 7, 8]) {
    await expect(cards.nth(waiting).locator('.btn')).toHaveCount(0)
    await expect(cards.nth(waiting)).toContainText('기다리시면 됩니다.')
  }
  await expect(cards.nth(1).locator('[aria-current=step]')).toContainText('조사')
})

test('운영자만 숫자 줄을 보고, 값은 예시 자료의 손 계산과 같다', async ({ page }) => {
  const calls = await fakeServer(page, operator, {
    'GET /cases': () => [200, demo], 'GET /health': health,
    'GET /ops/approvals': () => [200, [{ approval_id: 1, status: 'pending' }, { approval_id: 2, status: 'pending' }, { approval_id: 3, status: 'rejected' }]],
  })
  await page.goto('/cases')
  for (const [name, value] of [['찾는 중인 조사', '2'], ['탐색 범위 확인을 기다림', '3'], ['열지 못한 곳', '5'], ['어디서 봤는지 모르는 것', '1'], ['검사를 통과 못 한 부품', '1'], ['내 승인을 기다림', '2'], ['지금 쓰는 조사 엔진', 'sd@0123abcd']] as const) {
    await expect(page.getByTestId(name)).toHaveText(value)
  }
  expect(calls.some((each) => /^GET \/cases\/\d/.test(each.key))).toBe(false)
})

test('예시 조사는 눌러야 보이고, 연습용 표시는 위에 한 번만 알린다', async ({ page }) => {
  const mine = item(7, '[연습용] 물그릇 알림', 'researching', 2)
  await fakeServer(page, user, { 'GET /cases': () => [200, [mine, item(900000002, '가족 사진 묶어 보기', 'researching', 1)]], 'GET /health': health })
  await page.goto('/')
  await expect(page.getByRole('link', { name: '물그릇 알림', exact: true })).toBeVisible()
  await expect(page.getByText('가족 사진 묶어 보기')).toHaveCount(0)
  await page.goto('/cases')
  await expect(page.getByText('가족 사진 묶어 보기')).toHaveCount(0)
  await expect(page.getByText('[연습용]')).toHaveCount(0)
  await expect(page.getByText('지금은 준비 중인 답입니다.')).toHaveCount(1)
  await page.getByRole('link', { name: '예시 보기' }).click()
  await expect(page.getByRole('heading', { name: '예시 조사' })).toBeVisible()
  await expect(page.getByRole('link', { name: '가족 사진 묶어 보기', exact: true })).toBeVisible()
  await expect(page.getByText('물그릇 알림')).toHaveCount(0)
})

test('목록을 받지 못해도 적을 수 있고, 다시 불러올 수 있다', async ({ page }) => {
  let down = true
  await fakeServer(page, user, { 'GET /cases': () => (down ? [500, {}] : [200, demo]), 'GET /health': health })
  await page.goto('/')
  const again = page.getByRole('button', { name: '다시 불러오기' })
  await expect(again).toBeVisible({ timeout: 15_000 })
  await expect(page.getByLabel('무엇을 만들고 싶으세요?')).toBeEditable()
  down = false
  await again.click()
  await expect(page.getByRole('link', { name: '동네 텃밭의 물 주는 날', exact: true })).toBeVisible()
})

for (const [who, me, want] of [['사용자', user, '지금은 사이트를 열 수 없습니다.'], ['운영자', operator, '설정 값에서 간격을 정해 주세요']] as const) {
  test(`사이트를 여는 간격이 비어 있으면 시작하기 전에 ${who}에게 알린다`, async ({ page }) => {
    let ready = false
    await fakeServer(page, me, { 'GET /cases': () => [200, []], 'GET /ops/approvals': () => [200, []], 'GET /health': () => [200, { db: 'ok', crawl: { ready }, judge: { status: 'none' }, worker: {} }] })
    await page.goto('/')
    await expect(page.getByText(want)).toBeVisible()
    await expect(page.getByRole('link', { name: '설정 값에서 간격을 정해 주세요' })).toHaveCount(who === '운영자' ? 1 : 0)
    ready = true
    await page.reload()
    await expect(page.getByRole('heading', { name: '무엇을 만들고 싶으세요?' })).toBeVisible()
    await expect(page.getByText(want)).toHaveCount(0)
  })
}

for (const [who, me, path] of [['사용자', user, '/'], ['사용자', user, '/cases'], ['둘러보기', { ...operator, tour: true }, '/']] as const) {
  test(`좁은 화면이 옆으로 넘치지 않는다: ${who} ${path}`, async ({ page }) => {
    await page.setViewportSize({ width: 390, height: 800 })
    await fakeServer(page, me, { 'GET /cases': () => [200, demo], 'GET /health': health })
    await page.goto(path)
    await expect(page.locator('.case').first()).toBeVisible()
    expect(await page.evaluate(() => document.documentElement.scrollWidth - innerWidth)).toBeLessThanOrEqual(0)
  })
}
