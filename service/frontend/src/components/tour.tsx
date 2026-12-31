import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import type { ComponentProps } from 'react'
import { Link, matchPath, useNavigate } from 'react-router'
import { api, call } from '../api/client'
import ActionButton from './ActionButton'
import { ErrorNote } from './Loaded'
import { forgetData, meQuery } from './session'
import { ONLY_LOOK, useTour } from './tourMode'

/** 둘러보기에서 열리는 화면. 나머지는 고리를 잠그고, 주소로 바로 와도 까닭을 보인다. */
const SCREENS = ['/', '/cases', '/login', '/env-card', '/cases/:id/scope', '/cases/:id/progress', '/cases/:id/shelf', '/cases/:id/concepts/:cid', '/cases/:id/method',
  '/cases/:id/extra', '/cases/:id/setup/:sid', '/orgs/:org/overlay', '/ops']
export const tourOpens = (path: string) => SCREENS.some((screen) => matchPath(screen, path.split(/[?#]/)[0]!))

/** 둘러보기에서 갈 수 없는 화면이면 눌리지 않고 까닭을 보이는 고리. */
export function TourLink({ to, className = '', children, ...rest }: Omit<ComponentProps<typeof Link>, 'to'> & { to: string }) {
  if (useTour() && !tourOpens(to)) return <ActionButton className={className || 'btn quiet'}>{children}</ActionButton>
  return <Link to={to} className={className || undefined} {...rest}>{children}</Link>
}

/** 화면 위의 띠. 어느 화면에서나 보인다. */
export function TourBar() {
  return (
    <div className="tourbar" role="status">
      <b>예시 자료를 둘러보는 중</b> <span>볼 수만 있습니다.</span> <Link className="btn small primary" to="/login">로그인</Link>
    </div>
  )
}

export function TourClosed() {
  return (
    <section>
      <h1>둘러보기에 없는 화면</h1>
      <p>{ONLY_LOOK}.</p>
      <p><Link to="/login">로그인</Link> · <Link to="/cases">예시 조사로</Link></p>
    </section>
  )
}

/** 로그인 화면의 [로그인 없이 둘러보기]. 서버가 꺼 두었으면 아무것도 보이지 않는다. */
export function TourStart({ from }: { from: string }) {
  const navigate = useNavigate()
  const client = useQueryClient()
  const tour = useQuery({ queryKey: ['tour'], retry: false, queryFn: () => call(api.GET('/auth/tour')) })
  const start = useMutation({
    mutationFn: async () => {
      await call<unknown>(api.POST('/auth/tour'))
      await forgetData(client)
      if (!(await client.fetchQuery({ ...meQuery, staleTime: 0 }))) throw new Error('둘러보기를 열지 못했습니다. 브라우저의 쿠키 설정을 확인해 주세요.')
    },
    // 로그인 화면은 둘러보는 중에도 열려 있어야 해서 저절로 넘어가지 않는다
    onSuccess: () => navigate(tourOpens(from) ? from : '/', { replace: true }),
  })
  if (!tour.data?.open) return null
  return (
    <div style={{ marginTop: 'var(--s-4)' }}>
      <ActionButton className="btn" lockedReason={start.isPending ? '여는 중' : null} onClick={() => start.mutate()}>로그인 없이 둘러보기</ActionButton>
      <p className="hint">예시 조사로 어떤 결과를 받는지 볼 수 있습니다. 조사를 맡기려면 로그인해 주세요.</p>
      <ErrorNote error={start.error} />
    </div>
  )
}
