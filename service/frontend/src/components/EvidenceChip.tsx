import EmptyValue from './EmptyValue'

type Props =
  | { state: 'ok'; name: string; open: boolean; onOpen: () => void }
  | { state: 'broken'; reason: string } // G2. 서랍 대신 까닭
  | { state: 'unseen'; reason: string } // G3

/** 근거 칩(C1). 경로가 있을 때만 눌러서 출처 서랍을 연다. */
export default function EvidenceChip(props: Props) {
  if (props.state !== 'ok') {
    return <EmptyValue kind="blocked" reason={`${props.state === 'broken' ? '경로 끊김' : '못 봄'} - ${props.reason}`} />
  }
  return (
    <button
      type="button"
      className="btn small quiet"
      aria-label={`${props.name} 근거`}
      aria-haspopup="dialog"
      aria-expanded={props.open}
      onClick={props.onOpen}
    >
      근거
    </button>
  )
}
