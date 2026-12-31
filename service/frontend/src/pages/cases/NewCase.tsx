import { useMutation, useQueryClient } from '@tanstack/react-query'
import { useRef, useState, type FormEvent } from 'react'
import { Navigate, useNavigate } from 'react-router'
import type { CaseDetail, Level, ProjectType, ResearchMode } from '../../api/types'
import { api, call } from '../../api/client'
import { BRAND_GA } from '../../brand'
import type { components } from '../../api/schema'
import ActionButton from '../../components/ActionButton'
import CrawlNote from '../../components/CrawlNote'
import { caseKey } from '../../components/cases'
import Journey from '../../components/Journey'
import Kept from '../../components/Kept'
import { SEEN_BY_OTHERS, useGuest } from '../../components/guestMode'
import { webUrl } from '../../components/links'
import { LevelChoice, LevelInput } from '../../components/Level'
import { ErrorNote } from '../../components/Loaded'
import { TypeAsk, useGuess } from '../../components/ProjectType'

type Field = components['schemas']['InputField']

export const FIELDS: { field: Field; label: string; example: string; main: boolean }[] = [
  { field: 'situation', label: '어떤 상황인가', example: '예: 달 궤도선 사진은 많은데 새로 바뀐 곳을 눈으로 찾고 있습니다', main: true },
  { field: 'want', label: '무엇을 하고 싶은가', example: '예: 달 궤도 사진을 견줘 새 충돌구를 찾아 주는 서비스', main: true },
  { field: 'outcome', label: '어떻게 되면 좋은가', example: '예: 후보가 달 지도에 표시되고 전후 사진을 나란히 보면 좋겠습니다', main: true },
  { field: 'who_where', label: '누가, 어디서', example: '예: 천문 동아리 넷이 연구실에서', main: false },
  { field: 'scope_when', label: '어디까지, 언제', example: '예: 석 달 안에 달 앞면 일부만', main: false },
  { field: 'have', label: '이미 가진 것', example: '예: 그래픽 카드가 있는 컴퓨터 한 대', main: false },
  { field: 'cannot', label: '쓸 수 없는 것(돈, 가입, 설치)', example: '예: 돈이 드는 서비스는 안 됨', main: false },
]
export const MODES: { mode: ResearchMode; name: string; hint: string; more?: string }[] = [
  { mode: 'needed', name: '확인이 필요한 것만 조사', hint: '버전, 가격, 약관, 셋업에 들어갈 도구처럼 틀리기 쉬운 것만 찾아봅니다. 나머지는 확인하지 않았다고 표시합니다', more: '모델이 바뀌면 아는 것도 달라집니다. 중요한 것은 확인을 눌러 주세요' },
  { mode: 'all', name: '전부 조사', hint: '모든 자리를 찾아봅니다. 가장 오래 걸립니다' },
  { mode: 'none', name: '조사 없이', hint: '모델이 아는 것만 보입니다. 셋업에 넣으려면 나중에 확인해야 합니다' },
]
/** 눌러서 채우는 예. 고칠 수 있게 글 칸에 넣기만 한다. */
export const IDEAS = ['달 새 충돌구 탐지 서비스', '외계 행성 후보 선별 도구', '우주정거장 실시간 3D 지도 서비스']

/** 새 조사는 첫 화면에서 적는다. 옛 주소로 와도 그리로 간다. */
export default function NewCase() {
  return <Navigate to="/" replace />
}

/**
 * 구상 입력(S1). 한 줄이면 되고 나머지 칸은 서버가 짐작으로 채운다(IdeaInput 은 want·situation·outcome 가운데 하나만 요구).
 * 짐작과 되묻기는 조사 건이 생긴 뒤의 일이라 범위안 화면이 아래 두 부품을 가져다 쓴다.
 */
