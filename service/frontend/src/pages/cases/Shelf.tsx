import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useRef, useState, type ComponentType, type KeyboardEvent } from 'react'
import { Link, useNavigate, useSearchParams } from 'react-router'
import type { CaseDetail, Shelf as ShelfData, ShelfItem } from '../../api/types'
import { ApiError, api, call } from '../../api/client'
import { BRAND_GA } from '../../brand'
import ActionButton from '../../components/ActionButton'
import Answer from '../../components/Answer'
import { CaseHead, caseKey, isRunning, Missing, useCase, useCaseId, useScope } from '../../components/cases'
import ConfidenceBadge from '../../components/ConfidenceBadge'
import EvidenceChip from '../../components/EvidenceChip'
import Flow from '../../components/Flow'
import GlossBar, { Gloss } from '../../components/Gloss'
import GateBlock from '../../components/GateBlock'
import { useGate } from '../../components/gates'
import LevelBar, { Load } from '../../components/Level'
import Known from '../../components/Known'
import Loaded, { ErrorNote } from '../../components/Loaded'
import { saveFile } from '../../components/saveFile'
import { READ_ONLY, useSelection } from '../../components/selection'
import { bySlot, CandidateDrawer, shelfKey, useShelf } from '../../components/shelf'
import { levelName } from '../../components/levels'
import Split from '../../components/Split'
import { slotsOf, STAGES, stageName } from '../../components/stages'
import TrainingConsent from '../../components/TrainingConsent'
import VersionBadge from '../../components/VersionBadge'
import UsedBy from '../../components/UsedBy'
import FogMap from './FogMap'
import Proof from './Proof'
import Reasons from './Reasons'

/** 확정 뒤 셋업으로. 이미 만든 셋업이 있으면 그것을 연다(FR-044). */
function ToSetup({ id, detail }: { id: number; detail: CaseDetail }) {
  const navigate = useNavigate()
  const client = useQueryClient()
  const create = useMutation({
    mutationFn: () => call(api.POST('/cases/{case_id}/setups', { params: { path: { case_id: id } }, body: {} })),
    onSuccess: (setup) => {
      void client.invalidateQueries({ queryKey: caseKey(id) })
      void navigate(`/cases/${id}/setup/${setup.setup_id}`)
    },
  })
  // 볼 곳을 더해 다시 확정했으면 setup_id 는 옛 선택의 셋업이다. 그때는 새로 구성한다
  if (detail.status === 'setup' && detail.setup_id) return <Link className="btn go" to={`/cases/${id}/setup/${detail.setup_id}`}>셋업 보기</Link>
  return (
    <>
      <ActionButton className="btn go" needsEngine lockedReason={create.isPending ? '구성하는 중' : null} onClick={() => create.mutate()}>셋업 구성</ActionButton>
      <ErrorNote error={create.error} />
    </>
  )
}

/** 조사 결과를 설계 도구(DDBM 캔버스, speckit)에 넣는 파일로 받는다. 고르기 저장과 같은 줄(line)에 세워, 방금 고른 것까지 담긴다. */
function ToDesign({ id, line, lockedReason }: { id: number; line: { id: string }; lockedReason: string | null }) {
  const get = useMutation({
    scope: line,
    mutationFn: () => call(api.GET('/cases/{case_id}/handoff', { params: { path: { case_id: id } }, parseAs: 'blob' })) as Promise<unknown> as Promise<Blob>,
    onSuccess: (blob) => saveFile(blob, `design-${id}.zip`),
  })
  return (
    <section className="panel" aria-label="설계로 이어 가기">
      <b>설계로 이어 가기</b>
      <p>고른 것과 이유를 설계 도구에 바로 넣을 수 있는 파일 넷으로 받습니다. 조사에 없는 칸은 지어내지 않고 '자료 없음'으로 남깁니다.</p>
      <ul className="hint">
        <li>캔버스 열두 칸: DDBM 캔버스와 speckit 명세에 붙여 넣는 글</li>
        <li>반영 지침: 설계하는 동안 AI가 함께 읽을, 지킬 것과 쓰지 않을 것</li>
        <li>고른 것: 하나마다 결정, 이유, 견준 대안</li>
        <li>같은 내용을 프로그램이 읽는 파일(json)</li>
      </ul>
      <ActionButton className="btn" lockedReason={lockedReason ?? (get.isPending ? '파일을 만드는 중' : null)} onClick={() => get.mutate()}>설계 파일 내려받기</ActionButton>
      <ErrorNote error={get.error} />
    </section>
  )
}

