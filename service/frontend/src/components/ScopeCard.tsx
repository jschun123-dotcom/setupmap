import type { ReactNode } from 'react'
import type { components } from '../api/schema'
import EmptyValue from './EmptyValue'
import { webUrl } from './links'
import { MovingRow, SubtleNumber, useRows } from './motion'
import { STAGES } from './stages'
import VersionBadge from './VersionBadge'

type ScopePlan = components['schemas']['ScopePlan']
export type ScopeItem = NonNullable<ScopePlan['items']>[number]

const CHANGES = { added: '추가', changed: '바뀜', removed: '빠짐', kept: '' } as const

interface Props {
  plan: ScopePlan
  /** 승인·고치기 단추 자리 */
  children?: ReactNode
}

function stateText(plan: ScopePlan) {
  if (plan.status === 'draft') return '초안'
  if (plan.status === 'superseded') return '옛 판'
  if (plan.status !== 'fixed') return undefined
  return `고정 v${plan.version_no}`
}

/** 범위안 카드(C3): 흐름 여섯 칸의 볼 곳(진하게)과 안 볼 곳(흐리게), 이유, 멈춤 기준, 앞 판과의 차이. */
export default function ScopeCard({ plan, children }: Props) {
  const items = plan.items ?? []
  // 첫 초안은 견줄 앞 판이 없어 서버가 모두 '추가'로 준다. 차이가 아니므로 표시하지 않는다
  const first = plan.version_no === 1 && plan.revision_no === 1
  const changeOf = new Map(first ? [] : plan.diff?.map(({ item_no, change }) => [item_no, change]))
  // 빠진 항목은 지금 목록에 없을 수 있다. 말없이 사라지지 않게 번호로 적는다
  const gone = (plan.diff ?? []).filter(({ item_no, change }) => change === 'removed' && !items.some((item) => item.item_no === item_no))
  const state = stateText(plan)
  const rows = useRows(items, ({ item_no }) => String(item_no))
  return (
    <section className="panel" aria-label="범위안">
      <div className="ver">
        {plan.version_no !== undefined && plan.status !== 'fixed' && (
          <VersionBadge label="범위안" version={plan.version_no} state={plan.status === 'superseded' ? 'old' : 'current'} />
        )}
        <span className="chip strong">{state ?? <EmptyValue kind="unset" />}</span>
        {plan.confidence !== undefined && <span className="chip">확신 {Math.round(plan.confidence * 100)}%</span>}
      </div>
      {plan.approved_by_kind === 'system_skip' && (
        <p className="hint">확인 건너뜀 - {plan.skip_reason || <EmptyValue kind="unset" />}</p>
      )}
      <div className="band6">
        {STAGES.map(([stage, name]) => {
          const here = items.filter((item) => item.flow_stage === stage)
          return (
            <div className="cell" key={stage} role="group" aria-label={name}>
              <b>{name}<small><SubtleNumber value={here.filter((item) => item.included).length} /></small></b>
              {here.length === 0 && <EmptyValue kind="unset" />}
              {rows.filter(({ item }) => item.flow_stage === stage).map((row) => {
                const { item } = row
                const link = webUrl(item.link_url)
                const label = item.site_name || `${item.item_no}번 항목`
                const change = CHANGES[changeOf.get(item.item_no) ?? 'kept']
                return (
                  <MovingRow key={row.key} row={row} className={`site${item.included ? '' : ' skip'}${item.is_guess ? ' guessed' : ''}`}>
                    <span className="who">
                      {link ? <a href={link} target="_blank" rel="noopener noreferrer">{label}</a> : label}
                      {change && <span className="diffmark"> {change}</span>}
                      {!item.included && <span> 안 봄</span>}
                      {item.is_guess && <span> (짐작)</span>}
                    </span>
                    {item.look_for && <span className="what">{item.look_for}</span>}
                    <span className="why">{item.reason}</span>
                    {item.plain_note && <span className="what">{item.plain_note}</span>}
                  </MovingRow>
                )
              })}
            </div>
          )
        })}
      </div>
      {gone.length > 0 && <p className="diffmark">빠진 항목: {gone.map(({ item_no }) => `${item_no}번`).join(', ')}</p>}
      <p><b>멈춤 기준</b> {plan.stop_rule || <EmptyValue kind="unset" />}</p>
      {!!plan.aliases?.length && <p><b>목적의 다른 이름</b> {plan.aliases.join(', ')} (조사할 때 이 이름으로도 찾음)</p>}
      {children}
    </section>
  )
}
