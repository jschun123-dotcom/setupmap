import { expect, test } from 'vitest'
import { shortTitle, tell, type CaseSummary } from '../../src/components/caseWords'

const item = (status: string, more: Partial<CaseSummary> = {}): CaseSummary => ({ case_id: 7, title: '물 주는 날 알림', status, blocked_gates: [], questions_left: 0, result: null, setup_id: null, rail: {}, ...more })

test.each([
  ['물 줄 날을 알려 주는 화면을 만들고 싶습니다', '물 줄 날을 알려 주는 화면'],
  ['회의록에서 할 일을 뽑고 싶어요.', '회의록에서 할 일을 뽑기'],
  ['사진을 묶어 주는 도구를 만들어 줘', '사진을 묶어 주는 도구'],
  ['산책길 소음을 지도에 보이기', '산책길 소음을 지도에 보이기'],
  ['반납 알림을 보내고 싶다. 도서관이 작다', '반납 알림을 보내기'],
  ['만들고 싶어요', '만들기'],
])('제목: %s', (text, want) => expect(shortTitle(text)).toBe(want))

// 상태마다: 지금 점, 단추 글, 가는 곳. 단추가 없으면 기다리라는 말이 있다
test.each([
  ['질문이 남음', item('scope_pending', { questions_left: 2 }), 0, '질문에 답하기', '/cases/7/scope'],
  ['탐색 범위 확인', item('scope_pending'), 1, '탐색 범위 확인하기', '/cases/7/scope'],
  ['운영자 기다림', item('scope_pending', { awaiting_operator: true }), 1, undefined, '/cases/7/scope'],
  ['조사 중', item('researching'), 2, undefined, '/cases/7/progress'],
  ['더 볼 곳', item('extra_scope_pending'), 2, '추가 범위 확인하기', '/cases/7/extra'],
  ['더 찾는 중', item('extra_researching'), 2, undefined, '/cases/7/progress'],
  ['고르기', item('shelf'), 3, '쓸 것 고르기', '/cases/7/shelf'],
  ['근거 빠짐', item('shelf', { rail: { shelf: { no_evidence: 1 } } }), 3, '고른 것 고치기', '/cases/7/shelf'],
  ['고름', item('selected'), 4, '셋업 만들러 가기', '/cases/7/shelf'],
  ['셋업 초안', item('setup', { setup_id: 2, rail: { setup: { state: '미리보기' } } }), 4, '셋업 보기', '/cases/7/setup/2'],
  ['검사 불통과', item('setup', { setup_id: 2, rail: { setup: { scan_failed: 1 } } }), 4, '부품 바꾸기', '/cases/7/setup/2'],
  ['셋업 끝', item('setup', { setup_id: 2, rail: { setup: { state: '판 고정' } } }), 5, '셋업 받기', '/cases/7/setup/2'],
  ['멈춤', item('aborted'), undefined, '새로 적기', '/cases/7/scope'],
] as const)('%s', (_, given, at, label, to) => {
  const told = tell(given)
  expect([told.at, told.go?.label, told.to]).toEqual([at, label, to])
  expect(told.todo).toMatch(label ? /[다요]\.$/ : /기다리시면 됩니다\.$/)
  expect(JSON.stringify(told)).not.toMatch(/범위안|게이트|서가|못 본 곳|근거 없음|불통과|판 고정/)
})

test.each([
  [null, undefined],
  [{ seen: 0, picked: 0, confirmed: false }, undefined],
  [{ seen: 48, picked: 7, confirmed: true }, '48개를 보고 7개를 골랐습니다.'],
  [{ seen: 48, picked: 7, confirmed: false }, '48개를 보고 7개를 추려 두었습니다.'],
  [{ seen: 48, picked: 0, confirmed: false }, '48개를 보았고, 아직 고른 것은 없습니다.'],
  [{ seen: 3, picked: 5, confirmed: true }, '3개를 열어 보았고, 고른 것은 5개입니다.'],
])('결과 한 줄은 서버가 준 수로만: %o', (result, want) => expect(tell(item('shelf', { result })).result).toBe(want))

test('부탁한 것은 제목과 같으면 되풀이하지 않는다', () => {
  expect(tell(item('shelf', { asked: '물 주는 날 알림' })).asked).toBeUndefined()
  expect(tell(item('shelf', { asked: '물 주는 날 알림\n자꾸 잊습니다' })).asked).toBe('자꾸 잊습니다.')
  expect(tell(item('shelf', { title: '별 지도를 만들고 싶습니다', asked: '별 지도를 만들고 싶습니다' })).asked).toBeUndefined()
  expect(tell(item('shelf', { asked: '물 주는 날 알림. 비가 오면 미룹니다' })).asked).toBe('물 주는 날 알림. 비가 오면 미룹니다.')
  expect(tell(item('shelf')).asked).toBeUndefined()
})
