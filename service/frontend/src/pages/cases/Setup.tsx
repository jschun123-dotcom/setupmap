import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Fragment, useEffect, useState, type ReactNode } from 'react'
import { Link, useNavigate, useParams, useSearchParams } from 'react-router'
import type { Setup as SetupData, SetupPart, Trial } from '../../api/types'
import { ApiError, api, call } from '../../api/client'
import ActionButton from '../../components/ActionButton'
import CaseFrame, { caseKey } from '../../components/cases'
import CopyLine from '../../components/CopyLine'
import EmptyValue from '../../components/EmptyValue'
import { useEnvCard } from '../../components/envCard'
import EvidenceChip from '../../components/EvidenceChip'
import GateBlock from '../../components/GateBlock'
import { useGate } from '../../components/gates'
import Loaded, { ErrorNote } from '../../components/Loaded'
import { saveFile } from '../../components/saveFile'
import { CandidateDrawer, useShelf } from '../../components/shelf'
import { dateTime } from '../../components/time'
import { GUEST_WHY, useGuest } from '../../components/guestMode'
import { ONLY_LOOK, useTour } from '../../components/tourMode'
import VersionBadge from '../../components/VersionBadge'

type Op = { op: 'include' | 'exclude' | 'add' | 'replace'; candidate_id: number; replace_with?: number }

const GRADES = { required: ['꼭 필요', 'must'], recommended: ['추천', 'rec'], optional: ['있으면 좋음', 'nice'] } as const
const FIXED = '고정된 셋업 판은 바꾸지 않습니다'
/** 받은 묶음의 README.md 에 할 일의 차례가 있다(m10_setups/guide.py) */
const TO_AI = '이 폴더의 README.md를 먼저 읽고, 거기 적힌 차례대로 해 줘. 되면 다음에 만들 것을 제안해 줘.'
const setupKey = (id: number) => ['setup', id]

function Scan({ scan }: { scan: SetupPart['scan'] }) {
  if (scan?.state === 'passed') return <span className="ck pass">통과</span>
  if (scan?.state === 'failed') return <><span className="ck fail">불통과</span><div className="hint">{scan.reason || '이유 자료 없음 - 확인 필요'}</div></>
  return <><span className="ck none">검사 전</span>{scan?.reason && scan.reason !== '검사 전' && <div className="hint">{scan.reason}</div>}</>
}

/** 부품을 같은 자리의 다른 후보로 바꾼다. */
function Replace({ caseId, part, used, onReplace }: { caseId: number; part: SetupPart; used: number[]; onReplace: (to: number) => void }) {
  const [open, setOpen] = useState(false)
  const shelf = useShelf(caseId, open)
  if (!open) return <ActionButton className="btn small" aria-label={`${part.name} 다른 후보로 바꾸기`} onClick={() => setOpen(true)}>다른 후보로 바꾸기</ActionButton>
  const slot = part.slot ?? shelf.data?.items?.find((item) => item.candidate_id === part.candidate_id)?.slot
  // 근거 없는 후보는 셋업에도 넣지 않는다(U1)
  const options = shelf.data?.items?.filter((item) => item.slot === slot && item.has_evidence && !used.includes(item.candidate_id!)) ?? []
  return (
    <div className="acts" role="group" aria-label={`${part.name} 대신 쓸 후보`}>
      {shelf.isPending && <span role="status">후보를 불러오는 중</span>}
      <ErrorNote error={shelf.error} />
      {shelf.data && options.length === 0 && <span>같은 자리에 근거 있는 다른 후보가 없습니다.</span>}
      {options.map((item) => <button key={item.candidate_id} type="button" className="btn small" onClick={() => { setOpen(false); onReplace(item.candidate_id!) }}>{item.name}</button>)}
      <button type="button" className="btn small quiet" onClick={() => setOpen(false)}>그만두기</button>
    </div>
  )
}

