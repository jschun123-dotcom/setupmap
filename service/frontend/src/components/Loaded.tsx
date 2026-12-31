import type { UseQueryResult } from '@tanstack/react-query'
import type { ReactNode } from 'react'
import { ApiError } from '../api/client'
import ActionButton from './ActionButton'

/** 받지 못한 까닭 한 줄. 게이트로 막힌 것은 화면이 차단 블록으로 그리므로 여기서는 뺀다. */
export function ErrorNote({ error }: { error: unknown }) {
  if (!error || (error instanceof ApiError && error.gate)) return null
  return <p className="error" role="alert">{error instanceof ApiError ? error.message : '처리하지 못했습니다. 잠시 뒤 다시 해 주세요.'}</p>
}

/** 받는 중·못 받음·받음을 한 모양으로. 한 번 받은 것은 다시 받기에 실패해도 지우지 않는다(FR-105 기록 보존). */
export default function Loaded<T>({ query, children, missing }: {
  query: UseQueryResult<T>
  children: (data: T) => ReactNode
  /** 404 일 때 오류 대신 보일 것 */
  missing?: ReactNode
}) {
  if (query.data !== undefined) return <>{children(query.data)}</>
  if (query.isError) {
    if (missing !== undefined && query.error instanceof ApiError && query.error.status === 404) return <>{missing}</>
    return (
      <div className="acts">
        <ErrorNote error={query.error} />
        <ActionButton className="btn small" inTour lockedReason={query.isFetching ? '다시 불러오는 중' : null} onClick={() => void query.refetch()}>다시 불러오기</ActionButton>
      </div>
    )
  }
  return <p role="status">불러오는 중</p>
}
