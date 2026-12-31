// 안개 지도(#410)와 조직 서가의 방(#411)의 첫 화면과 가만히 둘 때의 CPU 를 잰다. 세 번 가운데 한 번이라도 넘으면 끝 코드 1.
// 사용: node scripts/map_speed.mjs [12 | room]   (12 를 주면 옛 조사의 자리 열둘로, room 을 주면 조직 서가의 방 열넷과 구성원 셋으로, 아니면 지금의 열넷으로 잰다. 약 1분. 운영처럼 만든 파일로 잰다. 다른 일이 PC 를 많이 쓰면 값이 나쁘게 나오므로 부하도 함께 찍는다)
// 첫 화면: 주소를 연 때부터 칸이 모두 글과 색까지(방은 방 단추 모두와 방의 그림이) 모두 그려질 때까지. 첫 방문, 4G(9Mbps, 왕복 165ms), CPU 1/6. 서버가 답을 만드는 시간은 없다(가짜 답)
// 화면 코드와 스타일은 운영의 앞단(Cloudflare)처럼 br 로 눌러 보낸다(2026-12-25 확인: 543KB 가 168KB 로 옴). PLAIN=1 이면 누르지 않고 잰다
// CPU: 메인 스레드가 일한 시간의 비율. 브라우저의 다른 프로세스는 들어 있지 않다
import { mkdtempSync, readdirSync, readFileSync, rmSync } from 'node:fs'
import { createServer } from 'node:http'
import { loadavg, tmpdir } from 'node:os'
import { extname, join, posix } from 'node:path'
import { brotliCompressSync, constants } from 'node:zlib'
import { chromium } from '@playwright/test'
import { build } from 'vite'

const FIRST_MS = 2000, IDLE = 15, RUNS = 3
// 옛 서버처럼 자리 칸을 빼면 화면이 옛 열둘로 그린다
const ROOMS = process.argv[2] === 'room'
const slots = process.argv[2] === '12' ? undefined : [
  ['평가지표·기준선', 'goal'], ['꼭 알아야 할 개념', 'goal'], ['데이터', 'data'], ['일하는 방식', 'method'], ['알고리즘·모델·연구 방법', 'method'],
  ['다른 분야의 같은 원리·비AI 해결책', 'method'], ['표준과 파일 형식', 'method'], ['라이브러리', 'build'], ['사전학습 모델', 'build'], ['스킬·MCP', 'build'],
  ['아키텍처', 'build'], ['비슷한 서비스·선례', 'verify'], ['인프라', 'release'], ['라이선스·비용·보안', 'release'],
].map(([slot, flow_stage]) => ({ slot, flow_stage }))
const ISLES = slots?.length ?? 12
const items = ['평가지표·기준선', '데이터', '라이브러리'].flatMap((slot, i) => [0, 1].map((n) => ({ candidate_id: i * 2 + n + 1, name: `후보 ${i}${n}`, slot, selected: !n, has_evidence: true, badge: 'verified', generality: 'general', reason: '이유' })))
const ANSWERS = {
  '/health': { db: 'ok', judge: { status: 'none' }, worker: {} }, '/api/v1/me': { user_id: 1, display_name: '가', user_role: 'user', orgs: [] },
  '/api/v1/cases/7': { case_id: 7, status: 'shelf', rail: {} }, '/api/v1/cases/7/shelf': { bundle_version: 1, read_only: false, slots, items }, '/api/v1/cases/7/scope': { items: [] },
  '/api/v1/cases/7/flow': { collected: 0, discarded: 0, not_selected: 0, selected: 0, reopened: 0, sources: [], items: [] },
}
if (ROOMS) {
  ANSWERS['/api/v1/me'].orgs = [{ org_id: 5, member_role: 'member' }]
  // 셋에 하나는 빈 곳, 나머지는 고른 사람 둘과 가려진 서가 하나. 그릴 것이 많은 쪽으로
  ANSWERS['/api/v1/orgs/5/overlay'] = { targets: [], members: [1, 2, 3].map((owner_id) => ({ owner_id, name: `${'김박이'[owner_id - 1]}**` })), slots: slots.map(({ slot }, i) => ({
    slot_id: i + 1, slot_name: slot, parts: [], cells: [1, 2, 3].map((owner_id) => ({ owner_id, state: i % 3 === 2 ? 'empty' : owner_id === 3 ? 'hidden' : 'chosen', chosen_count: i % 3 === 2 || owner_id === 3 ? null : owner_id })),
  })) }
}
const [NAME, STAND, PATH] = ROOMS ? ['방', '.rooms', '/orgs/5/overlay'] : ['칸', '.isles', '/cases/7/shelf?tab=map']
const TYPES = { '.js': 'text/javascript', '.css': 'text/css', '.png': 'image/png', '.html': 'text/html; charset=utf-8' }

