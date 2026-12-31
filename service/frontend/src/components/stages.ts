import type { Shelf } from '../api/types'
import type { ScopeItem } from './ScopeCard'

export type Stage = ScopeItem['flow_stage']

/** 흐름 여섯 단계. 범위안, 안개 지도, 서가가 같은 차례와 이름을 쓴다. */
export const STAGES: [Stage, string][] = [
  ['goal', '목표'], ['data', '자료'], ['method', '방법'], ['build', '만들기'], ['verify', '검증'], ['release', '내놓기'],
]
type Slot = NonNullable<Shelf['slots']>[number]
/** 자리를 주지 않던 옛 서버의 자리 열둘, 흐름 차례. **배포하는 동안의 짝(새 화면, 옛 서버)에만 쓴다.** 자리가 바뀌어도 고치지 않는다. */
const OLD_SLOTS = ([
  ['평가지표·기준선', 'goal'], ['꼭 알아야 할 개념', 'goal'], ['데이터', 'data'],
  ['진행 방법론·표준', 'method'], ['알고리즘·모델·연구 방법', 'method'], ['다른 분야의 같은 원리·비AI 해결책', 'method'],
  ['라이브러리', 'build'], ['사전학습 모델', 'build'], ['스킬·MCP', 'build'],
  ['비슷한 서비스·선례', 'verify'], ['인프라', 'release'], ['라이선스·비용·보안', 'release'],
] as const).map(([slot, flow_stage]): Slot => ({ slot, flow_stage }))
/** 이 조사의 자리들. 목록은 서버가 준다. 칸 자체가 없을 때만 옛 서버로 보고, 빈 목록은 준 그대로 둔다. */
export const slotsOf = (shelf: Shelf): Slot[] => shelf.slots ?? OLD_SLOTS
export const stageName = (stage: Stage | undefined) => STAGES.find(([key]) => key === stage)?.[1]
