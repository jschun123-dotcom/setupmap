import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useEffect, useMemo, useRef, useState } from 'react'
import { Link, useNavigate, useParams } from 'react-router'
import type { Overlay as OverlayData } from '../../api/types'
import { api, ApiError, call } from '../../api/client'
import ActionButton from '../../components/ActionButton'
import { caseKey } from '../../components/cases'
import { readTitle } from '../../components/examples'
import GateBlock from '../../components/GateBlock'
import { useGate } from '../../components/gates'
import Loaded, { ErrorNote } from '../../components/Loaded'
import Rooms from '../../components/map/Rooms'
import { roomsOf, SLOT, stateOf, type CellState } from '../../components/map/orgRooms'
import { dateTime } from '../../components/time'
import { TourLink } from '../../components/tour'
import { useTour } from '../../components/tourMode'
import { Decide, useDecide } from './access'

const CELL: Record<CellState, [text: string, look: string]> = { chosen: ['조사함', 'done'], empty: ['빈 곳', 'gap'], hidden: ['가려짐', 'hidden'] }

/** 방에서 연 판은 초점이 제목으로 온다. 표에서 연 것은 누르던 단추에 그대로 둔다. */
function PanelTitle({ name, focus }: { name: string; focus: boolean }) {
  const heading = useRef<HTMLHeadingElement>(null)
  useEffect(() => {
    if (!focus) return
    heading.current?.focus({ preventScroll: true })
    heading.current?.closest('section')?.scrollIntoView?.({ block: 'nearest' }) // 제목만이 아니라 판이 보이게
  }, [focus])
  return <h2 ref={heading} tabIndex={-1} style={{ marginTop: 0 }}>{name}</h2>
}

