import { useMutation, useQueryClient } from '@tanstack/react-query'
import { useState } from 'react'
import { Link, useNavigate } from 'react-router'
import type { CaseDetail } from '../../api/types'
import { ApiError, api, call } from '../../api/client'
import ActionButton from '../../components/ActionButton'
import CaseFrame, { caseKey, scopeKey, useScope, type ScopePlan } from '../../components/cases'
import CrawlNote from '../../components/CrawlNote'
import GateBlock from '../../components/GateBlock'
import { useGate } from '../../components/gates'
import { webUrl } from '../../components/links'
import Loaded, { ErrorNote } from '../../components/Loaded'
import ScopeCard, { type ScopeItem } from '../../components/ScopeCard'
import { TourLink } from '../../components/tour'
import { Clarify, Inputs } from './NewCase'

const EDITABLE = [['site_name', '사이트'], ['link_url', '주소'], ['look_for', '볼 내용']] as const

/** [고치기]. 저장하면 같은 초안에 새 수정본이 쌓이고 차이가 돌아온다(FR-017). */
function EditScope({ id, plan, onDone }: { id: number; plan: ScopePlan; onDone: () => void }) {
  const client = useQueryClient()
  const [items, setItems] = useState<ScopeItem[]>(plan.items ?? [])
  const change = (item_no: number, next: Partial<ScopeItem>) =>
    setItems(items.map((item) => (item.item_no === item_no ? { ...item, ...next } : item)))
  const same = JSON.stringify(items) === JSON.stringify(plan.items ?? [])
  const save = useMutation({
    mutationFn: () => call(api.PATCH('/cases/{case_id}/scope', {
      params: { path: { case_id: id } },
      // 빠진 항목이 '안 봄'으로 읽히지 않게 모두 보낸다
      body: { items: items.map(({ item_no, included, site_name, link_url, look_for }) => ({ item_no, included, site_name, link_url, look_for })) },
    })),
    onSuccess: (next) => {
      client.setQueryData(scopeKey(id), next)
      onDone()
    },
  })
  return (
    <form className="panel" aria-label="범위안 고치기" onSubmit={(event) => { event.preventDefault(); if (!same && !save.isPending) save.mutate() }}>
      {items.map((item) => {
        const name = item.site_name || `${item.item_no}번 항목`
        return (
          <fieldset key={item.item_no} style={{ marginBottom: 'var(--s-3)' }}>
            <legend>{item.item_no}번</legend>
            <label><input type="checkbox" checked={item.included} onChange={(event) => change(item.item_no, { included: event.target.checked })} /> {name} 보기</label>
            {EDITABLE.map(([key, label]) => (
              <label className="f" key={key}>{label}<input type="text" value={item[key] ?? ''} onChange={(event) => change(item.item_no, { [key]: event.target.value })} /></label>
            ))}
          </fieldset>
        )
      })}
      <ErrorNote error={save.error} />
      <div className="acts">
        <ActionButton type="submit" className="btn primary" lockedReason={save.isPending ? '저장하는 중' : same ? '바뀐 것이 없습니다' : null}>고친 범위안 저장</ActionButton>
        <button type="button" className="btn" onClick={onDone}>그만두기</button>
      </div>
    </form>
  )
}