export function IdeaForm() {
  const guest = useGuest()
  const navigate = useNavigate()
  const client = useQueryClient()
  const box = useRef<HTMLTextAreaElement>(null)
  const [openedAt] = useState(() => new Date().toISOString())
  const [values, setValues] = useState<Partial<Record<Field, string>>>({})
  const [mode, setMode] = useState<ResearchMode>('needed')
  const [level, setLevel] = useState<Level>()
  const [types, setTypes] = useState<ProjectType[]>()
  const [like, setLike] = useState('')
  const [more, setMore] = useState(false)
  const [nudge, setNudge] = useState(false)
  const examples = like.split(/\s+/).filter(Boolean)
  const badExample = examples.length > 3 || examples.some((each) => !webUrl(each))
  const filled = Object.fromEntries(Object.entries(values).map(([key, value]) => [key, value.trim()]).filter(([, value]) => value)) as Partial<Record<Field, string>>
  const guess = useGuess(filled, !!types)
  const create = useMutation({
    mutationFn: async () => await call(api.POST('/cases', { body: { ...filled, ...(examples.length && { examples }), form_opened_at: openedAt, research_mode: mode, ...(level && { level }), ...(types && { project_types: types }) } as components['schemas']['IdeaInput'] })),
    onSuccess: (detail) => {
      client.setQueryData(caseKey(detail.case_id!), detail)
      void client.invalidateQueries({ queryKey: ['cases'] })
      void navigate(`/cases/${detail.case_id}/scope`)
    },
  })
  const empty = !FIELDS.some(({ field, main }) => main && filled[field])
  const locked = create.isPending ? '정리하는 중' : badExample ? '예시는 http 로 시작하는 주소 셋까지 적습니다' : null
  const submit = (event: FormEvent) => {
    event.preventDefault()
    if (locked) return
    // 처음 온 사람에게 잠긴 단추를 보이지 않는다. 눌렀을 때 어디에 적는지 알린다
    setNudge(empty)
    if (empty) box.current?.focus()
    else create.mutate()
  }
  const set = (field: Field, value: string) => setValues({ ...values, [field]: value })
  const start = (
    <div className="acts">
      <ActionButton type="submit" className="btn go" needsEngine lockedReason={locked}>시작</ActionButton>
      <span className="hint" role="status">{create.isPending
        ? `${examples.length ? '주신 주소를 읽고 ' : ''}어디를 찾아볼지 정리하고 있습니다. 끝나면 확인할 화면으로 넘어갑니다.`
        : `${level ? '' : "고르지 않고 시작하면 '체험·발표용'으로 정하고, 다음 화면에 보여 드립니다. "}어디를 찾아볼지 먼저 보여 드립니다. 확인하기 전에는 조사를 시작하지 않습니다.`}</span>
    </div>
  )
  return (
    <form onSubmit={submit} className="idea">
      <h1><label htmlFor="want">무엇을 만들고 싶으세요?</label></h1>
      <p className="lead">만들고 싶은 것을 적으면 필요한 자료와 도구를 찾아 비교하고, 바로 쓸 셋업까지 만들어 드립니다. 짧아도 되지만, 가진 것과 조건을 함께 적으면 더 맞게 고릅니다.</p>
      {guest && <p className="hold" role="note"><b>{SEEN_BY_OTHERS}.</b> 여럿이 함께 쓰는 체험 계정입니다. 이름이나 회사 일처럼 알려지면 안 되는 것은 적지 마세요.</p>}
      <CrawlNote />
      <Journey />
      <textarea id="want" ref={box} rows={2} maxLength={1000} placeholder="예: 달 궤도 사진을 견줘 새 충돌구를 찾아 주는 서비스" value={values.want ?? ''} onChange={(event) => set('want', event.target.value)} />
      {nudge && empty && <p className="error" role="alert">무엇을 만들고 싶은지 적어 주세요</p>}
      <Kept />
      {/* 손대지 않은 짐작은 보내지 않는다. 서버가 같은 규칙으로 짐작이라고 적는다 */}
      <div className="asks">
        <div><TypeAsk guess={guess} picked={types} onPick={setTypes} /></div>
        <div>
          <fieldset className="level-ask">
            <legend>어느 정도로 만들고 싶으세요?</legend>
            <p className="hint">고르는 차례가 달라집니다. 빼는 것은 없고, 나중에 바꿀 수 있습니다.</p>
            <LevelChoice name="level" value={level} onChange={setLevel} />
          </fieldset>
        </div>
      </div>
      <ErrorNote error={create.error} />
      {!more && start}
      <div className="ideas" role="group" aria-label="눌러서 채우는 예">
        {IDEAS.map((idea) => <button type="button" key={idea} onClick={() => { set('want', idea); box.current?.focus() }}>{idea}</button>)}
      </div>
      <details onToggle={(event) => setMore(event.currentTarget.open)}>
        <summary>더 자세히 적기</summary>
        <p className="hint">비워도 됩니다. 적을수록 되묻는 질문이 줄어듭니다.</p>
        <div className="intake">
          {FIELDS.filter(({ field }) => field !== 'want').map(({ field, label, example }) => (
            <div className="line" key={field}>
              <label htmlFor={field}>{label}<small>{example}</small></label>
              <textarea id={field} rows={2} maxLength={1000} value={values[field] ?? ''} onChange={(event) => set(field, event.target.value)} />
            </div>
          ))}
          <div className="line">
            <label htmlFor="examples">이런 것처럼<small>닮고 싶은 서비스나 깃허브 저장소의 주소. 한 줄에 하나, 셋까지. 무엇을 하고 무엇을 쓰는지만 읽어 출발점으로 삼습니다</small></label>
            <textarea id="examples" rows={2} placeholder="https://" aria-invalid={badExample || undefined} value={like} onChange={(event) => setLike(event.target.value)} />
          </div>
          <fieldset className="kinds" style={{ flexDirection: 'column', gap: 'var(--s-2)' }}>
            <legend>조사 방식</legend>
            {MODES.map(({ mode: each, name, hint, more }) => (
              <label key={each}><input type="radio" name="research_mode" checked={mode === each} onChange={() => setMode(each)} /> {name}<small className="hint"> {hint}{more && <span className="more">{more}</span>}</small></label>
            ))}
          </fieldset>
        </div>
      </details>
      {more && start}
    </form>
  )
}

