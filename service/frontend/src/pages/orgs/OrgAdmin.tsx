import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useState, type FormEvent } from 'react'
import { useParams } from 'react-router'
import type { Policy as PolicyRow, PolicyChange } from '../../api/types'
import { api, call } from '../../api/client'
import ActionButton from '../../components/ActionButton'
import EmptyValue from '../../components/EmptyValue'
import Loaded, { ErrorNote } from '../../components/Loaded'
import { useMe } from '../../components/session'
import { dateTime } from '../../components/time'
import { Decide, useDecide } from './access'

type Kind = PolicyChange['target_kind']
type Viewer = PolicyChange['after_viewer']
const KINDS: [Kind, string][] = [['shelf', '구성원 서가'], ['env_card', '내 도구']]
const VIEWER: Record<Viewer, string> = { org: '조직 전체', self: '본인만' }

function Policy({ org, kind, name, current }: { org: number; kind: Kind; name: string; current?: PolicyRow }) {
  const client = useQueryClient()
  const before = { viewer: current?.viewer_scope ?? undefined, days: current?.retention_days?.toString() ?? '' }
  const [viewer, setViewer] = useState(before.viewer)
  const [days, setDays] = useState(before.days)
  const save = useMutation({
    mutationFn: () => call<unknown>(api.PUT('/orgs/{org_id}/policies/{target_kind}', {
      params: { path: { org_id: org, target_kind: kind } }, body: { viewer_scope: viewer!, retention_days: days.trim() ? Number(days) : null },
    })),
    onSuccess: () => client.invalidateQueries({ queryKey: ['org', org] }),
  })
  const locked = save.isPending ? '저장하는 중'
    : !viewer ? '볼 수 있는 사람을 골라 주세요'
    : days.trim() && !/^[1-9]\d*$/.test(days.trim()) ? '보관 기간은 1 이상의 날수입니다'
    : viewer === before.viewer && days.trim() === before.days ? '바뀐 값이 없습니다' : null
  const submit = (event: FormEvent) => {
    event.preventDefault()
    if (!locked) save.mutate()
  }
  return (
    <form className="panel" aria-label={`${name} 정책`} onSubmit={submit} style={{ marginBottom: 'var(--s-4)' }}>
      <h3 style={{ marginTop: 0 }}>{name}</h3>
      <fieldset className="kinds">
        <legend>볼 수 있는 사람 {!before.viewer && <EmptyValue kind="unset" />}</legend>
        {(Object.keys(VIEWER) as Viewer[]).map((each) => (
          <label key={each}><input type="radio" name={`viewer-${kind}`} checked={viewer === each} onChange={() => setViewer(each)} /> {VIEWER[each]}</label>
        ))}
      </fieldset>
      {kind === 'shelf' && viewer === 'self' && before.viewer !== 'self' && <p className="hint">저장하면 지금까지 허용한 열람을 모두 거둡니다.</p>}
      <label className="f" htmlFor={`days-${kind}`}>보관 기간(일) {!before.days && <EmptyValue kind="unset" />}</label>
      <input id={`days-${kind}`} type="text" inputMode="numeric" value={days} onChange={(event) => setDays(event.target.value)} />
      <p className="hint">비우면 서비스 전체 값을 따르고, 그 값도 없으면 지우지 않습니다.</p>
      <ErrorNote error={save.error} />
      <ActionButton type="submit" className="btn primary" lockedReason={locked}>정책 저장</ActionButton>
    </form>
  )
}

function Requests({ org }: { org: number }) {
  const list = useQuery({ queryKey: ['org', org, 'requests'], queryFn: () => call(api.GET('/orgs/{org_id}/access-requests', { params: { path: { org_id: org } } }))})
  const decide = useDecide(org, ['org', org])
  return (
    <section aria-label="열람 요청">
      <h2>열람 요청</h2>
      <p className="hint">열람은 서가의 주인만 허용하고, 관리자는 거둘 수 있습니다. 허용해도 보관 기간이 지난 서가는 계속 가려집니다.</p>
      <ErrorNote error={decide.error} />
      <Loaded query={list}>
        {(rows) => rows.length === 0 ? <p>요청이 없습니다.</p> : (
          <table className="plain">
            <thead><tr><th scope="col">요청자</th><th scope="col">대상 서가</th><th scope="col">요청한 때</th><th scope="col">처리</th></tr></thead>
            <tbody>
              {rows.map((row) => (
                <tr key={row.request_id}>
                  <td>{row.requester_name}</td><td>{row.owner_name} 서가</td><td>{dateTime(row.requested_at)}</td>
                  <td><Decide row={row} decide={decide} /></td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </Loaded>
    </section>
  )
}

/** 바뀐 것만 적는다. */
function changeText(row: PolicyChange) {
  const viewer = row.before_viewer !== row.after_viewer && `볼 수 있는 사람 ${row.before_viewer ? VIEWER[row.before_viewer] : '정하지 않음'} → ${VIEWER[row.after_viewer]}`
  const keep = row.before_retention !== row.after_retention && `보관 기간 ${days(row.before_retention)} → ${days(row.after_retention)}`
  return [viewer, keep].filter(Boolean).join(', ')
}

const days = (value: number | null) => (value === null ? '정하지 않음' : `${value}일`)

/** 조직 서가, 관리자 화면(S6-A). */
export default function OrgAdmin() {
  const org = Number(useParams().org)
  const path = { org_id: org }
  const policies = useQuery({ queryKey: ['org', org, 'policies'], queryFn: () => call(api.GET('/orgs/{org_id}/policies', { params: { path } })) })
  const history = useQuery({ queryKey: ['org', org, 'policy-history'], queryFn: () => call(api.GET('/orgs/{org_id}/policies/history', { params: { path } })) })
  const name = useMe().data?.orgs?.find((each) => each.org_id === org)?.org_name
  return (
    <section key={org}>
      <h1>{name ? `${name} 관리` : '조직 관리'}</h1>
      <h2>조직 서가 정책</h2>
      <Loaded query={policies}>
        {(rows) => KINDS.map(([kind, title]) => {
          const current = rows.find((each) => each.target_kind === kind)
          // 저장된 값이 바뀌면 입력 칸을 새 값으로 다시 연다
          return <Policy key={`${kind}-${current?.viewer_scope}-${current?.retention_days}`} org={org} kind={kind} name={title} current={current} />
        })}
      </Loaded>
      <Loaded query={history}>
        {(rows) => (
          <details>
            <summary>정책 변경 이력 {rows.length}</summary>
            <ul>
              {rows.map((row) => (
                <li key={row.hist_id}>
                  {dateTime(row.changed_at)} {row.changed_by_name} · {KINDS.find(([kind]) => kind === row.target_kind)?.[1]}: {changeText(row)}
                </li>
              ))}
            </ul>
          </details>
        )}
      </Loaded>
      <Requests org={org} />
    </section>
  )
}