/** 프로젝트의 종류와, 그 종류에서 보통 필요 없는 자리(결정 099). 권하기만 하고, 끄고 켜는 것은 사람이 한다. 권할 자리는 서버가 준 것만 보이고, 숫자를 사람이 정하기 전에는(Q86) 오지 않는다. */
function ProjectTypes({ id, plan, locked }: { id: number; plan: ScopePlan; locked: string | null }) {
  const client = useQueryClient()
  const done = (next: ScopePlan) => client.setQueryData(scopeKey(id), next)
  const path = { case_id: id }
  const types = plan.project_types?.types ?? []
  const chosen = types.filter((each) => each.chosen).map((each) => each.key)
  const pick = useMutation({ mutationFn: (next: typeof chosen) => call(api.PUT('/cases/{case_id}/project-types', { params: { path }, body: { types: next } })), onSuccess: done })
  const look = useMutation({
    mutationFn: ({ slot, included }: { slot: string; included: boolean }) => call(api.PATCH('/cases/{case_id}/scope', {
      params: { path }, body: { items: (plan.items ?? []).filter((item) => item.slot === slot).map(({ item_no }) => ({ item_no, included })) },
    })),
    onSuccess: done,
  })
  if (types.length === 0) return null
  const wait = locked ?? (pick.isPending || look.isPending ? '저장하는 중' : null)
  return (
    <section className="panel" aria-label="프로젝트의 종류">
      <h2 style={{ marginTop: 0 }}>프로젝트의 종류</h2>
      <p className="hint">
        {plan.project_types?.source === 'guess' ? '적어 주신 내용에 맞춰 미리 선택했습니다. 다르면 눌러서 바꿔 주세요.' : plan.project_types?.source === 'human' ? '직접 선택했습니다.' : '적어 주신 내용만으로는 알 수 없었습니다. 만들려는 것에 가까운 것을 골라 주세요.'}
        {' '}두 가지가 섞였으면 둘 다 고릅니다.
      </p>
      <div className="acts">
        {types.map((each) => (
          <ActionButton key={each.key} className={each.chosen ? 'btn small primary' : 'btn small'} aria-pressed={each.chosen}
            lockedReason={wait ?? (each.chosen && chosen.length === 1 ? '하나는 골라야 합니다' : null)}
            onClick={() => pick.mutate(each.chosen ? chosen.filter((key) => key !== each.key) : [...chosen, each.key])}>{each.name}</ActionButton>
        ))}
      </div>
      {plan.project_types?.more && <p className="hint">{plan.project_types.more}</p>}
      {!!plan.advice?.length && (
        <>
          <h3>이 종류에서는 보통 필요 없는 자리</h3>
          <ul>
            {plan.advice.map(({ slot, why }) => {
              const seen = plan.items?.some((item) => item.slot === slot && item.included) ?? false
              return (
                <li key={slot}>
                  <b>{slot}</b> <span className="hint">{why}. {seen ? '지금은 조사함' : '지금은 조사하지 않음'}</span>{' '}
                  <ActionButton className="btn small" aria-label={`${slot} ${seen ? '조사하지 않기' : '다시 조사하기'}`} lockedReason={wait}
                    onClick={() => look.mutate({ slot, included: !seen })}>{seen ? '조사하지 않기' : '다시 조사하기'}</ActionButton>
                </li>
              )
            })}
          </ul>
        </>
      )}
      <ErrorNote error={pick.error ?? look.error} />
    </section>
  )
}

function Draft({ detail, id, plan }: { detail: CaseDetail; id: number; plan: ScopePlan }) {
  const client = useQueryClient()
  const navigate = useNavigate()
  const [editing, setEditing] = useState(false)
  const approve = useMutation({
    mutationFn: () => call<unknown>(api.POST('/cases/{case_id}/scope/approve', { params: { path: { case_id: id } } })),
    onSettled: () => Promise.all([client.invalidateQueries({ queryKey: caseKey(id) }), client.invalidateQueries({ queryKey: ['cases'] })]),
  })
  const g1 = useGate('G1', 'S1', [{ action: '범위안 승인', kind: 'self' }, { action: '고치기', kind: 'self' }])
  const g4 = useGate('G4', 'S1', [])
  const pending = detail.status === 'scope_pending'
  // 되돌릴 수 없는 일이 있으면 승인(G4)이 먼저다. 그동안 범위 확인도 받지 않는다(FR-083)
  const refused = approve.error instanceof ApiError ? approve.error.gate : undefined
  const gate = !pending ? undefined : detail.awaiting_operator ? g4 : refused ? { ...refused, next_actions: refused.gate_id === 'G1' ? g1.next_actions : [] } : g1
  return (
    <>
      {editing ? <EditScope id={id} plan={plan} onDone={() => setEditing(false)} /> : <ScopeCard plan={plan} />}
      {pending && !editing && <ProjectTypes id={id} plan={plan} locked={detail.awaiting_operator ? g4.message : null} />}
      {gate && !editing && (
        <GateBlock gate={gate} locks={detail.awaiting_operator ? ['범위안 승인', '조사 시작'] : ['조사 시작']}
          onAction={({ action }) => (action === '고치기' ? setEditing(true) : approve.mutate())}>
          {detail.awaiting_operator && detail.irreversible_because && <p>구상에 적힌 “{detail.irreversible_because}” 때문에 막혔습니다. 실제 자료를 없애거나, 돈을 내거나, 남에게 보내는 일로 보았습니다.</p>}
          {detail.awaiting_operator && <p>승인되면 이 화면이 이어집니다. 거절되면 조사 건이 중단됩니다.</p>}
        </GateBlock>
      )}
      {pending && <CrawlNote />}
      <ErrorNote error={approve.error} />
      {detail.status === 'extra_scope_pending' && <p>더할 볼 곳을 확인해야 합니다. <Link to={`/cases/${id}/extra`}>바뀐 범위안 보기</Link></p>}
      {detail.status !== 'aborted' && detail.status !== 'extra_scope_pending' && !editing && (
        <p>
          <ActionButton className="btn go" inTour lockedReason={gate?.message} onClick={() => navigate(`/cases/${id}/progress`)}>
            {pending || detail.status === 'researching' ? '조사 시작' : '조사 진행 보기'}
          </ActionButton>
        </p>
      )}
      {!!plan.history?.length && (
        <details>
          <summary>판 기록</summary>
          <ul>
            {plan.history.map((each) => (
              <li key={`${each.version_no}-${each.revision_no}`}>범위안 v{each.version_no}, {(each.revision_no ?? 1) > 1 ? `${each.revision_no! - 1}번 고침` : '고친 적 없음'}{each.cancelled && ' (취소함)'}</li>
            ))}
          </ul>
        </details>
      )}
    </>
  )
}