const VIEWS = [['all', '모두'], ['general', '범용'], ['domain', '분야 고유']] as const

/** 표본 확인(FR-042). 표본 수를 정하지 않았으면 칸을 숨긴다. 비었다는 것은 정할 수 있는 운영자의 설정 화면에 보인다. */
function Samples({ id, shelf }: { id: number; shelf: ShelfData }) {
  const [answered, setAnswered] = useState<Record<number, 'correct' | 'incorrect'>>({})
  const answer = useMutation({
    mutationFn: ({ candidate, value }: { candidate: number; value: 'correct' | 'incorrect' }) =>
      call<unknown>(api.POST('/cases/{case_id}/samples/{candidate_id}', { params: { path: { case_id: id, candidate_id: candidate } }, body: { answer: value } })),
    onSuccess: (_, { candidate, value }) => setAnswered((all) => ({ ...all, [candidate]: value })),
  })
  if (!shelf.sample_size) return null
  const samples = shelf.items?.filter((item) => item.is_sample) ?? []
  if (samples.length === 0) return null
  return (
    <section className="panel" aria-label="표본 확인">
      <h2 style={{ marginTop: 0 }}>표본 확인 {samples.length}</h2>
      <p>{BRAND_GA} 고른 표본입니다. 상태와 이유가 맞는지 봐 주세요.</p>
      <ul>
        {samples.map((item) => {
          const candidate = item.candidate_id!
          const said = answered[candidate] ?? item.sample_answer
          return (
            <li key={candidate}>{item.name} · {item.selected ? '고름' : '탈락'} · {item.reason}{' '}
              {said ? <b>답함: {said === 'correct' ? '맞음' : '아님'}</b> : ([['correct', '맞음'], ['incorrect', '아님']] as const).map(([value, text]) => (
                <ActionButton key={value} className="btn small" aria-label={`${item.name} ${text}`} lockedReason={answer.isPending ? '보내는 중' : null} onClick={() => answer.mutate({ candidate, value })}>{text}</ActionButton>
              ))}
            </li>
          )
        })}
      </ul>
      <ErrorNote error={answer.error} />
    </section>
  )
}

const anchor = (slot: string) => `slot-${slot}`

/** 결과 목차: 목표에서 내놓기까지 흐름 차례로, 단계마다 어느 자리에 무엇이 몇 개 나왔나(W29). */
function Contents({ groups }: { groups: ReturnType<typeof bySlot> }) {
  if (!groups.some(([, items]) => items[0]?.flow_stage)) return null
  return (
    <nav aria-label="결과 목차">
      <ol className="contents">
        {STAGES.map(([stage, name]) => {
          const here = groups.filter(([, items]) => items[0]?.flow_stage === stage)
          return (
            <li key={stage} className={here.length ? undefined : 'nothing'}>
              <b>{name}</b>
              {here.length === 0 && <span>나온 것 없음</span>}
              {here.map(([slot, items]) => (
                <a key={slot} href={`#${encodeURIComponent(anchor(slot))}`}>{slot} <span className="num">고름 {items.filter((item) => item.selected).length} / {items.length}</span></a>
              ))}
            </li>
          )
        })}
      </ol>
    </nav>
  )
}

