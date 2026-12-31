import type { components } from '../api/schema'
import { readTitle } from './examples'

export type CaseSummary = components['schemas']['CaseSummary']

/** 카드의 다섯 점. 서버의 상태 이름을 쓰지 않고 처음 온 사람이 아는 말로 적는다. */
export const STEPS = ['말하기', '탐색 범위 확인', '조사', '고르기', '셋업'] as const

const WISH = /고\s*싶(?:습니다|어요|네요|은데요?|어|다|음)$/
const ORDER = /[을를]\s*(?:만들어|찾아)\s*(?:줘|줘요|주세요|주십시오)$/
/** 적은 글에서 제목으로 읽을 한 줄. "화면을 만들고 싶습니다" → "화면", "할 일을 뽑고 싶어요" → "할 일을 뽑기" */
export function shortTitle(text: string): string {
  const line = text.split('\n')[0]!.split(/(?<=[.!?])\s/)[0]!.replace(/[.!?\s]+$/, '')
  const made = line.replace(/[을를]\s*만들고\s*싶\S*$/, '').replace(ORDER, '')
  return (made === line ? line.replace(WISH, '기') : made).trim() || line
}

export interface Told {
  name: string
  /** 준비 중인 답으로 만든 조사 */
  practice: boolean
  /** 부탁한 글에서 제목과 다른 말만 */
  asked?: string
  /** 지금 와 있는 점(0~4). 다 끝났으면 5, 멈췄으면 없음 */
  at?: number
  /** 결과 한 줄. 서버가 준 수가 있을 때만 */
  result?: string
  /** 지금 할 일 한 줄 */
  todo: string
  /** 할 일의 단추. 기다리는 동안에는 없음 */
  go?: { label: string; to: string }
  /** 제목을 누르면 가는 곳 */
  to: string
}

const WAIT = '기다리시면 됩니다.'

function resultLine(result: CaseSummary['result']): string | undefined {
  if (!result?.seen) return undefined
  const { seen, picked, confirmed } = result
  if (!picked) return `${seen}개를 보았고, 아직 고른 것은 없습니다.`
  if (picked > seen) return `${seen}개를 열어 보았고, 고른 것은 ${picked}개입니다.` // 모델이 이미 알던 것도 고를 수 있다
  return confirmed ? `${seen}개를 보고 ${picked}개를 골랐습니다.` : `${seen}개를 보고 ${picked}개를 추려 두었습니다.`
}

type Now = Pick<Told, 'at' | 'todo' | 'go'> & { to?: string }

function now(item: CaseSummary): Now {
  const base = `/cases/${item.case_id}`
  const setup = item.setup_id ? `${base}/setup/${item.setup_id}` : undefined
  switch (item.status) {
    case 'scope_pending':
      if (item.questions_left) return { at: 0, todo: `질문 ${item.questions_left}개에 답해 주세요. 답을 보고 어디를 찾아볼지 정리합니다.`, go: { label: '질문에 답하기', to: `${base}/scope` } }
      if (item.awaiting_operator) return { at: 1, todo: `지우기처럼 되돌릴 수 없는 일이 있어 운영자가 살펴보고 있습니다. ${WAIT}`, to: `${base}/scope` }
      return { at: 1, todo: '어디를 찾아볼지 정리했습니다. 확인해 주시면 찾기 시작합니다.', go: { label: '탐색 범위 확인하기', to: `${base}/scope` } }
    case 'researching': return { at: 2, todo: `찾는 중입니다. ${WAIT}`, to: `${base}/progress` }
    case 'extra_scope_pending': return { at: 2, todo: '더 찾아볼 곳을 정리했습니다. 확인해 주시면 이어서 찾습니다.', go: { label: '추가 범위 확인하기', to: `${base}/extra` } }
    case 'extra_researching': return { at: 2, todo: `더 찾는 중입니다. ${WAIT}`, to: `${base}/progress` }
    case 'shelf': {
      const bare = item.rail?.shelf?.no_evidence
      return bare
        ? { at: 3, todo: `고른 것 가운데 ${bare}개는 어디서 봤는지 확인되지 않았습니다. 빼거나 바꿔 주세요.`, go: { label: '고른 것 고치기', to: `${base}/shelf` } }
        : { at: 3, todo: '찾은 것을 보고 쓸 것을 정해 주세요.', go: { label: '쓸 것 고르기', to: `${base}/shelf` } }
    }
    case 'selected': return { at: 4, todo: '고른 것으로 바로 쓸 셋업을 만들 차례입니다.', go: { label: '셋업 만들러 가기', to: `${base}/shelf` } }
    case 'setup': {
      const to = setup ?? `${base}/shelf`
      const failed = item.rail?.setup?.scan_failed
      if (failed) return { at: 4, todo: `셋업에 든 부품 ${failed}개가 안전 검사를 통과하지 못했습니다. 다른 것으로 바꿔 주세요.`, go: { label: '부품 바꾸기', to } }
      if (item.rail?.setup?.state === '판 고정') return { at: STEPS.length, todo: '셋업이 준비되었습니다. 내려받아 쓰시면 됩니다.', go: { label: '셋업 받기', to } }
      return { at: 4, todo: '셋업을 만들어 두었습니다. 살펴보고 내려받아 주세요.', go: { label: '셋업 보기', to } }
    }
    case 'aborted': return { todo: '멈춘 조사입니다. 필요하면 새로 적어 주세요.', go: { label: '새로 적기', to: '/' }, to: `${base}/scope` }
    default: return { todo: '열어서 확인해 주세요.', go: { label: '열기', to: `${base}/progress` } }
  }
}

/** 조사 하나를 카드에 적을 말로. 화면은 이 값만 그린다. */
export function tell(item: CaseSummary): Told {
  const { name, practice } = readTitle(item.title)
  const title = shortTitle(name) || `조사 ${item.case_id}번`
  // 제목과 같은 말("…화면"과 "…화면을 만들고 싶습니다")인 줄은 되풀이하지 않는다. 뒤에 다른 문장이 붙은 줄은 남긴다
  const same = (line: string) => shortTitle(line) === title && !/[.!?]\s+\S/.test(line)
  const asked = item.asked?.split('\n').map((line) => line.trim()).filter((line) => line && !same(line)).map((line) => (/[.!?]$/.test(line) ? line : `${line}.`)).join(' ')
  const { to, ...rest } = now(item)
  return { name: title, practice, asked: asked || undefined, result: resultLine(item.result), to: to ?? rest.go!.to, ...rest }
}
