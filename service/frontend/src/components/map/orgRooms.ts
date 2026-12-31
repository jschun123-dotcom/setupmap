import type { Overlay } from '../../api/types'
import { STAGES, type Stage } from '../stages'
import { STAGE_BY_SLOT } from './layout'

export type OrgSlot = Overlay['slots'][number]
export type CellState = OrgSlot['cells'][number]['state']

/** 자리 전체: 하나라도 조사했으면 조사됨. 가려진 서가가 걸렸으면 빈 곳이라고 단정하지 않는다(FR-070·071). */
export function stateOf(slot: OrgSlot): CellState {
  if (slot.cells.some((cell) => cell.state === 'chosen')) return 'chosen'
  return slot.cells.some((cell) => cell.state === 'hidden') ? 'hidden' : 'empty'
}
export const SLOT: Record<CellState, string> = { chosen: '조사됨', empty: '빈 곳', hidden: '가려진 서가 있음' }

export interface Person { name: string; /** members 에서의 차례. 옷 색과 표시를 정한다 */ seat: number }
export interface Room {
  slot_id: number
  slot: string
  stage?: Stage
  state: CellState
  /** 조사가 고른 것이 있는 구성원 */
  chosen: (Person & { count: number })[]
  /** 이 자리가 가려진 구성원. 표의 '가려짐' 칸과 같고, 수와 부품은 읽지 않는다 */
  hidden: Person[]
}

/**
 * 조직 서가의 방들, 흐름 차례(같은 단계 안은 서버가 준 차례, 단계를 모르는 자리는 맨 뒤).
 * 수는 칸의 상태가 chosen 일 때만 읽고 부품은 아예 읽지 않는다. 가려진 서가의 것이 그림으로 새지 않게 하려는 것이다.
 */
export function roomsOf({ slots, members }: Pick<Overlay, 'slots' | 'members'>): Room[] {
  const order = (stage: Stage | undefined) => (stage ? STAGES.findIndex(([key]) => key === stage) : STAGES.length)
  return slots.map((slot): Room => {
    const people = (state: CellState) => members.flatMap(({ owner_id, name }, seat) => {
      const cell = slot.cells.find((each) => each.owner_id === owner_id && each.state === state)
      return cell ? [{ name, seat, cell }] : []
    })
    return {
      slot_id: slot.slot_id, slot: slot.slot_name, stage: STAGE_BY_SLOT[slot.slot_name], state: stateOf(slot),
      chosen: people('chosen').map(({ name, seat, cell }) => ({ name, seat, count: cell.chosen_count ?? 0 })),
      hidden: people('hidden').map(({ name, seat }) => ({ name, seat })),
    }
  }).sort((a, b) => order(a.stage) - order(b.stage))
}

export const pickedIn = (room: Room) => room.chosen.reduce((sum, { count }) => sum + count, 0)
/** 화면 낭독이 읽는 말. 그림에 보이는 것을 모두 글로 */
export const spokenRoom = (room: Room) => [
  room.slot, SLOT[room.state],
  ...room.chosen.map(({ name, count }) => `${name} 조사가 고른 것 ${count}`),
  ...room.hidden.map(({ name }) => `${name} 가려짐`),
].join(', ')