/** 서가의 근거 있는 후보를 더한다. 더한 부품은 검사를 통과해야 쓸 수 있다(FR-065). */
function Add({ caseId, used, onAdd }: { caseId: number; used: number[]; onAdd: (candidate: number) => void }) {
  const [open, setOpen] = useState(false)
  const shelf = useShelf(caseId, open)
  if (!open) return <ActionButton onClick={() => setOpen(true)}>부품 더하기</ActionButton>
  const options = shelf.data?.items?.filter((item) => item.has_evidence && !used.includes(item.candidate_id!)) ?? []
  return (
    <div className="acts" role="group" aria-label="더할 부품">
      {shelf.isPending && <span role="status">후보를 불러오는 중</span>}
      <ErrorNote error={shelf.error} />
      {shelf.data && options.length === 0 && <span>더할 수 있는 근거 있는 후보가 없습니다.</span>}
      {options.map((item) => <button key={item.candidate_id} type="button" className="btn small" onClick={() => { setOpen(false); onAdd(item.candidate_id!) }}>{item.name}</button>)}
      <button type="button" className="btn small quiet" onClick={() => setOpen(false)}>그만두기</button>
    </div>
  )
}

/** 갱신 제안(FR-067). 받아들이면 새 판이 고정되고 지금 판은 그대로 남는다. */
function Proposals({ caseId, setup }: { caseId: number; setup: SetupData }) {
  const client = useQueryClient()
  const navigate = useNavigate()
  const accept = useMutation({
    mutationFn: (proposal: number) => call(api.POST('/setups/{setup_id}/proposals/{proposal_id}/accept', { params: { path: { setup_id: setup.setup_id!, proposal_id: proposal } } })),
    onSuccess: (next) => { if (next.setup_id) void navigate(`/cases/${caseId}/setup/${next.setup_id}`) },
    onSettled: () => Promise.all([client.invalidateQueries({ queryKey: setupKey(setup.setup_id!) }), client.invalidateQueries({ queryKey: caseKey(caseId) })]),
  })
  const waiting = setup.proposals?.filter((each) => each.status === 'open') ?? []
  const gate = accept.error instanceof ApiError ? accept.error.gate : undefined
  return (
    <>
      {waiting.map((each) => (
        <section className="update" key={each.proposal_id} aria-label={`갱신 제안 ${each.proposal_id}`}>
          <span className="tag">바뀐 자리 {each.changes.length}</span>
          <h3>갱신 제안</h3>
          <p>{each.reason}</p>
          <dl className="diff">
            {each.changes.map((change, index) => (
              <Fragment key={index}><dt>{change.slot || '자리'}</dt><dd><del>{change.old_name}</del> → <ins>{change.new_name}</ins></dd></Fragment>
            ))}
          </dl>
          <ActionButton className="btn primary" needsEngine lockedReason={gate?.message ?? (accept.isPending ? '새 판을 만드는 중' : null)} onClick={() => accept.mutate(each.proposal_id)}>받아들이기</ActionButton>
          <p className="hint">새 판으로 고정하고, 지금 판은 그대로 남깁니다.</p>
        </section>
      ))}
      {gate && <GateBlock gate={{ ...gate, next_actions: [] }} locks={['받아들이기']} onAction={() => {}} />}
      <ErrorNote error={accept.error} />
    </>
  )
}

/** 세 층(결정 066): 아래부터 범용, 분야, 프로젝트. 고르지 않았지만 층에 함께 든 것과 그 까닭도 보인다. */
function Layers({ setup }: { setup: SetupData }) {
  if (!setup.layers?.length) return null
  const mine = (layer: string) => (setup.parts ?? []).filter((part) => part.included && part.layer?.layer === layer)
  return (
    <section aria-label="셋업의 층">
      <h2>셋업의 층</h2>
      <p className="hint">맨 아래 범용 위에 분야와 이 조사의 부품을 쌓습니다. 프로젝트 부품을 바꿔도 아래 두 층은 그대로 다시 씁니다.</p>
      <ol className="layers">
        {[...setup.layers].reverse().map((each) => (
          <li key={each.layer} className={`layer-${['general', 'project'].includes(each.layer) ? each.layer : 'domain'}`}>
            <b>{each.title}</b> <span className="hint">{each.explain}</span>
            <div>고른 부품: {mine(each.layer).map((part) => part.name).join(', ') || '없음'}</div>
            {each.also.length > 0 && (
              <details>
                <summary>함께 들어 있는 것 {each.also.length}</summary>
                <ul>{each.also.map((one) => <li key={one.name}><b>{one.name}</b> {one.does}. <span className="hint">{one.why}</span></li>)}</ul>
              </details>
            )}
          </li>
        ))}
      </ol>
    </section>
  )
}

