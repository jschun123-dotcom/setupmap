import { useMutation, useQueries, useQuery, useQueryClient } from '@tanstack/react-query'
import { useEffect, useRef, useState, type KeyboardEvent } from 'react'
import { Link, useNavigate } from 'react-router'
import type { CaseDetail, Shelf, ShelfItem } from '../../api/types'
import { api, call } from '../../api/client'
import ActionButton from '../../components/ActionButton'
import { caseKey, useCase, useCaseId } from '../../components/cases'
import { GUEST_WHY, useGuest } from '../../components/guestMode'
import { webUrl } from '../../components/links'
import Loaded, { ErrorNote } from '../../components/Loaded'
import { shelfKey, useShelf } from '../../components/shelf'
import { slotsOf, stageName } from '../../components/stages'
import { dateTime } from '../../components/time'
import { ONLY_LOOK, useTour } from '../../components/tourMode'
import UsedBy from '../../components/UsedBy'

const LONGEST = 500
const FEW = 3 // 버린 것을 바로 보이는 수. 나머지는 접어 둔다

/** AI가 적은 고른 이유. 사람이 조사와 다르게 고른 것에 남은 까닭은 고르지 않은 까닭이라 이유로 보이지 않는다(서버 m10_setups/picks.py 와 같은 규칙) */
const draftOf = (item: ShelfItem) => (item.selected ? item.reason : undefined)
const leftWhy = (item: ShelfItem) =>
  item.selected ? '조사는 골랐지만 사람이 고르지 않음' : item.put_back ? item.against : item.conflict ? '판정이 엇갈림' : item.reason

/** 이유 한 칸. 눌러서 고치고 Enter 로 저장, Esc 로 그만둔다. 끝나면 초점이 이 칸에 남는다 */
function Reason({ caseId, item }: { caseId: number; item: ShelfItem }) {
  const client = useQueryClient()
  const tour = useTour()
  const guest = useGuest()
  const [text, setText] = useState<string>()
  const back = useRef(false)
  const opener = useRef<HTMLButtonElement>(null)
  const draft = draftOf(item)
  const shown = item.my_reason ?? draft
  const save = useMutation({
    mutationFn: async (reason: string | null) => {
      await call<unknown>(api.PUT('/candidates/{candidate_id}/my-reason', { params: { path: { candidate_id: item.candidate_id! } }, body: { reason } }))
      await client.invalidateQueries({ queryKey: shelfKey(caseId) })
    },
    onSuccess: () => close(),
  })
  // 저장하거나 되돌리는 동안에는 그만두기, 글 바꾸기, 다시 고치기를 모두 막는다. 늦게 온 답이 새로 쓰던 글을 닫지 않게
  const busy = save.isPending
  const locked = tour ? ONLY_LOOK : guest ? GUEST_WHY.reason : busy ? '저장하는 중' : null
  const close = () => {
    if (text === undefined) return opener.current?.focus() // 되돌리기: 누른 단추가 사라지므로 이유 칸으로
    back.current = true
    setText(undefined)
  }
  useEffect(() => {
    if (text !== undefined || !back.current) return
    back.current = false
    opener.current?.focus()
  }, [text])
  const submit = () => {
    if (busy) return
    const said = (text ?? '').split(/\s+/).filter(Boolean).join(' ')
    const next = !said || said === draft ? null : said
    if (next === (item.my_reason ?? null)) return close()
    save.mutate(next)
  }
  const giveUp = () => {
    if (busy) return
    save.reset()
    close()
  }
  const onKey = (event: KeyboardEvent) => {
    if (event.nativeEvent.isComposing) return // 한글을 조합하는 중의 Enter 는 글자를 끝내는 것이다
    if (event.key === 'Enter') { event.preventDefault(); submit() }
    if (event.key === 'Escape') giveUp()
  }
  if (text !== undefined) {
    return (
      <div className="why-edit">
        <textarea autoFocus readOnly={busy} rows={3} maxLength={LONGEST} aria-label={`${item.name} 고른 이유`} value={text} onChange={(event) => setText(event.target.value)} onKeyDown={onKey} />
        <div className="acts">
          <ActionButton className="btn small primary" lockedReason={busy ? '저장하는 중' : null} onClick={submit}>저장</ActionButton>
          <ActionButton className="btn small quiet" lockedReason={busy ? '저장하는 중' : null} onClick={giveUp}>그만두기</ActionButton>
        </div>
        <ErrorNote error={save.error} />
      </div>
    )
  }
  return (
    <>
      <button type="button" ref={opener} className="why-open" aria-label={`${item.name} 고른 이유 고치기: ${shown ?? '아직 이유가 없음'}`} aria-disabled={locked ? true : undefined} title={locked ?? undefined}
        onClick={() => { if (!locked) { save.reset(); setText(shown ?? '') } }}>
        {shown ?? <span className="hint">아직 이유가 없음. 눌러서 적기</span>}
      </button>
      {item.my_reason != null ? (
        <div className="acts">
          <span className="whose me">직접 고침</span>
          <ActionButton className="btn small quiet" aria-label={`${item.name} ${draft ? 'AI 초안으로 되돌리기' : '적은 이유 지우기'}`} lockedReason={guest ? GUEST_WHY.reason : busy ? '되돌리는 중' : null}
            onClick={() => save.mutate(null)}>{draft ? 'AI 초안으로 되돌리기' : '적은 이유 지우기'}</ActionButton>
        </div>
      ) : draft && <span className="whose">AI 초안</span>}
      <ErrorNote error={save.error} />
    </>
  )
}

