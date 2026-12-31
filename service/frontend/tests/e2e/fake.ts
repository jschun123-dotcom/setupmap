import type { Page } from '@playwright/test'
import type { EngineVersion } from '../../src/api/types'
import type { GateBlock } from '../../src/api/client'
import type { components } from '../../src/api/schema'

type Me = components['schemas']['Me']
export interface Call { params: string[]; body: any; query: URLSearchParams }
/** [응답 번호, 본문] */
export type Reply = [status: number, body?: unknown]
export type Handlers = Record<string, (call: Call) => Reply>

export const user: Me = { user_id: 1, display_name: '가온', user_role: 'user', orgs: [] }
export const operator: Me = { user_id: 2, display_name: '누리', user_role: 'operator', orgs: [] }

const G = {
  held: { gate_id: 'G8', message: '재지 못한 관문이 있어 승격을 보류합니다' }, awaiting_approval: { gate_id: 'G4', message: '되돌릴 수 없는 일은 운영자 승인 뒤에만 진행합니다' },
  failed: { gate_id: 'G9', message: '관문을 통과하지 못해 배포하지 않았습니다 - 현행 판 유지' }, rolled_back: { gate_id: 'G9', message: '배포 뒤 문제로 이전 판으로 되돌렸습니다' },
} as Partial<Record<EngineVersion['status'], Pick<GateBlock, 'gate_id' | 'message'>>>
/** 서버가 판마다 붙이는 차단 정보(m15_release/console.py) */
export const blockedOf = (status: EngineVersion['status']): GateBlock | null => (G[status] ? { release_subject: '서비스 운영자', next_actions: [], ...G[status] } : null)

/**
 * 가짜 서버(계약 contracts/openapi.yaml 의 주소와 응답 번호). 열쇠는 'GET /cases/:id' 꼴.
 * 정하지 않은 주소는 404 이고, 부른 차례는 돌려준 배열에 남는다.
 */
export async function fakeServer(page: Page, me: Me | null, handlers: Handlers = {}) {
  const calls: { key: string; body: any }[] = []
  const routes = Object.entries(handlers).map(([key, handler]) => {
    const [method, path] = key.split(' ') as [string, string]
    return { method, pattern: new RegExp(`^${path.replace(/:\w+/g, '([^/]+)')}$`), handler }
  })
  await page.route('**/api/v1/**', async (route) => {
    const request = route.request()
    const url = new URL(request.url())
    const path = url.pathname.replace('/api/v1', '')
    const body = request.postData() ? request.postDataJSON() : undefined
    calls.push({ key: `${request.method()} ${path}`, body })
    const send = ([status, json]: Reply) =>
      Buffer.isBuffer(json) ? route.fulfill({ status, body: json, contentType: 'application/zip' }) : json === undefined ? route.fulfill({ status }) : route.fulfill({ status, json })
    if (path !== '/health' && !me) return send([401, { code: 'unauthenticated', message: '로그인이 필요합니다.' }])
    for (const { method, pattern, handler } of routes) {
      const match = method === request.method() && pattern.exec(path)
      if (match) return send(handler({ params: match.slice(1), body, query: url.searchParams }))
    }
    if (path === '/health') return send([200, { db: 'ok', judge: { status: 'none' }, worker: {} }])
    if (path === '/me') return send([200, me])
    return send([404, { code: 'not_found', message: '찾을 수 없습니다.' }])
  })
  return calls
}

/** 화면에서 일어난 움직임의 기록. page.goto 전에 부른다. '이름 start', '이름 end'(CSS animation)와 '속성 run', '속성 end'(transition) */
export async function watchMotion(page: Page) {
  await page.addInitScript(() => {
    const log: string[] = []
    Object.assign(window, { motionLog: log })
    for (const type of ['animationstart', 'animationend', 'animationcancel'] as const) addEventListener(type, (event) => log.push(`${event.animationName} ${type.slice(9)}`), true)
    for (const type of ['transitionrun', 'transitionend', 'transitioncancel'] as const) addEventListener(type, (event) => { if ((event.target as Element).closest('.t-row, .isle')) log.push(`${event.propertyName} ${type.slice(10)}`) }, true)
  })
  const read = () => page.evaluate(() => (window as unknown as { motionLog: string[] }).motionLog)
  return { read, count: async (what: string) => (await read()).filter((each) => each === what).length, clear: () => page.evaluate(() => { (window as unknown as { motionLog: string[] }).motionLog.length = 0 }) }
}