/** 준 예시에서 읽은 것(점검 30번). 사실만 보이고, 못 열었으면 까닭을 보인다. */
function Examples({ examples }: { examples: NonNullable<CaseDetail['examples']> }) {
  return (
    <section className="panel" aria-label="예시에서 읽은 것">
      <h2 style={{ marginTop: 0 }}>예시에서 읽은 것</h2>
      <p className="hint">{examples.some((each) => each.does || each.uses.length) ? '범위안을 짤 때 출발점으로 씁니다. 그대로 따르지 않고 다른 것과 견줍니다.' : '읽어 낸 것이 없어 예시 없이 범위안을 짭니다.'}</p>
      <ul>
        {examples.map((each) => {
          const url = webUrl(each.url)
          return (
            <li key={each.url}>
              {url ? <a href={url} target="_blank" rel="noopener noreferrer">{each.opened ? each.note : each.url}</a> : each.url}
              {!each.opened && <div className="diffmark">열지 못함 - {each.note}</div>}
              {each.does && <div>{each.does}</div>}
              {each.uses.length > 0 && <div>쓰는 것: {each.uses.map((use) => `${use.name}(${use.slot})`).join(', ')}</div>}
              {each.opened && !each.does && each.uses.length === 0 && <div className="hint">쓸 만한 사실을 읽어 내지 못했습니다.</div>}
            </li>
          )
        })}
      </ul>
    </section>
  )
}

function Body({ detail, id }: { detail: CaseDetail; id: number }) {
  const asking = !!detail.clarify?.length
  const scope = useScope(id, !asking)
  return (
    <>
      {detail.status === 'aborted' && <p className="wall">이 조사 건은 중단되었습니다. 다시 하려면 <TourLink className="plainlink" to="/">새 조사</TourLink>로 시작해 주세요.</p>}
      {asking && <Clarify id={id} questions={detail.clarify!} />}
      {asking ? <p>답을 마치면 범위안이 나옵니다.</p> : (
        <Loaded query={scope} missing={detail.status === 'aborted' ? null : <p>범위안이 아직 없습니다. 잠시 뒤 화면을 새로 고쳐 주세요.</p>}>
          {(plan) => <Draft detail={detail} id={id} plan={plan} />}
        </Loaded>
      )}
      {!!detail.examples?.length && <Examples examples={detail.examples} />}
      {!!detail.inputs?.length && (
        <Inputs id={id} inputs={detail.inputs} level={detail.level} lockedReason={detail.status === 'scope_pending' && !detail.awaiting_operator ? null : '범위안이 고정되어 바꾸지 않습니다'} />
      )}
    </>
  )
}

/** 범위안(S1). */
export default function Scope() {
  return <CaseFrame step="scope" title="범위안">{(detail, id) => <Body key={id} detail={detail} id={id} />}</CaseFrame>
}
