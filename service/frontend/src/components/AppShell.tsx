import { useMutation, useQueryClient } from '@tanstack/react-query'
import { useEffect, useRef, type ReactNode } from 'react'
import { Link, Navigate, NavLink, Outlet, useLocation, useMatches } from 'react-router'
import { ApiError, api, call } from '../api/client'
import { BRAND, BRAND_KO } from '../brand'
import type { Access, ScreenHandle } from '../routes'
import ActionButton from './ActionButton'
import { ENGINE_DOWN_MESSAGE, EngineDownContext } from './engine'
import { GuestContext } from './guestMode'
import LookButton from './look'
import { SECTIONS } from './SkillIntro'
import { endSession, useHealth, useMe, type Me } from './session'
import { NowState } from './stateLinks'
import { TourBar, TourClosed, TourLink, tourOpens } from './tour'
import { TourContext } from './tourMode'

/** 이 화면을 볼 수 있는가. 감추는 데만 쓰고 최종 판정은 서버가 한다(FR-002). */
export function allowed(access: Access, me: Me, orgId?: string): boolean {
  const org = me.orgs?.find((each) => String(each.org_id) === orgId)
  switch (access) {
    case 'public':
    case 'self': return true
    case 'operator': return me.user_role === 'operator'
    case 'member': return org !== undefined
    case 'admin': return org?.member_role === 'admin'
  }
}

/** 메뉴. 운영자라고 조직 메뉴가 생기지 않고, 조직 관리자라고 운영 메뉴가 생기지 않는다. */
export function menuFor(me: Me): [to: string, label: string][] {
  const orgs = me.orgs ?? []
  // 조직이 하나면 이름 없이도 알 수 있다
  const mark = (id: number) => (orgs.length > 1 ? ` (${orgs.find((each) => each.org_id === id)?.org_name ?? `${id}번`})` : '')
  return [
    ['/', me.tour ? '소개' : '새 조사'],
    ['/cases', me.tour ? '예시 조사' : '내 조사'],
    ['/env-card', '내 도구'],
    ['/settings/tokens', '에이전트 토큰'],
    ...orgs.map(({ org_id }): [string, string] => [`/orgs/${org_id}/overlay`, `조직 서가${mark(org_id)}`]),
    ...orgs
      .filter(({ member_role }) => member_role === 'admin')
      .map(({ org_id }): [string, string] => [`/orgs/${org_id}/admin`, `조직 관리${mark(org_id)}`]),
    ...(me.user_role === 'operator' ? [['/ops', '운영 콘솔'] as [string, string]] : []),
  ]
}

/** 고리의 차례: 5에서 달라진 것을 알면 1로 돌아간다(12-29 수업의 다섯 화면). */
const OPS_MENU: [string, string][] = [
  ['/ops/training', '데이터 변화'], ['/ops/model', '모델 변화'], ['/ops/rollout', '롤백과 Pod 상태'], ['/ops/models', '모델 관리'], ['/ops/drift', '드리프트 관제'],
]
const OPS_REST: [string, string][] = [['/ops/service', '서비스 상태'], ['/ops', '판과 채점표'], ['/ops/approvals', '승인 대기'], ['/ops/settings', '설정 값'], ['/ops/admin', '계정과 조직']]

