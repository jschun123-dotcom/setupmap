import { render, screen, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { useState, type ReactElement } from 'react'
import { MemoryRouter } from 'react-router'
import { describe, expect, test, vi } from 'vitest'
import type { GateBlock as Gate } from '../../src/api/client'
import ActionButton from '../../src/components/ActionButton'
import ConfidenceBadge from '../../src/components/ConfidenceBadge'
import EmptyValue from '../../src/components/EmptyValue'
import { ENGINE_DOWN_MESSAGE, EngineDownContext } from '../../src/components/engine'
import EvidenceChip from '../../src/components/EvidenceChip'
import ModelNote from '../../src/components/ModelNote'
import GateBlock from '../../src/components/GateBlock'
import ProgressRail from '../../src/components/ProgressRail'
import ScopeCard from '../../src/components/ScopeCard'
import SourceDrawer from '../../src/components/SourceDrawer'
import Spent from '../../src/components/Spent'
import VersionBadge from '../../src/components/VersionBadge'

const show = (ui: ReactElement, at = '/') => render(<MemoryRouter initialEntries={[at]}>{ui}</MemoryRouter>)

// 문구는 db/fogmap_ddl.sql gate_def 와 data-model 3-1 에서 옮겼다
const g1: Gate = {
  gate_id: 'G1', message: '범위안을 확인해야 조사를 시작합니다', release_subject: '의뢰한 사람',
  next_actions: [{ action: '범위안 승인', kind: 'self' }],
}
const g7: Gate = {
  gate_id: 'G7', message: '볼 권한이 없거나 보관 기간이 지난 서가가 있습니다', release_subject: '조직 관리자',
  next_actions: [{ action: '직접 열기', kind: 'self' }, { action: '열람 요청 보내기', kind: 'request' }],
}

test.each([
  [{ tokens: 100_000, calls: 4, cost_usd: 0.434 }, '언어 모델 토큰 100,000개, 약 0.43달러'], [{ tokens: 90, calls: 1, cost_usd: 0.0004 }, '언어 모델 토큰 90개, 약 0.01달러 아래'],
  [{ tokens: 90, calls: 1, cost_usd: null }, '언어 모델 토큰 90개, 값은 모름'], [{ tokens: 90, calls: 1, cost_usd: 0 }, '언어 모델 토큰 90개, 돈 들지 않음'], [{ tokens: 0, calls: 0, cost_usd: 0 }, '언어 모델 쓴 기록 없음'],
])('쓴 토큰과 값 %o', (usage, want) => {
  const { container } = show(<Spent usage={usage} />)
  expect(container).toHaveTextContent(want)
})

test.each([
  [7, ['claude-sonnet-5-6', 'gemma3:4b'], '이 조사는 claude-sonnet-5-6, gemma3:4b 모델이 했습니다.'], [7, ['fake'], '지금은 준비 중인 답입니다.'],
  [7, ['claude-sonnet-5-6', 'fake'], '이 조사는 claude-sonnet-5-6 모델이 했습니다. 일부는 준비 중인 답입니다.'], [900000003, [], '어떤 결과를 받는지 보여 주는 예시 조사입니다.'],
])('조사를 한 모델 %i %o', (id, models, want) => {
  show(<ModelNote id={id} usage={{ tokens: 1, calls: models.length, cost_usd: 0, models }} />)
  const note = screen.getByRole('note', { name: '조사를 한 모델' })
  expect(note).toHaveTextContent(want)
  expect(note).toHaveTextContent('셋업에는 실제로 열어 본 것만 들어갑니다.')
  expect(note).not.toHaveTextContent('fake')
})

describe('차단 블록과 잠긴 단추', () => {
  test('첫 줄은 서버 문구 그대로이고 해제 주체와 잠긴 것이 보이며 닫기가 없다', () => {
    show(<GateBlock gate={g1} locks={['조사 시작']} onAction={() => {}} />)
    const block = screen.getByRole('region', { name: g1.message })
    expect(block).toHaveTextContent('의뢰한 사람')
    expect(block).toHaveTextContent('조사 시작')
    expect(within(block).getAllByRole('button').map((button) => button.textContent)).toEqual(['범위안 승인'])
  })

  test('다음 행동을 누르면 그 행동을 넘긴다', async () => {
    const onAction = vi.fn()
    show(<GateBlock gate={g1} locks={['조사 시작']} onAction={onAction} />)
    await userEvent.click(screen.getByRole('button', { name: '범위안 승인' }))
    expect(onAction).toHaveBeenCalledExactlyOnceWith(g1.next_actions[0])
  })

  test.each(['G3', 'G7'] as const)('%s 는 서버가 직접 푸는 단추를 줘도 요청 단추만 둔다', (gate_id) => {
    show(<GateBlock gate={{ ...g7, gate_id }} locks={['겹쳐 보기']} onAction={() => {}} />)
    expect(screen.getAllByRole('button').map((button) => button.textContent)).toEqual(['열람 요청 보내기'])
  })

  test('요청을 보낸 뒤에는 다시 보낼 수 없다', async () => {
    const onAction = vi.fn()
    show(<GateBlock gate={g7} locks={['겹쳐 보기']} onAction={onAction} requested />)
    await userEvent.click(screen.getByRole('button', { name: '열람 요청 보내기' }))
    expect(onAction).not.toHaveBeenCalled()
  })

  test('레일이 보낸 주소로 오면 블록에 포커스가 간다', () => {
    show(<GateBlock gate={g1} locks={['조사 시작']} onAction={() => {}} />, '/cases/7/scope#gate-G1')
    expect(screen.getByRole('region')).toHaveFocus()
  })

  test('잠긴 단추는 포커스를 받고 차단 블록 첫 줄을 읽어 주며, 마우스로도 키보드로도 눌리지 않는다', async () => {
    const onClick = vi.fn()
    const onSubmit = vi.fn((event: { preventDefault(): void }) => event.preventDefault())
    render(<form onSubmit={onSubmit}><input aria-label="글" /><ActionButton type="submit" lockedReason={g1.message} onClick={onClick}>조사 시작</ActionButton></form>)
    const button = screen.getByRole('button', { name: '조사 시작' })
    await userEvent.type(screen.getByLabelText('글'), '가{Enter}')
    await userEvent.tab()
    expect(button).toHaveFocus()
    expect(button).toHaveAttribute('aria-disabled', 'true')
    expect(button).not.toBeDisabled()
    expect(button).toHaveAccessibleDescription(g1.message)
    await userEvent.keyboard('{Enter} ')
    await userEvent.click(button)
    expect(onClick).not.toHaveBeenCalled()
    expect(onSubmit).not.toHaveBeenCalled()
  })

  test('엔진에 닿지 않으면 진행 단추만 잠긴다', () => {
    render(<EngineDownContext value={true}><ActionButton needsEngine>조사 시작</ActionButton><ActionButton>닫기</ActionButton></EngineDownContext>)
    expect(screen.getByRole('button', { name: '조사 시작' })).toHaveAccessibleDescription(ENGINE_DOWN_MESSAGE)
    expect(screen.getByRole('button', { name: '닫기' })).not.toHaveAttribute('aria-disabled')
  })
})

test('빈 값은 세 문구로 나뉜다', () => {
  const text = (ui: ReactElement) => render(ui).container.textContent
  expect(text(<EmptyValue kind="pending" />)).toBe('조사 중')
  expect(text(<EmptyValue kind="unset" />)).toBe('자료 없음 - 확인 필요')
  expect(text(<EmptyValue kind="blocked" reason="수집하지 않음 - robots" />)).toBe('막힘 · 수집하지 않음 - robots')
})

describe('확신 배지', () => {
  test.each([
    ['verified', '확인'], ['inferred', '추론'], ['unverified', '미확인'], ['model_memory', '모델 기억'], ['conflict', '엇갈림'],
  ] as const)('%s 는 글자 %s 로 읽힌다', (badge, text) => {
    render(<ConfidenceBadge badge={badge} />)
    expect(screen.getByText(text)).toBeVisible()
  })

  test('엇갈림은 두 판정의 주체와 값을 함께 보인다', () => {
    const { container } = render(<ConfidenceBadge badge="conflict" conflict={{ a: { judge: '판정 모델', label: '확인' }, b: { judge: '사람', label: '추론' } }} />)
    expect(container).toHaveTextContent('판정 모델: 확인 / 사람: 추론')
  })
})

describe('근거 칩과 출처 서랍', () => {
  const trace = { field: '우주', query: 'orbit library', site: 'github.com', page_url: 'https://github.com/a/b', reason: '최근 커밋 있음' }
  function Row({ page_url = trace.page_url }: { page_url?: string }) {
    const [open, setOpen] = useState(false)
    return (
      <>
        <EvidenceChip state="ok" name="도구 A" open={open} onOpen={() => setOpen(true)} />
        {open && <SourceDrawer name="도구 A" badge="verified" selected trace={{ ...trace, page_url }} onClose={() => setOpen(false)} />}
      </>
    )
  }

  test('키보드로 열고, 경로 넷과 이유를 보고, Esc 로 닫으면 칩으로 돌아온다', async () => {
    render(<Row />)
    await userEvent.tab()
    await userEvent.keyboard('{Enter}')
    const drawer = screen.getByRole('dialog', { name: '도구 A' })
    expect(within(drawer).getAllByRole('listitem').map((step) => step.textContent)).toEqual([
      '분야우주', '검색어orbit library', '사이트github.com', '페이지https://github.com/a/b',
    ])
    expect(drawer).toHaveTextContent('고른 이유최근 커밋 있음')
    expect(within(drawer).getByRole('link')).toHaveAttribute('target', '_blank')
    await userEvent.keyboard('{Escape}')
    expect(screen.queryByRole('dialog')).toBeNull()
    expect(screen.getByRole('button', { name: '도구 A 근거' })).toHaveFocus()
  })

  test('모은 주소가 웹 주소가 아니면 링크로 만들지 않는다', async () => {
    render(<Row page_url="javascript:alert(1)" />)
    await userEvent.click(screen.getByRole('button'))
    expect(screen.queryByRole('link')).toBeNull()
  })

  test('판정 모델은 판정만 보이고 점수는 보이지 않는다. 언어 모델이 말한 확신은 그대로다', () => {
    render(<SourceDrawer name="도구 A" badge="verified" onClose={() => {}} trace={{ judgements: [
      { judge_kind: 'judge_model', label: 'use', confidence: 0.83 },
      { judge_kind: 'judge_model', label: 'irrelevant', confidence: 1 },
      { judge_kind: 'llm', label: 'use', confidence: 0.7 },
      { judge_kind: 'human', label: 'unknown' },
    ] }} />)
    const said = within(screen.getByText('판정').nextElementSibling as HTMLElement).getAllByRole('listitem')
    expect(said.map((line) => line.textContent)).toEqual([
      '판정 모델: 쓸모 있음', '판정 모델: 무관', '언어 모델: 쓸모 있음 (확신 70%)', '사람: 모름',
    ])
  })

  test('경로가 끊기거나 못 본 칩은 단추가 아니라 까닭이다', () => {
    const { container } = render(<><EvidenceChip state="broken" reason="확인 페이지 없음" /><EvidenceChip state="unseen" reason="수집하지 않음 - robots" /></>)
    expect(screen.queryByRole('button')).toBeNull()
    expect(container).toHaveTextContent('경로 끊김 - 확인 페이지 없음')
    expect(container).toHaveTextContent('못 봄 - 수집하지 않음 - robots')
  })
})

test('진행 레일은 네 칸과 막힘 수를 보이고 막힌 칸은 차단 블록으로 간다', () => {
  show(
    <ProgressRail caseId={7} current="shelf" blockedGates={['G2']} setupId={2} rail={{
      scope: { state: '고정', version_no: 1 }, research: { state: '완료', unseen: 0 },
      shelf: { state: '열람', no_evidence: 2 }, setup: { state: '미리보기', scan_failed: 1, trial_blocked: true },
    }} />,
  )
  const steps = screen.getAllByRole('listitem')
  expect(steps.map((step) => step.textContent)).toEqual([
    '범위고정범위안 v1', '조사완료못 본 곳 0', '서가열람근거 없음 2', '셋업미리보기검사 불통과 1체험 불가',
  ])
  expect(steps[2]).toHaveAttribute('aria-current', 'step')
  expect(screen.getAllByRole('link').map((link) => link.getAttribute('href'))).toEqual([
    '/cases/7/scope', '/cases/7/progress', '/cases/7/shelf#gate-G2', '/cases/7/setup/2#gate-G5',
  ])
})

describe('범위안 카드', () => {
  const items = [
    { item_no: 1, slot: '데이터', flow_stage: 'data' as const, included: true, site_name: 'CelesTrak', link_url: 'https://celestrak.org/', reason: '가입 없이 받음' },
    { item_no: 2, slot: '데이터', flow_stage: 'data' as const, included: false, site_name: 'Space-Track', reason: '계정이 필요함' },
  ]

  test('여섯 칸에 볼 곳과 안 볼 곳, 이유, 앞 판과의 차이를 보인다', () => {
    render(<ScopeCard plan={{ version_no: 2, revision_no: 1, status: 'draft', stop_rule: '새 후보가 없을 때', items, diff: [{ item_no: 1, change: 'added' }, { item_no: 9, change: 'removed' }] }} />)
    expect(screen.getAllByRole('group').map((cell) => cell.getAttribute('aria-label'))).toEqual(['목표', '자료', '방법', '만들기', '검증', '내놓기'])
    const data = screen.getByRole('group', { name: '자료' })
    expect(data).toHaveTextContent('CelesTrak 추가')
    expect(data).toHaveTextContent('Space-Track 안 봄계정이 필요함')
    expect(screen.getByText('빠진 항목: 9번')).toBeVisible()
  })

  test('확인을 건너뛰었으면 이유가 보인다', () => {
    render(<ScopeCard plan={{ version_no: 1, status: 'fixed', approved_by_kind: 'system_skip', skip_reason: '확신이 기준보다 높음', items }} />)
    expect(screen.getByText(/확인 건너뜀/)).toHaveTextContent('확인 건너뜀 - 확신이 기준보다 높음')
    expect(screen.getByText('고정 v1')).toBeVisible()
  })
})

test('판 배지는 옛 판을 가리키면 바뀐 자리로 가는 링크를 둔다', () => {
  show(<VersionBadge label="조사 묶음" version={1} state="old" changes={{ count: 3, to: '/cases/7/shelf' }} />)
  expect(screen.getByText('조사 묶음 v1')).toBeVisible()
  expect(screen.getByText('옛 판 가리킴')).toBeVisible()
  expect(screen.getByRole('link', { name: '바뀐 자리 3' })).toHaveAttribute('href', '/cases/7/shelf')
})
