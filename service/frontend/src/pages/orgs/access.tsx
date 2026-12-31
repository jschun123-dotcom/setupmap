import { useMutation, useQueryClient } from '@tanstack/react-query'
import type { AccessRequest } from '../../api/types'
import { api, call } from '../../api/client'
import ActionButton from '../../components/ActionButton'
import { dateTime } from '../../components/time'

type Decision = Exclude<AccessRequest['status'], 'pending'>
const DECIDED: Record<Decision, string> = { granted: '허용함', rejected: '거절함', revoked: '거둠' }

/** 열람 요청의 처리. refresh 는 끝난 뒤 다시 받을 것. */
export function useDecide(org: number, refresh: unknown[]) {
  const client = useQueryClient()
  return useMutation({
    mutationFn: ({ id, decision }: { id: number; decision: Decision }) =>
      call<unknown>(api.POST('/orgs/{org_id}/access-requests/{request_id}', { params: { path: { org_id: org, request_id: id } }, body: { decision } })),
    onSettled: () => client.invalidateQueries({ queryKey: refresh }),
  })
}

/** 표의 '처리' 칸. 관리자의 목록과 주인의 목록이 함께 쓴다. */
export function Decide({ row, decide }: { row: AccessRequest; decide: ReturnType<typeof useDecide> }) {
  const locked = decide.isPending ? '처리하는 중' : null
  const send = (decision: Decision) => decide.mutate({ id: row.request_id, decision })
  if (row.status === 'pending') {
    // 관리자의 목록에만 오는 칸. 주인의 목록에는 없고 둘 다 할 수 있다
    const [grant, reject] = [row.can_grant !== false, row.can_reject !== false]
    return (
      <>
        {!grant && '주인의 답을 기다림'}
        {(grant || reject) && (
          <div className="acts">
            {grant && <ActionButton className="btn small primary" lockedReason={locked} onClick={() => send('granted')}>허용</ActionButton>}
            {reject && <ActionButton className="btn small" lockedReason={locked} onClick={() => send('rejected')}>거절</ActionButton>}
          </div>
        )}
      </>
    )
  }
  return (
    <>
      {DECIDED[row.status]} {row.decided_at && dateTime(row.decided_at)}
      {row.self_granted && <p className="hint">요청한 관리자가 스스로 허용한 것</p>}
      {row.status === 'granted' && <div className="acts"><ActionButton className="btn small" lockedReason={locked} onClick={() => send('revoked')}>거두기</ActionButton></div>}
    </>
  )
}
