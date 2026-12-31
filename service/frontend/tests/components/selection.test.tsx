// 고르기의 저장이 실패해도 화면, 받아 둔 서가, 다른 탭이 서버와 같아야 한다 (PR #488 검토 1)
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { act, cleanup, renderHook, waitFor } from '@testing-library/react'
import type { ReactNode } from 'react'
import { afterEach, beforeEach, expect, test, vi } from 'vitest'
import type { CaseDetail, Shelf } from '../../src/api/types'
import { useSelection } from '../../src/components/selection'
import { shelfKey, useShelf } from '../../src/components/shelf'

const item = (candidate_id: number, selected: boolean) => ({ candidate_id, name: `${candidate_id}`, slot: '데이터', selected, has_evidence: true })
const detail: CaseDetail = { case_id: 7, status: 'shelf', rail: {} }
/** 서버에 저장된 것과, 다음 저장들의 결과. 저장은 풀어 줄 때까지 기다린다 */
let kept: number[] | null, answers: { ok: boolean; release: Promise<void> }[], shelfFails: boolean, gets: number, hold: Promise<void> | undefined, client: QueryClient
beforeEach(() => {
  kept = null; answers = []; shelfFails = false; gets = 0; hold = undefined
  client = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  vi.stubGlobal('fetch', async (request: Request) => {
    const json = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status })
    if (request.method === 'PUT') {
      const { candidate_ids } = await request.json(), { ok, release } = answers.shift()!
      await release
      if (!ok) return json({ code: 'down', message: '저장하지 못했습니다' }, 500)
      kept = candidate_ids
      return json({})
    }
    gets++
    const selection = kept && { status: 'draft' as const, candidate_ids: kept } // 물은 때의 것. 답은 늦을 수 있다
    await hold
    if (shelfFails) return json({ code: 'down', message: '받지 못했습니다' }, 500)
    return json({ bundle_version: 1, read_only: false, items: [item(1, true), item(2, false), item(3, false)], selection } satisfies Shelf)
  })
})
afterEach(() => { cleanup(); vi.unstubAllGlobals() })

const next = (ok: boolean) => { let free = () => {}; answers.push({ ok, release: new Promise<void>((done) => { free = done }) }); return () => free() }
/** 탭 하나: 서가를 받아 고르기를 연다 */
async function openTab() {
  const tab = renderHook(() => { const shelf = useShelf(7); return { ready: shelf.data !== undefined, ...useSelection(7, detail, shelf.data ?? {}) } },
    { wrapper: ({ children }: { children: ReactNode }) => <QueryClientProvider client={client}>{children}</QueryClientProvider> })
  await waitFor(() => expect(tab.result.current.ready).toBe(true))
  return { ...tab, picked: () => [...tab.result.current.picked].sort(), toggle: (n: number) => act(() => tab.result.current.toggle(n)) }
}
const cached = () => client.getQueryData<Shelf>(shelfKey(7))?.selection?.candidate_ids

test.each([[false, '다시 받기 성공'], [true, '다시 받기도 실패']])('저장이 실패하면 화면과 받아 둔 서가와 다른 탭이 저장된 선택으로 돌아간다 (다시 받기 실패: %s)', async (fails) => {
  kept = [1, 2]
  const map = await openTab()
  const free = next(false)
  map.toggle(3)
  expect(map.picked()).toEqual([1, 2, 3]) // 누른 즉시. 한 박자 늦으면 체크 칸이 되돌아간다
  shelfFails = fails
  free()
  await waitFor(() => expect(map.picked()).toEqual([1, 2]))
  expect(map.result.current.save.error).toBeTruthy()
  expect(cached()).toEqual([1, 2])
  map.unmount()
  expect((await openTab()).picked()).toEqual([1, 2])
})

test('한 번도 저장한 적이 없으면 조사가 고른 것으로 돌아간다', async () => {
  const map = await openTab()
  next(false)()
  map.toggle(2)
  await waitFor(() => expect(map.result.current.save.isError).toBe(true))
  await waitFor(() => expect(map.picked()).toEqual([1]))
})

test.each([[false, [1]], [true, [1, 2]]])('저장하는 동안 탭을 옮겨 옛 서가를 다시 받아도 고른 것이 보이고, 끝나면 저장된 것과 같다 (저장됨: %s)', async (ok, after) => {
  const map = await openTab()
  const free = next(ok)
  map.toggle(2)
  map.unmount()
  const asked = gets
  const table = await openTab()
  await waitFor(() => expect(gets).toBe(asked + 1)) // 새 탭이 받은 서가에는 아직 옛 선택이 있다
  await waitFor(() => expect(client.isFetching()).toBe(0))
  expect(table.picked()).toEqual([1, 2])
  free()
  await waitFor(() => expect(client.isMutating()).toBe(0))
  await waitFor(() => expect(table.picked()).toEqual(after))
  expect(cached() ?? [1]).toEqual(after)
})

test('저장되기 전에 떠난 서가의 답이 저장 뒤에 늦게 와도 고른 것을 덮지 않는다', async () => {
  const tab = await openTab()
  const free = next(true)
  tab.toggle(2)
  let late = () => {}
  hold = new Promise<void>((done) => { late = done })
  void client.invalidateQueries({ queryKey: shelfKey(7) })
  await waitFor(() => expect(client.isFetching()).toBe(1))
  free()
  await waitFor(() => expect(client.isMutating()).toBe(0))
  late()
  await act(() => new Promise((done) => setTimeout(done, 50)))
  expect([tab.picked(), kept, cached()]).toEqual([[1, 2], [1, 2], [1, 2]])
})

test('앞 저장이 실패해도 뒤 저장이 남아 있으면 되돌리지 않고, 뒤 저장이 실패하면 앞에 저장된 것으로 돌아간다', async () => {
  const tab = await openTab()
  const first = next(false), second = next(true)
  act(() => { tab.result.current.toggle(2); tab.result.current.toggle(3) }) // 화면이 다시 그려지기 전에 연달아
  first()
  await waitFor(() => expect(answers).toHaveLength(0))
  await waitFor(() => expect(client.isMutating()).toBe(1))
  expect(tab.picked()).toEqual([1, 2, 3])
  second()
  await waitFor(() => expect(kept).toEqual([1, 2, 3]))
  await waitFor(() => expect(client.isMutating()).toBe(0))
  shelfFails = true
  next(true)(); next(false)()
  tab.toggle(3)
  tab.toggle(1)
  await waitFor(() => expect(client.isMutating()).toBe(0))
  expect([tab.picked(), kept, cached()]).toEqual([[1, 2], [1, 2], [1, 2]])
})