function useRefreshCase(id: number) {
  const client = useQueryClient()
  // caseKey 는 범위안·서가 같은 아래 열쇠를 모두 포함한다
  return () => client.invalidateQueries({ queryKey: caseKey(id) })
}

/** 내 구상과 짐작(FR-012). 짐작은 점선이고, 고치면 짐작 표시가 사라진다. */
export function Inputs({ id, inputs, level = null, lockedReason }: { id: number; inputs: NonNullable<CaseDetail['inputs']>; level?: CaseDetail['level']; lockedReason: string | null }) {
  const refresh = useRefreshCase(id)
  const [editing, setEditing] = useState<Field>()
  const [draft, setDraft] = useState('')
  const save = useMutation({
    mutationFn: ({ field, value }: { field: Field; value: string }) =>
      call<unknown>(api.PUT('/cases/{case_id}/inputs/{field}', { params: { path: { case_id: id, field } }, body: { value } })),
    onSuccess: async () => {
      await refresh()
      setEditing(undefined)
    },
  })
  const guessed = level?.source === 'guess' || inputs.some(({ source }) => source === 'guess')
  return (
    <section className="panel" aria-label="내 구상">
      <h2 style={{ marginTop: 0 }}>내 구상</h2>
      {guessed && !lockedReason && <p className="hint">짐작입니다, 틀리면 누르세요</p>}
      <dl>
        {inputs.map(({ field, value, source }) => {
          const label = FIELDS.find((each) => each.field === field)?.label ?? field
          return (
            <div key={field}>
              <dt className="hint">{label}</dt>
              <dd style={{ margin: '0 0 var(--s-2)' }}>
                {editing === field && field ? (
                  <form className="acts" onSubmit={(event) => { event.preventDefault(); if (draft.trim()) save.mutate({ field, value: draft.trim() }) }}>
                    <textarea aria-label={label} autoFocus rows={2} maxLength={1000} value={draft} onChange={(event) => setDraft(event.target.value)} />
                    <ActionButton type="submit" className="btn small primary" lockedReason={save.isPending ? '저장하는 중' : draft.trim() ? null : '비워 둘 수 없습니다'}>저장</ActionButton>
                    <button type="button" className="btn small" onClick={() => setEditing(undefined)}>그만두기</button>
                  </form>
                ) : lockedReason ? (
                  <span>{value}{source === 'guess' && ' (짐작)'}</span>
                ) : (
                  <ActionButton className={source === 'guess' ? 'guess' : 'btn quiet'} aria-label={`${label} 고치기: ${value}`}
                    onClick={() => { setEditing(field); setDraft(value ?? '') }}>{value}</ActionButton>
                )}
              </dd>
            </div>
          )
        })}
        <LevelInput id={id} level={level} lockedReason={lockedReason} />
      </dl>
      <ErrorNote error={save.error} />
    </section>
  )
}

