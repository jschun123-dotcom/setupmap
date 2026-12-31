import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Link } from 'react-router'
import { api, call } from '../../api/client'
import ActionButton from '../../components/ActionButton'
import CaseFrame, { caseKey, isRunning } from '../../components/cases'
import EmptyValue from '../../components/EmptyValue'
import Found from '../../components/Found'
import { gateAnchor } from '../../components/GateBlock'
import Known from '../../components/Known'
import { TourLink } from '../../components/tour'
import { ErrorNote } from '../../components/Loaded'
import TrainingConsent from '../../components/TrainingConsent'

const ANSWERS = [['use', '쓸모 있음'], ['irrelevant', '무관'], ['unknown', '모름']] as const

/** 확신이 낮은 후보만 묻는다(FR-019). 답하지 않아도 조사는 이어진다. */
function Questions({ id, running }: { id: number; running: boolean }) {
  const client = useQueryClient()
  const key = [...caseKey(id), 'questions']
  const list = useQuery({
    queryKey: key, retry: false, refetchInterval: running ? 10_000 : false,
    queryFn: () => call(api.GET('/cases/{case_id}/questions', { params: { path: { case_id: id } } })),
  })
  const answer = useMutation({
    mutationFn: ({ candidate, value }: { candidate: number; value: (typeof ANSWERS)[number][0] }) =>
      call<unknown>(api.POST('/cases/{case_id}/questions/{candidate_id}', { params: { path: { case_id: id, candidate_id: candidate } }, body: { answer: value } })),
    onSettled: () => client.invalidateQueries({ queryKey: key }),
  })
  if (!list.data?.length) return null
  return (
    <section aria-label="확신이 낮은 후보">
      <h2>확신이 낮은 후보 {list.data.length}</h2>
      <p className="hint">판정이 애매한 것만 묻습니다. 답하지 않아도 조사는 이어집니다.</p>
      {list.data.map((each) => (
        <div className="clarify" key={each.candidate_id} role="group" aria-label={each.name}>
          <div className="q">{each.name}</div>
          {each.purpose && <div className="imp">{each.purpose}</div>}
          <div className="opts">
            {ANSWERS.map(([value, text]) => <ActionButton key={value} className="btn small" lockedReason={answer.isPending ? '보내는 중' : null} onClick={() => answer.mutate({ candidate: each.candidate_id, value })}>{text}</ActionButton>)}
          </div>
        </div>
      ))}
      <TrainingConsent id={id} always />
      <ErrorNote error={answer.error} />
    </section>
  )
}

/** 조사 진행(S1). 상태와 수는 도는 동안 저절로 다시 받는다(useCase). */
export default function Progress() {
  return (
    <CaseFrame step="research" title="조사 진행">
      {({ status, progress }, id) => {
        const waiting = status === 'scope_pending' || status === 'extra_scope_pending'
        const count = (value: number | undefined) => value ?? <EmptyValue kind={isRunning(status) ? 'pending' : 'unset'} />
        return (
          <>
            <div role="status">
              {isRunning(status) && <p>조사하는 중입니다. 이 화면을 닫아도 조사는 이어지고, 끝나면 여기에 [서가 열기]가 나옵니다. 나온 것부터 아래에 쌓입니다.</p>}
              {status === 'aborted' && <p>이 조사 건은 중단되었습니다. 다시 하려면 <TourLink className="plainlink" to="/">새 조사</TourLink>로 시작해 주세요.</p>}
              {waiting && <p>아직 조사를 시작하지 않았습니다. <Link to={`/cases/${id}/${status === 'scope_pending' ? 'scope' : 'extra'}`}>범위안을 확인</Link>해 주세요.</p>}
              {!waiting && !isRunning(status) && status !== 'aborted' && (
                <div className="launch ready"><p><b>조사가 끝났습니다.</b> {progress?.collected === 0 && <>모은 것이 없습니다. 못 본 곳의 이유를 보고 <Link to={`/cases/${id}/extra`}>볼 곳을 더해</Link> 보세요.</>}</p><Link className="btn go" to={`/cases/${id}/shelf`}>서가 열기</Link></div>
              )}
            </div>
            <Found id={id} status={status}>
              <div className="tally" style={{ gridTemplateColumns: 'repeat(2, minmax(0, 1fr))' }}>
                <div><div className="k">모은 수</div><div className="v" data-testid="모은 수">{count(progress?.collected)}</div></div>
                <div id={gateAnchor('G3')}>
                  <div className="k">못 본 곳</div><div className="v" data-testid="못 본 곳">{count(progress?.unseen)}</div>
                  {!!progress?.unseen && <div className="x"><Link to={`/cases/${id}/shelf?tab=proof`}>어디인지와 이유 보기</Link></div>}
                </div>
              </div>
            </Found>
            {!waiting && status !== 'aborted' && <Questions id={id} running={isRunning(status)} />}
            {!waiting && status !== 'aborted' && <Known id={id} status={status} />}
            {!waiting && status !== 'aborted' && <p><Link to={`/cases/${id}/method`}>방법론 추천 보기</Link></p>}
            {!waiting && status !== 'aborted' && <p><Link to={`/cases/${id}/shelf?tab=map`}>지도에서 보기</Link></p>}
          </>
        )
      }}
    </CaseFrame>
  )
}
