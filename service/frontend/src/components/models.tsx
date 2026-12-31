import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import type { ModelScreens, ModelVersion } from '../api/types'
import { api, call } from '../api/client'
import ConfirmButton from './ConfirmButton'

const MOVING_MS = 2000
const REST_MS = 15_000

/** 롤백과 Pod 상태, 모델 관리가 함께 보는 것. 교체하는 동안에는 자주 묻는다. */
export function useModels() {
  return useQuery({
    queryKey: ['ops', 'models'],
    queryFn: () => call<ModelScreens>(api.GET('/ops/models')),
    refetchInterval: ({ state }) => ((state.data?.rollout?.step ?? 4) < 4 ? MOVING_MS : REST_MS),
  })
}

/** 누른 뒤에는 서버가 말하는 지금 모습을 다시 받는다. 받을 때까지 단추가 잠겨 있다. */
export function usePress<T>(send: (value: T) => Promise<unknown>) {
  const client = useQueryClient()
  return useMutation({ mutationFn: send, onSettled: () => client.invalidateQueries({ queryKey: ['ops'] }) })
}

/** from: 지금 서비스하는 판, to: 확인 창에 보인 돌아갈 판 */
export const useRollback = () => usePress(({ from, to, reason }: { from: number; to: number; reason?: string }) =>
  call<unknown>(api.POST('/ops/versions/{version_id}/{action}', { params: { path: { version_id: from, action: 'rollback' } }, body: { reason, to_version_id: to } })))

/** recall@3(%) */
export const score = (value: number | null) => (value === null ? '없음' : (value * 100).toFixed(1))

export function BackButton({ now, to, back, children, className }: {
  now: ModelVersion; to: ModelVersion; back: ReturnType<typeof useRollback>; children: string; className?: string
}) {
  return (
    <ConfirmButton className={className} subject={to.label} askReason lockedReason={back.isPending ? '처리하는 중' : to.back?.why_not}
      warning={`${score(now.score)}에서 ${score(to.score)}로 되돌립니다. ${now.label} → ${to.label}`}
      onConfirm={(reason) => back.mutate({ from: now.engine_version_id, to: to.engine_version_id, reason })}>{children}</ConfirmButton>
  )
}
