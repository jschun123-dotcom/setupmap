import { useMutation, useQuery } from '@tanstack/react-query'
import type { ReactNode } from 'react'
import { Link } from 'react-router'
import { api, call } from '../../api/client'
import type { components } from '../../api/schema'
import ActionButton from '../../components/ActionButton'
import { caseKey, useCaseId } from '../../components/cases'
import ComparedWith from '../../components/ComparedWith'
import EmptyValue from '../../components/EmptyValue'
import { useGate } from '../../components/gates'
import Loaded, { ErrorNote } from '../../components/Loaded'
import Missed from '../../components/Missed'
import PatentLinks from '../../components/PatentLinks'

type ProofData = components['schemas']['Proof']

export const useProof = (id: number) =>
  useQuery({ queryKey: [...caseKey(id), 'proof'], queryFn: () => call(api.GET('/cases/{case_id}/proof', { params: { path: { case_id: id } } })) })

function Cell({ name, hint, children }: { name: string; hint: string; children: ReactNode }) {
  return <div><div className="k">{name}</div><div className="v" data-testid={name}>{children}</div><div className="x">{hint}</div></div>
}
const number = (value: number | undefined) => value ?? <EmptyValue kind="unset" />

/** 숫자 증명(FR-039). 세거나 계산하지 않고 묶음 판에 고정된 값을 그대로 보인다. */
function Numbers({ proof }: { proof: ProofData }) {
  const { estimate } = proof
  const estimated = estimate?.status === 'estimated' && typeof estimate.value === 'number'
  return (
    <>
      <div className="tally four">
        <Cell name="본 수" hint="정한 범위 안에서 열어 본 것">{number(proof.seen)}</Cell>
        <Cell name="다른 목록과 겹침" hint="본 것 가운데 견준 목록에도 있는 것">{number(proof.overlap)}</Cell>
        <Cell name="어느 목록에도 없는 곳" hint="본 것 가운데 견준 목록에는 없는 것">{number(proof.outside)}</Cell>
        <Cell name="못 찾았을 수 추정" hint={`우리 조사와 다른 목록이 함께 찾은 수 ${proof.common_found ?? '자료 없음'}`}>
          {estimated ? <>약 {estimate.value} <small>범위 {estimate.low}~{estimate.high}</small></>
            : estimate?.status === 'not_estimable' ? <span className="cant">추정 불가</span> : <EmptyValue kind="unset" />}
        </Cell>
      </div>
      {/* 한계 문구는 접지 않는다 */}
      {estimate?.status === 'not_estimable' && <p>{proof.route_b === 0 ? '견줄 다른 목록이 없어 추정하지 않았습니다.' : '우리 조사와 다른 목록이 함께 찾은 것이 없어 추정하지 않았습니다.'}</p>}
      <p>{!estimate?.optimistic_note?.includes('낙관적일 수 있음') && <b>낙관적일 수 있음 </b>}{estimate?.optimistic_note}</p>
      <ComparedWith asked={proof.compared_with} />
      <p>{estimate?.limit_note || '두 경로가 서로 기대면 적게 나올 수 있습니다.'}</p>
      <Missed of={proof.missed} />
    </>
  )
}

/** 못 본 곳 한 줄(FR-045). 막힘을 직접 푸는 단추는 없고, 수집기에 요청하거나 볼 곳으로 다시 정한다. */
function UnseenRow({ id, place }: { id: number; place: NonNullable<ProofData['unseen']>[number] }) {
  const g3 = useGate('G3', 'S2', [])
  const reason = place.reason ? `수집하지 않음 - ${place.reason}` : g3.message
  const ask = useMutation({
    mutationFn: () => call<unknown>(api.POST('/unseen/{event_id}/recrawl-request', { params: { path: { event_id: place.event_id! } } })),
  })
  return (
    <li>
      {place.site} <span className="r">{reason}</span>
      <div className="acts">
        <ActionButton className="btn small" aria-label={`${place.site} 원문 열기`} lockedReason={reason}>열기</ActionButton>
        {ask.isSuccess ? <span role="status">요청 보냄. 푸는 쪽: {g3.release_subject}</span> : (
          <ActionButton className="btn small" aria-label={`${place.site} 재수집 요청`} needsEngine lockedReason={ask.isPending ? '보내는 중' : null} onClick={() => ask.mutate()}>재수집 요청</ActionButton>
        )}
        <Link className="btn small" aria-label={`${place.site} 다시 볼 곳으로 지정`} to={`/cases/${id}/extra?place=${encodeURIComponent(place.site ?? '')}`}>다시 볼 곳으로 지정</Link>
      </div>
      <ErrorNote error={ask.error} />
    </li>
  )
}

function Unseen({ id, proof }: { id: number; proof: ProofData }) {
  const unseen = proof.unseen ?? []
  const named = proof.name_only
  return (
    <section aria-label="못 본 곳">
      <h2>못 본 곳과 이유</h2>
      {unseen.length === 0 ? <p>막혀서 못 본 곳이 없습니다.</p> : (
        <ul className="unseen">{unseen.map((each) => <UnseenRow key={each.event_id} id={id} place={each} />)}</ul>
      )}
      {named && (
        <details>
          <summary>이름만 아는 곳 {named.count}</summary>
          <p className="hint">범위안에 이름만 있고 주소가 없는 곳입니다. 위 숫자와 못 본 곳에는 더하지 않았습니다.</p>
          <ul className="unseen">{named.places.map((each, index) => <li key={index}>{each.site_name} <span className="r">{each.reason}</span></li>)}</ul>
        </details>
      )}
    </section>
  )
}

export default function Proof() {
  const id = useCaseId()
  const proof = useProof(id)
  return (
    <section>
      <h2>숫자 증명</h2>
      <Loaded query={proof} missing={<p>조사가 끝나 묶음이 만들어지면 나옵니다.</p>}>
        {(data) => <>{data.seen === undefined ? <p>조사가 끝나 묶음이 만들어지면 숫자가 나옵니다.</p> : <Numbers proof={data} />}<Unseen id={id} proof={data} /></>}
      </Loaded>
      <PatentLinks />
    </section>
  )
}
