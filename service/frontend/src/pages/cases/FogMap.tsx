import { useQueryClient } from '@tanstack/react-query'
import { useEffect, useRef, type ReactNode } from 'react'
import { caseKey, isRunning, useCase, useCaseId, useScope, type ScopePlan } from '../../components/cases'
import EmptyValue from '../../components/EmptyValue'
import { webUrl } from '../../components/links'
import GlossBar, { Gloss } from '../../components/Gloss'
import { useFlow } from '../../components/Flow'
import Loaded, { ErrorNote } from '../../components/Loaded'
import Isles from '../../components/map/Isles'
import Missed from '../../components/Missed'
import PatentLinks from '../../components/PatentLinks'
import type { ScopeItem } from '../../components/ScopeCard'
import { bySlot, useShelf } from '../../components/shelf'
import { ApiError } from '../../api/client'
import { STAGES, stageName } from '../../components/stages'
import type { components } from '../../api/schema'
import { useProof } from './Proof'

type ProofData = components['schemas']['Proof']

const same = (left: string | undefined, right: string | undefined) => !!left && left.trim().toLowerCase() === right?.trim().toLowerCase()

/** 못 본 기록의 사이트가 범위안의 이 자리인가. 기록은 이름일 수도, 주소의 호스트일 수도 있다. */
function isSite(item: ScopeItem, site: string | undefined) {
  const url = webUrl(item.link_url)
  return same(item.site_name, site) || (url !== undefined && same(new URL(url).host, site))
}

/**
 * 글로 된 지도: 자리마다 본 곳·못 본 곳·이름만 아는 곳·안 본 곳과 이유.
 * fogmap/view.py 처럼 수는 다시 세지 않고(숫자 증명 탭의 일), 기록에 있는 이름과 이유만 자리에 놓는다.
 */
function PlaceList({ plan, proof, running }: { plan: ScopePlan; proof: ProofData; running: boolean }) {
  const items = plan.items ?? []
  const unseen = proof.unseen ?? []
  const lost = unseen.filter((each) => !items.some((item) => isSite(item, each.site)))
  const place = (item: ScopeItem): [state: string, look: string, why: ReactNode] => {
    if (!item.included) return ['안 본 곳', 'unread', item.reason]
    const blocked = unseen.filter((each) => isSite(item, each.site))
    if (blocked.length) return ['못 본 곳', 'out', blocked.map((each) => each.reason).join(', ') || <EmptyValue kind="unset" />]
    if (!item.link_url) return ['이름만 아는 곳', 'unread', item.reason]
    return [running ? '볼 곳' : '본 곳', 'read', item.reason]
  }
  return (
    <>
      <div className="legend">
        <span><i className="sw read" />{running ? '볼 곳' : '본 곳'}</span><span><i className="sw out" />못 본 곳</span><span><i className="sw unread" />안 본 곳, 이름만 아는 곳</span>
      </div>
      <div className="band6">
        {STAGES.map(([stage, name]) => {
          const here = items.filter((item) => item.flow_stage === stage)
          return (
            <div className="cell" role="group" aria-label={name} key={stage}>
              <b>{name}</b>
              {here.length === 0 && <EmptyValue kind="unset" />}
              {here.map((item) => {
                const [state, look, why] = place(item)
                const url = webUrl(item.link_url)
                const label = item.site_name || `${item.item_no}번 항목`
                return (
                  <span key={item.item_no} className={`site${look === 'read' ? '' : ' skip'}`}>
                    <i className={`sw ${look}`} aria-hidden="true" /> {url ? <a href={url} target="_blank" rel="noopener noreferrer">{label}</a> : label}
                    <span className="what">{state}{item.included && item.look_for && `: ${item.look_for}`}</span>
                    <span className="why">{why}</span>
                  </span>
                )
              })}
            </div>
          )
        })}
      </div>
      {lost.length > 0 && (
        <section aria-label="자리를 모르는 못 본 곳">
          <h3>범위안의 자리와 이어지지 않은 못 본 곳</h3>
          <ul className="unseen">{lost.map((each) => <li key={each.event_id}>{each.site} <span className="r">{each.reason}</span></li>)}</ul>
        </section>
      )}
    </>
  )
}

export default function FogMap() {
  const id = useCaseId()
  const detail = useCase(id)
  const scope = useScope(id)
  const proof = useProof(id)
  const running = isRunning(detail.data?.status)
  const shelf = useShelf(id, true, running)
  const flow = useFlow(id, running)
  const client = useQueryClient()
  const ran = useRef(running)
  useEffect(() => {
    // 마지막으로 받은 뒤에 들어온 것과 묶음까지 받는다
    if (ran.current && !running) void client.invalidateQueries({ queryKey: caseKey(id) })
    ran.current = running
  }, [client, id, running])
  // 한 번 받은 것은 다시 받기에 실패해도 지우지 않는다
  const failed = [shelf, flow, scope].find(({ data, error }) => !data && error && !(error instanceof ApiError && error.status === 404))?.error
  return (
    <section>
      <h2>셋업 지도</h2>
      <p>찾는 자리 하나가 한 칸입니다. 원문을 읽으면 켜집니다. 칸을 누르면 찾은 것을 보고 고르거나, 그 자리의 조사를 맡길 수 있습니다.</p>
      <ErrorNote error={failed} />
      {/* 셋 가운데 하나라도 못 받으면 본 곳을 '못 본 곳'이라 하게 된다. 다 받거나 없다는 답을 들은 뒤에 그린다 */}
      {detail.data && !failed && !shelf.isPending && !flow.isPending && !scope.isPending && (
        <Isles key={`${id}-${shelf.data?.bundle_version}`} id={id} detail={detail.data} shelf={shelf.data} flow={flow.data} plan={scope.data} missed={proof.data?.missed} />
      )}
      {/* 놓친 정도는 접지 않는다(이슈 #446) */}
      <Missed of={proof.data?.missed} />
      <details className="isles-text">
        <summary>글로 보기: 볼 곳마다 본 것과 이유, 자리마다 나온 것</summary>
        <Loaded query={scope} missing={<p>범위안이 아직 없습니다.</p>}>
          {(plan) => (
            <Loaded query={proof} missing={<p>조사가 끝나 묶음이 만들어지면 나옵니다.</p>}>
              {(data) => <PlaceList plan={plan} proof={data} running={running} />}
            </Loaded>
          )}
        </Loaded>
        {shelf.data && (
          <>
            <h3>자리마다 나온 것</h3>
            <GlossBar id={id} shelf={shelf.data} />
            {bySlot(shelf.data.items ?? []).map(([slot, items]) => (
              <div className="shelf" key={slot}>
                <div className="label"><span className="hint">{stageName(items[0]?.flow_stage)}</span><h3>{slot || '분류 자리 없음'}</h3></div>
                <div>
                  {items.filter((item) => item.selected).map((item) => <p key={item.candidate_id}><i className="sw chosen" aria-hidden="true" /> <b>{item.name}</b><Gloss text={item.gloss} /></p>)}
                  {items.filter((item) => !item.selected).map((item) => <p className="is-faded" key={item.candidate_id}>{item.name}{item.gloss ? <Gloss text={item.gloss} /> : ' · '}탈락 · {item.reason}</p>)}
                </div>
              </div>
            ))}
          </>
        )}
      </details>
      <PatentLinks />
    </section>
  )
}
