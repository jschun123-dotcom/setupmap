import type { components } from '../../api/schema'
import type { Shelf, ShelfItem } from '../../api/types'
import type { ScopePlan } from '../cases'
import { slotsOf, type Stage } from '../stages'

type Flow = components['schemas']['Flow']
export type Missed = components['schemas']['Proof']['missed']

/** 켜짐 · 찾아봤지만 읽은 원문 없음 · 조사 중 · 못 본 곳. 고른 것은 상태와 따로 picked 로 센다 */
export type Fog = 'clear' | 'thin' | 'searching' | 'unseen'
export interface Island {
  slot: string
  stage: Stage
  fog: Fog
  items: ShelfItem[]
  /** 원문을 연 후보 수 */
  read: number
  picked: number
  blocked: { site: string; reason: string }[]
  /** 범위안에서 이 자리를 통째로 안 보기로 한 이유 */
  skipped?: string
  /** 범위 확인 때 종류를 고쳐 더해진 자리면 그 말(Q128) */
  late?: string
  /** 이 자리에서 놓쳤을 정도. 적어 둔 값이 없으면 없다(0 이 아님) */
  missed?: NonNullable<NonNullable<Missed>['slots']>[number]
}

/** 섬마다의 상태. 섬은 이 조사의 자리 묶음이고 서버가 준다(결정 087, 구현 계획 '섬의 상태를 정하는 법'). 찾아본 곳을 '못 본 곳'이라 하지 않고, 돌지 않는 조사를 '조사 중'이라 하지 않는다. */
export function islandsOf({ shelf, flow, plan, status, picked, missed }: {
  shelf?: Shelf
  flow?: Flow
  plan?: ScopePlan
  status?: string
  picked: ReadonlySet<number>
  missed?: Missed
}): Island[] {
  const kept = new Set(plan?.diff?.filter(({ change }) => change === 'kept').map(({ item_no }) => item_no))
  // 추가 조사는 더한 곳만 돈다. 앞 판에서 온 줄까지 치면 끝난 자리가 도는 것처럼 보인다
  const going = (plan?.items ?? []).filter((item) => item.included && (status === 'researching' || (status === 'extra_researching' && !kept.has(item.item_no))))
  return slotsOf(shelf ?? {}).map(({ slot, flow_stage: stage }) => {
    const items = (shelf?.items ?? []).filter((item) => item.slot === slot)
    const sources = (flow?.sources ?? []).filter((source) => source.field === slot)
    const planned = (plan?.items ?? []).filter((item) => item.slot === slot)
    const read = items.filter((item) => item.has_evidence).length
    return {
      slot, stage, items, read,
      fog: read > 0 ? 'clear' : going.some((item) => item.slot === slot) ? 'searching' : sources.length > 0 ? 'thin' : 'unseen',
      picked: items.filter((item) => picked.has(item.candidate_id!)).length,
      blocked: sources.flatMap((source) => source.blocked),
      skipped: planned.every((item) => !item.included) ? planned[0]?.reason : undefined,
      late: shelf?.late_slots?.slots.includes(slot!) ? shelf.late_slots.label : undefined,
      missed: missed?.slots?.find((each) => each.slot === slot),
    }
  })
}

const STATE: Record<Exclude<Fog, 'clear'>, string> = { thin: '읽은 원문 없음', searching: '조사 중', unseen: '못 본 곳' }
/** 이름표 둘째 줄 */
export const stateText = ({ fog, read, picked }: Island) => [fog === 'clear' ? `원문 ${read}` : STATE[fog], picked > 0 && `고른 것 ${picked}`].filter(Boolean).join(' · ')
/** 이름표 셋째 줄. 놓친 것이 있을 때만. 둘째 줄에 이으면 폭 721 안팎에서 이름표끼리 겹친다 */
export const missedText = ({ missed }: Island) => (missed && missed.not_found > 0 ? `놓침 ${missed.not_found}` : '')
/** 화면 낭독이 읽는 말 */
export const spoken = (island: Island) => `${island.slot}, ${stateText(island).replace(/^원문/, '읽은 원문').replace(' · ', ', ')}${missedText(island) && `, ${missedText(island)}`}`

const SHORT: Record<string, string> = {
  '다른 분야의 같은 원리·비AI 해결책': '다른 분야의 원리', '비슷한 서비스·선례': '비슷한 서비스', '라이선스·비용·보안': '라이선스·비용',
  '진행 방법론·표준': '진행 방법론', '알고리즘·모델·연구 방법': '알고리즘·모델', '꼭 알아야 할 개념': '알아야 할 개념', '표준과 파일 형식': '표준·파일 형식',
  '설정과 비밀값의 이름': '설정·비밀값 이름',
}
export const shortName = (slot: string) => SHORT[slot] ?? slot
