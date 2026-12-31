import { useQuery } from '@tanstack/react-query'
import { ApiError, api, call } from '../api/client'
import type { components } from '../api/schema'

export type EnvCard = components['schemas']['EnvCard']
export const envCardKey = ['env-card']

/** 내 도구(환경 카드). 아직 없으면(404) null. */
export const useEnvCard = () =>
  useQuery({
    queryKey: envCardKey,
    queryFn: async (): Promise<EnvCard | null> => {
      try {
        return await call(api.GET('/env-card'))
      } catch (error) {
        if (error instanceof ApiError && error.status === 404) return null
        throw error
      }
    },
  })