const folder = mkdtempSync(join(tmpdir(), 'map-speed-'))
await build({ logLevel: 'error', build: { outDir: folder, emptyOutDir: true } })
const packed = new Map() // 누르는 시간이 재는 값에 섞이지 않게 한 번 누른 것을 다시 쓴다
const pack = (file) => {
  if (!packed.has(file)) packed.set(file, brotliCompressSync(readFileSync(join(folder, file)), { params: { [constants.BROTLI_PARAM_QUALITY]: 4 } }))
  return packed.get(file)
}
const server = createServer((request, response) => {
  const path = new URL(request.url, 'http://x').pathname
  if (path === '/health' || path.startsWith('/api/')) {
    response.writeHead(ANSWERS[path] ? 200 : 404, { 'Content-Type': 'application/json' }).end(JSON.stringify(ANSWERS[path] ?? {}))
    return
  }
  const file = path.startsWith('/assets/') ? posix.normalize(path) : '/index.html'
  const small = !process.env.PLAIN && /\.(js|css)$/.test(file)
  try {
    const body = small ? pack(file) : readFileSync(join(folder, file))
    response.writeHead(200, { 'Content-Type': TYPES[extname(file)] ?? 'application/octet-stream', ...(small && { 'Content-Encoding': 'br' }) }).end(body)
  } catch { response.writeHead(404).end() }
})
if (!process.env.PLAIN) for (const name of readdirSync(join(folder, 'assets'))) if (/\.(js|css)$/.test(name)) console.log(`${name} ${Math.round(pack(`/assets/${name}`).length / 1024)}KB 로 눌러 보냄`)
await new Promise((done) => server.listen(0, '127.0.0.1', done))
const url = `http://127.0.0.1:${server.address().port}${PATH}`
const browser = await chromium.launch()
let bad = false
try {
  for (const [width, height] of [[1440, 900], [390, 844]]) {
    const firsts = [], idles = []
    for (let run = 0; run < RUNS; run++) {
      const context = await browser.newContext({ viewport: { width, height } })
      const page = await context.newPage()
      const cdp = await context.newCDPSession(page)
      await cdp.send('Performance.enable')
      await cdp.send('Network.enable')
      await cdp.send('Network.emulateNetworkConditions', { offline: false, latency: 165, downloadThroughput: 9e6 / 8, uploadThroughput: 1.5e6 / 8 })
      await cdp.send('Emulation.setCPUThrottlingRate', { rate: 6 })
      await page.addInitScript(([count, rooms]) => {
        const drawn = async () => { // 방의 그림은 CSS 배경이라 같은 그림이 풀리기를 기다린 뒤 두 번째 프레임을 본다
          const urls = new Set([...document.querySelectorAll('.room-art i')].map((each) => getComputedStyle(each).backgroundImage.slice(5, -2)))
          await Promise.all([...urls].map((src) => Object.assign(new Image(), { src }).decode()))
          requestAnimationFrame(() => requestAnimationFrame(() => { window.firstMap = performance.now() }))
        }
        const look = () => {
          if (rooms) return document.querySelectorAll('button.room').length === count && document.querySelector('.room-art i') ? void drawn() : void setTimeout(look, 30)
          // 칸이 모두 자리를 차지하고 글이 있고, 읽은 칸만 켜진 색으로 칠해졌나. 빈 칸의 수만 세지 않는다
          const cells = [...document.querySelectorAll('button.isle')], color = (each) => getComputedStyle(each).backgroundColor
          const on = cells.filter((each) => each.matches('.is-clear')), off = cells.filter((each) => !each.matches('.is-clear'))
          const lit = on[0] && color(on[0])
          if (cells.length === count && on.length === 3 && cells.every((each) => each.offsetHeight > 20 && each.innerText.trim()) && lit !== 'rgba(0, 0, 0, 0)' && on.every((each) => color(each) === lit) && off.every((each) => color(each) !== lit)) requestAnimationFrame(() => requestAnimationFrame(() => { window.firstMap = performance.now() }))
          else setTimeout(look, 30)
        }
        look()
      }, [ISLES, ROOMS])
      await page.goto(url)
      await page.waitForFunction(() => window.firstMap, undefined, { timeout: 30_000 })
      firsts.push(await page.evaluate(() => window.firstMap))
      await page.locator(STAND).scrollIntoViewIfNeeded()
      await page.waitForTimeout(1000)
      const read = async () => Object.fromEntries((await cdp.send('Performance.getMetrics')).metrics.map(({ name, value }) => [name, value]))
      const from = await read()
      await page.waitForTimeout(4000)
      const to = await read()
      idles.push((to.TaskDuration - from.TaskDuration) / (to.Timestamp - from.Timestamp) * 100)
      await context.close()
    }
    const ok = Math.max(...firsts) <= FIRST_MS && Math.max(...idles) < IDLE // 한 번이라도 넘으면 넘은 것이다
    bad ||= !ok
    console.log(`${NAME} ${ISLES}, 폭 ${width}: 첫 화면 ${firsts.map((ms) => (ms / 1000).toFixed(3)).join(', ')}초 · 가만히 둘 때 CPU ${idles.map((part) => part.toFixed(1)).join(', ')}% · ${ok ? '모두 통과' : '넘은 것 있음'} (PC 부하 ${loadavg()[0].toFixed(1)})`)
  }
} finally {
  await browser.close()
  server.close()
  rmSync(folder, { recursive: true, force: true })
}
process.exitCode = bad ? 1 : 0
