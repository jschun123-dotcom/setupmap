import createClient from 'openapi-fetch'
import type { components, paths } from './schema'

// 화면에서 쓰는 법:
//   useQuery({ queryKey: ['cases'], queryFn: () => call(api.GET('/cases')) })
// 주소·칸·응답의 타입은 contracts/openapi.yaml 에서 나온다. 계약이 바뀌면 npm run gen:api

export type GateBlock = components['schemas']['GateBlock']

export const api = createClient<paths>({
  baseUrl: `${window.location.origin}/api/v1`,
  fetch: (request) => globalThis.fetch(request),
})

/** 서버가 거절했거나(status) 서버에 닿지 못했다(status 0). */
export class ApiError extends Error {
  constructor(
    readonly status: number,
    message: string,
    /** 409 가운데 게이트일 때만. 받은 그대로 그린다(FR-107) */
    readonly gate?: GateBlock,
  ) {
    super(message)
    this.name = 'ApiError'
  }
}

type Result<T> = { data?: T; error?: unknown; response: Response }

/** 성공이면 본문을, 아니면 ApiError 를 던진다. 본문이 없는 204 는 undefined. */
export async function call<T>(request: Promise<Result<T>>): Promise<T> {
  let result: Result<T>
  try {
    result = await request
  } catch {
    throw new ApiError(0, '서버에 닿지 못했습니다. 인터넷 연결을 확인하고 다시 해 주세요.')
  }
  const { data, error, response } = result
  if (response.ok) return data as T
  const body = (typeof error === 'object' && error !== null ? error : {}) as Partial<GateBlock>
  throw new ApiError(
    response.status,
    body.message ?? '처리하지 못했습니다. 잠시 뒤 다시 해 주세요.',
    response.status === 409 && body.gate_id ? (body as GateBlock) : undefined,
  )
}