/** 고른 것이 없는 자리와 까닭. 빈 자리가 말없이 사라지면 빠뜨린 것인지 필요 없는 것인지 알 수 없다. */
function Gaps({ id, shelf, picked }: { id: number; shelf: ShelfData; picked: ReadonlySet<number> }) {
  const navigate = useNavigate()
  const scope = useScope(id)
  const items = shelf.items ?? []
  // 자리의 목록은 서버가 준다. 조사마다 시작할 때의 것이라 옛 조사는 옛 자리 그대로다
  const gaps = slotsOf(shelf).map(({ slot, flow_stage: stage }) => ({ slot, stage, found: items.filter((item) => item.slot === slot) }))
    .filter(({ found }) => !found.some((item) => picked.has(item.candidate_id!)))
  if (shelf.bundle_version === undefined || gaps.length === 0) return null
  // 자리를 통째로 안 보기로 한 줄은 사이트 이름 칸에 자리 이름이 온다(m03_scope/draft.py skipped)
  const skipped = (slot: string) => scope.data?.items?.find((item) => !item.included && item.site_name === slot)?.reason
  return (
    <section aria-label="고른 것이 없는 자리">
      <h2>고른 것이 없는 자리 {gaps.length}</h2>
      <p className="hint">필요 없는 자리면 그대로 두어도 됩니다. 필요하면 그 자리만 더 찾아봅니다.</p>
      <ul className="unseen">
        {gaps.map(({ slot, stage, found }) => (
          <li key={slot}>
            <span className="stage-of">{stageName(stage)} </span><b>{slot}</b>{' '}
            <span className="r">{found.length > 0 ? `찾은 것 ${found.length}개 가운데 고른 것 없음` : skipped(slot) ? `범위안에서 안 보기로 함: ${skipped(slot)}` : '찾은 것 없음'}</span>{' '}
            <ActionButton className="btn small" aria-label={`${slot} 더 찾아보기`} lockedReason={shelf.read_only ? READ_ONLY : null}
              onClick={() => navigate(`/cases/${id}/extra?place=${encodeURIComponent(`${slot}: 이 목적에 쓸 만한 것`)}`)}>더 찾아보기</ActionButton>
          </li>
        ))}
      </ul>
    </section>
  )
}

/** 준비 차례(점검 28번): 고른 것을 먼저 있어야 하는 것부터. 고르지 않은 것이 먼저 있어야 하면 그렇다고 알린다. */
function Prepare({ shelf, picked }: { shelf: ShelfData; picked: ReadonlySet<number> }) {
  const chosen = (shelf.prepare ?? []).filter((each) => picked.has(each)).map((each) => shelf.items?.find((item) => item.candidate_id === each)).filter((item) => item !== undefined)
  if (chosen.length === 0) return null
  return (
    <section aria-label="준비 차례">
      <h2>준비 차례</h2>
      <p className="hint">고른 것을 먼저 있어야 하는 것부터 늘어놓았습니다. 언어 모델의 추론이라 확인하지 않았습니다.</p>
      <ol className="prepare">
        {chosen.map((item) => (
          <li key={item.candidate_id}>
            <b>{item.name}</b>
            {!item.needs?.length && <span className="hint"> 적어 둔 것 없음</span>}
            {item.needs?.map((need) => (
              <div key={need.name}>먼저 <b>{need.name}</b>{need.needs_candidate_id !== null && !picked.has(need.needs_candidate_id) && <span className="diffmark"> 고르지 않음</span>}{need.needs_candidate_id === null && <span className="hint"> (직접 준비)</span>} <span className="hint">{need.why}</span></div>
            ))}
          </li>
        ))}
      </ol>
    </section>
  )
}