function LeftOut({ items }: { items: ShelfItem[] }) {
  if (items.length === 0) return <span className="hint">없음</span>
  const list = (some: ShelfItem[]) => <ul className="discards">{some.map((item) => <li key={item.candidate_id}><b>{item.name}</b> <span className="hint">{leftWhy(item)}</span></li>)}</ul>
  return (
    <>
      {list(items.slice(0, FEW))}
      {items.length > FEW && <details><summary>그 밖 {items.length - FEW}개</summary>{list(items.slice(FEW))}</details>}
    </>
  )
}

/** 확정한 선택으로 셋업을 만들거나 연다. 문서는 셋업을 내려받을 때 서버가 넣는다(m10_setups/bundle.py). */
function IntoSetup({ id, detail, shelf }: { id: number; detail: CaseDetail; shelf: Shelf }) {
  const navigate = useNavigate()
  const client = useQueryClient()
  const made = detail.status === 'setup' && detail.setup_id && !shelf.stale_selection ? detail.setup_id : undefined
  const setup = useQuery({
    queryKey: ['setup', made], enabled: made !== undefined,
    queryFn: () => call(api.GET('/setups/{setup_id}', { params: { path: { setup_id: made! } } })),
  })
  const draft = made !== undefined && setup.data?.status === 'draft'
  const put = useMutation({
    mutationFn: async () => (draft ? made : (await call(api.POST('/cases/{case_id}/setups', { params: { path: { case_id: id } }, body: {} }))).setup_id),
    onSuccess: (next) => {
      void client.invalidateQueries({ queryKey: caseKey(id) })
      void navigate(`/cases/${id}/setup/${next}`)
    },
  })
  const confirmed = (detail.status === 'selected' || detail.status === 'setup') && !shelf.stale_selection
  return (
    <div className="acts reasons-foot">
      <p className="hint">
        {!confirmed ? <>서가에서 선택을 확정하면 셋업에 넣을 수 있습니다. <Link to={`/cases/${id}/shelf`}>서가로</Link></>
          : made !== undefined && setup.data && !draft ? `이미 내려받은 셋업 ${setup.data.version_no}판은 그대로 두고, 새 판을 만들어 넣습니다.`
            : '셋업을 내려받을 때 이 표가 고른_이유.md 로 함께 들어갑니다.'}
      </p>
      <ActionButton className="btn go" needsEngine={!draft} onClick={() => put.mutate()}
        lockedReason={!confirmed ? '먼저 서가에서 선택을 확정해 주세요' : made !== undefined && setup.isPending ? '셋업을 불러오는 중' : put.isPending ? '넣는 중' : null}>셋업에 문서로 넣기</ActionButton>
      <ErrorNote error={setup.error ?? put.error} />
    </div>
  )
}

