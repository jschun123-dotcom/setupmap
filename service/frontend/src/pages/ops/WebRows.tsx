import { useQuery } from '@tanstack/react-query'
import { useState, type FormEvent } from 'react'
import { api, call } from '../../api/client'
import type { Training as Whole, TrainingLine, TrainingRow, TrainingRows } from '../../api/types'
import ActionButton from '../../components/ActionButton'
import ConfirmButton from '../../components/ConfirmButton'
import Loaded, { ErrorNote } from '../../components/Loaded'
import { CELLS, count, KEY, useChange } from './trainingShared'

const WAY = (made: string) => (made === 'polite' ? '말투 바꾸기' : made === 'line1' ? '한 줄 의도' : '한 줄 빼기')
const LABEL = Object.fromEntries(CELLS)

/** 줄마다의 상태: 더함, 바꿈(앞 값 → 새 값), 증강, 시험셋(잠김) */
export function RowState({ row }: { row: TrainingRow }) {
  const locked = row.problems.some((each) => each.line === 'exam')
  if (locked) return <b className="stop">시험셋 (잠김)</b>
  if (row.state === 'same') return <span className="hint">그대로</span>
  if (row.state === 'added') return <b>더함{row.augmented && ` (증강: ${WAY(row.augmented)})`}</b>
  const goal = row.was?.purpose
  return (<>
    <b className="turned">바꿈 ({Object.entries(row.was ?? {}).map(([cell, was]) =>
      cell === 'purpose' ? '목적 글' : `${['item_name', 'kind'].includes(cell) ? '' : `${LABEL[cell]} `}${was || '빈칸'} → ${String(row[cell as keyof TrainingRow]) || '빈칸'}`).join(', ')})</b>
    {goal != null && (
      <details className="goals">
        <summary>목적 글의 앞 값과 새 값</summary>
        <dl><dt>앞 값</dt><dd>{goal || '빈칸'}</dd><dt>새 값</dt><dd>{row.purpose || '빈칸'}</dd></dl>
      </details>
    )}
  </>)
}

function EditRow({ row, onSave, onDone }: { row: TrainingRow; onSave: (values: Record<string, string>) => Promise<unknown>; onDone: () => void }) {
  const [values, setValues] = useState(() => Object.fromEntries(CELLS.map(([key]) => [key, String(row[key])])))
  const save = useChange(onSave, onDone)
  const changed = Object.fromEntries(Object.entries(values).filter(([key, value]) => value !== row[key as keyof TrainingRow]))
  const locked = save.isPending ? '고치는 중' : Object.keys(changed).length === 0 ? '바뀐 칸이 없습니다' : null
  const submit = (event: FormEvent) => { event.preventDefault(); if (!locked) save.mutate(changed) }
  return (
    <form onSubmit={submit} aria-label={`${row.row_no}번 줄 고치기`}>
      <Cells id={`row-${row.row_no}`} values={values} onChange={setValues} />
      <ErrorNote error={save.error} />
      <div className="acts">
        <ActionButton type="submit" className="btn small primary" lockedReason={locked}>고치기</ActionButton>
        <button type="button" className="btn small" onClick={onDone}>그만두기</button>
      </div>
    </form>
  )
}

/** 줄 하나의 여섯 칸. 새로 만들기와 고치기가 함께 쓴다 */
export function Cells({ id, values, onChange }: { id: string; values: Record<string, string>; onChange: (values: Record<string, string>) => void }) {
  const set = (key: string, value: string) => onChange({ ...values, [key]: value })
  return (
    <div className="cells">
      {CELLS.map(([key, label, hint]) => (
        <div key={key} className={key === 'purpose' ? 'wide' : undefined}>
          <label className="f" htmlFor={`${id}-${key}`}>{label}</label>
          {key === 'purpose' ? <textarea id={`${id}-${key}`} rows={3} placeholder={hint} value={values[key]} onChange={(event) => set(key, event.target.value)} />
            : key === 'kind' ? <select id={`${id}-${key}`} value={values[key]} onChange={(event) => set(key, event.target.value)}>
              {[...new Set(['도구', '방법', values[key]!])].map((each) => <option key={each} value={each}>{each || '빈칸'}</option>)}</select>
              : <input id={`${id}-${key}`} type="text" placeholder={hint} value={values[key]} onChange={(event) => set(key, event.target.value)} />}
        </div>
      ))}
    </div>
  )
}

/** stops: 저장을 막는 점검 어느 것에든 걸린 줄 */
export interface Look { line: TrainingLine | 'stops' | null; changed: boolean; removed: boolean }