function Table({ id, detail, shelf }: { id: number; detail: CaseDetail; shelf: ShelfData }) {
  const client = useQueryClient()
  const navigate = useNavigate()
  const items = shelf.items ?? []
  const { picked, current: now, put, line, save, confirmed, frozen, change: pick, lockOf } = useSelection(id, detail, shelf)
  const [open, setOpen] = useState<ShelfItem>()
  const [view, setView] = useState<(typeof VIEWS)[number][0]>('all')
  const [at, setAt] = useState<number>()
  const body = useRef<HTMLTableElement>(null)
  const confirm = useMutation({
    scope: line,
    mutationFn: async (ids: ReadonlySet<number>) => {
      await put(ids)
      await call<unknown>(api.POST('/cases/{case_id}/selection/confirm', { params: { path: { case_id: id } } }))
    },
    onSuccess: () => Promise.all([client.invalidateQueries({ queryKey: caseKey(id) }), client.invalidateQueries({ queryKey: ['cases'] })]),
    onError: () => client.invalidateQueries({ queryKey: shelfKey(id) }), // 확정은 막혔어도 고른 것은 저장됐을 수 있다
  })

  const g2 = useGate('G2', 'S2', [{ action: '이 항목들 빼기', kind: 'self' }, { action: '더 가져오기 - 볼 곳 추가', kind: 'self' }])
  const refused = confirm.error instanceof ApiError ? confirm.error.gate : undefined
  const broken = new Set(items.filter((item) => !item.has_evidence && picked.has(item.candidate_id!)).map((item) => item.candidate_id!))
  // 서버가 짚은 항목은 화면의 표에 없을 수도 있다(다른 조사 건의 후보)
  for (const target of refused?.targets ?? []) if (picked.has(target)) broken.add(target)
  const gate = broken.size > 0 ? { ...(refused ?? g2), next_actions: g2.next_actions } : undefined

  const change = (next: ReadonlySet<number>) => {
    confirm.reset()
    pick(next)
  }
  const toggle = (candidate: number) => {
    const next = new Set(now())
    if (!next.delete(candidate)) next.add(candidate)
    change(next)
  }
  // 전환은 보이는 줄만 바꾼다. 고른 것과 막힘은 늘 모든 항목으로 센다
  const shown = items.filter((item) => view === 'all' || item.generality === view)
  const groups = bySlot(shown)
  const current = shown.some((item) => item.candidate_id === at) ? at : groups[0]?.[1][0]?.candidate_id
  /** 표의 줄: ↑↓ 이동, Space 고르기, Enter 근거(FR-106). 줄 안의 칸과 단추에서 누른 것은 그대로 둔다 */
  const onKey = (event: KeyboardEvent<HTMLTableRowElement>, item: ShelfItem, locked: boolean) => {
    if (event.target !== event.currentTarget) return
    if (event.key === 'ArrowDown' || event.key === 'ArrowUp') {
      const all = [...(body.current?.querySelectorAll<HTMLElement>('tr[data-candidate]') ?? [])]
      all[all.indexOf(event.currentTarget) + (event.key === 'ArrowDown' ? 1 : -1)]?.focus()
    } else if (event.key === ' ') {
      if (!locked) toggle(item.candidate_id!)
    } else if (event.key === 'Enter') {
      if (item.has_evidence) setOpen(item)
    } else return
    event.preventDefault()
  }
  const changed = shelf.changed_slots ?? items.filter((item) => item.is_extra).length

  return (
    <>
      <div className="acts">
        {shelf.bundle_version !== undefined && <VersionBadge label="조사 묶음" version={shelf.bundle_version} />}
        <ActionButton className="btn small" lockedReason={shelf.read_only ? READ_ONLY : null} onClick={() => navigate(`/cases/${id}/extra`)}>볼 곳 추가</ActionButton>
        <span role="group" aria-label="보기" className="acts">
          {VIEWS.map(([key, name]) => (
            <button key={key} type="button" className={view === key ? 'btn small primary' : 'btn small'} aria-pressed={view === key} onClick={() => setView(key)}>
              {name} {key === 'all' ? items.length : items.filter((item) => item.generality === key).length}
            </button>
          ))}
        </span>
      </div>
      {shelf.read_only && <p className="hold" role="status">{READ_ONLY}</p>}
      {shelf.stale_selection && <p className="hold" role="status"><b>옛 판 - 바뀐 자리 {changed}</b> 새 묶음으로 다시 골라 확정해 주세요. 앞서 확정한 선택은 그대로 남아 있습니다.</p>}
      <LevelBar id={id} shelf={shelf} />
      <Contents groups={groups} />
      <GlossBar id={id} shelf={shelf} />
      <p className="hint keys" id="shelf-keys">표에서 ↑↓로 줄을 옮기고, Space로 고르고, Enter로 근거를 엽니다. Esc로 닫습니다.</p>
      <div className="scroll">
        <table className="plain stack" ref={body} aria-describedby="shelf-keys">
          <thead><tr><th scope="col">선택</th><th scope="col">항목</th><th scope="col">상태</th><th scope="col">확신</th><th scope="col">근거</th></tr></thead>
          {groups.map(([slot, rows]) => (
            <tbody key={slot}>
              <tr id={anchor(slot)}><th scope="rowgroup" colSpan={5}>{rows[0]?.flow_stage && <span className="stage-of">{stageName(rows[0].flow_stage)}{' '}</span>}{slot || '분류 자리 없음'}</th></tr>
              {rows.map((item) => {
                const candidate = item.candidate_id!
                const on = picked.has(candidate)
                const why = lockOf(item)
                const locked = why !== null
                return (
                  <tr key={candidate} data-candidate={candidate} className={item.selected ? 'is-chosen' : item.put_back ? 'is-faded put-back' : 'is-faded'}
                    tabIndex={candidate === current ? 0 : -1} aria-label={item.name} onFocus={() => setAt(candidate)} onKeyDown={(event) => onKey(event, item, locked)}>
                    <td>
                      {/* 잠긴 칸도 포커스를 받아 까닭을 읽는다(FR-106) */}
                      <input type="checkbox" aria-label={`${item.name} 선택`} checked={on} aria-disabled={locked || undefined}
                        title={why ?? undefined}
                        onChange={() => { if (!locked) toggle(candidate) }} />
                    </td>
                    <td>
                      {item.selected ? <b>{item.name}</b> : item.name}
                      {item.is_extra && <span className="reuse new"> 추가분</span>}
                      <Gloss text={item.gloss} />
                      <Load load={item.load} />
                      <UsedBy of={item.used_by} />
                      {!item.used_by && item.project_use && <div className="hint">이번에 본 공개 프로젝트 {item.project_use.seen}곳 가운데 {item.project_use.used}곳이 씀</div>}
                      {item.note && <div className="hint">{item.note}</div>}
                    </td>
                    <td data-label="상태">{item.selected ? '고름' : item.put_back ? '뒤로 미룸' : '탈락'}
                      {item.against && <div className="against">{item.against}</div>}
                      <div className="hint">{item.reason}{item.put_back && ' (고르면 그대로 셋업에 들어감)'}</div>
                    </td>
                    <td data-label="확신"><ConfidenceBadge badge={item.badge ?? 'unverified'} conflict={item.conflict} /></td>
                    <td>
                      {item.has_evidence
                        ? <EvidenceChip state="ok" name={item.name ?? ''} open={open?.candidate_id === candidate} onOpen={() => setOpen(item)} />
                        : <EvidenceChip state="broken" reason="확인 페이지 없음" />}
                    </td>
                  </tr>
                )
              })}
            </tbody>
          ))}
        </table>
      </div>
      {items.some((item) => item.load) && <p className="hint">'모름'은 확인하지 못한 것입니다. 모른다고 뒤로 미루지는 않습니다.</p>}
      {items.length === 0 && <p>모은 후보가 없습니다.</p>}
      <Gaps id={id} shelf={shelf} picked={picked} />
      <Prepare shelf={shelf} picked={picked} />
      {gate && (
        <GateBlock gate={gate} locks={['선택 확정']}
          onAction={({ action }) => (action === '이 항목들 빼기' ? change(new Set([...picked].filter((each) => !broken.has(each)))) : navigate(`/cases/${id}/extra`))}>
          <p>{[...broken].map((each) => items.find((item) => item.candidate_id === each)?.name ?? `후보 ${each}번`).join(', ')}</p>
        </GateBlock>
      )}
      <ErrorNote error={save.error} />
      <ErrorNote error={confirm.error} />
      <div className="acts" style={{ marginTop: 'var(--s-4)' }}>
        <span role="status">{confirmed ? '선택 확정됨' : `고른 항목 ${picked.size}개`}</span>
        {!confirmed && (
          <ActionButton className="btn go" onClick={() => confirm.mutate(picked)}
            lockedReason={gate?.message ?? frozen ?? (picked.size === 0 ? '고른 항목이 없습니다' : confirm.isPending ? '확정하는 중' : null)}>
            선택 확정
          </ActionButton>
        )}
        {confirmed && <ToSetup id={id} detail={detail} />}
      </div>
      {shelf.bundle_version !== undefined && <ToDesign id={id} line={line} lockedReason={shelf.read_only ? READ_ONLY : picked.size === 0 ? '고른 항목이 없습니다' : null} />}
      {open && (
        <CandidateDrawer key={open.candidate_id} caseId={id} onClose={() => setOpen(undefined)}
          candidate={{ candidate_id: open.candidate_id!, name: open.name ?? '', gloss: open.gloss, badge: open.badge ?? 'unverified', selected: !!open.selected }}
          fetchMore={open.selected ? undefined : { lockedReason: shelf.read_only ? READ_ONLY : null }} />
      )}
    </>
  )
}

