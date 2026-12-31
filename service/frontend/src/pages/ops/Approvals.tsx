import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import type { Approval } from '../../api/types'
import { api, call } from '../../api/client'
import ConfirmButton from '../../components/ConfirmButton'
import { isExample } from '../../components/examples'
import { useGate } from '../../components/gates'
import Loaded, { ErrorNote } from '../../components/Loaded'
import { dateTime } from '../../components/time'

const RESULT = { approved: '승인함', rejected: '거절함' }
const nameOf = (row: Approval) =>
  row.target_kind === 'engine_version' ? `판 승격 ${row.version_label ?? `${row.engine_version_id}번`}${isExample(row.engine_version_id ?? undefined) ? ' (예시)' : ''}` : isExample(row.case_id ?? undefined) ? '예시 조사의 승인' : `조사 건 ${row.case_id}번`

/** 되돌릴 수 없는 일의 승인(G4). 구상 원문은 보이지 않는다: 운영자도 남의 조사 건은 못 본다(FR-005). */
export default function Approvals() {
  const client = useQueryClient()
  const gate = useGate('G4', 'S0', [])
  const list = useQuery({ queryKey: ['ops', 'approvals'], queryFn: () => call(api.GET('/ops/approvals'))})
  const decide = useMutation({
    mutationFn: ({ id, decision }: { id: number; decision: 'approved' | 'rejected' }) =>
      call<unknown>(api.POST('/ops/approvals/{approval_id}', { params: { path: { approval_id: id } }, body: { decision } })),
    onSettled: () => client.invalidateQueries({ queryKey: ['ops'] }),
  })
  return (
    <section>
      <h1>승인 대기</h1>
      <p>{gate.message}</p>
      <ErrorNote error={decide.error} />
      <Loaded query={list}>
        {(rows) => {
          const waiting = rows.filter((row) => row.status === 'pending')
          const done = rows.filter((row) => row.status !== 'pending')
          return (
            <>
              {waiting.length === 0 && <p>기다리는 승인이 없습니다.</p>}
              {waiting.map((row) => {
                const run = (decision: 'approved' | 'rejected') => () => decide.mutate({ id: row.approval_id, decision })
                const locked = decide.isPending ? '처리하는 중' : null
                return (
                  <section className="approve" key={row.approval_id} aria-label={nameOf(row)}>
                    <div className="head"><span className="tag">승인 대기</span>{nameOf(row)}</div>
                    <dl>{row.requester && <><dt>의뢰한 사람</dt><dd>{row.requester}</dd></>}<dt>요청한 때</dt><dd>{dateTime(row.requested_at)}</dd></dl>
                    <div className="acts">
                      <ConfirmButton className="btn primary" warning="되돌릴 수 없는 일이 이어집니다." lockedReason={locked} onConfirm={run('approved')}>승인</ConfirmButton>
                      <ConfirmButton className="btn" warning="중단으로 끝나고 다시 열 수 없습니다." lockedReason={locked} onConfirm={run('rejected')}>거절</ConfirmButton>
                    </div>
                  </section>
                )
              })}
              {done.length > 0 && (
                <>
                  <h2>끝난 승인</h2>
                  <ul>{done.map((row) => <li key={row.approval_id}>{nameOf(row)}: {RESULT[row.status as keyof typeof RESULT]}</li>)}</ul>
                </>
              )}
            </>
          )
        }}
      </Loaded>
    </section>
  )
}
