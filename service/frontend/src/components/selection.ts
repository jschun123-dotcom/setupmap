import { useMutation, useMutationState, useQueryClient, type QueryClient } from '@tanstack/react-query'
import { useState } from 'react'
import type { CaseDetail, Shelf, ShelfItem } from '../api/types'
import { api, call } from '../api/client'
import { caseKey } from './cases'
import { shelfKey } from './shelf'
import { ONLY_LOOK, useTour } from './tourMode'

export const READ_ONLY = '추가 조사가 끝날 때까지 서가를 바꾸지 않습니다'
const CONFIRMED = '확정한 선택은 바꾸지 않습니다. 볼 곳을 추가하면 새로 고를 수 있습니다'

/** 서버에 마지막으로 저장된 선택. 탭을 옮겨도 남아야 해서 화면이 아니라 여기에 둔다. 저장이 실패하면 이것으로 되돌린다 */
const stored = new WeakMap<QueryClient, Map<number, Shelf['selection']>>()
const storedOf = (client: QueryClient) => {
  let all = stored.get(client)
  if (!all) stored.set(client, (all = new Map()))
  return all
}

/** 저장된 선택, 없으면 조사가 고른 것 */
export const idsOf = (shelf: Shelf | undefined): ReadonlySet<number> =>
  new Set(shelf?.selection?.candidate_ids ?? (shelf?.items ?? []).filter((item) => item.selected).map((item) => item.candidate_id!))

/** 고르기와 저장. 서가 표와 안개 지도의 판이 함께 쓴다. 바꿀 때마다 바로 저장하고, 다른 탭에서도 같은 것이 보이게 받아 둔 서가도 고친다. */
export function useSelection(id: number, detail: CaseDetail, shelf: Shelf) {
  const client = useQueryClient()
  const saving = ['save-selection', id]
  // 이 화면에서 바꾼 것, 없으면 저장하는 중인 것(다른 탭에서 누른 것), 저장된 선택, 조사가 고른 것의 차례.
  // 저장하는 중인 것이 저장된 것보다 먼저인 까닭: 그동안 다시 받은 서가에는 아직 옛 선택이 들어 있다
  const pending = { mutationKey: saving, status: 'pending' as const }
  const wanted = useMutationState({ filters: pending, select: ({ state }) => state.variables as ReadonlySet<number> }).at(-1)
  // 누른 즉시 체크 칸이 바뀌게 화면에도 둔다. 저장이 실패하면 비워 저장된 것을 따른다
  const [touched, setTouched] = useState<ReadonlySet<number> | null>(null)
  const picked = touched ?? wanted ?? idsOf(shelf)
  /** 지금 이 순간의 선택. 화면은 한 박자 늦게 바뀌므로, 연달아 눌러도 앞의 것을 잃지 않게 바꿀 때는 이것에서 더하고 뺀다 */
  const current = () => (client.getMutationCache().findAll(pending).at(-1)?.state.variables as ReadonlySet<number> | undefined) ?? idsOf(client.getQueryData<Shelf>(shelfKey(id)) ?? shelf)
  const put = (ids: ReadonlySet<number>) =>
    call<unknown>(api.PUT('/cases/{case_id}/selection', { params: { path: { case_id: id } }, body: { candidate_ids: [...ids] } }))
  // 저장과 확정은 같은 줄(scope)에 세운다. 먼저 누른 저장이 나중에 닿아 덮어쓰지 않게
  const line = { id: `selection-${id}` }
  const show = (selection: Shelf['selection']) => client.setQueryData<Shelf>(shelfKey(id), (old) => old && { ...old, selection })
  const save = useMutation({
    scope: line, mutationKey: saving, mutationFn: put,
    onSuccess: (_, ids) => {
      const selection = { status: 'draft' as const, candidate_ids: [...ids] }
      storedOf(client).set(id, selection)
      void client.cancelQueries({ queryKey: shelfKey(id) }) // 저장되기 전에 떠난 답이 늦게 와서 덮지 않게
      show(selection)
      return client.invalidateQueries({ queryKey: caseKey(id), exact: true })
    },
    onError: () => {
      // 다시 받기까지 실패해도 저장되지 않은 것이 남지 않게, 아는 것으로 먼저 되돌린다
      show(storedOf(client).get(id))
      setTouched(null)
      void client.invalidateQueries({ queryKey: shelfKey(id) })
    },
  })
  const confirmed = (detail.status === 'selected' || detail.status === 'setup') && !shelf.stale_selection
  const tour = useTour()
  const frozen = tour ? ONLY_LOOK : shelf.read_only ? READ_ONLY : confirmed ? CONFIRMED : null
  const change = (next: ReadonlySet<number>) => {
    if (client.isMutating({ mutationKey: saving }) === 0) storedOf(client).set(id, client.getQueryData<Shelf>(shelfKey(id))?.selection)
    void client.cancelQueries({ queryKey: shelfKey(id) }) // 저장 전의 답이 늦게 와서 덮지 않게
    setTouched(next)
    show({ status: 'draft', candidate_ids: [...next] })
    save.mutate(next)
  }
  const toggle = (candidate: number) => {
    const next = new Set(current())
    if (!next.delete(candidate)) next.add(candidate)
    change(next)
  }
  /** 이 항목을 바꿀 수 없는 까닭. 없으면 null */
  const lockOf = (item: ShelfItem) => frozen ?? (!item.has_evidence && !picked.has(item.candidate_id!) ? '확인 페이지가 없어 고를 수 없습니다' : null)
  return { picked, current, put, line, save, confirmed, frozen, change, toggle, lockOf }
}