function Table({ id, detail, shelf }: { id: number; detail: CaseDetail; shelf: Shelf }) {
  const items = shelf.items ?? []
  const picked = new Set(shelf.selection ? shelf.selection.candidate_ids : items.filter((item) => item.selected).map((item) => item.candidate_id!))
  const chosen = items.filter((item) => picked.has(item.candidate_id!))
  const opened = chosen.filter((item) => item.has_evidence)
  const traces = useQueries({
    queries: opened.map(({ candidate_id }) => ({
      queryKey: ['trace', candidate_id],
      queryFn: () => call(api.GET('/candidates/{candidate_id}/trace', { params: { path: { candidate_id: candidate_id! } } })),
    })),
  })
  const source = (item: ShelfItem) => {
    const at = opened.indexOf(item)
    if (at < 0) return <span className="hint">아직 읽은 원문 없음</span>
    const { data, isError } = traces[at]!
    if (!data) return <span className="hint">{isError ? '출처를 불러오지 못했습니다' : '불러오는 중'}</span>
    const url = webUrl(data.page_url)
    return <>{url ? <a href={url} target="_blank" rel="noopener noreferrer">{data.site ?? new URL(url).host}</a> : data.site}{data.opened_at && <div className="hint">{dateTime(data.opened_at)}에 읽음</div>}</>
  }
  // 이 조사의 자리는 서버가 준다. 목록에 없는 이름이 와도 빠뜨리지 않는다
  const slots = slotsOf(shelf)
  const known = new Set<string>(slots.map(({ slot }) => slot))
  const others = [...new Set(items.map((item) => item.slot ?? ''))].filter((slot) => !known.has(slot))
  const rows = [...slots.map(({ slot, flow_stage }) => ({ slot, stage: stageName(flow_stage) })), ...others.map((slot) => ({ slot, stage: undefined }))]
  return (
    <>
      <p>이유를 누르면 바로 고칠 수 있습니다. Enter로 저장하고 Esc로 그만둡니다.</p>
      <div className="scroll">
        <table className="plain stack pick-reasons">
          <thead><tr><th scope="col">항목</th><th scope="col">고른 것</th><th scope="col">고른 이유</th><th scope="col">출처</th><th scope="col">버린 것과 까닭</th></tr></thead>
          {rows.map(({ slot, stage }) => {
            const mine = chosen.filter((item) => (item.slot ?? '') === slot)
            const out = items.filter((item) => (item.slot ?? '') === slot && !picked.has(item.candidate_id!))
            const head = <th scope="rowgroup" rowSpan={Math.max(mine.length, 1)}>{stage && <span className="stage-of">{stage} </span>}{slot || '분류 자리 없음'}</th>
            if (mine.length === 0) return <tbody key={slot} className="none"><tr>{head}<td colSpan={3} className="hint">아직 고른 것 없음</td>{out.length > 0 ? <td data-label="버린 것과 까닭"><LeftOut items={out} /></td> : <td />}</tr></tbody>
            return (
              <tbody key={slot}>
                {mine.map((item, index) => (
                  <tr key={item.candidate_id} data-candidate={item.candidate_id}>
                    {index === 0 && head}
                    <td><b>{item.name}</b></td>
                    <td data-label="고른 이유"><Reason caseId={id} item={item} /><UsedBy of={item.used_by} /></td>
                    <td data-label="출처">{source(item)}</td>
                    {index === 0 && <td data-label="버린 것과 까닭" rowSpan={mine.length}><LeftOut items={out} /></td>}
                  </tr>
                ))}
              </tbody>
            )
          })}
        </table>
      </div>
      <IntoSetup id={id} detail={detail} shelf={shelf} />
    </>
  )
}

/** 고른 이유 탭(결정 087): 고른 것마다 이유, 출처, 버린 것과 까닭. AI가 초안을 적고 사람이 고친다. */
export default function Reasons() {
  const id = useCaseId()
  const detail = useCase(id)
  const shelf = useShelf(id)
  return (
    <Loaded query={detail}>
      {(found) => (
        <Loaded query={shelf} missing={<p>아직 서가가 없습니다. <Link to={`/cases/${id}/progress`}>조사 진행 보기</Link></p>}>
          {(data) => (data.bundle_version === undefined ? <p>조사가 끝나면 고른 것과 이유가 여기에 나옵니다.</p> : <Table id={id} detail={found} shelf={data} />)}
        </Loaded>
      )}
    </Loaded>
  )
}
