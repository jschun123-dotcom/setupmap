import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { render, screen, waitFor } from '@testing-library/react'
import { MemoryRouter } from 'react-router'
import { afterEach, expect, test, vi } from 'vitest'
import { NowState } from '../../src/components/stateLinks'

afterEach(() => vi.unstubAllGlobals())

test('한 번 읽은 뒤 다시 읽기가 실패하면 앞의 값을 지금이라고 하지 않고, 다시 읽히면 돌아온다', async () => {
  let down = false
  const told = { serving: { reachable: true, label: '0.1.7' }, rollout: null, versions: [{ engine_version_id: 7, label: '0.1.7', hash: '4d4d4d4d', release: 'R4', exam: '80dda6fd', data: { version_no: null, hash: '7daac9f5', rows: null }, is_champion: true }] }
  vi.stubGlobal('fetch', async () => new Response(JSON.stringify(down ? { code: 'x', message: 'x' } : told), { status: down ? 500 : 200, headers: { 'content-type': 'application/json' } }))
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  render(<QueryClientProvider client={client}><MemoryRouter><NowState /></MemoryRouter></QueryClientProvider>)
  const line = () => screen.getByLabelText('지금 상태')
  const fine = '지금 답하는 모델0.1.7 (4d4d4d4d) · R4배운 데이터D2 (7daac9f5)시험 묶음80dda6fd'
  await waitFor(() => expect(line()).toHaveTextContent(fine))
  down = true
  await client.invalidateQueries({ queryKey: ['ops', 'models'] })
  await waitFor(() => expect(line()).toHaveTextContent(/^지금 상태를 다시 읽지 못함.+에 읽은 것그때 답하던 모델0\.1\.7/))
  expect(line()).not.toHaveTextContent('지금 답하는 모델')
  down = false
  await client.invalidateQueries({ queryKey: ['ops', 'models'] })
  await waitFor(() => expect(line().textContent).toBe(fine))
})
