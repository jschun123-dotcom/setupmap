const STEPS = [
  ['의도 입력', '만들고 싶은 것을 적습니다. 가진 것과 조건을 함께 적으면 더 맞게 고르고, 빠진 조건은 기본값으로 제안해 드립니다.'],
  ['범위 확인', '조사 범위를 먼저 확인하고, 수정하거나 승인하면 조사가 시작됩니다.'],
  ['결과 받기', '무엇을 왜 선택했는지 보여 주는 셋업 지도와 바로 설치할 수 있는 셋업을 받습니다.'],
] as const

/** 이 서비스가 해 주는 일. 로그인 화면과 아직 조사가 없는 첫 화면이 함께 쓴다. */
export function Pitch() {
  return (
    <>
      <h1>만들고 싶은 것을 적으면 바로 쓸 셋업까지</h1>
      <p className="lead">해당 분야를 몰라도 됩니다. 하고 싶은 일을 입력하면 필요한 방법, 데이터, 도구를 찾아 비교하고, 어디까지 확인했는지도 함께 보여 드립니다.</p>
    </>
  )
}

export function Steps() {
  return <ol className="steps" aria-label="쓰는 차례">{STEPS.map(([name, text]) => <li key={name}><b>{name}</b><span>{text}</span></li>)}</ol>
}
