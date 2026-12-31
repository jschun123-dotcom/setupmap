import { useEffect, useEffectEvent, useId, useRef, type ReactNode } from 'react'
import type { components } from '../api/schema'
import ConfidenceBadge, { judgementText, type Badge } from './ConfidenceBadge'
import EmptyValue from './EmptyValue'
import { webUrl } from './links'
import { dateTime } from './time'

type Trace = components['schemas']['Trace']

interface Props {
  name: string
  /** 영어 이름의 우리말 한 줄 */
  gloss?: string | null
  badge: Badge
  /** 골랐으면 '고른 이유', 아니면 '고르지 않은 이유'. 고르는 대상이 아니면(개념 문단) 비운다 */
  selected?: boolean
  /** GET /candidates/{id}/trace 의 답. 아직 받는 중이면 비워 둔다 */
  trace?: Trace
  /** 경로를 받지 못했을 때의 까닭 */
  error?: string
  onClose: () => void
  /** 띄워 보기 검사 결과처럼 화면마다 더할 것 */
  children?: ReactNode
}

/** 출처 서랍(C1, FR-040). 원래 화면을 가리지 않는 창이라 바깥도 계속 쓸 수 있다. 열린 동안에만 그린다. */
export default function SourceDrawer({ name, gloss, badge, selected, trace, error, onClose, children }: Props) {
  const title = useId()
  const close = useRef<HTMLButtonElement>(null)
  const onEscape = useEffectEvent(onClose)

  useEffect(() => {
    const opener = document.activeElement
    const button = close.current
    const drawer = button?.closest('aside')
    button?.focus()
    const onKey = (event: KeyboardEvent) => {
      if (event.key === 'Escape' && !event.isComposing) onEscape()
    }
    document.addEventListener('keydown', onKey)
    return () => {
      document.removeEventListener('keydown', onKey)
      // 서랍 안에 있던 포커스만 연 단추로 돌려준다. 그 사이 다른 곳을 눌렀으면 그대로 둔다
      const now = document.activeElement
      if (opener instanceof HTMLElement && (now === document.body || drawer?.contains(now))) opener.focus()
    }
  }, [])

  const page = webUrl(trace?.page_url)
  const steps: [label: string, value: ReactNode][] = trace
    ? [
        ['분야', trace.field && trace.field_note ? `${trace.field} (${trace.field_note})` : trace.field],
        ['검색어', trace.query],
        ['사이트', trace.site],
        ['페이지', page ? <a href={page} target="_blank" rel="noopener noreferrer">{page}</a> : trace.page_url],
      ]
    : []

  return (
    <aside className="drawer side" role="dialog" aria-labelledby={title}>
      <div className="bar">
        <span className="state">{selected === undefined ? '' : selected ? '고름' : '고르지 않음'} <ConfidenceBadge badge={badge} /></span>
        <button ref={close} type="button" className="btn small" onClick={onClose}>닫기</button>
      </div>
      <h3 id={title}>{name}</h3>
      {gloss && <p className="gloss">{gloss}</p>}
      {error ? <p className="error" role="alert">{error}</p> : !trace && <p role="status">출처 경로를 불러오는 중</p>}
      {trace && (
        <>
          <ol className="path">
            {steps.map(([label, value]) => (
              <li key={label} className={value ? undefined : 'gap'}>
                <span className="lvl">{label}</span>
                {value || <EmptyValue kind="unset" />}
              </li>
            ))}
          </ol>
          {trace.opened_at && <p className="hint">연 시각 {dateTime(trace.opened_at)}</p>}
          {selected !== undefined && <><div className="k">{selected ? '고른 이유' : '고르지 않은 이유'}</div><p>{trace.reason || <EmptyValue kind="unset" />}</p></>}
          {trace.judged_from && <p className="hint">읽고 판정한 것 {trace.judged_from}</p>}
          {!!trace.judgements?.length && (
            <>
              <div className="k">판정</div>
              <ul>
                {trace.judgements.map((judgement, index) => (
                  <li key={index}>
                    {judgementText(judgement.judge_kind, judgement.label)}
                    {/* 판정 모델의 점수는 확률로 읽히지 않게 숫자를 보이지 않는다(결정 076·114). 언어 모델이 스스로 말한 확신은 다른 값이다 */}
                    {judgement.judge_kind !== 'judge_model' && judgement.confidence !== undefined && ` (확신 ${Math.round(judgement.confidence * 100)}%)`}
                  </li>
                ))}
              </ul>
            </>
          )}
        </>
      )}
      {children}
    </aside>
  )
}
