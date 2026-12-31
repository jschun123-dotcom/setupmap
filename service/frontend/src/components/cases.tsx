import { useQuery } from '@tanstack/react-query'
import type { ReactNode } from 'react'
import { Link, useParams } from 'react-router'
import type { CaseDetail } from '../api/types'
import { api, call } from '../api/client'
import type { components } from '../api/schema'
import { isExample, readTitle } from './examples'
import Loaded from './Loaded'
import ModelNote from './ModelNote'
import ProgressRail, { type RailStep } from './ProgressRail'
import Spent from './Spent'

type Status = NonNullable<CaseDetail['status']>

/** 조사 건 상태의 화면 글자. 목록과 상세가 같은 말을 쓴다(FR-010). */
export const CASE_STATUS: Record<Status, string> = {
  scope_pending: '범위안 확인 대기', researching: '조사 중', shelf: '서가 열람', extra_scope_pending: '추가 범위 확인 대기',
  extra_researching: '추가 조사 중', selected: '선택 확정', setup: '셋업', aborted: '중단',
}
export const statusText = (status: string | undefined) => CASE_STATUS[status as Status] ?? status ?? ''
export const isRunning = (status: string | undefined) => status === 'researching' || status === 'extra_researching'

/** 지금 막힌 게이트. 계약의 상세에는 없는 칸이라, 서버가 주지 않으면 상태로 안다. G4 가 G1 보다 먼저다. */
function blockedGates(detail: CaseDetail): string[] {
  if (detail.blocked_gates) return detail.blocked_gates
  if (detail.awaiting_operator) return ['G4']
  return detail.status === 'scope_pending' || detail.status === 'extra_scope_pending' ? ['G1'] : []
}

export const caseKey = (id: number) => ['case', id]
export function useCase(id: number) {
  return useQuery({
    queryKey: caseKey(id),
    queryFn: async () => await call(api.GET('/cases/{case_id}', { params: { path: { case_id: id } } })),
    // 조사와 운영자 승인은 다른 곳에서 진행된다. 기다리는 동안만 다시 묻는다
    refetchInterval: ({ state }) => (isRunning(state.data?.status) || state.data?.awaiting_operator ? 5_000 : false),
  })
}
export const useCaseId = () => Number(useParams().id)

export type ScopePlan = components['schemas']['ScopePlan']
export const scopeKey = (id: number) => ['case', id, 'scope']
export const useScope = (id: number, enabled = true) =>
  useQuery({
    queryKey: scopeKey(id),
    queryFn: () => call(api.GET('/cases/{case_id}/scope', { params: { path: { case_id: id } } })),
    enabled,
  })

export const Missing = () => <><h1>조사 건을 찾을 수 없습니다</h1><p>지워졌거나 다른 사람의 조사입니다. <Link to="/cases">내 조사로</Link></p></>

/** 번호, 상태, 진행 레일 */
export function CaseHead({ id, detail, step }: { id: number; detail: CaseDetail; step?: RailStep }) {
  return (
    <>
      {detail.title && <p style={{ margin: 0 }}><b>{readTitle(detail.title).name}</b></p>}
      <p className="hint">{isExample(id) ? <span className="reuse">예시</span> : `조사 ${id}번`} · {statusText(detail.status)}{!!detail.usage?.calls && <> · <Spent usage={detail.usage} /></>}</p>
      <ProgressRail caseId={id} rail={detail.rail ?? {}} current={step} blockedGates={blockedGates(detail)} extraPending={detail.status === 'extra_scope_pending'} setupId={detail.setup_id ?? undefined} />
      <ModelNote id={id} usage={detail.usage} />
    </>
  )
}

/** 조사 건 화면의 공통 틀. 없는 건과 남의 건은 같은 말로 알린다. */
export default function CaseFrame({ step, title, children }: {
  step?: RailStep
  title: string
  children: (detail: CaseDetail, id: number) => ReactNode
}) {
  const id = useCaseId()
  const query = useCase(id)
  return (
    <Loaded query={query} missing={<Missing />}>
      {(detail) => (
        <>
          <CaseHead id={id} detail={detail} step={step} />
          <h1>{title}</h1>
          {children(detail, id)}
        </>
      )}
    </Loaded>
  )
}