/** 웹에서 더한 줄. 여기서 고르고 고치고 뺀다. 고치던 것이 없으면 마지막 판의 줄이 보이고, 처음 손댈 때 이어 고치기가 열린다. */
export default function WebRows({ round, data, look, onLook, picked, onPick, reason, openDraft }: {
  /** 줄 번호의 뜻이 바뀔 때마다 커지는 수 */
  round: number
  data: Whole; look: Look; onLook: (look: Look) => void
  picked: ReadonlySet<number>; onPick: (picked: ReadonlySet<number>) => void
  /** 바꾼 까닭 칸의 글. 고치거나 뺄 때의 기록에도 함께 적는다 */
  reason: string; openDraft: () => Promise<number>
}) {
  const [page, setPage] = useState(1)
  const [editing, setEditing] = useState<number | null>(null)
  const [erase, setErase] = useState(false)
  // 보는 조건이나 자료가 바뀌면 첫 쪽부터. 검사 결과처럼 이 표 밖에서 바뀐 것도 같다
  const seeing = JSON.stringify([round, look])
  const [seen, setSeen] = useState(seeing)
  if (seen !== seeing) { setSeen(seeing); setPage(1); setEditing(null); setErase(false) }
  const { draft } = data
  const latest = data.versions[0]
  const query = draft ? { ...(look.line && !look.removed ? { line: look.line } : {}), removed: look.removed, changed: look.changed && !look.removed, page } : { version_no: latest?.version_no, page }
  const rows = useQuery({
    queryKey: [...KEY, 'rows', draft?.draft_id ?? 0, query], enabled: !!(draft || latest),
    queryFn: () => call<TrainingRows>(api.GET('/ops/training/rows', { params: { query } })),
  })
  const why = reason.trim() || '화면에서 고침(까닭은 저장할 때 적음)'
  const mark = useChange(async (row_nos: number[]) => call<unknown>(api.POST('/ops/training/rows', { body: { draft_id: await openDraft(), row_nos, removed: !look.removed, reason: why, erase: erase && !look.removed } })),
    () => { onPick(new Set()); setErase(false); setPage(1) })
  const edit = (row_no: number) => async (values: Record<string, string>) =>
    call<unknown>(api.PATCH('/ops/training/rows/{row_no}', { params: { path: { row_no } }, body: { ...values, draft_id: await openDraft(), reason: why } }))
  const flip = (no: number) => { const next = new Set(picked); if (!next.delete(no)) next.add(no); onPick(next) }
  const add = (nos: number[]) => onPick(new Set([...picked, ...nos]))
  const markLock = mark.isPending ? '처리하는 중' : picked.size === 0 ? '줄을 골라 주세요' : null
  const see = (next: Look) => { onLook(next); setPage(1); onPick(new Set()) }
  if (!draft && !latest) return <p>아직 웹에서 더한 줄이 없습니다. [새로 만들기]로 첫 줄을 더해 주세요.</p>
  return (
    <>
      <div className="acts filters">
        <button type="button" className="btn small" aria-pressed={!look.changed && !look.removed && !look.line} onClick={() => see({ line: null, changed: false, removed: false })}>모든 줄</button>
        {draft && <button type="button" className="btn small" aria-pressed={look.changed} onClick={() => see({ line: null, changed: true, removed: false })}>바뀐 줄만</button>}
        {draft && <button type="button" className="btn small" aria-pressed={look.removed} onClick={() => see({ line: null, changed: false, removed: true })}>뺀 줄</button>}
        {look.line && <span className="hint">{look.line === 'stops' ? '점검에 걸린 줄' : `'${draft?.lines.find((each) => each.key === look.line)?.name}'에 걸린 줄`}만 보는 중. 서로 부딪친 줄은 견줄 상대 줄도 함께 보입니다</span>}
      </div>
      <Loaded query={rows}>
        {(got) => {
          const last = Math.max(1, Math.ceil(got.total / got.size))
          return got.total === 0 ? <p>{look.removed ? '뺀 줄이 없습니다.' : look.line ? '걸린 줄이 없습니다.' : '보일 줄이 없습니다.'}</p> : (
            <>
              <div className="scroll narrow">
                <table className="plain" aria-label="웹에서 더한 줄">
                  <thead><tr><th scope="col"><span className="sr">고름</span></th><th scope="col">글(목적 글)</th><th scope="col">답(쓴 것, 종류)</th><th scope="col">상태</th></tr></thead>
                  <tbody>
                    {got.rows.map((row) => editing === row.row_no ? (
                      <tr key={row.row_no}><td colSpan={4}><EditRow row={row} onSave={edit(row.row_no)} onDone={() => setEditing(null)} /></td></tr>
                    ) : (
                      <tr key={row.row_no}>
                        <td><input type="checkbox" aria-label={`${row.row_no}번 줄 고르기`} checked={picked.has(row.row_no)} onChange={() => flip(row.row_no)} /></td>
                        <td className="goal"><details><summary>{row.purpose.split('\n')[0] || '빈칸'}</summary><p>{row.purpose.split('\n').slice(1).join('\n')}</p></details><span className="hint">{row.row_no}번 · {row.source.split('#')[0] || '출처 빈칸'} · {row.opened_on || '날 빈칸'}</span></td>
                        <td><b>{row.item_name || '빈칸'}</b> <span className="hint">{row.kind || '빈칸'}</span></td>
                        <td><RowState row={row} />
                          {row.problems.length > 0 && <p className="error">{row.problems.map((each) => each.why).join(', ')}{row.rival ? ` (${row.rival}번 줄과)` : ''}</p>}
                          {!look.removed && !row.problems.some((each) => each.line === 'exam') && <> <button type="button" className="btn small quiet" aria-label={`${row.row_no}번 줄 고치기`} onClick={() => setEditing(row.row_no)}>고치기</button></>}</td>
                      </tr>
                    ))}
                    {!look.removed && !look.line && !look.changed && page === last && (
                      <tr className="exam"><td /><td>시험 묶음의 문제. 저장소 {count(data.base.exam_repos)}곳, 지문 {data.base.exam_print} <span className="hint">글은 웹에 두지 않습니다</span></td><td>잠김</td><td>시험셋 (잠김)</td></tr>
                    )}
                  </tbody>
                </table>
              </div>
              <div className="acts">
                {look.line && got.hit_nos && got.hit_nos.length > 0 && <button type="button" className="btn small" onClick={() => onPick(new Set(got.hit_nos))}>{`걸린 ${count(got.hit_nos.length)}줄만 고르기`}</button>}
                <button type="button" className="btn small quiet" onClick={() => add(got.rows.map(({ row_no }) => row_no))}>{`이 쪽의 ${count(got.rows.length)}줄 모두 고르기`}</button>
                <button type="button" className="btn small quiet" onClick={() => onPick(new Set(got.row_nos))}>{`${count(got.total)}줄 모두 고르기`}</button>
                {picked.size > 0 && <button type="button" className="btn small quiet" onClick={() => onPick(new Set())}>고른 것 풀기</button>}
                {last > 1 && (
                  <span className="acts" role="group" aria-label="쪽">
                    <ActionButton className="btn small" lockedReason={page === 1 ? '첫 쪽입니다' : null} onClick={() => setPage(page - 1)}>앞쪽</ActionButton>
                    <span>{page}/{last}</span>
                    <ActionButton className="btn small" lockedReason={page >= last ? '마지막 쪽입니다' : null} onClick={() => setPage(page + 1)}>뒤쪽</ActionButton>
                  </span>
                )}
              </div>
              {/* 고르는 단추와 줄을 달리해, 빼기가 고르기를 푸는 것으로 읽히지 않게 한다(이슈 #657) */}
              <div className="acts picked" role="group" aria-label="고른 줄로 할 일">
                <span role="status">고른 줄 {count(picked.size)}</span>
                {look.removed
                  ? <ActionButton className="btn small" lockedReason={markLock} onClick={() => mark.mutate([...picked])}>{`고른 ${count(picked.size)}줄 되살리기`}</ActionButton>
                  : <ConfirmButton className="btn small" lockedReason={markLock} onConfirm={() => mark.mutate([...picked])}
                    warning={erase ? '고른 줄과 같은 출처의 줄이 모두 데이터에서 빠지고, 저장한 뒤에는 거둘 수 없습니다.' : '고른 줄이 학습 데이터에서 빠집니다. 되돌리려면 [뺀 줄]에서 되살리거나 [고치던 것 버리기]를 누릅니다.'}>{`고른 ${count(picked.size)}줄을 데이터에서 빼기`}</ConfirmButton>}
                {!look.removed && picked.size > 0 && <label><input type="checkbox" checked={erase} onChange={(event) => setErase(event.target.checked)} /> 지워 달라는 요청 <span className="hint">같은 출처의 줄이 모두 빠지고 다시 들지 않음. 저장한 뒤에는 거둘 수 없음</span></label>}
              </div>
              <ErrorNote error={mark.error} />
            </>
          )
        }}
      </Loaded>
    </>
  )
}
