import type { components } from '../api/schema'
import { BRAND_GA } from '../brand'

export type Badge = components['schemas']['Badge']
type Conflict = { a?: { judge?: string; label?: string }; b?: { judge?: string; label?: string } }

const BADGES: Record<Badge, { text: string; look: string; meaning: string }> = {
  verified: { text: '확인', look: 'b-ok', meaning: '열어 본 페이지가 붙어 있음' },
  inferred: { text: '추론', look: 'b-inf', meaning: `${BRAND_GA} 보탠 판단` },
  unverified: { text: '미확인', look: 'b-unv', meaning: '확인한 페이지가 없거나 출처가 끊김' },
  model_memory: { text: '모델 기억', look: 'b-mem', meaning: '언어 모델이 알던 것. 근거로 쓰지 않음' },
  conflict: { text: '엇갈림', look: 'b-con', meaning: '두 판정이 달라 낮은 쪽을 따름' },
}

const JUDGES: Record<string, string> = { judge_model: '판정 모델', llm: '언어 모델', human: '사람' }
const LABELS: Record<string, string> = { use: '쓸모 있음', irrelevant: '무관', unknown: '모름' }
/** 판정한 쪽과 판정 값(judgement 의 부호)을 화면 글자로. 모르는 부호는 그대로 둔다. */
export const judgementText = (judge: string | undefined, label: string | undefined) => `${JUDGES[judge ?? ''] ?? judge}: ${LABELS[label ?? ''] ?? label}`

interface Props {
  badge: Badge
  /** 엇갈림일 때 두 판정의 주체와 값(FR-037) */
  conflict?: Conflict | null
}

/** 확신 배지. 색을 못 봐도 글자와 테두리 꼴로 구분된다(FR-036). */
export default function ConfidenceBadge({ badge, conflict }: Props) {
  const { text, look, meaning } = BADGES[badge]
  const sides = badge === 'conflict' ? [conflict?.a, conflict?.b].filter((side) => side?.judge && side.label) : []
  return (
    <>
      <span className={`b ${look}`} title={meaning}>{text}</span>
      {sides.length > 0 && (
        <span className="judges"> {sides.map((side) => judgementText(side!.judge, side!.label)).join(' / ')}</span>
      )}
    </>
  )
}
