import { useId, type ButtonHTMLAttributes, type MouseEvent } from 'react'
import { ENGINE_DOWN_MESSAGE, useEngineDown } from './engine'
import { ONLY_LOOK, useTour } from './tourMode'

interface Props extends Omit<ButtonHTMLAttributes<HTMLButtonElement>, 'disabled'> {
  /** 있으면 잠긴다. 차단 블록 첫 줄(gate.message)을 그대로 넘긴다(FR-102). */
  lockedReason?: string | null
  /** 조사를 앞으로 보내는 단추. 엔진에 닿지 않는 동안 잠긴다(FR-105). */
  needsEngine?: boolean
  /** 둘러보기에서도 눌리는 단추. 보기만 하거나 로그인하는 것에만 붙인다. */
  inTour?: boolean
}

/**
 * 잠길 수 있는 단추. disabled 를 쓰지 않는다: disabled 는 포커스를 받지 못해 까닭을 키보드로 읽을 수 없다(FR-106).
 * 잠겨 있으면 누름과 폼 보내기를 모두 막는다.
 */
export default function ActionButton({ lockedReason, needsEngine, inTour, className = 'btn', onClick, type = 'button', ...rest }: Props) {
  const id = useId()
  const engineDown = useEngineDown()
  const tour = useTour() && !inTour
  const reason = tour ? ONLY_LOOK : needsEngine && engineDown ? ENGINE_DOWN_MESSAGE : lockedReason
  if (!reason) return <button {...rest} type={type} className={className} onClick={onClick} />

  const stop = (event: MouseEvent) => {
    event.preventDefault()
    event.stopPropagation()
  }
  return (
    <span className="lockable">
      <button {...rest} type={type} className={className} aria-disabled="true" aria-describedby={id} onClick={stop} />
      <span className="why" role="tooltip" id={id}>{reason}</span>
    </span>
  )
}
