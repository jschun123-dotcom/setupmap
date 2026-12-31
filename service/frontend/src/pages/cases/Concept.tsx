import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useState } from 'react'
import { Link, useParams } from 'react-router'
import type { Concept as Card } from '../../api/types'
import { api, call } from '../../api/client'
import ActionButton from '../../components/ActionButton'
import CaseFrame, { caseKey } from '../../components/cases'
import ConfidenceBadge, { type Badge } from '../../components/ConfidenceBadge'
import EvidenceChip from '../../components/EvidenceChip'
import { LEVELS, needed, type Level } from '../../components/levels'
import Loaded, { ErrorNote } from '../../components/Loaded'
import SourceDrawer from '../../components/SourceDrawer'
import { ONLY_LOOK, useTour } from '../../components/tourMode'

type Paragraph = Card['paragraphs'][number]
/** 근거가 없으면 서버가 뭐라 적었든 '확인'으로 보이지 않는다(FR-055). */
const badgeOf = ({ confidence_label, evidence }: Paragraph): Badge => (!evidence && confidence_label === 'verified' ? 'unverified' : confidence_label)

function CardView({ caseId, card }: { caseId: number; card: Card }) {
  const { quiz } = card
  const tour = useTour()
  const client = useQueryClient()
  const [open, setOpen] = useState<Paragraph>()
  const [chosen, setChosen] = useState<string>()
  const attempt = useMutation({
    mutationFn: (choice: string) => call(api.POST('/concepts/{concept_id}/attempts', { params: { path: { concept_id: card.concept_id } }, body: { chosen: choice } })),
    onSuccess: ({ correct }) => { if (correct) void client.invalidateQueries({ queryKey: [...caseKey(caseId), 'concepts'] }) },
  })
  const choose = useMutation({
    mutationFn: (level: Level) => call<unknown>(api.PUT('/concepts/{concept_id}/level', { params: { path: { concept_id: card.concept_id } }, body: { level } })),
    onSuccess: (_, level) => {
      client.setQueryData(['concept', card.concept_id], { ...card, level })
      void client.invalidateQueries({ queryKey: [...caseKey(caseId), 'concepts'] })
    },
  })
  const mine = choose.isPending ? choose.variables : card.level // 답을 기다리지 않고 바로 보인다. 실패하면 앞의 것으로 돌아간다
  const result = attempt.data
  const marked = result && !result.correct ? result.highlight : []
  // 틀려서 다시 볼 문단은 건너뛰기로 했어도 보인다
  const shown = (each: Paragraph) => needed(each.level, mine) || marked.includes(each.seq)
  const all = card.paragraphs.every((each) => !shown(each)) // 읽을 것이 하나도 안 남으면 모두 보인다
  const skipped = all ? [] : card.paragraphs.filter((each) => !shown(each))
  const text = (paragraph: Paragraph) => (
    <div key={paragraph.seq} className={marked.includes(paragraph.seq) ? 'para marked' : 'para'} data-paragraph={paragraph.seq}>
      {marked.includes(paragraph.seq) && <b className="diffmark">다시 볼 문단</b>}
      <p>{paragraph.body}</p>
      <p>
        <ConfidenceBadge badge={badgeOf(paragraph)} />{' '}
        {paragraph.evidence
          ? <EvidenceChip state="ok" name={`${paragraph.seq}번 문단`} open={open === paragraph} onOpen={() => setOpen(paragraph)} />
          : <span className="hint">모델이 아는 것, 확인 안 함</span>}
      </p>
    </div>
  )
  return (
    <>
      <h2>{card.title}</h2>
      <p>쓰인 곳: {card.used_in.length ? card.used_in.map((each) => each.name).join(', ') : '아직 없음'}</p>
      <fieldset className="kinds">
        <legend>이 개념을 얼마나 아나요</legend>
        {LEVELS.map(({ level, name, hint }) => (
          <label key={level}><input type="radio" name="level" checked={mine === level} disabled={choose.isPending || tour} title={tour ? ONLY_LOOK : undefined} onChange={() => choose.mutate(level)} /> {name}<small className="hint"> {hint}</small></label>
        ))}
      </fieldset>
      <ErrorNote error={choose.error} />
      {skipped.length > 0 && <details><summary>아는 것으로 보고 건너뛴 문단 {skipped.length}</summary>{skipped.map(text)}</details>}
      {card.paragraphs.filter((each) => !skipped.includes(each)).map(text)}
      {!quiz && <p className="hint">이 카드에는 확인 문제가 없습니다.</p>}
      {quiz && (
        <form className="panel" aria-label="확인 문제" onSubmit={(event) => { event.preventDefault(); if (chosen && !attempt.isPending && !result?.correct) attempt.mutate(chosen) }}>
          <fieldset className="kinds">
            <legend><b>{quiz.question}</b></legend>
            {quiz.choices.map((choice) => (
              <label key={choice}>
                <input type="radio" name="choice" value={choice} checked={chosen === choice} disabled={result?.correct} onChange={() => { setChosen(choice); attempt.reset() }} /> {choice}
              </label>
            ))}
          </fieldset>
          <div role="status">
            {result && <p><b>{result.correct ? '맞았습니다.' : '틀렸습니다. 표시한 문단을 다시 읽고 골라 주세요.'}</b> {result.explanation}</p>}
          </div>
          <ErrorNote error={attempt.error} />
          {!result?.correct && (
            <ActionButton type="submit" className="btn primary" lockedReason={attempt.isPending ? '보내는 중' : !chosen ? '답을 골라 주세요' : result ? '다른 답을 골라 주세요' : null}>답 내기</ActionButton>
          )}
        </form>
      )}
      <p style={{ marginTop: 'var(--s-4)' }}><Link className="btn" to={`/cases/${caseId}/shelf`}>서가로 돌아가기</Link></p>
      {open && <SourceDrawer key={open.seq} name={`${open.seq}번 문단의 근거`} badge={badgeOf(open)} trace={open.evidence ?? undefined} onClose={() => setOpen(undefined)} />}
    </>
  )
}

/** 개념 카드(S3). 읽기는 막지 않는다. */
export default function Concept() {
  const cid = Number(useParams().cid)
  const card = useQuery({
    queryKey: ['concept', cid],
    queryFn: () => call(api.GET('/concepts/{concept_id}', { params: { path: { concept_id: cid } } })),
  })
  return (
    <CaseFrame step="shelf" title="개념 카드">
      {(_, id) => <Loaded query={card} missing={<p>개념 카드를 찾을 수 없습니다. <Link to={`/cases/${id}/shelf`}>서가로 돌아가기</Link></p>}>{(data) => <CardView key={cid} caseId={id} card={data} />}</Loaded>}
    </CaseFrame>
  )
}
