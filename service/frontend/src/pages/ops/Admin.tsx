import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useState, type FormEvent } from 'react'
import type { Account, Retention } from '../../api/types'
import { api, call } from '../../api/client'
import ActionButton from '../../components/ActionButton'
import EmptyValue from '../../components/EmptyValue'
import { isExample } from '../../components/examples'
import Loaded, { ErrorNote } from '../../components/Loaded'

const USERS = ['admin', 'users']
const ORGS = ['admin', 'orgs']
const useUsers = () => useQuery({ queryKey: USERS, queryFn: () => call(api.GET('/admin/users')) })
const ROLE = { user: '일반 사용자', operator: '서비스 운영자' } as const
const MEMBER = { member: '구성원', admin: '조직 관리자', none: '탈퇴' } as const

function Issue() {
  const client = useQueryClient()
  const [login, setLogin] = useState('')
  const [name, setName] = useState('')
  const [role, setRole] = useState<Account['user_role']>('user')
  const issue = useMutation({
    gcTime: 0, // 임시 비밀번호는 이 화면이 보이는 동안만 들고 있는다
    mutationFn: async () => await call(api.POST('/admin/users', { body: { login_id: login.trim(), display_name: name.trim(), user_role: role } })),
    onSuccess: () => {
      setLogin('')
      setName('')
      setRole('user')
      void client.invalidateQueries({ queryKey: USERS })
    },
  })
  const locked = issue.isPending ? '발급하는 중' : issue.data ? '위 비밀번호를 먼저 전해 주세요' : !login.trim() || !name.trim() ? '아이디와 이름을 적어 주세요' : null
  const submit = (event: FormEvent) => {
    event.preventDefault()
    if (!locked) issue.mutate()
  }
  return (
    <>
      {issue.data && (
        <section className="panel secret" aria-label="임시 비밀번호">
          <p role="status"><b>지금 한 번만 보입니다.</b> 계정 주인에게 직접 전해 주세요.</p>
          <code>{issue.data.temp_password}</code>
          <button type="button" className="btn" onClick={() => issue.reset()}>전했음</button>
        </section>
      )}
      <form className="panel" aria-label="계정 발급" onSubmit={submit}>
        <h3 style={{ marginTop: 0 }}>계정 발급</h3>
        <label className="f" htmlFor="new-login">아이디</label>
        <input id="new-login" type="text" autoComplete="off" autoCapitalize="none" value={login} onChange={(event) => setLogin(event.target.value)} />
        <label className="f" htmlFor="new-name">이름</label>
        <input id="new-name" type="text" autoComplete="off" value={name} onChange={(event) => setName(event.target.value)} />
        <fieldset className="kinds">
          <legend>역할</legend>
          {(['user', 'operator'] as const).map((each) => <label key={each}><input type="radio" name="role" checked={role === each} onChange={() => setRole(each)} /> {ROLE[each]}</label>)}
        </fieldset>
        <ErrorNote error={issue.error} />
        <ActionButton type="submit" className="btn primary" lockedReason={locked}>발급</ActionButton>
      </form>
    </>
  )
}

function Users() {
  const users = useUsers()
  return (
    <Loaded query={users}>
      {(rows) => (
        <div className="scroll">
          <table className="plain">
            <thead><tr><th scope="col">번호</th><th scope="col">이름</th><th scope="col">역할</th><th scope="col">조직</th></tr></thead>
            <tbody>{rows.map((row) => (
              <tr key={row.user_id}><td>{isExample(row.user_id) ? <span className="reuse">예시</span> : row.user_id}</td><th scope="row">{row.display_name}{row.login_id && <div className="hint">{row.login_id}</div>}</th><td>{ROLE[row.user_role]}</td>
                <td>{row.orgs?.length ? row.orgs.map((org) => `${org.org_name ?? `조직 ${org.org_id}번`} ${MEMBER[org.member_role]}`).join(', ') : '없음'}</td></tr>
            ))}</tbody>
          </table>
        </div>
      )}
    </Loaded>
  )
}

const positive = (text: string) => /^[1-9]\d*$/.test(text.trim())

