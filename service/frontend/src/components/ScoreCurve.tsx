import { useState, type KeyboardEvent, type PointerEvent } from 'react'
import type { Drift } from '../api/types'

type Spread = NonNullable<Drift['scores']['recent']>
const W = 1000, H = 200 // 그림 안의 자. 그림은 자리에 맞춰 늘어나고, 글자와 점은 늘어나지 않게 그림 밖에 둔다
const SIDES = [[0, 0.2, '무관'], [0.2, 0.8, '뚜렷하지 않음'], [0.8, 1, '쓸모 있음']] as const
const percent = (value: number) => `${(value * 100).toFixed(1)}%`

/** 칸의 수로 셈한 평균과 중앙값. 칸 안에서는 고르게 퍼져 있다고 본다 */
export function middle(bins: number[]): { mean: number; median: number } {
  const all = bins.reduce((sum, share) => sum + share, 0)
  const mean = bins.reduce((sum, share, i) => sum + share * (i + 0.5), 0) / all / bins.length
  let before = 0
  const at = bins.findIndex((share) => (before += share) >= all / 2)
  return { mean, median: (at + 1 - (before - all / 2) / bins[at]!) / bins.length }
}

const LEAST_MOVE = 0.05 // 칸 하나의 폭. 이보다 작은 움직임은 옮겨 갔다고 하지 않는다
/** 점수가 옮겨 간 방향은 평균과 중앙값이 함께 움직였을 때만 말한다. 왜도는 꼬리의 방향이라 여기에 쓰지 않는다 */
export function moved(train: Spread | null, recent: Spread | null): string {
  if (!train || !recent) return ''
  const [a, b] = [middle(train.bins), middle(recent.bins)]
  const [mean, median] = [b.mean - a.mean, b.median - a.median]
  const says = Math.min(mean, median) >= LEAST_MOVE ? '학습 때보다 높은 쪽으로 옮겨 갔습니다'
    : Math.max(mean, median) <= -LEAST_MOVE ? '학습 때보다 낮은 쪽으로 옮겨 갔습니다'
      : Math.max(Math.abs(mean), Math.abs(median)) < LEAST_MOVE ? '학습 때와 비슷합니다' : '한쪽으로 옮겨 갔다고 말하기 어렵습니다'
  return `점수의 평균 ${a.mean.toFixed(2)} → ${b.mean.toFixed(2)}, 중앙값 ${a.median.toFixed(2)} → ${b.median.toFixed(2)}. ${says}`
}

/** 판정 점수의 분포를 학습 때와 요즘으로 겹친 곡선(이슈 #675). 색은 답의 비율 막대와 같다: 학습 때는 회색, 요즘은 소나무색. */
export default function ScoreCurve({ train, recent }: { train: Spread | null; recent: Spread | null }) {
  const [at, setAt] = useState<number | null>(null)
  const n = (recent ?? train)!.bins.length
  const top = Math.max(...(train?.bins ?? [0]), ...(recent?.bins ?? [0])) * 1.1
  const x = (score: number) => score * W
  const y = (share: number) => H - (share / top) * H
  const place = (score: number, share: number) => ({ left: `${score * 100}%`, bottom: `${(share / top) * 100}%` })
  const mid = (i: number) => (i + 0.5) / n
  const line = (one: Spread) => one.bins.map((share, i) => `${i ? 'L' : 'M'}${x(mid(i)).toFixed(1)} ${y(share).toFixed(1)}`).join('')
  const pick = (event: PointerEvent<HTMLDivElement>) => {
    const box = event.currentTarget.getBoundingClientRect()
    const score = (event.clientX - box.left) / box.width
    setAt(score < 0 || score > 1 ? null : Math.min(n - 1, Math.floor(score * n)))
  }
  const step = (event: KeyboardEvent) => {
    const move = { ArrowRight: 1, ArrowLeft: -1 }[event.key]
    if (!move) return
    event.preventDefault()
    setAt((now) => Math.max(0, Math.min(n - 1, now === null ? 0 : now + move)))
  }
  const said = at === null ? '' : `점수 ${(at / n).toFixed(2)}~${((at + 1) / n).toFixed(2)}: 학습 때 ${train ? percent(train.bins[at]!) : '기준 없음'}, 요즘 ${recent ? percent(recent.bins[at]!) : '아직 모름'}`
  return (
    <figure className="curve">
      <ul className="keys" aria-hidden="true">
        {train && <li className="train">학습 때</li>}
        {recent && <li className="recent">요즘</li>}
      </ul>
      <div className="plot" role="img" tabIndex={0} aria-label="판정 점수의 분포. 화살표 키로 칸마다 값을 읽음"
        onPointerMove={pick} onPointerLeave={() => setAt(null)} onKeyDown={step} onBlur={() => setAt(null)}>
        <svg viewBox={`0 0 ${W} ${H}`} preserveAspectRatio="none" aria-hidden="true">
          {recent && <path className="under" d={`${line(recent)}L${x(mid(n - 1))} ${H}L${x(mid(0))} ${H}Z`} />}
          {train && <path className="train" d={line(train)} />}
          {recent && <path className="recent" d={line(recent)} />}
        </svg>
        {[0.5, 1].map((part) => <span key={part} className="grid" style={{ bottom: `${part / 1.1 * 100}%` }}><i>{(top * part / 1.1 * 100).toFixed(0)}%</i></span>)}
        {SIDES.map(([from, to, name]) => <span key={name} className="side" style={{ left: `${from * 100}%`, width: `${(to - from) * 100}%` }}><i>{name}</i></span>)}
        {at !== null && <span className="cross" style={{ left: `${mid(at) * 100}%` }} />}
        {at !== null && train && <span className="dot train" style={place(mid(at), train.bins[at]!)} />}
        {at !== null && recent && <span className="dot recent" style={place(mid(at), recent.bins[at]!)} />}
      </div>
      <figcaption role="status" className="num">{said || moved(train, recent)}</figcaption>
    </figure>
  )
}
