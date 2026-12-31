import type { FogMap, Slot } from '../types'

/** fogmap 의 기록 한 줄. 쓰는 칸만 적음 */
export type Event = {
  step: string
  item?: number
  result?: string
  slot?: string
  name?: string
  reason?: string
  closed?: Record<string, string>
  plan?: { purpose?: string }
  run?: string
  source?: string
  slot_set?: number
}

/** 여섯 단계와 그 안의 자리. 단계는 웹(m03_scope/draft.py 의 STAGE_OF)과 같고, 열쇠는 fogmap/record.py 의 ALL_SLOTS(어느 때의 기록이든 쓰는 것).
 * 한 조사에 보이는 것은 이 가운데 그 기록의 자리만(slotsOf) */
export const STAGES: { name: string; land: string; slots: [string, string][] }[] = [
  { name: '목표', land: '#8fb573', slots: [['metric', '평가지표·기준선'], ['concept', '알아야 할 개념']] },
  { name: '자료', land: '#c9a959', slots: [['data', '데이터']] },
  { name: '방법', land: '#6bab8a', slots: [['process', '진행 방법론'], ['practice', '일하는 방식'], ['method', '알고리즘·모델'], ['principle', '다른 분야의 원리'], ['standard', '표준과 파일 형식']] },
  { name: '만들기', land: '#cc8f5e', slots: [['tool', '라이브러리'], ['model', '사전학습 모델'], ['skill', '스킬·MCP'], ['architecture', '아키텍처']] },
  { name: '검증', land: '#a79bcb', slots: [['service', '비슷한 서비스']] },
  { name: '내놓기', land: '#7fa9c4', slots: [['infra', '인프라'], ['platform', '도는 바탕'], ['outside', '바깥 서비스'], ['settings', '설정과 비밀값의 이름'], ['kept_at', '남겨 둘 곳'], ['license', '라이선스·비용']] },
]
/** 판의 세 줄. 웹의 판, 결과 문서(fogmap/view.py 의 ROWS)와 같은 짝 */
export const ROWS: [string, string[]][] = [
  ['가져다 쓸 것', ['data', 'method', 'standard', 'tool', 'model', 'skill']],
  ['돌릴 곳과 짜임', ['architecture', 'infra', 'platform', 'outside', 'settings', 'kept_at']],
  ['알고 시작할 것', ['metric', 'concept', 'service', 'practice', 'process', 'principle', 'license']],
]
/** 칸이 좁을 때 쓰는 짧은 이름 */
export const SHORT: Record<string, string> = { metric: '평가지표', concept: '개념', practice: '일하는 법', method: '알고리즘', principle: '다른 분야', standard: '표준', model: '모델', skill: '스킬', service: '비슷한 것', settings: '설정 이름', license: '라이선스' }
export const NAMES: Record<string, string> = Object.fromEntries(STAGES.flatMap(stage => stage.slots))

/** 열여덟에만 있는 자리, 열둘에는 없던 자리, 열둘에만 있던 자리. fogmap/record.py 의 INFRA_KEYS, NEW_KEYS 와 같다 */
const INFRA_KEYS = ['platform', 'outside', 'settings', 'kept_at']
const NEW_KEYS = ['practice', 'architecture', 'standard']
const OLD_KEY = 'process'

/** 이 기록이 채울 자리들. fogmap/record.py 의 asked_slots 와 같은 규칙: 첫 범위안에 적힌 묶음이 먼저고,
 * 묶음을 적지 않고 시작한 기록은 적힌 자리로 알고, 새 자리를 쓴 적이 없으면 그때의 열둘이다 */
export function slotsOf(all: Event[]): string[] {
  const scope = all.find(e => e.step === 'scope')
  const said = (keys: string[]) => all.some(e => keys.includes(e.slot ?? '') || Object.keys(e.closed ?? {}).some(key => keys.includes(key)))
  const written = [12, 14, 18].includes(scope?.slot_set ?? 0) ? scope!.slot_set! : 0
  const size = written || (scope === undefined || said(INFRA_KEYS) ? 18 : said(NEW_KEYS) ? 14 : 12)
  const isIn = (key: string) => (size === 18 || !INFRA_KEYS.includes(key)) && (size === 12 ? !NEW_KEYS.includes(key) : key !== OLD_KEY)
  return Object.keys(NAMES).filter(isIn)
}

export function parse(text: string): Event[] {
  const out: Event[] = []
  for (const line of text.split('\n')) {
    if (!line.trim()) continue
    try {
      out.push(JSON.parse(line) as Event)
    } catch {
      // 쓰는 중에 읽어 덜 적힌 마지막 줄. 다음에 다시 읽음
    }
  }
  return out
}

/** 항목마다의 자리. 모을 때 적은 것보다 고를 때 적은 것을 따름(고르는 쪽이 나중에 정한 것) */
export function places(all: Event[]): Map<number, string> {
  const at = new Map<number, string>()
  for (const e of all) {
    if (e.item !== undefined && e.slot && (e.step === 'collect' || e.step === 'rescue' || (e.step === 'pick' && e.result === 'picked'))) at.set(e.item, e.slot)
  }
  return at
}

