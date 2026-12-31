import { useQuery } from '@tanstack/react-query'
import { useState, type ReactNode } from 'react'
import { api, call } from '../api/client'
import type { components } from '../api/schema'
import { caseKey, isRunning, useCase, useCaseId } from './cases'
import EmptyValue from './EmptyValue'
import Loaded from './Loaded'
import { CandidateDrawer } from './shelf'

type FlowData = components['schemas']['Flow']
type Item = FlowData['items'][number]
type Source = FlowData['sources'][number]
/** 한 줄: 결과와 이유가 같은 후보들. 고른 것과 견주어 뺀 것은 이유가 저마다라 하나씩이다 */
interface Line { outcome: Item['outcome']; reason?: string; items: Item[] }

const OUT: Record<Exclude<Item['outcome'], 'selected'>, string> = { not_selected: '고르지 않음', discarded: '버림', blocked: '막혀서 못 엶', waiting: '아직 정하지 않음' }
const ORDER: Item['outcome'][] = ['selected', 'not_selected', 'waiting', 'blocked', 'discarded']
const SHOWN = 3 // 이유가 같은 줄에서 바로 보이는 이름 수. 나머지는 펼친다

function linesOf(items: Item[]): Line[] {
  const lines: Line[] = []
  for (const outcome of ORDER) {
    for (const item of items.filter((each) => each.outcome === outcome)) {
      const same = lines.find((line) => line.outcome === outcome && line.reason === item.reason)
      if (same) same.items.push(item)
      else lines.push({ outcome, reason: item.reason, items: [item] })
    }
  }
  return lines
}

function From({ source }: { source: Source | undefined }) {
  if (!source) return <>들어온 길 <EmptyValue kind="unset" /></>
  if (source.kind === 'reopen') return <><b>따로 들어온 것</b><span className="src">검색이 아니라 비교 목록, 조직 서가, 사람이 들여옴</span></>
  return (
    <>
      {source.kind === 'page' && <span className="src">볼 곳에서 바로</span>}
      <b>{source.text || <EmptyValue kind="unset" />}</b>
      <span className="src">{[source.field, source.site].filter(Boolean).join(' · ')}</span>
      {source.blocked.map((each, index) => <span className="src blocked" key={index}>못 본 곳 {each.site}: {each.reason}</span>)}
    </>
  )
}

function Row({ line, first, onOpen }: { line: Line; first: ReactNode; onOpen: (item: Item) => void }) {
  const picked = line.outcome === 'selected'
  const name = (item: Item) => <li key={item.candidate_id}><button type="button" className="name" onClick={() => onOpen(item)}>{item.name}</button></li>
  const reason = line.reason || <EmptyValue kind="unset" />
  return (
    <tr className={picked ? 'to-chosen' : 'to-out'}>
      {first}
      <td className="came">
        <ul>{line.items.slice(0, SHOWN).map(name)}</ul>
        {line.items.length > SHOWN && <details><summary>같은 이유 {line.items.length - SHOWN}개 더</summary><ul>{line.items.slice(SHOWN).map(name)}</ul></details>}
      </td>
      {line.outcome === 'selected'
        ? <><td className="pass" aria-label="빠지지 않음" /><td className="end"><div className="box"><b>고름</b> {reason}</div></td></>
        : <><td className="end"><div className="box"><b>{OUT[line.outcome]}{line.items.length > 1 && ` ${line.items.length}`}</b> {reason}</div></td><td className="none" aria-label="고르지 않음" /></>}
    </tr>
  )
}

function Follow({ id, data }: { id: number; data: FlowData }) {
  const [slot, setSlot] = useState('')
  const [open, setOpen] = useState<Item>()
  const slots = [...new Set(data.items.map((item) => item.slot))]
  const groups = [...data.sources, undefined]
    .map((source) => ({ source, items: data.items.filter((item) => item.source_no === (source?.source_no ?? null) && (!slot || item.slot === slot)) }))
    .filter(({ source, items }) => items.length > 0 || (source && source.kind !== 'reopen' && (!slot || source.field === slot)))
  return (
    <>
      {slots.length > 1 && (
        <p><label className="follow-slot">자리 <select value={slot} onChange={(event) => setSlot(event.target.value)}>
          <option value="">모두</option>
          {slots.map((each) => <option key={each}>{each}</option>)}
        </select></label></p>
      )}
      {data.late_slots && <p className="hint">{data.late_slots.label}: {data.late_slots.slots.join(', ')}</p>}
      <table className="follow">
        <thead>
          <tr>
            <th scope="col">검색어</th>
            <th scope="col">들어온 것 <b className="n" data-testid="들어옴">{data.collected}</b><span className="src">되살리거나 다시 엶 <b data-testid="다시 엶">{data.reopened}</b></span></th>
            <th scope="col">빠진 것과 이유<span className="src">버림 <b data-testid="버림">{data.discarded}</b> · 고르지 않음 <b data-testid="고르지 않음">{data.not_selected}</b></span></th>
            <th scope="col">고른 것과 이유 <b className="n" data-testid="골라짐">{data.selected}</b></th>
          </tr>
        </thead>
        {groups.map(({ source, items }) => {
          const lines = linesOf(items)
          const from = <th scope="rowgroup" className="from" rowSpan={Math.max(1, lines.length)}><From source={source} /></th>
          return (
            <tbody key={source?.source_no ?? 0}>
              {lines.length === 0 && <tr>{from}<td colSpan={3} className="nothing">새로 들어온 것 없음</td></tr>}
              {lines.map((line, index) => <Row key={line.items[0]!.candidate_id} line={line} first={index === 0 && from} onOpen={setOpen} />)}
            </tbody>
          )
        })}
      </table>
      <p className="hint">여러 검색에 나온 것은 처음 찾은 검색에 한 번만 있습니다. 위 수는 조사 전체에서 센 것이고, 다시 판정한 것은 두 칸에 모두 셉니다.</p>
      {open && (
        <CandidateDrawer key={open.candidate_id} caseId={id} onClose={() => setOpen(undefined)}
          candidate={{ candidate_id: open.candidate_id, name: open.name, badge: open.badge, selected: open.outcome === 'selected' }} />
      )}
    </>
  )
}

export const useFlow = (id: number, running: boolean, enabled = true) =>
  useQuery({
    queryKey: [...caseKey(id), 'flow'],
    queryFn: () => call(api.GET('/cases/{case_id}/flow', { params: { path: { case_id: id } } })),
    enabled,
    refetchInterval: running ? 5_000 : false,
  })

/** 순서도 탭(FR-038): 검색어 → 들어온 것 → 빠진 이유 → 고른 것을 한 줄로 따라간다. 수는 서버가 사건 기록에서 센 그대로다. */
export default function Flow() {
  const id = useCaseId()
  const running = isRunning(useCase(id).data?.status)
  const flow = useFlow(id, running)
  return (
    <section>
      <h2>순서도</h2>
      <p>왼쪽 검색어에서 오른쪽으로 따라가면 무엇이 들어왔고, 왜 빠졌고, 무엇이 남았는지 보입니다. 이름을 누르면 근거가 열립니다.</p>
      <Loaded query={flow} missing={<p>조사가 시작되면 나옵니다.</p>}>
        {(data) => (data.sources.length + data.items.length === 0 ? <p>조사가 시작되면 나옵니다.</p> : <Follow id={id} data={data} />)}
      </Loaded>
    </section>
  )
}
