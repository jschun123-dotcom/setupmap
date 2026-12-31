/** 조사의 차례: 사람이 하는 일의 순서다. 옆 패널의 여섯 역(내용의 단계)이나 지도의 세 구역과 다른 것이라 이름을 섞지 않는다(이슈 #690) */
const JOURNEY = ['입력', '범위 확인', '탐색', '선택', '셋업']

/** 새 조사의 입력창 위 한 줄. 적는 화면에만 있어 지금은 언제나 첫 걸음이다 */
export default function Journey() {
  return (
    <ol className="journey" aria-label="조사의 차례">
      {JOURNEY.map((name, n) => <li key={name} aria-current={n === 0 ? 'step' : undefined}><span className="no">{n + 1}</span> {name}</li>)}
    </ol>
  )
}