/** 이 조사에서 나온 꼭 알아야 할 개념(S3 로 가는 길) */
function Concepts({ id }: { id: number }) {
  const concepts = useQuery({
    queryKey: [...caseKey(id), 'concepts'], retry: false,
    queryFn: () => call(api.GET('/cases/{case_id}/concepts', { params: { path: { case_id: id } } })),
  })
  if (!concepts.data?.length) return null
  return (
    <nav aria-label="개념 카드">
      <h2>개념 카드 {concepts.data.length}</h2>
      <ul>{concepts.data.map((each) => <li key={each.concept_id}><Link to={`/cases/${id}/concepts/${each.concept_id}`}>{each.title}</Link>{each.level && <span className="hint"> {levelName(each.level)}</span>}{each.passed && <span className="hint"> · 확인 문제 맞힘</span>}</li>)}</ul>
    </nav>
  )
}

/** 아직 모은 것이 없는 서가. 빈 표 대신 다음 할 일을 알린다. */
function NotYet({ id, status }: { id: number; status: string | undefined }) {
  return status === 'scope_pending'
    ? <p>아직 조사를 시작하지 않았습니다. <Link to={`/cases/${id}/scope`}>범위안을 확인</Link>하면 조사가 시작되고, 찾은 것이 여기에 모입니다.</p>
    : <p>조사하는 중입니다. 찾은 것이 여기에 모입니다. <Link to={`/cases/${id}/progress`}>조사 진행 보기</Link></p>
}

