import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import type { ReactNode } from 'react'
import type { ShelfItem } from '../api/types'
import { ApiError, api, call } from '../api/client'
import ActionButton from './ActionButton'
import { caseKey } from './cases'
import type { Badge } from './ConfidenceBadge'
import { ErrorNote } from './Loaded'
import SourceDrawer from './SourceDrawer'

export const shelfKey = (id: number) => [...caseKey(id), 'shelf']
export const useShelf = (id: number, enabled = true, running = false) =>
  useQuery({
    queryKey: shelfKey(id),
    queryFn: async () => await call(api.GET('/cases/{case_id}/shelf', { params: { path: { case_id: id } } })),
    enabled,
    // running: 첫 조사가 도는 동안에도 읽은 것이 하나씩 보여야 하는 화면(안개 지도)이 켠다
    // 추가 조사가 끝나면 새 묶음 판으로 바뀐다. 우리말 풀이는 조사가 끝난 뒤에 뒤에서 채워진다
    refetchInterval: ({ state }) => (running || state.data?.read_only ? 5_000 : state.data?.gloss_filling || state.data?.load_filling ? 10_000 : false),
  })

/** 서버가 준 차례를 지키며 분류 자리별로 묶는다. */
export function bySlot(items: ShelfItem[]): [slot: string, items: ShelfItem[]][] {
  const slots = new Map<string, ShelfItem[]>()
  for (const item of items) {
    const slot = item.slot ?? ''
    slots.set(slot, [...(slots.get(slot) ?? []), item])
  }
  return [...slots]
}

/** 후보 하나의 출처 서랍. 연하게 남은 후보에는 [더 가져오기]가 붙는다(FR-052). */
export function CandidateDrawer({ caseId, candidate, onClose, fetchMore, children }: {
  caseId: number
  candidate: { candidate_id: number; name: string; gloss?: string | null; badge: Badge; selected: boolean }
  onClose: () => void
  fetchMore?: { lockedReason: string | null }
  children?: ReactNode
}) {
  const client = useQueryClient()
  const id = candidate.candidate_id
  const trace = useQuery({ queryKey: ['trace', id], queryFn: () => call(api.GET('/candidates/{candidate_id}/trace', { params: { path: { candidate_id: id } } })) })
  const more = useMutation({
    mutationFn: () => call<unknown>(api.POST('/candidates/{candidate_id}/fetch-more', { params: { path: { candidate_id: id } } })),
    onSuccess: () => Promise.all([client.invalidateQueries({ queryKey: ['trace', id] }), client.invalidateQueries({ queryKey: caseKey(caseId) })]),
  })
  return (
    <SourceDrawer name={candidate.name} gloss={candidate.gloss} badge={candidate.badge} selected={candidate.selected} trace={trace.data}
      error={trace.error ? (trace.error instanceof ApiError ? trace.error.message : '처리하지 못했습니다.') : undefined} onClose={onClose}>
      {children}
      {fetchMore && (
        more.isSuccess ? <p role="status">가져오는 중입니다. 끝나면 서가의 이 항목이 바뀝니다. 범위안은 그대로입니다.</p>
          : <ActionButton needsEngine lockedReason={fetchMore.lockedReason ?? (more.isPending ? '요청하는 중' : null)} onClick={() => more.mutate()}>더 가져오기</ActionButton>
      )}
      <ErrorNote error={more.error} />
    </SourceDrawer>
  )
}
