import { useEffect, type ReactNode } from 'react'
import { missedText, shortName, spoken, stateText, type Island } from './islands'

/** 판의 세 줄. 같은 자리는 어느 조사에서나 같은 줄에 있다. 서버의 여섯 단계와 다른, 화면만의 짝이다 */
const ROWS: [name: string, slots: string[]][] = [
  ['가져다 쓸 것', ['데이터', '알고리즘·모델·연구 방법', '표준과 파일 형식', '라이브러리', '사전학습 모델', '스킬·MCP']],
  ['실행 환경과 구조', ['아키텍처', '인프라', '도는 바탕', '바깥 서비스', '설정과 비밀값의 이름', '남겨 둘 곳']],
  ['미리 확인할 것', ['평가지표·기준선', '꼭 알아야 할 개념', '비슷한 서비스·선례', '일하는 방식', '진행 방법론·표준', '다른 분야의 같은 원리·비AI 해결책', '라이선스·비용·보안']],
]

/** 구역의 색 이름(zmap.css). 줄이 비어 빠져도 색이 밀리지 않게 이름으로 찾는다 */
export const zoneOf = (name: string) => `zone zone-${ROWS.findIndex(([row]) => row === name) + 1}`

/** 자리들을 세 줄로. 고른 종류에서만 찾는 자리처럼 줄에 적히지 않은 것은 첫 줄 뒤에 붙어, 어느 자리도 빠지지 않는다. */
export function rowsOf<T extends { slot: string }>(islands: T[]): [name: string, islands: T[]][] {
  const known = new Set(ROWS.flatMap(([, slots]) => slots))
  return ROWS.map(([name, slots], n): [string, T[]] => [name, [
    ...slots.flatMap((slot) => islands.find((island) => island.slot === slot) ?? []),
    ...(n === 0 ? islands.filter(({ slot }) => !known.has(slot)) : []),
  ]]).filter(([, here]) => here.length > 0)
}

/** 고른 것의 이름: 하나면 그 이름, 여럿이면 '첫 이름 외 몇' */
function Won({ island, picked }: { island: Island; picked: ReadonlySet<number> }) {
  const names = island.items.filter((item) => picked.has(item.candidate_id!)).map(({ name }) => name)
  return names.length > 0 && <span className="won">{names[0]}{names.length > 1 && ` 외 ${names.length - 1}`}</span>
}

const lookOf = ({ fog, picked }: Island) => `isle is-${fog}${picked > 0 ? ' is-won' : ''}`

/** 켜지는 칸의 판: 찾을 것 하나가 한 칸이고, 원문을 읽으면 켜진다. onOpen 이 없으면 보기만 하는 작은 판이다. */
export default function Board({ islands, picked, open, onOpen, buttons }: {
  islands: Island[]
  picked: ReadonlySet<number>
  open?: string
  onOpen?: (slot: string) => void
  /** 닫을 때 누르던 칸으로 돌아가려고 단추를 모아 둔다 */
  buttons?: React.RefObject<Map<string, HTMLButtonElement>>
}) {
  useEffect(() => {
    // 아래에서 올라온 판에 누른 칸이 가리지 않게(scroll-margin 이 판의 높이만큼 비운다)
    if (open) buttons?.current.get(open)?.scrollIntoView?.({ block: 'nearest' })
  }, [buttons, open])
  const inside = (island: Island): ReactNode => (
    <>
      <b>{shortName(island.slot)}</b><em>{stateText(island)}</em>{missedText(island) && <em>{missedText(island)}</em>}
      {onOpen && <Won island={island} picked={picked} />}
    </>
  )
  return (
    <div className={onOpen ? 'isles' : 'isles small'}>
      {rowsOf(islands).map(([name, here]) => (
        <section key={name} className={zoneOf(name)} aria-label={name}>
          <h3>{name}</h3>
          <div className="isles-row">
            {here.map((island) => (onOpen ? (
              <button key={island.slot} type="button" className={lookOf(island)} aria-label={spoken(island)} aria-expanded={open === island.slot}
                ref={(element) => { if (element) buttons?.current.set(island.slot, element); else buttons?.current.delete(island.slot) }}
                onClick={() => onOpen(island.slot)}>{inside(island)}</button>
            ) : <div key={island.slot} className={lookOf(island)}>{inside(island)}</div>))}
          </div>
        </section>
      ))}
    </div>
  )
}
