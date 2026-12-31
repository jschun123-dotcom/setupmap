import { useEffect, useLayoutEffect, useRef, useState, type CSSProperties, type ReactNode } from 'react'

/** 움직임을 줄이라는 기기이거나 물어볼 수 없는 곳(시험)이면 움직이지 않는다 */
const calm = () => typeof matchMedia !== 'function' || matchMedia('(prefers-reduced-motion: reduce)').matches
/** 접히는 줄을 두는 시간. 접힘은 350ms(motion.css 의 --rows-exit + --rows-collapse)지만 바쁜 기기에서는 늦게 시작한다. 접힌 줄은 높이가 없어 더 두어도 보이지 않는다 */
const LEAVING = 1000

/** 바뀐 줄을 칠해 두는 시간. --rows-flash-dur 보다 조금 길다 */
const FLASH = 1300

export interface Row<T> {
  key: string
  item: T
  state: 'open' | 'closed'
  /** 높이가 바뀌는 동안 */
  moving: boolean
  /** 더해졌거나 내용이 바뀐 줄 */
  fresh: boolean
}

/**
 * 줄이 더해지고 빠지고 바뀐 것을 보이게(motion.css 의 1번). 빠진 줄은 접히는 동안만 남는다. 처음 그릴 때는 움직이지 않는다.
 * 줄을 닫힌 채 한 번 그린 뒤 여는 차례는 Transitions.dev 48번의 것이다.
 */
export function useRows<T>(items: readonly T[], keyOf: (item: T) => string): Row<T>[] {
  const now = items.map((item) => ({ key: keyOf(item), item, text: JSON.stringify(item) }))
  const sign = now.map(({ key, text }) => key + text).join('\n')
  const last = useRef({ sign, rows: now })
  const [moving, setMoving] = useState<{ sign: string; gone: { key: string; item: T; after: string | undefined }[]; added: Set<string>; fresh: Set<string>; opened: boolean }>()
  useLayoutEffect(() => {
    const before = last.current
    if (before.sign === sign) return
    last.current = { sign, rows: now }
    if (calm()) return setMoving(undefined)
    const was = new Map(before.rows.map(({ key, text }) => [key, text])), here = new Set(now.map(({ key }) => key))
    const added = new Set(now.filter(({ key }) => !was.has(key)).map(({ key }) => key))
    setMoving({
      sign, added, opened: false, fresh: new Set(now.filter(({ key, text }) => was.get(key) !== text).map(({ key }) => key)),
      gone: before.rows.flatMap(({ key, item }, n) => (here.has(key) ? [] : [{ key, item, after: before.rows[n - 1]?.key }])),
    })
  })
  const opened = moving?.opened
  useEffect(() => {
    if (!moving || opened) return
    // 닫힌 모습이 한 번 그려진 다음 프레임에 연다. 같은 프레임에 열면 움직이지 않고 바로 펴진다
    let frame = requestAnimationFrame(() => { frame = requestAnimationFrame(() => setMoving((at) => at && { ...at, opened: true })) })
    return () => cancelAnimationFrame(frame)
  }, [moving, opened])
  useEffect(() => {
    if (!opened) return
    const timers = [setTimeout(() => setMoving((at) => at && { ...at, gone: [], added: new Set() }), LEAVING), setTimeout(() => setMoving(undefined), FLASH)]
    return () => timers.forEach(clearTimeout)
  }, [opened])
  const live = moving?.sign === sign ? moving : undefined
  const rows = now.map(({ key, item }): Row<T> => ({ key, item, fresh: !!live?.fresh.has(key), moving: !!live?.added.has(key), state: live && !live.opened && live.added.has(key) ? 'closed' : 'open' }))
  for (const { key, item, after } of live?.gone ?? []) {
    rows.splice(rows.findIndex((row) => row.key === after) + 1, 0, { key, item, fresh: false, moving: true, state: live!.opened ? 'closed' : 'open' })
  }
  return rows
}

/** 줄 하나의 껍데기. 접히는 줄에는 키보드가 들어가지 않는다 */
export function MovingRow({ row, className, children }: { row: Row<unknown>; className: string; children: ReactNode }) {
  return (
    <div className="t-row" data-state={row.state} data-moving={row.moving || undefined} data-fresh={row.fresh || undefined} inert={row.state === 'closed'}>
      <div className="t-row-clip"><div className={`t-row-inner ${className}`}>{children}</div></div>
    </div>
  )
}

/** 바뀐 숫자만 갈아 끼운다(motion.css 의 2번). 옛 숫자는 낭독에서 빼고, 움직임이 끝나면 지금 숫자의 글만 남긴다 */
export function SubtleNumber({ value }: { value: number }) {
  const [shown, setShown] = useState<{ value: number; from?: number }>({ value })
  if (shown.value !== value) setShown(calm() ? { value } : { value, from: shown.value })
  const { from } = shown, text = String(value), old = String(from ?? value)
  if (from === undefined) return <>{text}</>
  return (
    <span className="t-subtle-number" key={`${from}-${value}`} style={{ '--subtle-dir': value > from ? 1 : -1 } as CSSProperties} onAnimationEnd={() => setShown({ value })}>
      {[...text].map((digit, n) => (old.length === text.length && old[n] === digit ? digit : (
        <span key={n} className="t-subtle-slot">
          {old.length === text.length && <span className="t-subtle-old" aria-hidden="true">{old[n]}</span>}
          <span className="t-subtle-new">{digit}</span>
        </span>
      )))}
    </span>
  )
}
