import { Fragment, useId, useState } from 'react'
import data from './board.json'
import { rowsOf, zoneOf } from './map/Board'
import { shortName } from './map/islands'

interface Item { name: string; reason: string; quoted: boolean }
/** 고르지 않은 후보. read 가 거짓이면 제목과 한 줄만 보고 뺀 것 */
interface Lost { name: string; reason: string; read: boolean }
interface Area { slot: string; items: Item[]; lost: Lost[]; closed?: string }
export const AREAS = data.slots as Area[]

/** 첫 화면에서만 쓰는 말(이슈 #669). 조사 화면과 문서의 낱말은 그대로다 */
const WORDS: Record<string, string> = { '도는 바탕': '실행 환경', '바깥 서비스': '외부 서비스', '남겨 둘 곳': '저장 위치' }
const nameOf = (slot: string) => WORDS[slot] ?? shortName(slot)

/** 칸에 들어가게 괄호 앞까지. 그것이 영역의 이름뿐이면 괄호 안의 것. 온전한 이름은 아래 이유 칸에 있다 */
const brief = (name: string, slot: string) => {
  const [head = '', inside] = name.split(/[()]/)
  return (head.trim() === slot && inside) || head.trim()
}
const REASON = /^(필요 없음|못 찾음): */
/** 선택, 못 찾음(주의), 필요 없음. 색만으로 알리지 않는다: 글이 함께 있다 */
const lookOf = ({ items, closed }: Area) => (items.length ? 'is-won' : closed?.startsWith('못 찾음') ? 'is-going' : 'is-left')

/** 탐색 지도 보드: 실제로 돌린 조사 하나의 영역 열여덟. 칸에는 고른 것의 이름이 모두 보이고, 누르면 고른 이유와 고르지 않은 것의 뺀 까닭이 아래에 나온다(이슈 #690). 말은 안쪽 지도(map/Isles.tsx)와 같다. */
export default function ExploreBoard() {
  const [open, setOpen] = useState(() => AREAS.find(({ slot }) => slot === '데이터')!)
  const detail = useId()
  const state = REASON.exec(open.closed ?? '')?.[1]
  // 누른 칸이 있는 구역의 바로 아래에 둔다. 맨 아래에 두면 위쪽 칸을 눌렀을 때 화면 밖에 나온다
  const why = (
    <div className="why" id={detail} role="status">
      <p className="head"><b>{nameOf(open.slot)}</b> <span className={open.items.length ? 'tag-won' : `tag-lost ${lookOf(open)}`}>{open.items.length ? `고름 ${open.items.length}` : state}</span></p>
      {open.items.length
        ? <ul>{open.items.map(({ name, reason, quoted }) => <li key={name}><b>{name}</b> {reason}{!quoted && <em> 원문 미확인</em>}</li>)}</ul>
        : <p>{open.closed!.replace(REASON, '')}</p>}
      {open.lost.length > 0 && <>
        <p className="head lost"><b>고르지 않음 {open.lost.length}</b> 조사가 뺀 까닭</p>
        <ul>{open.lost.map(({ name, reason, read }) => <li key={name}><b>{name}</b> {reason}{!read && <em> 읽지 않고 뺌</em>}</li>)}</ul>
      </>}
    </div>
  )
  return (
    <section className="board" aria-label="셋업 지도">
      <header><h2>실제 셋업 지도</h2><p>영역을 누르면 고른 이유와 뺀 까닭이 나옵니다</p></header>
      <p className="asked">국제우주정거장이 지금 어디에 있는지 3D 지구 위에 보여 주는 웹</p>
      {rowsOf(AREAS).map(([row, here]) => (
        <Fragment key={row}><section className={zoneOf(row)} aria-label={row}>
          <h3>{row}</h3>
          <ul className="areas">
            {here.map((area) => {
              const { slot, items, lost, closed } = area
              const read = items.length + lost.filter((each) => each.read).length
              return (
                <li key={slot}>
                  <button type="button" className={`area ${lookOf(area)}`} aria-pressed={slot === open.slot} aria-controls={detail}
                    onClick={() => setOpen(area)}>
                    <b>{nameOf(slot)}</b>
                    {items.length ? items.map(({ name }) => <span key={name}>{brief(name, slot)}</span>) : <span>{REASON.exec(closed!)?.[1]}</span>}
                    <small>고름 {items.length} · 읽음 {read}</small>
                  </button>
                </li>
              )
            })}
          </ul>
        </section>{here.includes(open) && why}</Fragment>
      ))}
    </section>
  )
}
