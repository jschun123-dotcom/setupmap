import { useQuery, useQueryClient } from '@tanstack/react-query'
import { useRef, useState, type FormEvent } from 'react'
import { Link } from 'react-router'
import { api, call } from '../../api/client'
import type { LearningTable as Learned, Training as Whole, TrainingAugmented, TrainingDraft, TrainingLine, TrainingVersionDetail } from '../../api/types'
import ActionButton from '../../components/ActionButton'
import ConfirmButton from '../../components/ConfirmButton'
import { dataName, dataPlace, EARLIER } from '../../components/dataName'
import Loaded, { ErrorNote } from '../../components/Loaded'
import { LearnedBy, Place } from '../../components/stateLinks'
import { dateTime } from '../../components/time'
import { TooLongLine, uploads } from '../../components/trainingFile'
import LearningTable from './LearningTable'
import { CELLS as COLUMNS, count, KEY, TABLE_KEY, useChange } from './trainingShared'
import { useRuns } from './TrainingRuns'
import WebRows, { Cells, type Look } from './WebRows'

const DID = { edit: '고침', remove: '뺌', restore: '되살림' }
const ALL: Look = { line: null, changed: false, removed: false }

function Upload({ limits, onDone }: { limits: Whole['limits']; onDone: () => void }) {
  const input = useRef<HTMLInputElement>(null)
  const [step, setStep] = useState('')
  const send = useChange(async (file: File) => {
    // 나눠 보낸 것은 마지막 조각이 가야 한 번에 담긴다. 가운데서 실패하면 서버가 모두 버리므로 다시 올려도 겹치지 않는다
    for (const body of uploads(file.name, await file.text(), limits.request_bytes, crypto.randomUUID())) {
      setStep(`올리는 중 ${body.part}/${body.parts}`)
      await call<unknown>(api.POST('/ops/training/uploads', { body }))
    }
  }, () => { if (input.current) input.current.value = ''; onDone() })
  return (
    <details>
      <summary>여러 줄을 파일로 올리기</summary>
      <p className="hint">CSV(UTF-8)나 JSONL. 칸은 {COLUMNS.map(([, label]) => label).join(', ')}. 쓴 것은 쌍반점(;)으로 여럿을 적어도 됩니다. 한 판에 {count(limits.rows)}줄까지.</p>
      <label className="f" htmlFor="training-file">파일</label>
      <input id="training-file" ref={input} type="file" accept=".csv,.jsonl" disabled={send.isPending}
        onChange={(event) => { const file = event.target.files?.[0]; if (file) send.mutate(file) }} />
      {send.isPending && <p role="status">{step}</p>}
      {send.error instanceof TooLongLine ? <p className="error" role="alert">{send.error.message}</p> : <ErrorNote error={send.error} />}
      {send.isError && <p className="hint">담긴 줄이 없습니다. 파일을 고친 뒤 다시 올려 주세요.</p>}
    </details>
  )
}

const BLANK = { purpose: '', item_name: '', kind: '도구', opened_on: '', source: '', allowed: '예' }

function NewRow({ data, onDone }: { data: Whole; onDone: () => void }) {
  const [values, setValues] = useState<Record<string, string>>(BLANK)
  const add = useChange(() => call<unknown>(api.POST('/ops/training/rows/new', { body: { ...BLANK, ...values, draft_id: data.draft?.draft_id ?? null } })), onDone)
  const submit = (event: FormEvent) => { event.preventDefault(); if (!add.isPending) add.mutate(undefined) }
  return (
    <section className="panel" aria-label="새로 만들기">
      <form onSubmit={submit}>
        <Cells id="new" values={values} onChange={setValues} />
        <p className="hint">{data.base.before}부터 공개된 것은 시험의 때와 겹쳐 받지 않습니다. 이메일이나 전화번호가 든 글은 담지 않습니다.</p>
        <ErrorNote error={add.error} />
        <div className="acts">
          <ActionButton type="submit" className="btn primary" lockedReason={add.isPending ? '더하는 중' : null}>줄 더하기</ActionButton>
        </div>
      </form>
      <Upload limits={data.limits} onDone={onDone} />
    </section>
  )
}

/** 서버는 말투 바꾸기(polite)도 받는다. 바꾸는 글이 배우는 자료와 문제에 하나도 없어 잴 수 없었으므로 화면에서 내렸다(#660, 12-29). 이미 만든 줄은 그대로 보인다 */
type Way = 'line' | 'drop'