/** 지금 선택과 내 도구로 새 셋업 판을 만든다. 달라진 것이 없는 초안이면 서버가 그 초안을 돌려준다. */
function Again({ caseId, setupId }: { caseId: number; setupId: number }) {
  const client = useQueryClient()
  const navigate = useNavigate()
  const create = useMutation({
    mutationFn: () => call(api.POST('/cases/{case_id}/setups', { params: { path: { case_id: caseId } }, body: {} })),
    onSuccess: (next) => {
      void client.invalidateQueries({ queryKey: caseKey(caseId) })
      if (next.setup_id !== setupId) void navigate(`/cases/${caseId}/setup/${next.setup_id}`)
    },
  })
  return (
    <div className="acts">
      <ActionButton className="btn small" needsEngine lockedReason={create.isPending ? '구성하는 중' : null} onClick={() => create.mutate()}>지금 내 도구로 다시 구성</ActionButton>
      <span role="status">{create.data?.setup_id === setupId && '바뀐 것이 없어 이 구성 그대로입니다.'}</span>
      <ErrorNote error={create.error} />
    </div>
  )
}

/** 구성이 지키는 조건 */
function EnvSummary({ children }: { children: ReactNode }) {
  const card = useEnvCard()
  const value = (text: string | null | undefined) => text || <EmptyValue kind="unset" />
  return (
    <section className="panel" aria-label="내 도구">
      <b>내 도구</b>{' '}
      {card.data === null && <EmptyValue kind="unset" />}
      {card.data && <span>언어 {value(card.data?.language)} · 프레임워크 {value(card.data?.framework)} · 쓰는 도구 {value(card.data?.dependencies)}</span>}{' '}
      <Link to="/env-card">내 도구 고치기</Link>
      <ErrorNote error={card.error} />
      {children}
    </section>
  )
}

const clock = (seconds: number) => `${Math.floor(seconds / 60)}분 ${String(seconds % 60).padStart(2, '0')}초`

/** 체험 패널(FR-063). 띄우기와 지우기는 작업 프로그램이 하므로 상태를 다시 묻는다. */
function TrialPanel({ trialId, onGone }: { trialId: number; onGone: () => void }) {
  const client = useQueryClient()
  const key = ['trial', trialId]
  const live = (status: Trial['status'] | undefined) => status === 'pending' || status === 'running'
  const trial = useQuery({
    queryKey: key,
    queryFn: () => call(api.GET('/trials/{trial_id}', { params: { path: { trial_id: trialId } } })),
    refetchInterval: ({ state }) => (!state.data || live(state.data.status) ? 2_000 : false),
  })
  const stop = useMutation({
    mutationFn: () => call<unknown>(api.DELETE('/trials/{trial_id}', { params: { path: { trial_id: trialId } } })),
    onSettled: () => client.invalidateQueries({ queryKey: key }),
  })
  const running = live(trial.data?.status)
  const [now, setNow] = useState(() => Date.now())
  useEffect(() => {
    if (!running) return
    const timer = setInterval(() => setNow(Date.now()), 1_000)
    return () => clearInterval(timer)
  }, [running])
  return (
    <section className="launch ready" aria-label="체험 실행">
      <h3>체험 실행</h3>
      <Loaded query={trial} missing={<p>없는 체험입니다. <button type="button" className="btn small" onClick={onGone}>닫기</button></p>}>
        {(data) => {
          const end = data.browser_opened_at ?? data.stopped_at
          const seconds = Math.max(0, Math.round(((end ? Date.parse(end) : now) - Date.parse(data.requested_at)) / 1000))
          return (
            <>
              <p role="status">{{ pending: data.view_ready ? '화면이 준비됨' : '띄우는 중', running: '떠 있음', stopped: '끝남', blocked_resource: '자원이 모자라 띄우지 못함', blocked_vuln: '검사를 통과하지 못해 띄우지 않음' }[data.status]}</p>
              <p>경과 <b className="num" data-testid="경과">{clock(seconds)}</b> · 목표 1분</p>
              {running && data.expires_at && <p>{dateTime(data.expires_at)}에 저절로 끝납니다.</p>}
              {running && data.view_ready && (
                <p><a className="btn" href={`/api/v1/trials/${trialId}/view`} target="_blank" rel="noopener noreferrer">열어 보기</a> 예제가 만든 화면이 새 창에 열립니다. 결과 글은 끝낸 뒤에 나옵니다.</p>
              )}
              {data.result && <><p><b>{data.checked === 'example' ? '첫 작업 예제 결과' : '설치 확인'}</b></p><pre className="told">{data.result}</pre></>}
              {data.status === 'stopped' && (
                <p>{data.residual_count === 0 ? '남은 실행 자원이 없음을 확인했습니다.' : typeof data.residual_count === 'number' ? `남은 실행 자원 ${data.residual_count}개` : '남은 자원을 확인하는 중입니다.'}</p>
              )}
              {running && <ActionButton lockedReason={stop.isPending || stop.isSuccess ? '끝내는 중' : null} onClick={() => stop.mutate()}>끝내기</ActionButton>}
              {!running && <button type="button" className="btn small" onClick={onGone}>체험 닫기</button>}
              <ErrorNote error={stop.error} />
            </>
          )
        }}
      </Loaded>
    </section>
  )
}