function ShelfTable() {
  const id = useCaseId()
  const detail = useCase(id)
  const shelf = useShelf(id)
  return (
    <Loaded query={detail}>
      {(found) => (
        <Loaded query={shelf} missing={<p>아직 서가가 없습니다. <Link to={`/cases/${id}/progress`}>조사 진행 보기</Link></p>}>
          {/* 묶음 판이 바뀌면 고른 것을 새로 읽는다 */}
          {(data) => <><Split id={id} /><TrainingConsent id={id} />{(data.items ?? []).length === 0 && (found.status === 'scope_pending' || isRunning(found.status)) ? <NotYet id={id} status={found.status} /> : <Table key={`${id}-${data.bundle_version}`} id={id} detail={found} shelf={data} />}<Known id={id} status={found.status} /><Samples id={id} shelf={data} /><Concepts id={id} /></>}
        </Loaded>
      )}
    </Loaded>
  )
}

// 탭 등록 자리. 고른 탭은 주소(?tab=)에 남아 새로 고침·링크 공유에도 그대로다
const tabs: { key: string; title: string; Component: ComponentType }[] = [
  { key: '', title: '서가', Component: ShelfTable },
  { key: 'reasons', title: '고른 이유', Component: Reasons },
  { key: 'flow', title: '순서도', Component: Flow },
  { key: 'proof', title: '숫자 증명', Component: Proof },
  { key: 'map', title: '셋업 지도', Component: FogMap },
]

export default function Shelf() {
  const id = useCaseId()
  const detail = useCase(id)
  const [params] = useSearchParams()
  const current = tabs.find((t) => t.key === (params.get('tab') ?? '')) ?? tabs[0]!
  if (!detail.data && detail.error instanceof ApiError && detail.error.status === 404) return <Missing />
  return (
    <section>
      {detail.data && <CaseHead id={id} detail={detail.data} step="shelf" />}
      <h1>서가</h1>
      {detail.data && <Answer id={id} detail={detail.data} />}
      <nav className="viewtabs" aria-label="서가 탭">
        {tabs.map((t) => (
          <Link key={t.key} to={{ search: t.key && `?tab=${t.key}` }} aria-current={t === current ? 'true' : undefined}>
            {t.title}
          </Link>
        ))}
      </nav>
      <current.Component />
    </section>
  )
}
