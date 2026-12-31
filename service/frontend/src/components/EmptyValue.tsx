/** 값이 없을 때의 세 문구(FR-104). 회색 자리표시나 0, 빈칸으로 채우지 않는다. */
type Props =
  | { kind: 'pending' } // 진행 중
  | { kind: 'blocked'; reason: string } // 못 봄. 차단 블록의 줄임 꼴
  | { kind: 'unset' } // 정해지지 않은 값

export default function EmptyValue(props: Props) {
  if (props.kind === 'pending') return <span className="empty-value">조사 중</span>
  if (props.kind === 'unset') return <span className="empty-value">자료 없음 - 확인 필요</span>
  return <span className="empty-value blocked">막힘 · {props.reason}</span>
}