function Preview({ caseId, setup }: { caseId: number; setup: SetupData }) {
  const client = useQueryClient()
  const id = setup.setup_id!
  const [params, setParams] = useSearchParams()
  const trialId = Number(params.get('trial')) || undefined
  const showTrial = (next?: number) => setParams(next ? { trial: String(next) } : {}, { replace: true })
  const [open, setOpen] = useState<SetupPart>()
  const parts = setup.parts ?? []
  const refresh = () => Promise.all([client.invalidateQueries({ queryKey: setupKey(id) }), client.invalidateQueries({ queryKey: caseKey(caseId) })])

  const edit = useMutation({
    scope: { id: `setup-${id}` },
    mutationFn: (ops: Op[]) => call<unknown>(api.PATCH('/setups/{setup_id}', { params: { path: { setup_id: id } }, body: { ops } })),
    onSettled: refresh,
  })
  const trial = useMutation({
    mutationFn: async () => (await call<unknown>(api.POST('/setups/{setup_id}/trials', { params: { path: { setup_id: id } } }))) as { trial_id: number },
    onSuccess: ({ trial_id }) => showTrial(trial_id),
    onError: refresh, // 막혔으면 어느 부품 때문인지 최신 검사 결과를 다시 받는다
  })
  const download = useMutation({
    mutationFn: () => call(api.POST('/setups/{setup_id}/download', { params: { path: { setup_id: id } }, parseAs: 'blob' })) as Promise<unknown> as Promise<Blob>,
    onSuccess: (blob) => {
      saveFile(blob, `fogmap-setup-${id}.zip`)
    },
    onSettled: refresh,
  })

  const tour = useTour()
  const guest = useGuest()
  const fixed = setup.status !== undefined && setup.status !== 'draft'
  const included = parts.filter((part) => part.included)
  const failed = included.filter((part) => part.scan?.state === 'failed')
  const waiting = included.filter((part) => part.scan?.state !== 'passed' && part.scan?.state !== 'failed')
  const g5 = useGate('G5', 'S5', [])
  const gateOf = (error: unknown) => (error instanceof ApiError ? error.gate : undefined)
  const refused = [gateOf(trial.error), gateOf(download.error)]
  // 부품을 고치면 앞선 거절은 옛말이 된다. 서버가 다시 준 셋업의 상태를 따른다
  const blocked5 = failed.length > 0 || waiting.length > 0 ? (setup.gate_g5 ?? refused.find((gate) => gate?.gate_id === 'G5') ?? g5) : (setup.gate_g5 ?? undefined)
  const g6 = refused.find((gate) => gate?.gate_id === 'G6')
  const lock5 = blocked5?.message ?? (edit.isPending ? '바꾸는 중' : included.length === 0 ? '넣은 부품이 없습니다' : setup.no_tool?.blocks ? '설치할 도구가 없습니다' : null)
  const change = (ops: Op[]) => {
    trial.reset()
    download.reset()
    edit.mutate(ops)
  }

  return (
    <>
      <div className="acts">
        {fixed && typeof setup.version_no === 'number' ? <VersionBadge label="셋업 판" version={setup.version_no} state={setup.status === 'superseded' ? 'old' : 'current'} /> : <span className="hint">아직 확정하지 않은 구성입니다. 내려받을 때 확정됩니다.</span>}
      </div>
      {setup.no_tool && (
        <section className="panel" role={setup.no_tool.blocks ? 'alert' : 'status'} aria-label="설치할 도구 없음">
          <b>{setup.no_tool.message}</b>
          <p>{setup.no_tool.slot} 자리를 더 찾아보면 설치할 수 있는 도구가 나올 수 있습니다. 서가에서 다른 것을 골라도 됩니다.</p>
          <div className="acts">
            <Link className="btn primary" to={`/cases/${caseId}/extra?place=${encodeURIComponent(`${setup.no_tool.slot}: 설치해서 쓸 수 있는 것`)}`}>이 자리를 더 찾아보기</Link>
            <Link className="btn" to={`/cases/${caseId}/shelf`}>서가에서 고르기</Link>
          </div>
        </section>
      )}
      <Proposals caseId={caseId} setup={setup} />
      <EnvSummary><Again caseId={caseId} setupId={id} /></EnvSummary>
      <h2>구성 미리보기</h2>
      <p className="hint">{fixed ? FIXED : '추천한 부품이 미리 들어 있습니다. 빼거나 같은 자리의 다른 후보로 바꿀 수 있습니다.'}</p>
      <table className="parts">
        <thead><tr><th scope="col">넣기</th><th scope="col">부품</th><th scope="col">등급</th><th scope="col">근거</th><th scope="col">건강도</th><th scope="col">점수(건강도 넣음 / 뺌)</th><th scope="col">띄워 보기 검사</th>{!fixed && <th scope="col">바꾸기</th>}</tr></thead>
        <tbody>
          {parts.map((part) => {
            const [grade, look] = GRADES[part.grade ?? 'optional']
            const candidate = part.candidate_id!
            return (
              <tr key={candidate} data-candidate={candidate} className={!part.included ? 'out' : part.scan?.state === 'failed' ? 'fail' : undefined}>
                <td><input type="checkbox" aria-label={`${part.name} 넣기`} checked={!!part.included} aria-disabled={fixed || tour || undefined} title={tour ? ONLY_LOOK : fixed ? FIXED : undefined}
                  onChange={() => { if (!fixed && !tour) change([{ op: part.included ? 'exclude' : 'include', candidate_id: candidate }]) }} /></td>
                <td className="part"><b>{part.name}</b>{part.installable === false && <div className="hint">설치하는 것이 아님</div>}{part.layer && <div className="hint"><span className="layer-tag">{part.layer.title}</span> {part.layer.why}</div>}{part.conflict_warning && <div className="hold" role="note">부딪침 경고: {part.conflict_warning}</div>}</td>
                <td><span className={`tier ${look}`}>{grade}</span></td>
                <td data-label="근거">{part.badge_text || <EmptyValue kind="unset" />} <EvidenceChip state="ok" name={part.name ?? ''} open={open?.candidate_id === candidate} onOpen={() => setOpen(part)} /></td>
                <td className="num" data-label="건강도">{part.health ?? <EmptyValue kind="unset" />}</td>
                <td className="num" data-label="점수(건강도 넣음 / 뺌)">{typeof part.score_without_health !== 'number' ? <EmptyValue kind="unset" /> : <>{part.score_with_health ?? <EmptyValue kind="unset" />} / {part.score_without_health}</>}</td>
                <td data-label="띄워 보기 검사"><Scan scan={part.scan} /></td>
                {!fixed && <td><Replace caseId={caseId} part={part} used={included.map((each) => each.candidate_id!)} onReplace={(to) => change([{ op: 'replace', candidate_id: candidate, replace_with: to }])} /></td>}
              </tr>
            )
          })}
        </tbody>
      </table>
      {!fixed && <div style={{ marginTop: 'var(--s-3)' }}><Add caseId={caseId} used={parts.map((each) => each.candidate_id!)} onAdd={(candidate) => change([{ op: 'add', candidate_id: candidate }])} /></div>}
      <Layers setup={setup} />
      {trialId && !fixed && <p className="hint">체험 중에 바꾼 부품은 검사를 통과한 뒤 체험에 반영됩니다.</p>}
      <ErrorNote error={edit.error} />

      {blocked5 && (
        // 취약점은 우회가 없다. 서버가 다른 길을 줘도 빼기와 바꾸기만 둔다(FR-062)
        <GateBlock gate={{ ...blocked5, next_actions: [] }} locks={['체험 실행', '도커 컴포즈 내려받기']} onAction={() => {}}>
          <ul>
            {failed.map((part) => (
              <li key={part.candidate_id}>
                {part.name}: {part.scan?.reason || '검사 불통과'}{' '}
                {!fixed && <ActionButton className="btn small" aria-label={`${part.name} 이 부품 빼기`} onClick={() => change([{ op: 'exclude', candidate_id: part.candidate_id! }])}>이 부품 빼기</ActionButton>}
              </li>
            ))}
            {waiting.map((part) => <li key={part.candidate_id}>{part.name}: 검사를 기다리는 중</li>)}
          </ul>
          {failed.length > 0 && <p className="hint">표의 [다른 후보로 바꾸기]로도 풀 수 있습니다.</p>}
        </GateBlock>
      )}
      {g6 && !blocked5 && (
        <GateBlock gate={{ ...g6, next_actions: [{ action: '도커 컴포즈 내려받기', kind: 'bypass' }] }} locks={['체험 실행']} onAction={() => download.mutate()} />
      )}
      <ErrorNote error={trial.error} />
      <ErrorNote error={download.error} />
      <div className="launch" style={{ marginTop: 'var(--s-4)' }}>
        <div className="row">
          <ActionButton className="btn trial" needsEngine lockedReason={guest ? GUEST_WHY.trial : lock5 ?? g6?.message ?? (trialId ? '이미 띄운 체험이 있습니다' : trial.isPending ? '요청하는 중' : null)} onClick={() => trial.mutate()}>체험 실행</ActionButton>
          {!g6 && <ActionButton className="btn" needsEngine lockedReason={lock5 ?? (download.isPending ? '파일을 만드는 중' : null)} onClick={() => download.mutate()}>도커 컴포즈 내려받기</ActionButton>}
          {g6 && blocked5 && <span>{g6.message}</span>}
        </div>
        <p className="hint">{fixed ? '고정된 판이라 다시 받아도 같은 파일입니다.' : '내려받으면 이 구성이 셋업 판으로 고정됩니다.'} 받은 묶음의 README.md 에 먼저 할 것과 부품마다 고른 이유가 있습니다.</p>
        <CopyLine name="받은 폴더에서 쓰던 AI를 열고 붙여 넣기" button="AI에게 할 말 복사" text={TO_AI} />
        {!fixed && <p className="hint">고른 이유, 출처, 버린 것과 까닭은 고른_이유.md 로 함께 들어갑니다. <Link to={`/cases/${caseId}/shelf?tab=reasons`}>고른 이유 보고 고치기</Link></p>}
        <p className="hint">체험 실행은 부품이 모두 깔리고 불러와지는지 확인합니다. 첫 작업 예제를 만들었으면 받은 묶음에 함께 들어 있습니다.</p>
      </div>
      {trialId && <TrialPanel key={trialId} trialId={trialId} onGone={() => showTrial()} />}
      {open && (
        <CandidateDrawer key={open.candidate_id} caseId={caseId} candidate={{ candidate_id: open.candidate_id!, name: open.name ?? '', badge: 'verified', selected: true }} onClose={() => setOpen(undefined)}>
          <div className="k">띄워 보기 검사</div>
          <div><Scan scan={open.scan} /></div>
        </CandidateDrawer>
      )}
    </>
  )
}

/** 셋업과 체험(S5). */
export default function Setup() {
  const sid = Number(useParams().sid)
  const setup = useQuery({
    queryKey: setupKey(sid),
    queryFn: async () => await call(api.GET('/setups/{setup_id}', { params: { path: { setup_id: sid } } })),
    // 새 부품의 검사는 뒤에서 돈다. 기다리는 부품이 있을 때만 다시 묻는다
    refetchInterval: ({ state }) => (state.data?.parts?.some((part) => part.included && part.scan?.state === 'pending') ? 3_000 : false),
  })
  return (
    <CaseFrame step="setup" title="셋업">
      {(_, id) => <Loaded query={setup} missing={<p>셋업을 찾을 수 없습니다. <Link to={`/cases/${id}/shelf`}>서가로 돌아가기</Link></p>}>{(data) => <Preview key={sid} caseId={id} setup={data} />}</Loaded>}
    </CaseFrame>
  )
}
