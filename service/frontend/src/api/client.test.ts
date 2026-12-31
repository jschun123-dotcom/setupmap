import { afterEach, expect, test, vi } from 'vitest'
import { ApiError, api, call } from './client'

const answer = (status: number, body?: unknown) => {
  const fetch = vi.fn(async (_: Request) => new Response(body === undefined ? null : JSON.stringify(body), { status }))
  vi.stubGlobal('fetch', fetch)
  return fetch
}

afterEach(() => vi.unstubAllGlobals())

test('같은 출처의 /api/v1 로 부르고 본문을 돌려준다', async () => {
  const fetch = answer(200, [])
  expect(await call(api.GET('/cases'))).toEqual([])
  expect(fetch.mock.calls[0]![0].url).toBe(`${window.location.origin}/api/v1/cases`)
})

test('본문 없는 204 도 성공이다', async () => {
  answer(204)
  expect(await call(api.POST('/auth/logout'))).toBeUndefined()
})

test('게이트 409 는 받은 문구 그대로 전한다', async () => {
  const gate = { gate_id: 'G1', message: '범위안을 확인해 주세요.', release_subject: '의뢰한 사람', next_actions: [] }
  answer(409, gate)
  await expect(call(api.GET('/cases'))).rejects.toMatchObject({ status: 409, message: gate.message, gate })
})

test('게이트가 아닌 409 는 gate 가 비어 있다', async () => {
  answer(409, { code: 'conflict', message: '지금 상태에서는 할 수 없습니다.' })
  const error = await call(api.GET('/cases')).catch((e: unknown) => e)
  expect(error).toBeInstanceOf(ApiError)
  expect(error).toMatchObject({ status: 409, gate: undefined })
})

test('409 가 아니면 gate_id 가 있어도 게이트가 아니다', async () => {
  answer(500, { gate_id: 'G1', message: '오류' })
  await expect(call(api.GET('/cases'))).rejects.toMatchObject({ status: 500, gate: undefined })
})

test('서버가 JSON 이 아닌 오류를 줘도, 닿지 못해도 ApiError 다', async () => {
  vi.stubGlobal('fetch', async () => new Response('<html>502</html>', { status: 502 }))
  await expect(call(api.GET('/cases'))).rejects.toMatchObject({ name: 'ApiError', status: 502 })
  vi.stubGlobal('fetch', async () => { throw new TypeError('network') })
  await expect(call(api.GET('/cases'))).rejects.toMatchObject({ name: 'ApiError', status: 0 })
})