/** 앞의 n 줄까지의 지도. 읽은 수와 고른 수는 fogmap count 와 같은 규칙: 읽음은 result 가 read 인 항목, 고른 것은 항목마다 마지막 결정 */
export function chart(all: Event[], n: number, isReplay: boolean): FogMap {
  const at = places(all.slice(0, n)) // 뒤에 바뀐 자리를 미리 보이지 않음
  const slots: Record<string, Slot> = Object.fromEntries(slotsOf(all).map(key => [key, { found: 0, read: 0, picks: [], others: [], closed: '' }]))
  const names = new Map<number, string>()
  const read = new Set<number>()
  const picks = new Map<number, string>()
  const judged = new Map<number, string>()
  const left = new Map<number, string>() // 고르기에서 뺀 것과 까닭
  const closed: Record<string, string> = {}
  let title = ''
  let now: FogMap['now'] = null
  for (const e of all.slice(0, n)) {
    if (e.run) title = e.run
    if (e.item !== undefined && e.name && !names.has(e.item)) names.set(e.item, e.name)
    if (e.step === 'read' && e.item !== undefined) {
      if (e.result === 'read') read.add(e.item)
      now = { slot: at.get(e.item) ?? '', name: names.get(e.item) ?? '', doing: isReplay ? '읽는 중' : '읽음' }
    } else now = null
    if (e.step === 'pick' && e.item !== undefined) {
      picks.delete(e.item)
      left.delete(e.item)
      ;(e.result === 'picked' ? picks : left).set(e.item, e.reason ?? '')
    }
    if (e.step === 'judge' && e.item !== undefined) judged.set(e.item, e.reason ?? '')
    if (e.step === 'stop') Object.assign(closed, e.closed)
  }
  if (!isReplay && n >= all.length) now = null // 적힌 것은 이미 끝난 일. 하는 중으로 남기지 않음
  for (const item of names.keys()) {
    const slot = slots[at.get(item) ?? '']
    if (slot) slot.found++
  }
  let nowhere = 0
  for (const item of read) {
    const slot = slots[at.get(item) ?? '']
    if (slot) slot.read++
    else nowhere++
  }
  // 차례와 까닭은 결과 문서의 칸(fogmap/view.py 의 _in_slot)과 같음: 번호 차례, 마지막 고르기의 까닭, 없으면 읽고 판단한 까닭
  const inOrder = (items: Iterable<number>) => [...items].sort((a, b) => a - b)
  const nameOf = (item: number) => names.get(item) ?? `${item}번`
  for (const item of inOrder(picks.keys())) slots[at.get(item) ?? '']?.picks.push({ item, name: nameOf(item), why: picks.get(item)! })
  for (const item of inOrder(read)) {
    if (!picks.has(item)) slots[at.get(item) ?? '']?.others.push({ item, name: nameOf(item), why: (left.get(item) ?? judged.get(item)) || '읽음' })
  }
  for (const [key, why] of Object.entries(closed)) {
    const slot = slots[key]
    if (slot && !slot.picks.length) slot.closed = why
  }
  return { title, slots, now, read: read.size, picked: picks.size, nowhere, isReplay, isDone: n >= all.length && all.some(e => e.step === 'stop') }
}

/** 못 본 곳: 읽은 것도 고른 것도 없고, 까닭을 적어 끝맺지도 않은 자리 */
export const isUnseen = (slot: Slot) => slot.read === 0 && slot.picks.length === 0 && slot.closed === ''
export const unseen = (map: FogMap) => Object.values(map.slots).filter(isUnseen).length
export const count = (map: FogMap) => Object.keys(map.slots).length
/** 판의 줄마다 그 지도에 있는 자리만. 빈 줄은 빠짐 */
export const rowsOf = (map: FogMap) => ROWS.map(([title, keys]) => ({ title, keys: keys.filter(key => key in map.slots) })).filter(row => row.keys.length > 0)
/** 단계마다 그 지도에 있는 자리만 */
export const stagesOf = (map: FogMap) => STAGES.map(stage => ({ ...stage, slots: stage.slots.filter(([key]) => key in map.slots) }))

const page = (url: string) => url.trim().replace(/#.*$/, '').replace(/\/+$/, '').replace(/^https?:\/\/(www\.)?/i, '')

/** 지금 여는 주소가 어느 후보의 것인가. 후보 여럿이 같은 주소(목록 쪽)에서 나왔으면 어느 것인지 모르므로 빈 글 */
export function whose(all: Event[], url: string): { slot: string; name: string } {
  const found = new Map<number, string>()
  for (const e of all) {
    if ((e.step === 'collect' || e.step === 'rescue') && e.item !== undefined && e.source && page(e.source) === page(url)) found.set(e.item, e.name ?? '')
  }
  const [only] = found
  if (!only || found.size > 1) return { slot: '', name: page(url) }
  return { slot: places(all).get(only[0]) ?? '', name: only[1] }
}

/** 다시 보기에서 한 번에 넘길 곳. 읽기와 고르기는 하나씩, 모으기는 셋씩, 나머지는 한꺼번에 */
export function stops(all: Event[]): number[] {
  const out: number[] = []
  let run = 0
  all.forEach((e, i) => {
    const next = all[i + 1]
    run = i > 0 && all[i - 1]!.step === e.step ? run + 1 : 1
    const isEach = e.step === 'read' || e.step === 'pick'
    if (isEach || (e.step === 'collect' && run % 3 === 0) || !next || next.step !== e.step) out.push(i + 1)
  })
  return out
}

/** 터미널에서 차지하는 칸 수. 한글은 두 칸 */
export function cells(text: string): number {
  let n = 0
  for (const c of text) n += /[\u1100-\u115f\u2e80-\ua4cf\uac00-\ud7a3\uf900-\ufaff\ufe30-\ufe6f\uff00-\uff60\uffe0-\uffe6]/.test(c) ? 2 : 1
  return n
}

export function fit(text: string, room: number): string {
  if (cells(text) <= room) return text + ' '.repeat(room - cells(text))
  let out = ''
  for (const c of text) {
    if (cells(out + c) > room - 1) break
    out += c
  }
  return out + '…' + ' '.repeat(Math.max(0, room - cells(out) - 1))
}