function View({ org, data }: { org: number; data: OverlayData }) {
  const client = useQueryClient()
  const navigate = useNavigate()
  const [slotId, setSlotId] = useState<number>()
  const [inRoom, setInRoom] = useState(false) // 방에서 열었나. 판을 누른 곳 가까이에 둔다
  const buttons = useRef(new Map<number, HTMLButtonElement>())
  const rooms = useMemo(() => roomsOf(data), [data])
  const [chosen, setChosen] = useState<number>()
  const target = data.targets.find((each) => each.case_id === chosen) ?? data.targets[0]
  const [asked, setAsked] = useState<number[]>([])
  const path = { org_id: org }
  const ask = useMutation({
    mutationFn: (owner_id: number) => call<unknown>(api.POST('/orgs/{org_id}/access-requests', { params: { path }, body: { owner_id } })),
    onSuccess: (_, owner_id) => setAsked((all) => [...all, owner_id]),
  })
  const hand = useMutation({
    mutationFn: (slot_id: number) => call(api.POST('/orgs/{org_id}/gaps', { params: { path }, body: { slot_id } })),
    onSuccess: (made) => {
      void client.invalidateQueries({ queryKey: ['cases'] })
      void navigate(`/cases/${made.case_id}/scope`)
    },
  })
  const reuse = useMutation({
    mutationFn: (body: { slot_id: number; candidate_id: number; case_id: number }) => call(api.POST('/orgs/{org_id}/reuse', { params: { path }, body })),
    onSuccess: (made) => Promise.all([client.invalidateQueries({ queryKey: caseKey(made.case_id) }), client.invalidateQueries({ queryKey: ['setup', made.setup_id] })]),
  })
  // 도는 동안 잠긴 단추는 새로 그려져 초점을 잃는다. 끝나면 누르던 단추로 돌려준다(키보드로 이어 쓸 수 있게)
  const pressed = useRef<string>(undefined)
  const busy = reuse.isPending || hand.isPending
  useEffect(() => {
    if (busy || !pressed.current) return
    if (document.activeElement === document.body) document.querySelector<HTMLElement>(`[data-act="${pressed.current}"]`)?.focus()
    pressed.current = undefined
  }, [busy])
  const nameOf = (owner: number) => data.members.find((each) => each.owner_id === owner)?.name ?? '구성원'
  const hiddenOwners = [...new Set(data.slots.flatMap((slot) => slot.cells.filter((cell) => cell.state === 'hidden').map((cell) => cell.owner_id)))]
  const waiting = hiddenOwners.filter((owner) => !asked.includes(owner))
  const g7 = useGate('G7', 'S6-M', waiting.map((owner) => ({ action: `${nameOf(owner)} 서가 열람 요청 보내기`, kind: 'request' })))
  const locked = data.slots.filter((slot) => stateOf(slot) === 'hidden')
  const slot = data.slots.find((each) => each.slot_id === slotId)
  const choose = (slot_id: number | undefined, room: boolean) => { setSlotId(slot_id); setInRoom(room); hand.reset(); reuse.reset() }
  const close = () => {
    if (slotId !== undefined) buttons.current.get(slotId)?.focus()
    choose(undefined, false)
  }
  const gaps = data.slots.filter((each) => stateOf(each) !== 'chosen').length

  const panel = slot && (
    <section key={slot.slot_id} className={inRoom ? 'panel room-panel' : 'panel'} aria-label={`고른 자리 ${slot.slot_name}`}
      onKeyDown={(event) => { if (inRoom && event.key === 'Escape' && !event.nativeEvent.isComposing) close() }}>
      {inRoom && <div className="bar"><button type="button" className="btn small" onClick={close}>닫기</button></div>}
      <PanelTitle name={slot.slot_name} focus={inRoom} />
      <p>쓸 수 있는 공유 분야 부품 {slot.parts.length}개</p>
      {slot.parts.length > 0 && (target
        ? (
          <p><label>가져갈 내 조사 <select value={target.case_id} onChange={(event) => { setChosen(Number(event.target.value)); reuse.reset() }}>
            {data.targets.map((each) => <option key={each.case_id} value={each.case_id}>{readTitle(each.title).name} ({each.into === 'shelf' ? '서가에 넣기' : '셋업에 넣기'})</option>)}
          </select></label></p>
        )
        : <p>부품을 가져갈 내 조사가 없습니다. 서가를 고르는 중이거나 셋업을 고치는 중인 조사에 넣을 수 있습니다. <TourLink to="/">새 조사 시작</TourLink></p>)}
      <ul>
        {slot.parts.map((part) => (
          <li key={part.candidate_id}>{part.name}{' '}
            <ActionButton className="btn small" aria-label={`${part.name} 부품만 가져다 쓰기`} lockedReason={!target ? '가져갈 내 조사가 없습니다' : reuse.isPending ? '가져오는 중' : null}
              data-act={`part-${part.candidate_id}`} onClick={() => { pressed.current = `part-${part.candidate_id}`; reuse.mutate({ slot_id: slot.slot_id, candidate_id: part.candidate_id, case_id: target!.case_id }) }}>부품만 가져다 쓰기</ActionButton>
          </li>
        ))}
      </ul>
      <div role="status">{reuse.isSuccess && (
        <p>
          <b>{slot.parts.find((part) => part.candidate_id === reuse.variables.candidate_id)?.name}</b>:{' '}
          {reuse.data.into === 'shelf' ? '내 조사의 서가에 넣고 골라 두었습니다. ' : '내 셋업에 넣었습니다. 검사를 통과하면 쓸 수 있습니다. '}
          <Link to={reuse.data.into === 'shelf' ? `/cases/${reuse.data.case_id}/shelf` : `/cases/${reuse.data.case_id}/setup/${reuse.data.setup_id}`}>{reuse.data.into === 'shelf' ? '서가에서 보기' : '셋업에서 보기'}</Link>
        </p>
      )}</div>
      {stateOf(slot) !== 'chosen' && (
        <ActionButton className="btn primary" needsEngine lockedReason={stateOf(slot) === 'hidden' ? g7.message : hand.isPending ? '맡기는 중' : null} data-act="hand" onClick={() => { pressed.current = 'hand'; hand.mutate(slot.slot_id) }}>
          이 자리만 조사 맡기기
        </ActionButton>
      )}
      <ErrorNote error={reuse.error} />
      <ErrorNote error={hand.error} />
    </section>
  )

  return (
    <>
      <Rooms rooms={rooms} open={inRoom ? slotId : undefined} onOpen={(slot_id) => (inRoom && slot_id === slotId ? close() : choose(slot_id, true))} buttons={buttons} />
      {inRoom && panel}
      <div className="scroll">
        <table className="grid-org">
          <thead><tr><th scope="col">분류 자리</th>{data.members.map((each) => <th scope="col" key={each.owner_id}>{each.name} 서가</th>)}<th scope="col">상태</th><th scope="col">할 일</th></tr></thead>
          <tbody>
            {data.slots.map((each) => {
              const state = stateOf(each)
              return (
                <tr key={each.slot_id} className={state === 'chosen' ? undefined : 'gaprow'}>
                  <th scope="row">{each.slot_name}</th>
                  {data.members.map((member) => {
                    // 답에 없는 칸을 빈 곳으로 보이지 않는다
                    const cell = each.cells.find((one) => one.owner_id === member.owner_id)
                    const [text, look] = cell ? CELL[cell.state] : ['자료 없음 - 확인 필요', 'hidden']
                    return <td key={member.owner_id} className={look}>{text}</td>
                  })}
                  <td><b>{SLOT[state]}</b></td>
                  <td><button type="button" className="btn small" aria-label={`${each.slot_name} 고르기`} aria-pressed={slotId === each.slot_id} onClick={() => choose(each.slot_id, false)}>고르기</button></td>
                </tr>
              )
            })}
          </tbody>
        </table>
      </div>
      {gaps === 0 && <p>빈 곳이 없습니다. 자리를 골라 부품만 가져다 쓸 수 있습니다.</p>}
      {hiddenOwners.length > 0 && (
        <GateBlock gate={g7} locks={locked.length ? locked.map((each) => `${each.slot_name} 조사 맡기기`) : ['가려진 서가 보기']}
          onAction={({ action }) => { const owner = waiting.find((each) => action === `${nameOf(each)} 서가 열람 요청 보내기`); if (owner !== undefined && !ask.isPending) ask.mutate(owner) }}>
          {asked.length > 0 && <p role="status">요청 보냄: {asked.map(nameOf).join(', ')}. 서가의 주인이 허용하면 보입니다.</p>}
        </GateBlock>
      )}
      <ErrorNote error={ask.error} />
      {!inRoom && panel}
    </>
  )
}

