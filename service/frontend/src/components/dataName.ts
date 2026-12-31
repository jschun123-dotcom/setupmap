/** 웹에서 저장하기 전의 데이터 판(발표 기록과 deploy/judge_releases.md 와 같은 차례). 사실만 적는다. 새로 넣거나 차례를 바꾸면 뒤의 번호가 모두 밀리므로 고치지 않는다. */
export const EARLIER = [
  { hash: 'cf816155', rows: 8668, since: '2026-12-23 22:01', learned: 'R1, R2', what: '첫 데이터. 우주 논문 704편' },
  { hash: '7daac9f5', rows: 38094, since: '2026-12-23 23:54', learned: 'R3, R4', what: '우주에서 다섯 도메인(우주, 생명과학, 교통, 언어, 의료)으로 넓힘. 도구의 정답은 공식 저장소의 것으로. 연구 2,446편' },
] as const

const numberOf = (version_no: number | null, hash?: string | null) => (version_no ? version_no + EARLIER.length : EARLIER.findIndex((each) => each.hash === hash?.slice(0, 8)) + 1)

/** 데이터 변화 화면에서 그 판의 줄이 있는 자리(D3). 차례를 모르는 바탕은 줄이 없으므로 없음 */
export function dataPlace(version_no: number | null, hash?: string | null): string | null {
  const no = numberOf(version_no, hash)
  return no ? `D${no}` : null
}

/** 데이터 판의 이름. 어느 화면에서나 이 꼴이다: D3 (ed287277) · 38,105줄 (이슈 #657).
 *
 * D1, D2 는 웹에서 저장하기 전의 판(EARLIER), D3 부터는 웹에서 저장한 차례(서버의 version_no 에 2를 더함. 서버의 rules.d_name 과 같음)라 다시 매겨지지 않는다.
 * hash 는 저장한 판의 것(바탕이면 바탕의 것), rows 는 모델이 실제로 배우는 줄 수. 모르는 것은 적지 않는다: 차례를 모르는 바탕은 번호 없이 '바탕'이다. */
export function dataName(version_no: number | null, hash?: string | null, rows?: number | null): string {
  const short = hash?.slice(0, 8)
  const no = numberOf(version_no, hash)
  return `${no ? `D${no}` : '바탕'}${short ? ` (${short})` : ''}${rows == null ? '' : ` · ${rows.toLocaleString('ko-KR')}줄`}`
}