function Orgs() {
  const client = useQueryClient()
  const orgs = useQuery({ queryKey: ORGS, queryFn: () => call(api.GET('/admin/orgs')) })
  const users = useUsers()
  const [name, setName] = useState('')
  const [org, setOrg] = useState('')
  const [user, setUser] = useState('')
  const [role, setRole] = useState<keyof typeof MEMBER>('member')
  const create = useMutation({
    mutationFn: async () => await call(api.POST('/admin/orgs', { body: { org_name: name.trim() } })),
    onSuccess: ({ org_id }) => {
      void client.invalidateQueries({ queryKey: ORGS })
      setOrg(String(org_id))
      setName('')
    },
  })
  const assign = useMutation({
    mutationFn: () => call<unknown>(api.PUT('/admin/orgs/{org_id}/members', { params: { path: { org_id: Number(org) } }, body: { user_id: Number(user), member_role: role } })),
    onSuccess: () => Promise.all([client.invalidateQueries({ queryKey: USERS }), client.invalidateQueries({ queryKey: ORGS })]),
  })
  const lockCreate = create.isPending ? '만드는 중' : name.trim() ? null : '조직 이름을 적어 주세요'
  const lockAssign = assign.isPending ? '반영하는 중' : org && user ? null : '조직과 계정을 골라 주세요'
  return (
    <>
      <form className="panel" aria-label="조직 만들기" onSubmit={(event) => { event.preventDefault(); if (!lockCreate) create.mutate() }}>
        <label className="f" htmlFor="org-name">조직 이름</label>
        <input id="org-name" type="text" value={name} onChange={(event) => setName(event.target.value)} />
        <div role="status">{create.data && <p>{create.data.org_name} 조직을 만들었습니다.</p>}</div>
        <ErrorNote error={create.error} />
        <ActionButton type="submit" className="btn primary" lockedReason={lockCreate}>조직 만들기</ActionButton>
      </form>
      <form className="panel" aria-label="구성원 지정" style={{ marginTop: 'var(--s-4)' }} onSubmit={(event) => { event.preventDefault(); if (!lockAssign) assign.mutate() }}>
        <label className="f" htmlFor="org-id">조직</label>
        <select id="org-id" value={org} onChange={(event) => { setOrg(event.target.value); assign.reset() }}>
          <option value="">고르기</option>
          {orgs.data?.map((each) => <option key={each.org_id} value={each.org_id}>{each.org_name}{each.member_count !== undefined && ` (${each.member_count}명)`}</option>)}
        </select>
        <ErrorNote error={orgs.error} />
        <label className="f" htmlFor="member-id">계정</label>
        <select id="member-id" value={user} onChange={(event) => { setUser(event.target.value); assign.reset() }}>
          <option value="">고르기</option>
          {users.data?.map((each) => <option key={each.user_id} value={each.user_id}>{each.display_name}{each.login_id && ` (${each.login_id})`}</option>)}
        </select>
        <fieldset className="kinds">
          <legend>조직 역할</legend>
          {(Object.keys(MEMBER) as (keyof typeof MEMBER)[]).map((each) => <label key={each}><input type="radio" name="member" checked={role === each} onChange={() => { setRole(each); assign.reset() }} /> {MEMBER[each]}</label>)}
        </fieldset>
        <div role="status">{assign.isSuccess && <p>반영했습니다.</p>}</div>
        <ErrorNote error={assign.error} />
        <ActionButton type="submit" className="btn primary" lockedReason={lockAssign}>반영</ActionButton>
      </form>
    </>
  )
}

const KEEP: [keyof Retention, string][] = [['idea_text', '구상 원문'], ['env_card', '내 도구'], ['shelf', '조직 서가']]

function RetentionForm({ saved }: { saved: Retention }) {
  const client = useQueryClient()
  const [edits, setEdits] = useState<Partial<Record<keyof Retention, string>>>({})
  const text = (key: keyof Retention) => edits[key] ?? saved[key]?.toString() ?? ''
  const wrong = KEEP.some(([key]) => text(key).trim() && !positive(text(key)))
  const changed = KEEP.filter(([key]) => text(key).trim() !== (saved[key]?.toString() ?? ''))
  const save = useMutation({
    mutationFn: () => call<unknown>(api.PUT('/admin/retention', { body: Object.fromEntries(changed.map(([key]) => [key, text(key).trim() ? Number(text(key)) : null])) })),
    onSuccess: async () => {
      await client.invalidateQueries({ queryKey: ['admin', 'retention'] })
      setEdits({})
    },
  })
  const locked = save.isPending ? '저장하는 중' : wrong ? '보관 기간은 1 이상의 날수입니다' : changed.length === 0 ? '바뀐 값이 없습니다' : null
  return (
    <form className="panel" aria-label="보관 기간" onSubmit={(event) => { event.preventDefault(); if (!locked) save.mutate() }}>
      <p className="hint">비우면 기간이 지나도 지우지 않습니다. 기간이 지난 구상 원문은 익명으로 바뀌고 되살릴 수 없습니다.</p>
      {KEEP.map(([key, label]) => (
        <div key={key}>
          <label className="f" htmlFor={`keep-${key}`}>{label}(일) {!saved[key] && <EmptyValue kind="unset" />}</label>
          <input id={`keep-${key}`} type="text" inputMode="numeric" value={text(key)} onChange={(event) => setEdits({ ...edits, [key]: event.target.value })} />
        </div>
      ))}
      <ErrorNote error={save.error} />
      <ActionButton type="submit" className="btn primary" lockedReason={locked}>보관 기간 저장</ActionButton>
    </form>
  )
}

/** 계정과 조직, 서비스 전체 보관 기간(FR-008·009). */
export default function Admin() {
  const retention = useQuery({ queryKey: ['admin', 'retention'], queryFn: () => call(api.GET('/admin/retention'))})
  return (
    <section>
      <h1>계정과 조직</h1>
      <h2>계정</h2>
      <Users />
      <div style={{ marginTop: 'var(--s-4)' }}><Issue /></div>
      <h2>조직</h2>
      <Orgs />
      <h2>보관 기간</h2>
      <Loaded query={retention}>{(saved) => <RetentionForm saved={saved} />}</Loaded>
    </section>
  )
}