function Augment({ picked, openDraft, onDone }: { picked: ReadonlySet<number>; openDraft: () => Promise<number>; onDone: (made: TrainingAugmented) => void }) {
  const [ways, setWays] = useState<Way[]>(['line'])
  const make = useChange(async () => call<TrainingAugmented>(api.POST('/ops/training/augment', { body: { draft_id: await openDraft(), row_nos: [...picked], ways } })), onDone)
  const flip = (way: Way) => setWays(ways.includes(way) ? ways.filter((each) => each !== way) : [...ways, way])
  const locked = make.isPending ? '만드는 중' : picked.size === 0 ? '아래 표에서 웹에서 더한 줄을 골라 주세요' : ways.length === 0 ? '방법을 골라 주세요' : null
  return (
    <section className="panel" aria-label="증강">
      <p>고른 줄에서 뜻은 그대로 두고 조금 다른 줄을 만들어 늘립니다. 학습 자료에만 하고, 같은 출처의 줄은 함께 만듭니다. 할 수 없는 줄(점검에 걸린 출처, 이미 증강한 줄)은 건너뛰고 나머지만 합니다.</p>
      <div className="acts">
        <label><input type="checkbox" checked={ways.includes('line')} onChange={() => flip('line')} /> 한 줄 의도 <span className="hint">첫 줄만 남김. 실제로 적는 짧은 의도와 가깝게</span></label>
        <label><input type="checkbox" checked={ways.includes('drop')} onChange={() => flip('drop')} /> 한 줄 빼기 <span className="hint">목적 글 세 줄 가운데 하나를 뺌</span></label>
        <ActionButton className="btn primary" lockedReason={locked} onClick={() => make.mutate(undefined)}>{`고른 ${count(picked.size)}줄 증강`}</ActionButton>
      </div>
      <p className="hint">서비스의 모델로 잰 recall@3의 차이(12-29, 학습 자료 전체를 늘렸을 때).</p>
      <ul className="hint" aria-label="증강마다 잰 값">
        <li>한 줄 의도: 한 줄로 물으면 +2.2(99% 구간 +0.4~+4.1), 세 줄로 물으면 -1.2(-2.8~+0.5, 확인되지 않음). 고른 줄만 늘렸을 때는 재지 않음</li>
        <li>한 줄 빼기: 한 줄이 빠진 글로 물으면 +0.6(-0.9~+2.1), 세 줄로 물으면 -0.7(-2.2~+0.9). 둘 다 확인되지 않음</li>
      </ul>
      <ErrorNote error={make.error} />
    </section>
  )
}

