import type { FogMap, Slot } from '../types'
import { cells, fit, isUnseen, NAMES, SHORT } from './map'

/** 색은 웹의 어두운 판(service/frontend/src/styles/tokens.css)과 같음 */
export const BACK = '#14191f'
export const TEXT = '#f0f4f7'
export const DIM = '#b0bcc7'
export const MARK = '#f3b63f'
const DARK_INK = '#14191f'
/** 켜짐(읽음), 이름만 나옴, 못 본 곳. 색만으로 갈리지 않게 칸마다 말로도 적음 */
const LIT = { back: '#d6e6ef', color: DARK_INK }
const HALF = { back: '#4a5b6b', color: '#ffffff' }
const UNLIT = { back: '#2b343e', color: '#c3cdd6' }
/** 입력창 위의 띠에만 쓰는 색 */
const INK = '#18212b'
const GOLD = '#f0b93a'
const FOG = '#b4c0ca'
const MIST = '#d6dee4'

export type Run = { text: string; color?: string; back?: string; isBold?: boolean }

function mix(a: string, b: string, share: number): string {
  const of = (c: string, i: number) => parseInt(c.slice(1 + i * 2, 3 + i * 2), 16)
  return '#' + [0, 1, 2].map(i => Math.round(of(a, i) * (1 - share) + of(b, i) * share).toString(16).padStart(2, '0')).join('')
}

/** 칸의 둘째 줄: 읽은 칸과 못 본 칸이 말로 갈림 */
export function status(slot: Slot): string {
  if (slot.read > 0) return `읽음 ${slot.read}`
  if (slot.closed) return slot.closed.split(':')[0]!.trim()
  if (slot.picks.length) return '읽지 않음'
  return slot.found ? `후보 ${slot.found}` : '못 본 곳'
}

/** 칸 하나. 이름, 상태, 고른 수. 읽으면 켜지고 못 본 곳은 어두움. width 에는 칸 사이의 빈 한 칸이 들어 있음. 판이 낮으면(isShort) 고른 수를 둘째 줄에 붙임 */
export function cell(key: string, slot: Slot, width: number, now: string, isShort = false): Run[][] {
  const room = width - 1
  const face = now ? { back: MARK, color: DARK_INK } : slot.read ? LIT : slot.found ? HALF : UNLIT
  const line = (text: string, more: Partial<Run> = {}): Run[] => [{ text: fit(cells(text) < room ? ` ${text}` : text, room), ...face, ...more }, { text: ' ' }]
  const name = cells(NAMES[key]!) <= room ? NAMES[key]! : (SHORT[key] ?? NAMES[key]!)
  const last = slot.picks.length ? line(`고름 ${slot.picks.length}`, { back: MARK, color: DARK_INK }) : line(slot.read && slot.closed ? slot.closed.split(':')[0]!.trim() : '')
  if (isShort) return [line(name, { isBold: true }), line(now || status(slot) + (slot.picks.length ? `, 고름 ${slot.picks.length}` : ''))]
  return [line(name, { isBold: true }), line(now || status(slot)), last]
}

/** 한 줄에 놓는 칸의 수. 여섯이 기본이고, 이름이 잘릴 만큼 좁으면 셋씩 두 줄 */
export const perLine = (width: number) => (width >= 72 ? 6 : 3)

/** 한 줄로 줄인 지도. 자리마다 한 칸 */
export function strip(map: FogMap, lands: Record<string, string>): Run[] {
  return Object.entries(map.slots).map(([key, slot]) => {
    if (map.now?.slot === key) return { text: '▣', color: INK, back: GOLD }
    if (isUnseen(slot)) return { text: slot.found ? '▒' : '░', color: MIST, back: FOG }
    return { text: ' ', back: slot.closed ? mix(lands[key]!, '#7d8a96', 0.65) : lands[key]! }
  })
}
