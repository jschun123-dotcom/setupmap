import { useEffect, useMemo, useRef, useState } from 'react'
import { useNavigate } from 'react-router'
import type { components } from '../../api/schema'
import type { CaseDetail, Shelf, ShelfItem } from '../../api/types'
import ActionButton from '../ActionButton'
import { isRunning, type ScopePlan } from '../cases'
import { Gloss } from '../Gloss'
import { ErrorNote } from '../Loaded'
import { READ_ONLY, useSelection } from '../selection'
import { CandidateDrawer } from '../shelf'
import { stageName } from '../stages'
import UsedBy from '../UsedBy'
import Board from './Board'
import { islandsOf, missedText, stateText, type Island, type Missed } from './islands'

const NOTHING: Shelf = {}

/** 여기 조사 맡기기가 잠기는 까닭. 첫 조사가 끝나야 볼 곳을 더할 수 있다(Extra). */
function askLock(status: CaseDetail['status']) {
  if (status === 'researching') return '조사가 끝나면 이 자리를 더 맡길 수 있습니다'
  if (status === 'extra_researching') return READ_ONLY
  if (status === 'scope_pending') return '범위안을 확인해야 조사를 시작합니다'
  if (status === 'aborted') return '중단된 조사입니다'
  return null
}

const SAYS: Record<Exclude<Island['fog'], 'clear'>, string> = {
  thin: '찾아봤지만 읽은 원문이 없습니다.',
  searching: '조사 중입니다. 첫 원문을 읽으면 켜집니다.',
  unseen: '아직 찾아보지 않은 자리입니다. 쓸 만한 것이 없다는 뜻이 아닙니다.',
}

/** 이 자리에서 놓쳤을 정도(결정 112). 값이 없는 것과 0 을 가르고, 확신과 다른 수라는 말을 함께 둔다. */
function MissedHere({ of, here }: { of: NonNullable<Missed>; here: Island['missed'] }) {
  return (
    <section className="isles-missed" aria-label="이 자리에서 놓쳤을 정도">
      <b>이 자리에서 놓쳤을 정도</b>
      <p>{of.status === 'no_list' ? of.line : here ? here.line : '값 없음. 이 조사에는 자리마다 적어 둔 수가 없습니다.'}</p>
      {here && !!of.slot_unknown && <p>다른 목록에만 있던 것 가운데 {of.slot_unknown}개는 어느 자리의 것인지 몰라 어느 칸에도 세지 않았습니다.</p>}
      <p className="hint">{of.note}</p>
    </section>
  )
}

/** 칸을 누르면 열리는 판: 찾은 것, 고르기, 근거, 여기 조사 맡기기 */
function Panel({ id, island, missed, detail, selection, unready, onClose }: {
  id: number
  island: Island
  missed: Missed
  detail: CaseDetail
  selection: ReturnType<typeof useSelection>
  /** 아직 고를 수 없는 까닭(첫 조사가 도는 중) */
  unready: string | null
  onClose: () => void
}) {
  const navigate = useNavigate()
  const heading = useRef<HTMLHeadingElement>(null)
  const [source, setSource] = useState<ShelfItem>()
  useEffect(() => heading.current?.focus({ preventScroll: true }), [])
  const { picked, save, toggle, lockOf } = selection
  // 조사가 고른 것을 위에. 누를 때마다 줄이 옮겨 다니지 않게 내 고르기로는 차례를 바꾸지 않는다
  const items = [...island.items].sort((a, b) => Number(b.selected ?? false) - Number(a.selected ?? false) || Number(b.has_evidence ?? false) - Number(a.has_evidence ?? false))
  return (
    <>
      <section className="isles-panel" aria-labelledby="isle-title" onKeyDown={(event) => { if (event.key === 'Escape' && !event.nativeEvent.isComposing) onClose() }}>
        <div className="bar">
          <span className="hint">{stageName(island.stage)}</span>
          <button type="button" className="btn small" onClick={onClose}>닫기</button>
        </div>
        <h3 id="isle-title" ref={heading} tabIndex={-1}>{island.slot}</h3>
        <p className="hint">{[stateText(island), missedText(island)].filter(Boolean).join(' · ')}</p>
        {island.late && <p>{island.late}입니다. 처음 보인 범위안에는 없었습니다.</p>}
        {island.fog !== 'clear' && <p>{SAYS[island.fog]}</p>}
        {island.fog === 'unseen' && island.skipped && <p>범위안에서 안 보기로 함: {island.skipped}</p>}
        {island.blocked.length > 0 && (
          <div className="isles-blocked"><b>막힌 곳 {island.blocked.length}</b>
            <ul>{island.blocked.map(({ site, reason }, n) => <li key={n}>{site}: {reason}</li>)}</ul>
          </div>
        )}
        {items.length > 0 && (
          <ul className="isles-items">
            {items.map((item) => {
              const on = picked.has(item.candidate_id!)
              return (
                <li key={item.candidate_id} className={on ? 'on' : undefined}>
                  <div className="name"><b>{item.name}</b><span className="tag">{on ? '고름' : '고르지 않음'}</span></div>
                  <Gloss text={item.gloss} />
                  <UsedBy of={item.used_by} />
                  {item.against && <p className="against">{item.against}</p>}
                  {/* 이유는 조사가 적은 것이다. 내가 바꿔 골라도 내 이유처럼 보이지 않게 누구의 것인지 적는다 */}
                  {item.reason && <p className="reason"><b>{item.selected || item.put_back ? '조사가 고른 이유' : '조사가 뺀 까닭'}</b>{item.reason}</p>}
                  {on && item.my_reason && <p className="reason"><b>내가 고친 이유</b>{item.my_reason}</p>}
                  <div className="acts">
                    <ActionButton className="btn small" aria-label={`${item.name} ${on ? '고르기 취소' : '고르기'}`} lockedReason={unready ?? lockOf(item)} onClick={() => toggle(item.candidate_id!)}>{on ? '고르기 취소' : '고르기'}</ActionButton>
                    {item.has_evidence
                      ? <button type="button" className="btn small" aria-label={`${item.name} 근거`} onClick={() => setSource(item)}>근거 보기</button>
                      : <span className="hint">읽은 원문 없음</span>}
                  </div>
                </li>
              )
            })}
          </ul>
        )}
        {missed && <MissedHere of={missed} here={island.missed} />}
        <p className="hint" role="status">{save.isPending ? '저장하는 중' : save.isSuccess ? '저장했습니다. 확정은 서가 탭에서 합니다.' : ''}</p>
        <ErrorNote error={save.error} />
        {/* 켜진 칸에도 둔다. 찾은 것이 모자라면 그 자리를 더 찾게 해야 한다. 조사가 도는 동안에는 까닭과 함께 잠긴다 */}
        <ActionButton className="btn go" lockedReason={askLock(detail.status)}
          onClick={() => navigate(`/cases/${id}/extra?place=${encodeURIComponent(`${island.slot}: 이 목적에 쓸 만한 것`)}`)}>여기 조사 맡기기</ActionButton>
      </section>
      {source && (
        <CandidateDrawer key={source.candidate_id} caseId={id} onClose={() => setSource(undefined)}
          candidate={{ candidate_id: source.candidate_id!, name: source.name ?? '', gloss: source.gloss, badge: source.badge ?? 'unverified', selected: !!source.selected }} />
      )}
    </>
  )
}

