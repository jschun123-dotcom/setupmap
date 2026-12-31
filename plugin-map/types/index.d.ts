export type Pick = { item: number; name: string; why: string }
/** 자리 하나: 모은 후보, 읽은 것, 고른 것, 읽었지만 고르지 않은 것과 까닭, 고른 것 없이 끝맺은 까닭 */
export type Slot = { found: number; read: number; picks: Pick[]; others: Pick[]; closed: string }
export type FogMap = {
  title: string
  slots: Record<string, Slot>
  /** 지금 보는 자리와 이름. 자리를 모르면 slot 은 빈 글 */
  now: { slot: string; name: string; doing: string } | null
  read: number
  picked: number
  /** 읽었지만 어느 자리인지 기록에 없는 것 */
  nowhere: number
  /** 다시 보기인가, 끝났나 */
  isReplay: boolean
  isDone: boolean
}

declare module 'claude-code' {
  interface PluginState {
    'setupmap': { map: Shaped<FogMap | null>; selected: string; from: number; opened: number; isOpen: boolean; isShut: boolean }
  }
}
