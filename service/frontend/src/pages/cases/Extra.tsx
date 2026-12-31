import { useMutation, useQueryClient } from '@tanstack/react-query'
import { useState, type FormEvent } from 'react'
import { Link, useNavigate, useSearchParams } from 'react-router'
import type { CaseDetail } from '../../api/types'
import { ApiError, api, call } from '../../api/client'
import ActionButton from '../../components/ActionButton'
import CaseFrame, { caseKey, useScope, type ScopePlan } from '../../components/cases'
import CrawlNote from '../../components/CrawlNote'
import EmptyValue from '../../components/EmptyValue'
import GateBlock from '../../components/GateBlock'
import { useGate } from '../../components/gates'
import { webUrl } from '../../components/links'
import Loaded, { ErrorNote } from '../../components/Loaded'
import VersionBadge from '../../components/VersionBadge'

const CHANGE = { kept: '유지', added: '추가', changed: '바뀜', removed: '빠짐' } as const
const HOW = '추가분만 조사 - 처음부터 다시 하지 않음'

function useRefresh(id: number) {
  const client = useQueryClient()
  return () => Promise.all([client.invalidateQueries({ queryKey: caseKey(id) }), client.invalidateQueries({ queryKey: ['cases'] })])
}

function Ask({ id }: { id: number }) {
  const refresh = useRefresh(id)
  const [params] = useSearchParams()
  const [text, setText] = useState(params.get('place') ?? '') // 못 본 곳에서 왔으면 그 이름
  const targets = [...new Set(text.split('\n').map((line) => line.trim()).filter(Boolean))]
  const add = useMutation({
    mutationFn: () => call<unknown>(api.POST('/cases/{case_id}/extra-scope', { params: { path: { case_id: id } }, body: { targets } })),
    onSuccess: refresh,
  })
  const locked = add.isPending ? '바뀐 범위안을 만드는 중' : targets.length === 0 ? '더 볼 곳을 적어 주세요' : null
  const submit = (event: FormEvent) => {
    event.preventDefault()
    if (!locked) add.mutate()
  }
  return (
    <form className="panel" onSubmit={submit}>
      <label className="f" htmlFor="targets">추가할 볼 곳(한 줄에 하나)</label>
      <textarea id="targets" rows={3} value={text} onChange={(event) => setText(event.target.value)} />
      <p className="hint">{HOW}. 확정해 둔 선택은 그대로 남습니다.</p>
      <CrawlNote />
      <ErrorNote error={add.error} />
      <div className="acts">
        <ActionButton type="submit" className="btn primary" needsEngine lockedReason={locked}>바뀐 범위안 보기</ActionButton>
        <Link className="btn" to={`/cases/${id}/shelf`}>서가로</Link>
      </div>
    </form>
  )
}

function Rows({ plan }: { plan: ScopePlan }) {
  const changes = new Map(plan.diff?.map(({ item_no, change }) => [item_no, change]))
  return (
    <section className="panel" aria-label="바뀐 범위안">
      <div className="acts">
        {plan.version_no !== undefined && <VersionBadge label="범위안" version={plan.version_no} />}
        <span>{plan.status === 'draft' ? '확인 전. 바뀐 곳은 진하게' : '확정'}</span>
      </div>
      <table className="plain">
        <thead><tr><th scope="col">구분</th><th scope="col">볼 곳</th><th scope="col">이유</th></tr></thead>
        <tbody>
          {(plan.items ?? []).map((item) => {
            const change = changes.get(item.item_no) ?? 'kept'
            const url = webUrl(item.link_url)
            const name = item.site_name || `${item.item_no}번 항목`
            return (
              <tr key={item.item_no} data-change={change} className={change === 'kept' ? 'is-faded' : 'is-chosen'}>
                <td>{change === 'kept' ? CHANGE.kept : <b className="diffmark">{CHANGE[change]}</b>}</td>
                <td>{url ? <a href={url} target="_blank" rel="noopener noreferrer">{name}</a> : name}{!item.included && ' (안 봄)'}</td>
                <td>{item.reason || <EmptyValue kind="unset" />}</td>
              </tr>
            )
          })}
        </tbody>
      </table>
      <p style={{ marginTop: 'var(--s-3)' }}><b>조사 방식</b> {HOW}</p>
    </section>
  )
}

function Pending({ id }: { id: number }) {
  const refresh = useRefresh(id)
  const navigate = useNavigate()
  const scope = useScope(id)
  const approve = useMutation({
    mutationFn: () => call<unknown>(api.POST('/cases/{case_id}/extra-scope/approve', { params: { path: { case_id: id } } })),
    onSettled: refresh,
  })
  const cancel = useMutation({
    mutationFn: () => call<unknown>(api.POST('/cases/{case_id}/extra-scope/cancel', { params: { path: { case_id: id } } })),
    onSuccess: async () => {
      await refresh()
      void navigate(`/cases/${id}/shelf`)
    },
  })
  const g1 = useGate('G1', 'S4', [{ action: '바뀐 범위안 확인', kind: 'self' }, { action: '취소 - 기존 서가로', kind: 'self' }])
  const refused = approve.error instanceof ApiError ? approve.error.gate : undefined
  const gate = { ...(refused ?? g1), next_actions: g1.next_actions }
  return (
    <>
      <Loaded query={scope}>{(plan) => <Rows plan={plan} />}</Loaded>
      <GateBlock gate={gate} locks={['추가 조사 시작']}
        onAction={({ action }) => {
          if (approve.isPending || cancel.isPending) return
          if (action === '취소 - 기존 서가로') cancel.mutate()
          else approve.mutate()
        }} />
      <CrawlNote />
      <ErrorNote error={approve.error} />
      <ErrorNote error={cancel.error} />
      <ActionButton className="btn go" lockedReason={gate.message}>추가 조사 시작</ActionButton>
    </>
  )
}

function Running({ id }: { id: number }) {
  const scope = useScope(id)
  const navigate = useNavigate()
  return (
    <>
      <p role="status">추가한 곳만 조사하는 중입니다. 끝날 때까지 서가는 읽기만 할 수 있습니다.</p>
      <Loaded query={scope}>{(plan) => <Rows plan={plan} />}</Loaded>
      <p><ActionButton className="btn go" onClick={() => navigate(`/cases/${id}/shelf`)}>추가 조사 시작</ActionButton></p>
    </>
  )
}

const page = ({ status }: CaseDetail, id: number) => {
  if (status === 'extra_scope_pending') return <Pending id={id} />
  if (status === 'extra_researching') return <Running id={id} />
  if (status === 'shelf' || status === 'selected' || status === 'setup') return <Ask id={id} />
  return <p>첫 조사가 끝나야 볼 곳을 더할 수 있습니다. <Link to={`/cases/${id}/progress`}>조사 진행 보기</Link></p>
}

/** 볼 곳 추가(S4). */
export default function Extra() {
  return <CaseFrame step="shelf" title="볼 곳 추가">{page}</CaseFrame>
}
