import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useState, type FormEvent } from 'react'
import { ApiError, api, call } from '../../api/client'
import type { Token } from '../../api/types'
import { BRAND } from '../../brand'
import ActionButton from '../../components/ActionButton'
import EmptyValue from '../../components/EmptyValue'
import { GUEST_WHY, useGuest } from '../../components/guestMode'
import { useMe } from '../../components/session'
import { dateTime } from '../../components/time'

type Kind = Token['kind']

const KINDS: Record<Kind, string> = { agent: '에이전트', ci: 'CI(배포 기록용)' }
const LIST = ['tokens']
const reasonOf = (error: Error) => (error instanceof ApiError ? error.message : '처리하지 못했습니다.')

function Secret({ token, onDone }: { token: string; onDone: () => void }) {
  const [copied, setCopied] = useState<boolean>()
  const copy = async () => {
    try {
      await navigator.clipboard.writeText(token)
      setCopied(true)
    } catch {
      setCopied(false)
    }
  }
  return (
    <section className="panel secret" aria-label="새 토큰">
      <p role="status"><b>지금 한 번만 보입니다.</b> 이 화면을 떠나면 다시 볼 수 없습니다.</p>
      <code>{token}</code>
      <div className="acts">
        <button type="button" className="btn primary" onClick={copy}>복사</button>
        <button type="button" className="btn" onClick={onDone}>옮겨 적음</button>
        {copied !== undefined && <span role="status">{copied ? '복사했습니다.' : '복사하지 못했습니다. 글자를 골라 직접 복사해 주세요.'}</span>}
      </div>
    </section>
  )
}

function TokenRow({ token }: { token: Token }) {
  const client = useQueryClient()
  const [asking, setAsking] = useState(false)
  const revoke = useMutation({
    mutationFn: () => call(api.DELETE('/agent/tokens/{token_id}', { params: { path: { token_id: token.token_id } } })),
    onSuccess: () => setAsking(false),
    // 실패해도 다시 받는다. 다른 창에서 먼저 폐기했을 수 있다
    onSettled: () => client.invalidateQueries({ queryKey: LIST }),
  })
  return (
    <tr>
      <th scope="row">{token.label}</th>
      <td>{KINDS[token.kind] ?? token.kind}</td>
      <td>{token.created_at ? dateTime(token.created_at) : <EmptyValue kind="unset" />}</td>
      <td>
        {token.revoked_at ? (
          <span className="stt paused">폐기됨 {dateTime(token.revoked_at)}</span>
        ) : asking ? (
          <div className="acts">
            <span>이 토큰을 쓰는 연결이 바로 끊기고 되돌릴 수 없습니다.</span>
            <ActionButton className="btn small primary" autoFocus lockedReason={revoke.isPending ? '폐기하는 중' : null} onClick={() => revoke.mutate()}>
              폐기 확정
            </ActionButton>
            <button type="button" className="btn small" onClick={() => setAsking(false)}>그만두기</button>
          </div>
        ) : (
          <button type="button" className="btn small" aria-label={`${token.label} 폐기`} onClick={() => setAsking(true)}>폐기</button>
        )}
        {revoke.isError && <p className="error" role="alert">{reasonOf(revoke.error)}</p>}
      </td>
    </tr>
  )
}

export default function Tokens() {
  const client = useQueryClient()
  const operator = useMe().data?.user_role === 'operator'
  const guest = useGuest()
  const [label, setLabel] = useState('')
  const [kind, setKind] = useState<Kind>('agent')
  const tokens = useQuery({ queryKey: LIST, queryFn: () => call(api.GET('/agent/tokens'))})
  const issue = useMutation({
    gcTime: 0, // 토큰 원문은 이 화면이 보이는 동안만 들고 있는다
    mutationFn: (body: { label: string; kind: Kind }) => call(api.POST('/agent/tokens', { body })),
    onSuccess: () => {
      setLabel('')
      void client.invalidateQueries({ queryKey: LIST })
    },
  })

  const name = label.trim()
  const locked = guest ? GUEST_WHY.token : issue.isPending ? '발급하는 중' : issue.data ? '위 토큰을 먼저 옮겨 적어 주세요' : name ? null : '이름을 적어야 발급합니다'
  const submit = (event: FormEvent) => {
    event.preventDefault()
    if (!locked) issue.mutate({ label: name, kind: operator ? kind : 'agent' })
  }
  return (
    <section>
      <h1>에이전트 토큰</h1>
      <p>쓰던 AI(Claude, Codex 등)를 {BRAND}에 이을 때 쓰는 열쇠입니다. AI는 내 조사만 볼 수 있습니다. AI 안에서만 조사할 때는 없어도 됩니다.</p>

      {issue.data && <Secret key={issue.data.token_id} token={issue.data.token} onDone={() => issue.reset()} />}

      {guest && <p role="note">{GUEST_WHY.token}.</p>}
      <form className="panel" onSubmit={submit} aria-label="토큰 발급">
        <label className="f" htmlFor="token-label">이름</label>
        <input id="token-label" type="text" value={label} onChange={(event) => setLabel(event.target.value)} aria-describedby="token-label-hint" />
        <p className="hint" id="token-label-hint">어디에 쓰는지 알 수 있게. 예: 노트북 클로드</p>
        {operator && (
          <fieldset className="kinds">
            <legend>종류</legend>
            {(Object.keys(KINDS) as Kind[]).map((each) => (
              <label key={each}>
                <input type="radio" name="kind" value={each} checked={kind === each} onChange={() => setKind(each)} /> {KINDS[each]}
              </label>
            ))}
          </fieldset>
        )}
        {issue.isError && <p className="error" role="alert">{reasonOf(issue.error)}</p>}
        <ActionButton type="submit" className="btn primary" lockedReason={locked}>토큰 발급</ActionButton>
      </form>

      <h2>내 토큰</h2>
      {tokens.isPending && <p role="status">불러오는 중</p>}
      {tokens.isError && <p className="error" role="alert">{reasonOf(tokens.error)}</p>}
      {tokens.data?.length === 0 && <p>발급한 토큰이 없습니다. 위에서 이름을 적고 발급해 주세요.</p>}
      {!!tokens.data?.length && (
        <div className="scroll">
          <table className="plain">
            <thead><tr><th scope="col">이름</th><th scope="col">종류</th><th scope="col">발급한 때</th><th scope="col">상태</th></tr></thead>
            <tbody>{tokens.data.map((token) => <TokenRow key={token.token_id} token={token} />)}</tbody>
          </table>
        </div>
      )}
    </section>
  )
}
