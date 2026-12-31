import { useQueryClient } from '@tanstack/react-query'
import { useEffect, useRef, useState, type ReactNode } from 'react'
import type { CaseDetail, ShelfItem } from '../api/types'
import { caseKey, isRunning, useScope } from './cases'
import { useFlow } from './Flow'
import { Gloss } from './Gloss'
import { ErrorNote } from './Loaded'
import Board from './map/Board'
import { islandsOf } from './map/islands'
import { MovingRow, SubtleNumber, useRows } from './motion'
import { CandidateDrawer, useShelf } from './shelf'
import UsedBy from './UsedBy'

/** 쌓이는 줄. 받은 뒤에 처음 그려, 화면을 열 때 이미 있던 것은 움직이지 않는다 */
function Feed({ items, onSource }: { items: ShelfItem[]; onSource: (item: ShelfItem) => void }) {
  return useRows(items, (item) => String(item.candidate_id)).map((row) => {
    const { item } = row
    return (
      <MovingRow key={row.key} row={row} className="found-row">
        <span className="slot">{item.slot}</span>
        <div>
          <h3>{item.name}</h3>
          <Gloss text={item.gloss} />
          {item.reason && <p>{item.reason}</p>}
          <UsedBy of={item.used_by} />
        </div>
        {item.has_evidence && <button type="button" className="btn small" aria-label={`${item.name} 근거`} onClick={() => onSource(item)}>근거 보기</button>}
      </MovingRow>
    )
  })
}

/**
 * 기다림 화면: 조사하는 동안 먼저 나온 것과 고른 까닭이 나온 차례로 쌓인다.
 * 서버는 모든 자리의 이름을 먼저 모으고 그다음에 읽고 고르므로, 앞부분에는 수만 늘어난다.
 * 보는 동안 조사가 끝나면 쌓인 것을 그대로 둔다.
 */
export default function Found({ id, status, children }: { id: number; status: CaseDetail['status']; children: ReactNode }) {
  const running = isRunning(status)
  const [watched, setWatched] = useState<CaseDetail['status']>()
  if (running && watched !== status) setWatched(status)
  const shelf = useShelf(id, watched !== undefined, running)
  const flow = useFlow(id, running, watched !== undefined)
  const scope = useScope(id, watched !== undefined)
  const client = useQueryClient()
  const ran = useRef(running)
  useEffect(() => {
    // 마지막으로 받은 뒤에 고른 것까지 받는다
    if (ran.current && !running) void client.invalidateQueries({ queryKey: caseKey(id) })
    ran.current = running
  }, [client, id, running])

  // 추가 조사면 앞 조사에서 온 것은 '먼저 나온 것'이 아니다
  const items = (shelf.data?.items ?? []).filter((item) => watched === 'researching' || item.is_extra)
  // 서버는 몇 번째 추가 조사에서 나왔는지 주지 않는다(is_extra 는 첫 조사가 아니라는 말). 범위안이 2판일 때만 모두 이번 것이고,
  // 그 뒤로는 앞의 추가 조사 것과 가를 수 없으므로 화면의 글을 그렇게 적는다
  const mixed = watched === 'extra_researching' && !scope.isPending && scope.data?.version_no !== 2
  const title = mixed ? '추가 조사에서 나온 것' : '먼저 나온 것'
  const picks = new Map(items.filter((item) => item.selected).map((item) => [item.candidate_id!, item]))
  // 서버의 차례는 자리의 차례라 새것이 가운데에 끼어든다. 처음 본 차례를 지켜 아래로 쌓는다
  const [order, setOrder] = useState<number[]>([])
  const fresh = [...picks.keys()].filter((each) => !order.includes(each))
  if (fresh.length > 0) setOrder([...order, ...fresh])
  const picked = new Set(picks.keys())
  const rows = order.flatMap((each) => picks.get(each) ?? [])
  // 원문의 수가 아니다. 같은 원문이 여러 후보의 근거일 수 있고, 서버는 원문을 가르는 번호를 주지 않는다
  const read = items.filter((item) => item.has_evidence).length
  const [source, setSource] = useState<ShelfItem>()

  if (!watched) return children
  return (
    <div className="cols found">
      <section aria-label={title}>
        <h2>{title} <span className="num">{shelf.data && <SubtleNumber value={rows.length} />}</span></h2>
        {running && <p className="hint">다 볼 때까지 바뀔 수 있습니다.</p>}
        {mixed && <p className="hint">앞서 한 추가 조사에서 나온 것도 함께 있습니다.</p>}
        {!shelf.data && <ErrorNote error={shelf.error} />}
        {running && rows.length === 0 && <p>{mixed ? '조사하는 중입니다.' : read === 0 ? '아직 이름을 모으는 중입니다.' : '읽는 중입니다.'} 고른 것과 까닭이 여기에 나옵니다.</p>}
        <div aria-live="polite">
          {shelf.data && <Feed items={rows} onSource={setSource} />}
        </div>
      </section>
      <aside>
        <h2>{!running ? '끝남' : mixed ? '조사하는 중' : read === 0 ? '이름을 모으는 중' : '읽고 고르는 중'}</h2>
        <p>근거가 있는 후보 <b className="num" data-testid="근거가 있는 후보">{shelf.data && <SubtleNumber value={read} />}</b></p>
        {children}
        {/* 범위안과 찾은 기록까지 받은 뒤에 그린다. 하나라도 없으면 찾는 중인 칸을 못 본 곳이라 하게 된다 */}
        {shelf.data && flow.data && scope.data && <Board islands={islandsOf({ shelf: shelf.data, flow: flow.data, plan: scope.data, status, picked })} picked={picked} />}
      </aside>
      {source && (
        <CandidateDrawer key={source.candidate_id} caseId={id} onClose={() => setSource(undefined)}
          candidate={{ candidate_id: source.candidate_id!, name: source.name ?? '', gloss: source.gloss, badge: source.badge ?? 'unverified', selected: !!source.selected }} />
      )}
    </div>
  )
}
