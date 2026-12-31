import type { CaseDetail } from '../api/types'
import { isExample } from './examples'

const PRACTICE = 'fake' // 언어 모델이 붙지 않았을 때 서버가 적는 이름(m06_ledger/usage.py)

/** 이 조사를 한 언어 모델과 그 한계. 조사 건의 모든 화면에서 이 한 곳에만 보인다. 이름은 실제로 부른 기록에서 온다. */
export default function ModelNote({ id, usage }: { id: number; usage: CaseDetail['usage'] }) {
  const models = usage?.models ?? []
  const real = models.filter((each) => each !== PRACTICE)
  const practice = models.includes(PRACTICE)
  const limit = 'AI가 아는 것으로 적은 글은 틀리거나 없는 것을 말할 수 있어 확인 안 함으로 표시합니다. 셋업에는 실제로 열어 본 것만 들어갑니다.'
  if (practice && real.length === 0) {
    return <p className="hold" role="note" aria-label="조사를 한 모델"><b>지금은 준비 중인 답입니다.</b> 언어 모델이 아직 붙지 않아 AI가 적는 글은 연습용입니다. {limit}</p>
  }
  return (
    <p className="hint" role="note" aria-label="조사를 한 모델">
      {real.length > 0 ? <>이 조사는 <b>{real.join(', ')}</b> 모델이 했습니다. {practice && '일부는 준비 중인 답입니다. '}</> : isExample(id) && '어떤 결과를 받는지 보여 주는 예시 조사입니다. '}
      {limit}
    </p>
  )
}
