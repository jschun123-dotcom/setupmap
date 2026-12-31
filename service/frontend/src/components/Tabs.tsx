import type { KeyboardEvent } from 'react'

/** 탭 줄. 내용은 부르는 쪽이 id 가 `${id}` 인 role=tabpanel 하나에 넣는다. 좌우 화살표와 Home, End 로도 옮긴다 */
export default function Tabs({ id, label, names, at, onPick }: { id: string; label: string; names: readonly string[]; at: number; onPick: (at: number) => void }) {
  const move = (event: KeyboardEvent<HTMLDivElement>) => {
    const to = { ArrowRight: (at + 1) % names.length, ArrowLeft: (at + names.length - 1) % names.length, Home: 0, End: names.length - 1 }[event.key]
    if (to === undefined) return
    event.preventDefault()
    onPick(to)
    event.currentTarget.querySelectorAll<HTMLButtonElement>('[role=tab]')[to]?.focus()
  }
  return (
    <div className="tabs" role="tablist" aria-label={label} onKeyDown={move}>
      {names.map((name, n) => (
        <button key={name} type="button" role="tab" id={`${id}-tab-${n}`} aria-selected={n === at} aria-controls={id} tabIndex={n === at ? 0 : -1} onClick={() => onPick(n)}>{name}</button>
      ))}
    </div>
  )
}
