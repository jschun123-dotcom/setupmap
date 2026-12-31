import { useMutation, useQueryClient } from '@tanstack/react-query'
import { useRef, useState, type FormEvent } from 'react'
import { Navigate, useLocation } from 'react-router'
import { ApiError, api, call } from '../api/client'
import ActionButton from '../components/ActionButton'
import GuestStart from '../components/GuestStart'
import InYourAi from '../components/InYourAi'
import { Pitch, Steps } from '../components/Intro'
import { TourStart } from '../components/tour'
import { forgetData, meQuery, safeReturn, useMe } from '../components/session'

function failure(error: Error): string {
  if (!(error instanceof ApiError)) return error.message
  // 어느 칸이 틀렸는지 알리지 않는다
  if (error.status === 401) return '아이디 또는 비밀번호가 맞지 않습니다.'
  if (error.status === 0 || error.status === 503) return error.message // 설정이 비었거나 저장소에 닿지 않음: 서버가 준 말
  return '지금은 로그인할 수 없습니다. 잠시 뒤 다시 해 주세요.'
}

// 좁은 화면에서는 글 칸으로 뛰지 않는다. 무엇을 해 주는 곳인지가 먼저 보이고, 자판이 화면을 가리지 않게
const wide = window.matchMedia?.('(min-width: 861px)').matches ?? true

export default function Login() {
  const client = useQueryClient()
  const me = useMe()
  const from = safeReturn((useLocation().state as { from?: unknown } | null)?.from)
  const [loginId, setLoginId] = useState('')
  const [password, setPassword] = useState('')
  const passwordBox = useRef<HTMLInputElement>(null)

  const login = useMutation({
    gcTime: 0, // 비밀번호가 요청 기록에 남지 않게 바로 지운다
    mutationFn: async (body: { login_id: string; password: string }) => {
      await call(api.POST('/auth/login', { body }))
      await forgetData(client)
      const account = await client.fetchQuery({ ...meQuery, staleTime: 0 })
      if (!account) throw new Error('로그인 정보를 저장하지 못했습니다. 브라우저의 쿠키 설정을 확인해 주세요.')
    },
    onError: () => {
      setPassword('')
      void client.invalidateQueries({ queryKey: ['guest'] }) // 체험 계정의 비밀번호가 그 사이 바뀌었을 수 있다
      passwordBox.current?.focus()
    },
  })

  if (me.data && !me.data.tour) return <Navigate to={from} replace />

  const submit = (event: FormEvent) => {
    event.preventDefault()
    if (!login.isPending) login.mutate({ login_id: loginId.trim(), password })
  }
  return (
    <div className="welcome">
    <div className="says"><Pitch /></div>
    <section className="panel login" aria-label="로그인">
      <h2>로그인</h2>
      <p className="hint">계정은 서비스 운영자에게 받습니다.</p>
      <form onSubmit={submit}>
        <label className="f" htmlFor="login-id">아이디</label>
        <input id="login-id" type="text" autoComplete="username" autoCapitalize="none" spellCheck={false} required autoFocus={wide}
          value={loginId} onChange={(event) => setLoginId(event.target.value)} />
        <label className="f" htmlFor="login-password">비밀번호</label>
        <input id="login-password" ref={passwordBox} type="password" autoComplete="current-password" required
          value={password} onChange={(event) => setPassword(event.target.value)} />
        {login.isError && <p className="error" role="alert">{failure(login.error)}</p>}
        <ActionButton type="submit" inTour className="btn go" lockedReason={login.isPending ? '로그인하는 중' : null}>로그인</ActionButton>
      </form>
      <GuestStart busy={login.isPending} onStart={(account) => { if (!login.isPending) login.mutate(account) }} />
      {!me.data && <TourStart from={from} />}
    </section>
    <div className="how"><Steps /><InYourAi /></div>
    </div>
  )
}
