import { Link } from 'react-router'
import type { CaseDetail } from '../api/types'
import { ApiError } from '../api/client'
import { isRunning, useScope } from './cases'
import { useFlow } from './Flow'
import { islandsOf } from './map/islands'
import { idsOf } from './selection'
import { useShelf } from './shelf'

/** 결과 맨 위의 답 한 줄: 몇 가지를 골랐고 몇 곳을 못 봤나. 못 본 곳은 지도와 같은 법(islandsOf)으로 센다. */
export default function Answer({ id, detail }: { id: number; detail: CaseDetail }) {
  const over = !isRunning(detail.status) && detail.status !== 'scope_pending' && detail.status !== 'aborted'
  const shelf = useShelf(id, over)
  const flow = useFlow(id, false, over)
  const scope = useScope(id, over)
  if (!over || shelf.data?.bundle_version === undefined) return null
  const picked = idsOf(shelf.data)
  // 하나라도 지금 받지 못했으면 본 곳을 못 봤다고 하게 된다. 다시 받기가 실패해도 앞의 자료가 남으므로 오류를 먼저 본다.
  // 처음부터 없다는 답(404)은 받은 것이다
  const known = !shelf.error && [flow, scope].every(({ data, error }) => (error ? !data && error instanceof ApiError && error.status === 404 : !!data))
  const places = known ? islandsOf({ shelf: shelf.data, flow: flow.data, plan: scope.data, status: detail.status, picked }) : []
  const unseen = places.filter(({ fog }) => fog === 'unseen').length
  return (
    <p className="answer" data-testid="답 한 줄">
      <b>{picked.size > 0 ? `${picked.size}가지를 골랐습니다.` : '아직 고른 것이 없습니다.'}</b>{' '}
      {places.length > 0 && (unseen > 0
        ? <>찾을 자리 {places.length}곳 가운데 <Link to={`/cases/${id}/shelf?tab=map`}>{unseen}곳은 못 봤습니다</Link>.</>
        : <>찾을 자리 {places.length}곳을 모두 찾아봤습니다.</>)}
    </p>
  )
}