export default function AppShell() {
  const client = useQueryClient()
  const { pathname, search } = useLocation()
  const match = useMatches().at(-1)
  const handle = match?.handle as ScreenHandle | undefined
  const access = handle?.access ?? 'self'
  const title = handle?.title ?? '없는 주소'
  const me = useMe()
  const tour = me.data?.tour === true
  const health = useHealth()
  const engineDown = health.isError
  const main = useRef<HTMLElement>(null)
  // 스스로 로그아웃했으면 다음 사람을 보던 화면으로 데려가지 않는다
  const leaving = useRef(false)
  // 로그인하지 않고 온 사람의 첫 화면은 소개(Home). 쓰는 도중 세션이 끝난 사람은 앞과 같이 로그인 화면으로 보낸다
  const wasIn = useRef(false)
  const intro = pathname === '/' && me.data === null && !wasIn.current

  useEffect(() => {
    document.title = intro ? BRAND : `${title} · ${BRAND}`
  }, [title, intro])

  // 화면이 바뀌면 화면 낭독기와 키보드가 새 화면에서 시작한다
  const lastPath = useRef(pathname)
  useEffect(() => {
    if (lastPath.current === pathname) return
    lastPath.current = pathname
    main.current?.focus()
  }, [pathname])

  // 쓰는 도중 세션이 끝나면 어느 화면의 요청이든 401 을 받는다. 담아 둔 자료를 비우고 로그인으로 보낸다
  useEffect(() => {
    const onError = (error: unknown) => {
      if (error instanceof ApiError && error.status === 401 && client.getQueryData(['me'])) void endSession(client)
    }
    const offQueries = client.getQueryCache().subscribe((event) => {
      if (event.type === 'updated' && event.action.type === 'error') onError(event.action.error)
    })
    const offMutations = client.getMutationCache().subscribe((event) => {
      if (event.type === 'updated' && event.action.type === 'error') onError(event.action.error)
    })
    return () => {
      offQueries()
      offMutations()
    }
  }, [client])

  const logout = useMutation({
    mutationFn: () => call(api.POST('/auth/logout')),
    onMutate: () => { leaving.current = true },
    onSuccess: () => endSession(client),
    onError: () => { leaving.current = false },
  })

  const retry = () => {
    void health.refetch()
    if (me.isError) void me.refetch()
  }

  const opsLink = (to: string, label: ReactNode) =>
    (tour && !tourOpens(to) ? <TourLink key={to} to={to}>{label}</TourLink> : <NavLink key={to} to={to} end aria-current="true">{label}</NavLink>)

  let page
  if (access === 'public' || intro) page = <Outlet />
  else if (me.data === null) {
    page = <Navigate to="/login" replace state={leaving.current ? null : { from: pathname + search }} />
  } else if (!me.data) {
    page = me.isError
      ? <p role="alert">계정을 확인하지 못해 화면을 열지 않았습니다. <button type="button" className="btn small" onClick={retry}>다시 확인</button></p>
      : <p role="status">계정을 확인하는 중</p>
  } else if (tour && !tourOpens(pathname)) page = <TourClosed />
  else if (!allowed(access, me.data, match?.params.org)) {
    page = (
      <section>
        <h1>권한 없음</h1>
        <p>이 화면을 볼 수 있는 역할이 아닙니다. 역할은 서비스 운영자가 정합니다.</p>
        <p><Link to="/cases">내 조사로</Link></p>
      </section>
    )
  } else page = <Outlet />

  // 로그인 화면에 닿으면 다음 로그인은 새로 시작한다
  useEffect(() => {
    if (access === 'public') leaving.current = wasIn.current = false
    else if (me.data) wasIn.current = true
  }, [access, me.data])

  return (
    <EngineDownContext value={engineDown}>
    <TourContext value={tour}>
    <GuestContext value={me.data?.guest === true}>
      <a className="btn skip-link" href="#main">본문으로</a>
      {tour && <TourBar />}
      <header className={intro ? 'top over' : 'top'}>
        <Link className="brand" to="/">{BRAND}{intro && <small>{BRAND_KO}</small>}</Link>
        {me.data && (
          <nav aria-label="주 메뉴">
            {menuFor(me.data).map(([to, label]) => (tour && !tourOpens(to) ? <TourLink key={to} to={to}>{label}</TourLink> : <NavLink key={to} to={to} end={to !== '/ops' && to !== '/cases'}>{label}</NavLink>))}
          </nav>
        )}
        {intro && <nav aria-label="이 장의 구간">{SECTIONS.map(([to, name]) => <a key={to} href={to}>{name}</a>)}</nav>}
        <div className="account">
          <LookButton preview={intro} />
          {me.data && !tour ? (
            <>
              <span>{me.data.display_name}{me.data.user_role === 'operator' && ' (운영자)'}</span>
              <ActionButton className="btn small" lockedReason={logout.isPending ? '로그아웃하는 중' : null} onClick={() => logout.mutate()}>
                로그아웃
              </ActionButton>
            </>
          ) : (
            !me.isPending && !tour && <Link className="btn small" to="/login">로그인</Link>
          )}
        </div>
      </header>
      {engineDown && (
        <div className="wall outage" role="alert">
          <div className="in">
            <div className="head"><span className="tag">막힘</span>{ENGINE_DOWN_MESSAGE}</div>
            <button type="button" className="btn small" onClick={retry}>다시 시도</button>
          </div>
        </div>
      )}
      <main className="wrap" id="main" ref={main} tabIndex={-1}>
        {logout.isError && me.data && <p className="error" role="alert">로그아웃하지 못했습니다. 아직 로그인되어 있습니다.</p>}
        {me.data?.user_role === 'operator' && access === 'operator' && (
          <nav className="viewtabs subnav" aria-label="운영 메뉴">
            {OPS_MENU.map(([to, label], at) => opsLink(to, <span className="loop"><b>{at + 1}</b>{label}</span>))}
            <span className="rest">{OPS_REST.map(([to, label]) => opsLink(to, label))}</span>
          </nav>
        )}
        {me.data?.user_role === 'operator' && !tour && OPS_MENU.some(([to]) => to === pathname) && <NowState />}
        {page}
      </main>
    </GuestContext>
    </TourContext>
    </EngineDownContext>
  )
}
