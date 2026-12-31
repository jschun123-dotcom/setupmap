import type { CaseDetail } from '../api/types'

/** 이 조사에 쓴 언어 모델 토큰과 값(결정 064). 값은 서버가 셈한 달러 어림이다. */
export default function Spent({ usage }: { usage: CaseDetail['usage'] }) {
  if (!usage) return null
  const { tokens, calls, cost_usd: cost } = usage
  const price = cost === null ? '값은 모름' : cost === 0 && calls > 0 ? '돈 들지 않음' : cost > 0 && cost < 0.01 ? '약 0.01달러 아래' : `약 ${cost.toFixed(2)}달러`
  return <>{calls === 0 ? '언어 모델 쓴 기록 없음' : `언어 모델 토큰 ${tokens.toLocaleString('ko-KR')}개, ${price}`}</>
}
