import { Link } from 'react-router'
import { shortVersion } from './version'

interface Props {
  /** 범위안 · 조사 묶음 · 셋업 판 · 엔진 판 */
  label: string
  version: number | string
  /** 현행 / 옛 판을 가리킴 / 갱신 제안 있음 */
  state?: 'current' | 'old' | 'update'
  /** 옛 판을 가리킬 때 바뀐 자리 수와 보러 갈 곳 */
  changes?: { count: number; to: string }
}

/** 판 배지(C5). */
export default function VersionBadge({ label, version, state = 'current', changes }: Props) {
  return (
    <span className="ver">
      <span className={state === 'current' ? 'chip strong' : 'chip'}>
        {label} {typeof version === 'number' ? `v${version}` : shortVersion(version)}
      </span>
      {state === 'old' && <span className="chip update">옛 판 가리킴</span>}
      {state === 'update' && <span className="chip update">갱신 제안 있음</span>}
      {changes && <Link to={changes.to}>바뀐 자리 {changes.count}</Link>}
    </span>
  )
}
