import type { ComponentType } from 'react'
import { Link, Outlet, type RouteObject } from 'react-router'
import Concept from './pages/cases/Concept'
import Extra from './pages/cases/Extra'
import List from './pages/cases/List'
import Method from './pages/cases/Method'
import NewCase from './pages/cases/NewCase'
import Progress from './pages/cases/Progress'
import Scope from './pages/cases/Scope'
import Setup from './pages/cases/Setup'
import Shelf from './pages/cases/Shelf'
import EnvCard from './pages/EnvCard'
import Home from './pages/Home'
import Login from './pages/Login'
import Admin from './pages/ops/Admin'
import Approvals from './pages/ops/Approvals'
import ModelChange from './pages/ops/ModelChange'
import Models from './pages/ops/Models'
import Drift from './pages/ops/Drift'
import OpsConsole from './pages/ops/OpsConsole'
import Rollout from './pages/ops/Rollout'
import Service from './pages/ops/Service'
import Settings from './pages/ops/Settings'
import Training from './pages/ops/Training'
import OrgAdmin from './pages/orgs/OrgAdmin'
import Overlay from './pages/orgs/Overlay'
import Tokens from './pages/settings/Tokens'

// 화면 등록 자리. 뒤 이슈는 자기 화면 파일의 속만 채운다. 이 파일은 고치지 않는다.
// 나눠 받기(lazy)를 쓰지 않는다: 판을 바꾸는 중에 옛 조각 파일이 사라지면 열려 있던 화면이 깨진다.

/** 누가 보는 화면인가(contracts/ui-routes.md 역할 칸). 화면을 감추는 데만 쓰고 최종 판정은 서버가 한다. */
export type Access = 'public' | 'self' | 'member' | 'admin' | 'operator'

/** 공통 틀이 useMatches() 로 읽는다. */
export interface ScreenHandle {
  access: Access
  title: string
}

const screen = (path: string, Component: ComponentType, access: Access, title: string): RouteObject => ({
  path,
  Component,
  handle: { access, title } satisfies ScreenHandle,
})

export const screens: RouteObject[] = [
  screen('/login', Login, 'public', '로그인'),
  screen('/', Home, 'self', '새 조사'),
  screen('/cases', List, 'self', '내 조사'),
  screen('/cases/new', NewCase, 'self', '새 조사'),
  screen('/cases/:id/scope', Scope, 'self', '범위안'),
  screen('/cases/:id/progress', Progress, 'self', '조사 진행'),
  screen('/cases/:id/shelf', Shelf, 'self', '서가'),
  screen('/cases/:id/concepts/:cid', Concept, 'self', '개념 카드'),
  screen('/cases/:id/method', Method, 'self', '일하는 방법'),
  screen('/cases/:id/extra', Extra, 'self', '볼 곳 추가'),
  screen('/cases/:id/setup/:sid', Setup, 'self', '셋업'),
  screen('/env-card', EnvCard, 'self', '내 도구'),
  screen('/settings/tokens', Tokens, 'self', '에이전트 토큰'),
  screen('/orgs/:org/overlay', Overlay, 'member', '조직 서가'),
  screen('/orgs/:org/admin', OrgAdmin, 'admin', '조직 관리'),
  screen('/ops', OpsConsole, 'operator', '운영 콘솔'),
  screen('/ops/approvals', Approvals, 'operator', '승인 대기'),
  screen('/ops/settings', Settings, 'operator', '설정 값'),
  screen('/ops/training', Training, 'operator', '데이터 변화'),
  screen('/ops/model', ModelChange, 'operator', '모델 변화'),
  screen('/ops/rollout', Rollout, 'operator', '롤백과 Pod 상태'),
  screen('/ops/models', Models, 'operator', '모델 관리'),
  screen('/ops/service', Service, 'operator', '서비스 상태'),
  screen('/ops/drift', Drift, 'operator', '드리프트 관제'),
  screen('/ops/admin', Admin, 'operator', '계정과 조직'),
]

function NotFound() {
  return <><h1>없는 주소</h1><p>주소가 바뀌었거나 잘못 적혔습니다. <Link to="/">첫 화면으로</Link></p></>
}

// 공통 틀(메뉴·로그인 자리·권한 없음)은 components/AppShell.tsx 가 생기면 저절로 감싼다.
// 그 파일은 default 로 내보내고 화면이 들어갈 곳에 <Outlet /> 을 둔다.
const shells = import.meta.glob<ComponentType>('./components/AppShell.tsx', { eager: true, import: 'default' })

export const routes: RouteObject[] = [
  {
    Component: Object.values(shells)[0] ?? Outlet,
    children: [...screens, { path: '*', Component: NotFound }],
  },
]