function Checklist({ draft, line, onPick }: { draft: TrainingDraft; line: Look['line']; onPick: (line: TrainingLine | null) => void }) {
  return (
    <div className="scroll" id="checklist">
      <table className="plain" aria-label="점검표">
        <thead><tr><th scope="col">검사</th><th scope="col">걸린 수</th><th scope="col">까닭</th><th scope="col">줄</th></tr></thead>
        <tbody>
          {draft.lines.map((each) => (
            <tr key={each.key}>
              <th scope="row">{each.name}</th>
              <td>{count(each.count)}{each.count > 0 && !each.stops ? ' (알림)' : ''}</td>
              <td>{each.reasons.map((r) => `${r.why}${each.stops ? ` ${count(r.count)}` : ''}`).join(', ') || '걸린 줄 없음'}</td>
              <td>{each.count > 0 && each.stops && (
                <button type="button" className="btn small" aria-pressed={line === each.key} aria-label={`${each.name}에 걸린 줄 보기`} onClick={() => onPick(line === each.key ? null : each.key)}>걸린 줄 보기</button>
              )}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  )
}

/** 바뀐 것 한 줄, 검사, 바꾼 까닭, 저장. 여러 줄을 고쳐도 저장은 한 번이고, 한 번이 데이터 한 판이 된다. */
function Save({ data, reason, onReason, look, onLook }: { data: Whole; reason: string; onReason: (reason: string) => void; look: Look; onLook: (look: Look) => void }) {
  const [open, setOpen] = useState(false)
  const { draft } = data
  const [told, setTold] = useState<{ name: string; why_not: string | null } | null>(null)
  const save = useChange((draft_id: number) => call<TrainingVersionDetail & { training: { started: boolean; why_not: string | null } }>(api.POST('/ops/training/versions', { body: { draft_id, note: reason.trim() } })),
    (made) => { onReason(''); setTold({ name: dataName(made.version_no, made.data_hash), why_not: made.training.started ? null : made.training.why_not }) })
  const drop = useChange((draft_id: number) => call<unknown>(api.DELETE('/ops/training/draft', { params: { query: { draft_id } } })))
  const did = draft?.changes ?? { added: 0, edited: 0, removed: 0, augmented: 0 }
  const locked = save.isPending ? '저장하는 중' : !draft ? '바뀐 것이 없습니다' : draft.why_not_save ?? (reason.trim() ? null : '바꾼 까닭을 적어 주세요')
  return (
    <section className="saving" aria-label="저장">
      <p>
        바뀐 것: 더함 {count(did.added)}{did.augmented > 0 && `(증강 ${count(did.augmented)})`} · 바꿈 {count(did.edited)} · 뺌 {count(did.removed)}
        {draft ? <button type="button" className={`btn small ${draft.stopped ? '' : 'quiet'}`} aria-expanded={open} aria-controls="checklist" onClick={() => setOpen(!open)}>검사: 문제 {count(draft.stopped)}</button> : <span>검사: 문제 0</span>}
      </p>
      {draft && open && <Checklist draft={draft} line={look.line} onPick={(line) => onLook({ ...ALL, line })} />}
      <div className="why-row">
        <label htmlFor="training-why">바꾼 까닭</label>
        <input id="training-why" type="text" maxLength={500} placeholder="예: 라벨이 틀린 줄을 고침" value={reason} onChange={(event) => onReason(event.target.value)} />
        <ActionButton className="btn go" lockedReason={locked} onClick={() => draft && save.mutate(draft.draft_id)}>저장</ActionButton>
      </div>
      <ErrorNote error={save.error ?? drop.error} />
      {told && <p className="hold" role="status">{told.name} 저장됨. {told.why_not === null ? '학습은 ' : `학습은 시작하지 못했습니다. ${told.why_not} `}<Link to="/ops/model">모델 변화</Link>에서{told.why_not === null ? ' 봅니다.' : ' 다시 할 수 있습니다.'}</p>}
      <p className="hint">저장하면 새 데이터 판이 되고 번호(D3, D4 …)가 붙습니다.
        {draft && <> <ConfirmButton className="btn small quiet" warning="올리고 고친 것이 사라집니다. 저장한 판은 그대로입니다." lockedReason={drop.isPending ? '처리하는 중' : null} onConfirm={() => drop.mutate(draft.draft_id)}>고치던 것 버리기</ConfirmButton></>}</p>
    </section>
  )
}

/** 한 번에 한 일(때, 사람, 까닭이 같은 줄들)을 한 줄로 묶는다. */
function together(edits: TrainingVersionDetail['edits']) {
  const out: (TrainingVersionDetail['edits'][number] & { rows: number[] })[] = []
  for (const each of edits) {
    const last = out.at(-1)
    if (last && (['acted_at', 'actor', 'action', 'changed', 'reason'] as const).every((key) => last[key] === each[key])) last.rows.push(each.row_no)
    else out.push({ ...each, rows: [each.row_no] })
  }
  return out
}
const FEW = 10

function Edits({ no }: { no: number }) {
  const detail = useQuery({ queryKey: [...KEY, 'version', no], queryFn: () => call<TrainingVersionDetail>(api.GET('/ops/training/versions/{version_no}', { params: { path: { version_no: no } } })) })
  return (
    <Loaded query={detail}>
      {({ edits }) => edits.length === 0 ? <p>고치거나 뺀 줄이 없습니다.</p> : (
        <ul>{together(edits).map((each, n) => (
          <li key={n}>{dateTime(each.acted_at)} {each.actor}: {count(each.rows.length)}줄 {each.changed ? `${each.changed} ` : ''}{DID[each.action]}. {each.reason} <span className="hint">({each.rows.slice(0, FEW).join(', ')}{each.rows.length > FEW ? ' …' : ''}번)</span></li>
        ))}</ul>
      )}
    </Loaded>
  )
}

function Versions({ data }: { data: Whole }) {
  // 배우는 줄 수는 CI 가 올린 표에만 있다. 위의 표와 같은 열쇠라 한 번만 받는다
  const learned = useQuery({ queryKey: [...TABLE_KEY, { page: 1 }], queryFn: () => call<Learned>(api.GET('/ops/training/table', { params: { query: { page: 1 } } })) })
  const rowsOf = (version_no: number) => learned.data?.tables.find((each) => each.version_no === version_no)?.row_count
  const [open, setOpen] = useState<number | null>(null)
  const from = useChange((version_no: number) => call<unknown>(api.POST('/ops/training/versions/{version_no}/draft', { params: { path: { version_no } } })))
  return (
    <section className="panel" aria-label="저장한 데이터">
      <h2>저장한 데이터</h2>
      <p className="hint">누가, 언제, 왜 바꿨는지 남습니다. D1과 D2는 이 화면이 생기기 전의 데이터이고, 번호는 다시 매기지 않습니다.</p>
      <ErrorNote error={from.error} />
      {data.versions.length === 0 && <p>아직 이 화면에서 저장한 데이터가 없습니다.</p>}
      <div className="scroll">
        <table className="plain">
          <thead><tr><th scope="col">데이터</th><th scope="col">이 데이터로 배운 모델</th><th scope="col">웹에서 더한 줄</th><th scope="col">더함, 바꿈, 뺌</th><th scope="col">저장</th><th scope="col">할 일</th></tr></thead>
          <tbody>
            {data.versions.map((v) => (
              <Place key={v.version_no} id={dataPlace(v.version_no)!}>
                <th scope="row" title={v.data_hash}>{dataName(v.version_no, v.data_hash, rowsOf(v.version_no))}<br /><span className="hint">{v.from_version ? `${dataName(v.from_version)}에서 이어 고침, ` : ''}바탕 {dataName(null, v.base_version)}, 시험 지문 {v.exam_print}</span></th>
                <td><LearnedBy version_no={v.version_no} hash={v.data_hash} /></td>
                <td>{count(v.row_count)}</td>
                <td>{count(v.added_count)}{v.augmented_count > 0 && ` (증강 ${count(v.augmented_count)})`}, {count(v.edited_count)}, {count(v.removed_count)}</td>
                <td>{dateTime(v.saved_at)}<br /><span className="hint">{v.saved_by}{v.note ? `. ${v.note}` : ''}</span></td>
                <td>
                  <div className="acts">
                    <button type="button" className="btn small" aria-expanded={open === v.version_no} aria-label={`${dataName(v.version_no)} 고친 기록`} onClick={() => setOpen(open === v.version_no ? null : v.version_no)}>고친 기록</button>
                    <ActionButton className="btn small" aria-label={`${dataName(v.version_no)}에서 이어 고치기`} lockedReason={from.isPending ? '여는 중' : data.draft ? '고치던 것을 저장하거나 버린 뒤에 열 수 있습니다' : null} onClick={() => from.mutate(v.version_no)}>이어 고치기</ActionButton>
                  </div>
                  {open === v.version_no && <Edits no={v.version_no} />}
                </td>
              </Place>
            ))}
            {[...EARLIER].reverse().map((each) => (
              <Place key={each.hash} id={dataPlace(null, each.hash)!}>
                <th scope="row">{dataName(null, each.hash, each.rows)}</th>
                <td><LearnedBy version_no={null} hash={each.hash} /></td>
                <td colSpan={2}>{each.what}<br /><span className="hint">{each.learned}가 배움</span></td>
                <td>{each.since}<br /><span className="hint">부터 씀</span></td>
                <td className="hint">{learned.data && (learned.data.tables.some((table) => table.hash === each.hash) ? '위의 표에서 볼 수 있음' : '표 없음')}</td>
              </Place>
            ))}
          </tbody>
        </table>
      </div>
    </section>
  )
}

function Erasures({ list }: { list: Whole['erasures'] }) {
  if (list.length === 0) return null
  return (
    <section className="panel" aria-label="지워 달라는 요청">
      <h2>지워 달라는 요청</h2>
      <p className="hint">이 출처들은 어느 판에서 이어 고쳐도 다시 들지 않습니다. 이름 대신 해시로 보입니다.</p>
      <ul>{list.map((each) => <li key={each.erasure_no}>{dateTime(each.asked_at)} {each.asked_by}: 출처 <code>{each.source_key.slice(0, 8) || '없음'}</code>. {each.reason}</li>)}</ul>
    </section>
  )
}

type Tool = 'new' | 'augment' | null

/** 수업의 화면 1 '데이터 변화': 표 하나에서 보고, 만들고, 고치고, 늘리고, 한 번에 저장한다(이슈 #636, 강의안 5쪽). 시험 묶음의 글은 이 화면 어디에도 없다. */
function DataChange({ data }: { data: Whole }) {
  const client = useQueryClient()
  useRuns(data.retrain) // 학습은 보이지 않지만, 끝나면 저장의 잠금과 표가 저절로 새로워져야 한다
  const [view, setView] = useState<'learned' | 'web'>('learned')
  const [tool, setTool] = useState<Tool>(null)
  const [look, setLook] = useState<Look>(ALL)
  const [picked, setPicked] = useState<ReadonlySet<number>>(new Set())
  const [reason, setReason] = useState('')
  const [round, setRound] = useState(0)
  const [grown, setGrown] = useState<TrainingAugmented | null>(null)
  // 고른 줄과 고치던 줄은 번호로 기억한다. 저장하거나 버리거나 다른 자료가 열리면 같은 번호가 다른 줄이 되므로 모두 비운다.
  // 마지막 판을 처음 손대며 이어 연 것은 번호가 그대로라 둔다
  const latest = data.versions[0]?.version_no ?? null
  const [at, setAt] = useState({ draft: data.draft?.draft_id ?? null, latest })
  if (at.draft !== (data.draft?.draft_id ?? null) || at.latest !== latest) {
    const opened = at.draft === null && at.latest === latest && !!data.draft && data.draft.from_version === latest
    setAt({ draft: data.draft?.draft_id ?? null, latest })
    if (!opened) { setPicked(new Set()); setLook(ALL); setRound(round + 1); setGrown(null) }
  }
  const web = (next: Look) => { setView('web'); setLook(next); setPicked(new Set()) }
  const pull = (name: Exclude<Tool, null>) => { setTool(tool === name ? null : name); setGrown(null); if (name === 'augment') setView('web') }
  // 고치던 것이 없으면 마지막 판에서 이어 연다. 줄 번호는 그 판의 차례와 같다
  const openDraft = async () => {
    if (data.draft) return data.draft.draft_id
    const made = await call<TrainingDraft>(api.POST('/ops/training/versions/{version_no}/draft', { params: { path: { version_no: data.versions[0]!.version_no } } }))
    client.setQueryData<Whole>(KEY, (old) => old && { ...old, draft: made })
    return made.draft_id
  }
  return (
    <>
      <LearningTable
        table={view === 'learned'}
        versions={data.versions}
        actions={<>
          <button type="button" className="btn" aria-expanded={tool === 'new'} onClick={() => pull('new')}>새로 만들기</button>
          <button type="button" className="btn" aria-expanded={tool === 'augment'} onClick={() => pull('augment')}>증강</button>
        </>}
        views={<div className="acts views" role="group" aria-label="볼 것">
          <button type="button" className="btn small" aria-pressed={view === 'learned'} onClick={() => setView('learned')}>배우는 데이터 전체</button>
          <button type="button" className="btn small" aria-pressed={view === 'web'} onClick={() => setView('web')}>웹에서 더한 줄(고칠 수 있음)</button>
        </div>}>
        {tool === 'new' && <NewRow data={data} onDone={() => { setTool(null); web({ ...ALL, changed: true }) }} />}
        {tool === 'augment' && <Augment picked={picked} openDraft={openDraft} onDone={(made) => { setTool(null); setGrown(made); web({ ...ALL, changed: true }) }} />}
        {grown && <p className="hold" role="status"><b>증강한 줄 {count(grown.made)}개를 더했습니다.</b>{grown.skipped.length > 0 && ` 고른 줄 가운데 ${count(grown.skipped.reduce((sum, each) => sum + each.count, 0))}줄은 건너뛰었습니다: ${grown.skipped.map((each) => `${each.why} ${count(each.count)}`).join(', ')}.`}</p>}
        {!!data.draft?.stopped && <p className="hold stuck" role="status"><b>점검에 걸린 줄 {count(data.draft.stopped)}개</b>: 고치거나 빼야 저장할 수 있습니다. 증강은 이 줄의 출처를 건너뜁니다.
          {look.line !== 'stops' && <> <button type="button" className="btn small" onClick={() => web({ ...ALL, line: 'stops' })}>걸린 줄 보기</button></>}</p>}
        {view === 'web' && <WebRows round={round} data={data} look={look} onLook={setLook} picked={picked} onPick={setPicked} reason={reason} openDraft={openDraft} />}
      </LearningTable>
      <Save data={data} reason={reason} onReason={setReason} look={look} onLook={web} />
    </>
  )
}

export default function Training() {
  const all = useQuery({ queryKey: KEY, queryFn: () => call<Whole>(api.GET('/ops/training')) })
  return (
    <section className="data-change">
      <h1>데이터 변화</h1>
      <p className="lead">판정 모델이 배우는 데이터를 보고, 만들고, 고치고, 늘립니다.</p>
      <Loaded query={all}>
        {(data) => (
          <>
            <DataChange data={data} />
            <Versions data={data} />
            <Erasures list={data.erasures} />
          </>
        )}
      </Loaded>
    </section>
  )
}
