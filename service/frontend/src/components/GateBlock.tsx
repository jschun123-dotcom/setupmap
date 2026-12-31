import { useEffect, useId, useRef, type ReactNode } from 'react'
import { useLocation } from 'react-router'
import type { GateBlock as Gate } from '../api/client'
import ActionButton from './ActionButton'

export type GateAction = NonNullable<Gate['next_actions']>[number]

interface Props {
  gate: Gate
  /** 이 게이트가 잠근 단추 이름. 게이트마다 하나 이상(FR-101) */
  locks: string[]
  onAction: (action: GateAction) => void
  /** 요청을 이미 보냈으면 요청 단추를 잠근다 */
  requested?: boolean
  /** G4 를 지금 보는 사람이 풀 수 있는가(운영자 화면) */
  releasable?: boolean
  /** 막힌 항목 이름 같은 덧붙임 */
  children?: ReactNode
}

/** 진행 레일이 이 자리로 보낸다. */
export const gateAnchor = (gateId: string) => `gate-${gateId}`

// gate_def.release_subject = 'other': 푸는 사람이 지금 보는 사람이 아니다(FR-103)
const RELEASED_BY_OTHERS = ['G3', 'G4', 'G7']

/**
 * 차단 블록(C4). 닫기 단추가 없고 풀릴 때까지 남는다(FR-101).
 * 첫 줄은 서버가 준 문구 그대로다. 잠근 단추에는 같은 gate.message 를 ActionButton 의 lockedReason 으로 넘긴다.
 */
export default function GateBlock({ gate, locks, onAction, requested, releasable, children }: Props) {
  const id = gateAnchor(gate.gate_id)
  const head = useId()
  const box = useRef<HTMLElement>(null)
  const { hash, key } = useLocation()
  useEffect(() => {
    if (hash === `#${id}`) box.current?.focus()
  }, [hash, key, id])

  const actions = gate.next_actions.filter(
    (action) => !(action.kind === 'self' && !releasable && RELEASED_BY_OTHERS.includes(gate.gate_id)),
  )
  return (
    <section className="wall" id={id} ref={box} tabIndex={-1} aria-labelledby={head}>
      <div className="head"><span className="tag">막힘</span><span id={head}>{gate.message}</span></div>
      <dl>
        <dt>누가 풀 수 있나</dt><dd>{gate.release_subject}</dd>
        <dt>잠긴 것</dt><dd>{locks.join(', ')}</dd>
      </dl>
      {children}
      <div className="acts">
        {actions.map((action, index) => (
          <ActionButton
            key={index}
            className={index === 0 ? 'btn primary' : 'btn'}
            needsEngine
            lockedReason={requested && action.kind === 'request' ? '요청을 보냈습니다. 답을 기다리는 중입니다' : null}
            onClick={() => onAction(action)}
          >
            {action.action}
          </ActionButton>
        ))}
      </div>
    </section>
  )
}