/** 눌러 쓰는 켜지는 칸의 판(결정 087, #593). 고르기는 서가 표와 같은 것을 쓴다. */
export default function Isles({ id, detail, shelf = NOTHING, flow, plan, missed }: {
  id: number
  detail: CaseDetail
  shelf?: Shelf
  flow?: components['schemas']['Flow']
  plan?: ScopePlan
  missed?: Missed
}) {
  const selection = useSelection(id, detail, shelf)
  const chosen = [...selection.picked].join()
  const islands = useMemo(
    () => islandsOf({ shelf, flow, plan, status: detail.status, missed, picked: new Set(chosen ? chosen.split(',').map(Number) : []) }),
    [shelf, flow, plan, detail.status, missed, chosen],
  )
  const [open, setOpen] = useState<string>()
  const buttons = useRef(new Map<string, HTMLButtonElement>())
  const at = islands.findIndex(({ slot }) => slot === open)
  const close = () => {
    if (open) buttons.current.get(open)?.focus()
    setOpen(undefined)
  }

  // 조사가 도는 동안 바뀐 칸을 한 번 읽어 준다
  const [news, setNews] = useState('')
  const said = useRef<Map<string, string>>(undefined)
  useEffect(() => {
    const now = new Map(islands.map((island) => [island.slot, island.fog === 'clear' ? `읽은 원문 ${island.read}` : stateText({ ...island, picked: 0 })]))
    const changed = [...now].filter(([slot, text]) => said.current && said.current.get(slot) !== text)
    said.current = now
    if (changed.length > 0) setNews(changed.map(([slot, text]) => `${slot}, ${text}`).join('. '))
  }, [islands])

  const unseen = islands.filter(({ fog }) => fog === 'unseen').length
  const unready = isRunning(detail.status) && !shelf.read_only ? '조사가 끝나면 고를 수 있습니다' : shelf.bundle_version === undefined ? '아직 고를 수 있는 서가가 없습니다' : null
  return (
    <div className="isles-box">
      <div className="isles-top">
        <span>못 본 곳 <b className="num">{unseen}</b> / {islands.length}</span>
        <span>고른 것 <b className="num">{selection.picked.size}</b></span>
        <ul className="isles-legend" aria-label="지도 읽는 법">
          <li><i className="won" />고른 것</li><li><i />원문을 읽음</li><li><i className="going" />조사 중이거나, 찾아봤지만 읽은 원문 없음</li><li><i className="left" />못 본 곳</li>
          {missed?.slots && <li>놓침: 다른 목록을 보고서야 찾은 것</li>}
        </ul>
      </div>
      <div className={at < 0 ? 'isles-stand' : 'isles-stand with-panel'}>
        <Board islands={islands} picked={selection.picked} open={open} onOpen={(slot) => (slot === open ? close() : setOpen(slot))} buttons={buttons} />
        {at >= 0 && <Panel key={open} id={id} island={islands[at]!} missed={missed} detail={detail} selection={selection} unready={unready} onClose={close} />}
      </div>
      <p className="sr" role="status">{news}</p>
    </div>
  )
}
