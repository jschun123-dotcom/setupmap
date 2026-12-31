import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import type { components } from '../api/schema'
import { api, call } from '../api/client'
import ActionButton from './ActionButton'
import { caseKey } from './cases'
import { judgementText } from './ConfidenceBadge'
import { ErrorNote } from './Loaded'

type SplitData = components['schemas']['Split']
const ANSWERS = [['use', '쓸모 있음'], ['irrelevant', '무관'], ['unknown', '모름']] as const

/** 판정 모델에게 물은 결과 한 줄. 묻지 못했으면 엇갈림이 없는 것과 헷갈리지 않게 밝힌다. */
function asked({ state, asked: count, said }: SplitData) {
  if (state === 'done') return `언어 모델이 판정한 ${count}개를 판정 모델에게도 물었습니다. 뚜렷하게 답한 것은 ${said}개입니다.`
  if (state === 'no_model') return '아직 배포된 판정 모델이 없어 언어 모델의 판정 하나로만 봤습니다.'
  if (state === 'down') return '판정 모델에 닿지 않아 언어 모델의 판정 하나로만 봤습니다.'
  return null
}

/** 두 판정이 엇갈린 후보만 모은 자리(FR-037). 답은 사람 판정으로 남고, 고르는 일은 아래 표에서 한다. */
export default function Split({ id }: { id: number }) {
  const client = useQueryClient()
  const split = useQuery({
    queryKey: [...caseKey(id), 'split'], retry: false,
    queryFn: () => call(api.GET('/cases/{case_id}/split', { params: { path: { case_id: id } } })),
  })
  const answer = useMutation({
    mutationFn: ({ candidate, value }: { candidate: number; value: (typeof ANSWERS)[number][0] }) =>
      call<unknown>(api.POST('/cases/{case_id}/questions/{candidate_id}', { params: { path: { case_id: id, candidate_id: candidate } }, body: { answer: value } })),
    onSettled: () => client.invalidateQueries({ queryKey: caseKey(id) }),
  })
  if (!split.data) return null
  const note = asked(split.data)
  const { items } = split.data
  if (items.length === 0) return note && <p className="hint">{note} 엇갈린 후보는 없습니다.</p>
  return (
    <section className="panel" aria-label="판정이 엇갈린 후보">
      <h2 style={{ marginTop: 0 }}>판정이 엇갈린 후보 {items.length}</h2>
      <p>낮은 쪽을 따라 탈락으로 두었습니다. 쓰고 싶으면 아래 표에서 직접 고르세요.</p>
      {note && <p className="hint">{note}</p>}
      {items.map((item) => (
        <div className="clarify" key={item.candidate_id} role="group" aria-label={item.name}>
          <div className="q">{item.name} <span className="hint">{item.slot}</span></div>
          <div>{[item.conflict.a, item.conflict.b].map((side) => judgementText(side.judge, side.label)).join(' / ')}</div>
          {item.reason && <div className="imp">언어 모델이 적은 이유: {item.reason}</div>}
          <div className="opts">
            {ANSWERS.map(([value, text]) => (
              <ActionButton key={value} className={item.answer === value ? 'btn small primary' : 'btn small'} aria-pressed={item.answer === value} aria-label={`${item.name} ${text}`}
                lockedReason={answer.isPending ? '보내는 중' : null} onClick={() => answer.mutate({ candidate: item.candidate_id, value })}>{text}</ActionButton>
            ))}
          </div>
        </div>
      ))}
      <ErrorNote error={answer.error} />
    </section>
  )
}
