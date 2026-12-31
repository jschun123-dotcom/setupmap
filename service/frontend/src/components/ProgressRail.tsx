import { Link } from 'react-router'
import type { components } from '../api/schema'
import EmptyValue from './EmptyValue'
import { gateAnchor } from './GateBlock'
import VersionBadge from './VersionBadge'

type Rail = components['schemas']['Rail']
export type RailStep = 'scope' | 'research' | 'shelf' | 'setup'

/** 끝난 칸을 뜻하는 서버의 글자(m02_cases/summary.py) */
const DONE = ['고정', '완료', '선택 확정', '판 고정']

interface Props {
  caseId: number
  rail: Rail
  /** 지금 보고 있는 칸 */
  current?: RailStep
  /** 지금 막힌 게이트(CaseSummary.blocked_gates) */
  blockedGates?: string[]
  /** 볼 곳 추가를 확인할 차례면 범위 칸이 그 화면으로 간다 */
  extraPending?: boolean
  /** 셋업이 만들어졌으면 그 번호. 없으면 셋업 칸은 링크가 아니다 */
  setupId?: number
}

/** 진행 레일(C6, FR-100). 칸 상태는 서버가 준 글자 그대로이고, 막힌 칸은 그 화면의 차단 블록으로 간다. */
export default function ProgressRail({ caseId, rail, current, blockedGates = [], extraPending, setupId }: Props) {
  const base = `/cases/${caseId}`
  const count = (label: string, value: number | undefined) => (value ? [`${label} ${value}`] : [])
  const steps: { key: RailStep; name: string; to?: string; state?: string; notes: string[]; gate?: string; version?: number }[] = [
    {
      key: 'scope', name: '범위', to: `${base}/${extraPending ? 'extra' : 'scope'}`, state: rail.scope?.state, version: rail.scope?.version_no,
      notes: [], gate: blockedGates.find((gate) => gate === 'G4' || gate === 'G1'),
    },
    {
      // 못 본 곳은 늘 보이는 수다. 조사를 막지 않으므로 G3 이 있을 때만 막힌 칸이 된다
      key: 'research', name: '조사', to: `${base}/progress`, state: rail.research?.state,
      notes: rail.research?.unseen === undefined ? [] : [`못 본 곳 ${rail.research.unseen}`],
      gate: blockedGates.find((gate) => gate === 'G3'),
    },
    {
      key: 'shelf', name: '서가', to: `${base}/shelf`, state: rail.shelf?.state,
      notes: count('근거 없음', rail.shelf?.no_evidence), gate: rail.shelf?.no_evidence ? 'G2' : undefined,
    },
    {
      key: 'setup', name: '셋업', to: setupId === undefined ? undefined : `${base}/setup/${setupId}`, state: rail.setup?.state,
      notes: [...count('검사 불통과', rail.setup?.scan_failed), ...(rail.setup?.trial_blocked ? ['체험 불가'] : [])],
      gate: rail.setup?.scan_failed ? 'G5' : rail.setup?.trial_blocked ? 'G6' : undefined,
    },
  ]
  return (
    <nav aria-label="조사 진행">
      <ol className="rail">
        {steps.map(({ key, name, to, state, notes, gate, version }) => (
          <li key={key} className={gate ? 'blocked' : key === current ? 'now' : DONE.includes(state ?? '') ? 'done' : undefined} aria-current={key === current ? 'step' : undefined}>
            {to ? <Link to={gate ? `${to}#${gateAnchor(gate)}` : to}>{name}</Link> : name}
            <b>{state || <EmptyValue kind="unset" />}</b>
            {notes.map((note) => <span className="sub" key={note}>{note}</span>)}
            {!!version && <VersionBadge label="범위안" version={version} />}
          </li>
        ))}
      </ol>
    </nav>
  )
}
