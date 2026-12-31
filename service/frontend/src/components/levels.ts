import type { components } from '../api/schema'

export type Level = components['schemas']['ConceptLevel']
/** 개념을 얼마나 아나(의도 1절). 아는 만큼 앞 문단을 건너뛴다. */
export const LEVELS: { level: Level; name: string; hint: string }[] = [
  { level: 'first', name: '처음 봄', hint: '무엇인지부터 모두 읽습니다' },
  { level: 'heard', name: '들어 봄', hint: '무엇인지는 건너뛰고, 이 일에서 어떻게 쓰이는지부터 읽습니다' },
  { level: 'used', name: '써 봄', hint: '이 일에서 따질 것만 읽습니다' },
]
const at = (level: Level) => LEVELS.findIndex((each) => each.level === level)
export const levelName = (level: Level | null) => LEVELS.find((each) => each.level === level)?.name
/** 그 단계의 사람에게 필요한 문단인가. 단계가 없는 문단은 언제나 필요하다. */
export const needed = (paragraph: Level | null, mine: Level | null) => !paragraph || !mine || at(paragraph) >= at(mine)