/** 되묻기(FR-013). 질문마다 추천 답이 있고, 받아들이거나 직접 적는다. 보기가 있으면 보기에서 누른다. */
export function Clarify({ id, questions }: { id: number; questions: NonNullable<CaseDetail['clarify']> }) {
  const refresh = useRefreshCase(id)
  const [answers, setAnswers] = useState<Record<number, string>>({})
  const answer = useMutation({
    mutationFn: ({ question, text }: { question: number; text?: string }) =>
      call<unknown>(api.POST('/cases/{case_id}/clarify/{question_id}', {
        params: { path: { case_id: id, question_id: question } },
        body: text ? { answer: text } : { accept_suggested: true },
      })),
    onSettled: refresh,
  })
  const last = questions.length === 1
  const locked = answer.isPending ? (last ? '볼 곳을 고르는 중' : '답을 보내는 중') : null
  return (
    <section aria-label="되묻는 질문">
      <h2>되묻는 질문 {questions.length}개</h2>
      <p className="hint">답에 따라 볼 곳이 크게 바뀌는 것만 묻습니다. 사실은 {BRAND_GA} 찾아봅니다.</p>
      {last && <p className="hint" role="status">{answer.isPending ? '어디를 찾아볼지 고르고 있습니다. 1분 남짓 걸릴 수 있으니 이 화면을 그대로 두어 주세요.' : '이 답을 보내면 어디를 찾아볼지 고릅니다. 1분 남짓 걸릴 수 있습니다.'}</p>}
      {questions.map(({ question_id, question, suggested_answer, choices = [] }, index) => {
        const text = answers[question_id]?.trim()
        return (
          <form className="clarify" key={question_id} aria-label={question} onSubmit={(event) => { event.preventDefault(); if (text && !locked) answer.mutate({ question: question_id, text }) }}>
            <div className="q"><span className="n">{index + 1}</span>{question}</div>
            <div className="opts">
              {choices.length > 0 ? choices.map((choice) => {
                const guessed = choice === suggested_answer && choice !== '아직 모름'
                return <ActionButton key={choice} className={`btn small${guessed ? ' primary' : ''}`} lockedReason={locked} onClick={() => answer.mutate({ question: question_id, text: choice === suggested_answer ? undefined : choice })}>{guessed && '추천 답: '}{choice}</ActionButton>
              }) : (
                <ActionButton className="btn small primary" lockedReason={locked} onClick={() => answer.mutate({ question: question_id })}>추천 답: {suggested_answer}</ActionButton>
              )}
            </div>
            <label className="f" htmlFor={`answer-${question_id}`}>직접 답하기</label>
            <input id={`answer-${question_id}`} type="text" value={answers[question_id] ?? ''} onChange={(event) => setAnswers({ ...answers, [question_id]: event.target.value })} />
            <ActionButton type="submit" className="btn small" lockedReason={locked ?? (text ? null : '답을 적어야 보냅니다')}>이 답으로</ActionButton>
          </form>
        )
      })}
      <ErrorNote error={answer.error} />
    </section>
  )
}
