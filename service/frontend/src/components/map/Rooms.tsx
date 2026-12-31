import type { CSSProperties, RefObject } from 'react'
import thingsUrl from './art/room-things.png?inline'
import roomsUrl from './art/rooms.png?inline'
import spritesUrl from './art/sprites.png?inline'
import { STAGES } from '../stages'
import { shortName } from './islands'
import { ICON, ICONS, ROOM, ROOM_SHEET, ROOM_THINGS, ROOM_THINGS_SHEET, SHEET, THINGS } from './layout'
import { pickedIn, SLOT, spokenRoom, type Room } from './orgRooms'

const NAMES = 2 // 방에 앉는 사람과 이름표. 나머지는 '외 n명'
const MARKS = ['●', '▲', '■']

const percent = (part: number, whole: number) => `${(part / whole) * 100}%`
/** 그림 한 장(sheet)에서 한 조각(from)을 방 안의 자리(at)에 놓는다. 방의 크기에 맞춰 커지게 모두 비율로 */
function Piece({ url, sheet, from: [x, y, w, h], at: [left, top] }: {
  url: string
  sheet: readonly [number, number]
  from: readonly [number, number, number, number]
  at: readonly [number, number]
}) {
  const style: CSSProperties = {
    left: percent(left, ROOM[0]), top: percent(top, ROOM[1]), width: percent(w, ROOM[0]), height: percent(h, ROOM[1]),
    backgroundImage: `url(${url})`, backgroundSize: `${percent(sheet[0], w)} ${percent(sheet[1], h)}`,
    backgroundPosition: `${percent(x, sheet[0] - w || 1)} ${percent(y, sheet[1] - h || 1)}`,
  }
  return <i style={style} />
}
const thing = (name: keyof typeof ROOM_THINGS, at: readonly [number, number]) => <Piece url={thingsUrl} sheet={ROOM_THINGS_SHEET} from={ROOM_THINGS[name]} at={at} />

function Inside({ room }: { room: Room }) {
  const known = ICONS.indexOf(room.slot)
  const lit = room.state === 'chosen'
  const [x, y, w, h] = THINGS.flag
  return (
    <span className="room-art" aria-hidden="true">
      <Piece url={roomsUrl} sheet={ROOM_SHEET} from={[(known < 0 ? ICONS.length : known) * ROOM[0], 0, ...ROOM]} at={[0, 0]} />
      {!lit && <span className="room-shade" />}
      {known >= 0 && <Piece url={spritesUrl} sheet={SHEET} from={[known * ICON, lit ? 0 : ICON, ICON, ICON]} at={[9, 19]} />}
      {room.hidden.length > 0 && thing('lock', lit ? [45, 18] : [26, 52])}
      {/* 깃발은 하나만. 여럿이면 좁은 방에서 엉킨다. 수는 이름표에 글로 있다 */}
      {pickedIn(room) > 0 && <Piece url={spritesUrl} sheet={SHEET} from={[x, y, w, h]} at={[46, 39]} />}
      {room.chosen.slice(0, NAMES).map(({ seat }, n) => <span key={seat}>{thing(`man${(seat % 3) as 0 | 1 | 2}`, [[47, 57], [28, 57]][n] as [number, number])}</span>)}
    </span>
  )
}

function Tags({ room }: { room: Room }) {
  const rest = room.chosen.length - NAMES
  return (
    <span className="room-tags">
      {room.chosen.slice(0, NAMES).map(({ name, seat, count }) => <em key={seat}><i className={`seat${seat % 3}`}>{MARKS[seat % 3]}</i>{name} <b>{count}</b></em>)}
      {rest > 0 && <em>외 {rest}명</em>}
      {room.hidden.length > 0 && <em>{room.hidden.length === 1 ? `${room.hidden[0]!.name} 가려짐` : `가려진 서가 ${room.hidden.length}`}</em>}
      {room.state === 'empty' && <em className="gap">{SLOT.empty}</em>}
    </span>
  )
}

/** 조직 서가의 방 그림(결정 087). 방마다 진짜 단추이고 차례는 흐름 차례다. 움직이는 것이 없어 가만히 둘 때 일하지 않는다. */
export default function Rooms({ rooms, open, onOpen, buttons }: {
  rooms: Room[]
  open: number | undefined
  onOpen: (slot_id: number) => void
  /** 닫을 때 누르던 방으로 돌아가려고 단추를 모아 둔다 */
  buttons: RefObject<Map<number, HTMLButtonElement>>
}) {
  return (
    <div className="rooms-box">
      <div className="isles-top">
        <span>빈 곳 <b className="num">{rooms.filter(({ state }) => state === 'empty').length}</b> / {rooms.length}</span>
        <span>조사된 자리 <b className="num">{rooms.filter(({ state }) => state === 'chosen').length}</b></span>
        <ul className="isles-legend" aria-label="방 그림 읽는 법">
          <li>깃발: 조사가 고른 것</li><li>사람: 고른 것이 있는 구성원</li><li>어두운 방: 빈 곳</li><li>자물쇠: 가려진 서가</li>
        </ul>
      </div>
      <div className="rooms">
        {rooms.map((room, index) => {
          const at = STAGES.findIndex(([key]) => key === room.stage)
          const first = rooms[index - 1]?.stage !== room.stage
          return (
            <button key={room.slot_id} type="button" className={`room is-${room.state} ${room.stage ?? ''}`} aria-label={spokenRoom(room)} aria-expanded={open === room.slot_id}
              ref={(element) => { if (element) buttons.current.set(room.slot_id, element); else buttons.current.delete(room.slot_id) }}
              onClick={() => onOpen(room.slot_id)}>
              <span className="room-stage">{first && at >= 0 && <><b>{at + 1}</b>{STAGES[at]![1]}</>}</span>
              <Inside room={room} />
              <span className="room-name">{shortName(room.slot)}</span>
              <Tags room={room} />
            </button>
          )
        })}
      </div>
    </div>
  )
}
