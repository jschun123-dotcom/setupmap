import { useState } from 'react'
import ActionButton from './ActionButton'

interface Props {
  /** 단추 글자 */
  children: string
  /** 같은 단추가 여럿일 때 무엇의 단추인지 */
  subject?: string
  /** 한 번 더 물을 때의 말: 누르면 무엇이 되나 */
  warning: string
  lockedReason?: string | null
  /** 이유를 받아 함께 넘긴다 */
  askReason?: boolean
  className?: string
  onConfirm: (reason?: string) => void
}

/** 되돌리기 어려운 일은 그 자리에서 한 번 더 묻는다. */
export default function ConfirmButton({ children, subject, warning, lockedReason, askReason, className = 'btn small', onConfirm }: Props) {
  const [asking, setAsking] = useState(false)
  const [reason, setReason] = useState('')
  const label = subject ? `${subject} ${children}` : undefined
  if (!asking || lockedReason) {
    return <ActionButton className={className} aria-label={label} lockedReason={lockedReason} onClick={() => setAsking(true)}>{children}</ActionButton>
  }
  return (
    <span className="acts" role="group" aria-label={`${label ?? children} 확인`}>
      <span>{warning}</span>
      {askReason && <input type="text" aria-label="이유(적지 않아도 됨)" placeholder="이유(적지 않아도 됨)" value={reason} onChange={(event) => setReason(event.target.value)} />}
      <button type="button" className="btn small primary" autoFocus={!askReason}
        onClick={() => { setAsking(false); setReason(''); onConfirm(reason.trim() || undefined) }}>{children} 확정</button>
      <button type="button" className="btn small" onClick={() => setAsking(false)}>그만두기</button>
    </span>
  )
}