/** 내 서가를 누가 보겠다고 했고 누구에게 열려 있나. 주인이 허용하고 거둔다(결정 139). */
function MyShelf({ org }: { org: number }) {
  const key = ['org', org, 'mine'] // 겹친 지도는 다시 받지 않는다. 받을 때마다 열람 기록이 남는다
  const list = useQuery({ queryKey: key, queryFn: () => call(api.GET('/orgs/{org_id}/access-requests/mine', { params: { path: { org_id: org } } })) })
  const decide = useDecide(org, key)
  // 판을 바꾸는 동안의 옛 서버에는 이 목록이 없다
  if (!list.data && list.error instanceof ApiError && [404, 405].includes(list.error.status)) return null
  return (
    <section aria-label="내 서가의 열람">
      <h2>내 서가의 열람</h2>
      <p className="hint">허용한 사람에게 이 조직에서 한 내 조사가 보입니다. 거두면 다시 가려집니다. 조직의 정책이 '조직 전체'이면 허용과 상관없이 모두에게 보입니다.</p>
      <ErrorNote error={decide.error} />
      <Loaded query={list}>
        {(rows) => rows.length === 0 ? <p>내 서가에 온 요청이 없습니다.</p> : (
          <table className="plain">
            <thead><tr><th scope="col">요청자</th><th scope="col">요청한 때</th><th scope="col">처리</th></tr></thead>
            <tbody>
              {rows.map((row) => <tr key={row.request_id}><td>{row.requester_name}</td><td>{dateTime(row.requested_at)}</td><td><Decide row={row} decide={decide} /></td></tr>)}
            </tbody>
          </table>
        )}
      </Loaded>
    </section>
  )
}

/** 조직 서가, 구성원 화면(S6-M). */
export default function Overlay() {
  const org = Number(useParams().org)
  const tour = useTour()
  const overlay = useQuery({
    queryKey: ['org', org, 'overlay'],
    queryFn: () => call(api.GET('/orgs/{org_id}/overlay', { params: { path: { org_id: org } } })),
  })
  return (
    <section>
      <h1>조직 서가</h1>
      <p>같은 분류 자리 위에 구성원의 서가를 겹쳐, 이미 조사한 곳과 빈 곳을 보입니다. 방이나 표에서 자리를 고르면 부품을 가져다 쓰거나 그 자리의 조사를 맡길 수 있습니다.</p>
      <Loaded query={overlay}>{(data) => <View key={org} org={org} data={data} />}</Loaded>
      {!tour && <MyShelf key={`mine-${org}`} org={org} />}
    </section>
  )
}
