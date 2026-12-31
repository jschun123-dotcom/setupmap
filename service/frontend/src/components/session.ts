import { useQuery, type QueryClient } from '@tanstack/react-query'
import { ApiError, api, call } from '../api/client'
import type { components } from '../api/schema'

export type Me = components['schemas']['Me']

const ME = ['me']
const HEALTH = ['health']

/** 내 계정. null 은 로그인하지 않음이고, 서버에 닿지 못한 것(error)과 다르다. */
export const meQuery = {
  queryKey: ME,
  queryFn: async (): Promise<Me | null> => {
    try {
      return await call(api.GET('/me'))
    } catch (error) {
      if (error instanceof ApiError && error.status === 401) return null
      throw error
    }
  },
}
export const useMe = () => useQuery(meQuery)

/** 엔진·DB·판정 모델에 닿는가. 503 이거나 답이 없으면 error 다(FR-105). */
export const useHealth = () =>
  useQuery({ queryKey: HEALTH, queryFn: () => call(api.GET('/health')), refetchInterval: 30_000, retry: 1 })

/** 앞 사람이 받아 둔 자료를 지운다. 같은 화면에서 다른 계정이 이어 쓸 수 있다. */
export async function forgetData(client: QueryClient) {
  const personal = { predicate: ({ queryKey }: { queryKey: readonly unknown[] }) => queryKey[0] !== HEALTH[0] && queryKey[0] !== ME[0] }
  await client.cancelQueries(personal)
  client.removeQueries(personal)
}

/** 로그아웃했거나 세션이 끝났다. */
export async function endSession(client: QueryClient) {
  await client.cancelQueries({ queryKey: ME })
  client.setQueryData(ME, null)
  await forgetData(client)
}

/** 로그인 뒤 돌아갈 주소. 이 서비스 안의 경로만 받는다(//다른곳 은 바깥 주소다). */
export function safeReturn(from: unknown): string {
  return typeof from === 'string' && /^\/(?![/\\])/.test(from) ? from : '/'
}
