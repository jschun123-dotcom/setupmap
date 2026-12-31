import { useId, useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import type { MethodCompare as Data } from '../api/types'
import { api, call } from '../api/client'
import type { paths } from '../api/schema'
import ActionButton from './ActionButton'
import { ONLY_LOOK, useTour } from './tourMode'
import { caseKey } from './cases'
import Loaded, { ErrorNote } from './Loaded'

type Change = NonNullable<paths['/cases/{case_id}/methods']['put']['requestBody']>['content']['application/json']
type Stage = Data['stages'][number]
type Option = Stage['options'][number]
type Fit = Option['fits'][number]
type Send = (change: Change) => void

type Name = keyof Data['conditions']

/** 조건들이 어디서 왔는지 한 줄. 하나만 고쳤을 때 나머지까지 고른 것으로 말하지 않는다. */
function sourceText(data: Data): string {
  const sources = Object.values(data.sources)
  if (sources.every((source) => source === 'human')) return '내가 고른 조건입니다.'
  if (sources.includes('guess')) return `${sources.includes('human') ? "'추론'이 붙은 것은 내가 고르지 않고 " : ''}구상에서 짐작한 값입니다. 틀리면 고쳐 주세요.`
  return sources.includes('human') ? '고르지 않은 것은 처음 값입니다. 내 사정에 맞게 고쳐 주세요.' : '아직 짐작한 것이 없어 처음 값입니다. 내 사정에 맞게 고쳐 주세요.'
}
const FORM = { 방법: '일하는 순서를 알려 주는 것', 틀: '칸을 채우는 양식. 순서는 알려 주지 않음', '분석 순서': '자료를 다루는 정해진 차례' }

function Form({ form }: { form: Option['form'] }) {
  return <span className={form === '틀' ? 'mtag frame' : 'mtag'} title={FORM[form]}>{form}</span>
}

const Guess = ({ title = '원전에 적힌 말이 아니라 우리가 이끌어 낸 것' }: { title?: string }) => <span className="mtag infer" title={title}>추론</span>
const GuessedCondition = () => <Guess title="내가 고르지 않고 구상에서 짐작한 것" />

function Source({ option }: { option: Option }) {
  return (
    <>
      <a href={option.source_url} target="_blank" rel="noreferrer" aria-label={`${option.name} ${option.direct ? '설명 글' : '모은 목록'}`}>{option.direct ? '설명 글' : '모은 목록'}</a>
      {option.page_url && <> · <a href={option.page_url} target="_blank" rel="noreferrer" aria-label={`${option.name} 이번 조사에서 연 쪽`}>이번 조사에서 연 쪽</a></>}
    </>
  )
}

/** 까닭 여러 줄. 모두 우리가 이끌어 낸 것이면 '추론'을 끝에 한 번만 붙인다. */
function Reasons({ fits, said }: { fits: Fit[]; said: (fit: Fit) => string }) {
  const all = fits.every((fit) => fit.basis === '추론')
  return fits.map((fit, index) => <div key={fit.text}>{said(fit)}{fit.why && `. ${fit.why}`} {fit.basis === '추론' && (!all || index === fits.length - 1) && <Guess />}</div>)
}

/** 조건들을 한 줄로. 하나라도 우리가 이끌어 낸 것이면 '추론'을 붙인다. */
function When({ label, fits }: { label: string; fits: Fit[] }) {
  if (!fits.length) return null
  return <div><b>{label}</b> {fits.map((fit) => fit.text).join(' · ')} {fits.some((fit) => fit.basis === '추론') && <Guess />}</div>
}

function Method({ option }: { option: Option }) {
  return (
    <>
      <div><b>{option.name}</b> <Form form={option.form} /> <span className="hint">{option.name_en !== option.name && `${option.name_en}, `}<Source option={option} /></span></div>
      <div>{option.summary}</div>
      <When label="맞는 때" fits={option.fits} />
    </>
  )
}

function whyNot(option: Option, best: Option | undefined): string {
  const bad = option.unfits.find((fit) => fit.mine)
  if (bad) return `이럴 때는 맞지 않음 - ${bad.text}`
  if (option.helper) return '혼자서는 이 단계를 끝내지 못해, 다른 방법에 곁들이는 것'
  if (best && option.score < best.score) return '내 조건과 맞는 것이 추천보다 적음'
  return '맞는 정도는 같음. 하나만 고르느라 뒤로 감'
}

function StageCard({ stage, number, send, busy, said }: { stage: Stage; number: number; send: Send; busy: boolean; said: (fit: Fit) => string }) {
  const of = (key: string | null) => stage.options.find((option) => option.key === key)
  const chosen = of(stage.chosen)
  const best = of(stage.recommended ?? stage.suggest)
  const pick = (key: string | null) => send({ methods: { [stage.key]: key } })
  const lock = busy ? '바꾸는 중' : null
  const rest = stage.options.filter((option) => option !== chosen)
  const gone = stage.left_out.reduce((sum, each) => sum + each.names.length, 0)
  const mine = chosen?.fits.filter((fit) => fit.mine) ?? []
  const bad = chosen?.unfits.filter((fit) => fit.mine) ?? []
  const id = useId()
  return (
    <section className={chosen ? 'mstage' : 'mstage off'} aria-labelledby={id}>
      <div className="mhead">
        <span className="mnum" aria-hidden="true">{number}</span>
        <div><h2 id={id}>{stage.title}</h2><p className="hint">{stage.when}</p></div>
      </div>
      <div className="mbody">
        {chosen ? (
          <>
            <h3>{chosen.name} <Form form={chosen.form} /> {stage.picked && <span className="mtag best">내가 고름</span>} {stage.recommended === chosen.key && <span className="mtag best">추천</span>}</h3>
            <p>{chosen.summary} <span className="hint">{chosen.name_en !== chosen.name && `${chosen.name_en}, `}<Source option={chosen} /></span></p>
            <dl className="mwhy">
              {mine.length > 0 && <><dt>내 조건과 맞음</dt><dd><Reasons fits={mine} said={said} /></dd></>}
              {bad.length > 0 && <><dt>걸리는 점</dt><dd><Reasons fits={bad} said={said} /></dd></>}
              {stage.otherwise.length > 0 && <><dt>다른 때는</dt><dd>{stage.otherwise.map((each) => <div key={each.when}>{each.when} → {each.name}</div>)}</dd></>}
            </dl>
            {stage.picked && <ActionButton className="btn small" aria-label={`${stage.title} 추천으로 되돌리기`} lockedReason={lock} onClick={() => pick(null)}>{!stage.recommended ? '이 단계는 건너뛰기' : stage.recommended === chosen.key ? '고른 것을 풀고 추천 따르기' : `추천(${best?.name})으로 되돌리기`}</ActionButton>}
          </>
        ) : (
          <>
            <h3 className="quiet">이번에는 필요 없음</h3>
            <p>{stage.why_not_needed}</p>
            <dl className="mwhy"><dt>필요한 때</dt><dd>{stage.needed_when}</dd></dl>
            {best && <ActionButton className="btn small" lockedReason={lock} onClick={() => pick(best.key)}>그래도 써 보기: {best.name}</ActionButton>}
          </>
        )}
        <details>
          <summary>목록 {stage.total}개에서 내 조건에 맞는 {stage.matched}개{chosen && stage.recommended === chosen.key && ', 그중 이것'}</summary>
          <p className="hint">어디서 가져왔나: {stage.lists.map((list, index) => <span key={list.url}>{index > 0 && ', '}<a href={list.url} target="_blank" rel="noreferrer">{list.title}</a></span>)}. 이름을 모아 겹친 것을 합쳤고, 맞는 때는 우리가 이끌어 낸 것입니다.</p>
          <ul className="mlist">
            {rest.map((option) => (
              <li key={option.key}>
                <div><Method option={option} /><div className="hint">고르지 않은 까닭: {whyNot(option, best)}</div></div>
                <ActionButton className="btn small" aria-label={`${option.name}(으)로 바꾸기`} lockedReason={lock} onClick={() => pick(option.key)}>이것으로 바꾸기</ActionButton>
              </li>
            ))}
          </ul>
          {gone > 0 && (
            <details>
              <summary>뺀 {gone}개와 까닭</summary>
              <ul>{stage.left_out.map((each) => <li key={each.why}><b>{each.why}</b> ({each.names.length}개)<div className="hint">{each.names.join(', ')}</div></li>)}</ul>
            </details>
          )}
        </details>
      </div>
    </section>
  )
}

/** 내 조건 하나를 글로. 예와 아니오로 답한 것은 답만 적어도 뜻이 통한다. */
function mineText(data: Data, name: string): string {
  const asked = data.asked.find((each) => each.name === name)
  const value = data.conditions[name as Name]
  const text = asked?.values.find((each) => each.value === value)?.text ?? ''
  return value === 'yes' || value === 'no' ? text : `${asked?.label}: ${text}`
}

function Conditions({ data, send, busy }: { data: Data; send: Send; busy: boolean }) {
  const [open, setOpen] = useState(false)
  const groups = [null, ...data.stages.map((stage) => stage.key)]
  return (
    <section aria-label="내 조건">
      <p className="mconds"><span className="hint">내 조건</span>
        {data.asked.filter((each) => !['no', 'none'].includes(data.conditions[each.name])).map((each) => (
          <span className="mcond" key={each.name}>{mineText(data, each.name)}{data.sources[each.name] === 'guess' && <> <GuessedCondition /></>}</span>
        ))}
        <button type="button" className="btn small" aria-expanded={open} onClick={() => setOpen(!open)}>{open ? '접기' : '바꾸기'}</button>
      </p>
      {open && (
        <div className="panel">
          <p className="hint" style={{ marginTop: 0 }}>{sourceText(data)}</p>
          {groups.map((group) => (
            <fieldset className="mfields" key={group ?? 'all'}>
              <legend>{group ? `${data.stages.find((stage) => stage.key === group)!.title}에 쓰는 것` : '어디에나 쓰는 것'}</legend>
              {data.asked.filter((each) => each.stage === group).map(({ name, label, values }) => (
                <label className="f" key={name}><span>{label}{data.sources[name] === 'guess' && <> <GuessedCondition /></>}</span>
                  <select value={data.conditions[name]} disabled={busy} onChange={(event) => send({ conditions: { [name]: event.target.value } })}>
                    {values.map(({ value, text }) => <option key={value} value={value}>{text}</option>)}
                  </select>
                </label>
              ))}
            </fieldset>
          ))}
        </div>
      )}
    </section>
  )
}

const GROUP = { method: '', spec: '명세와 설계 ', verify: '검증 ' }

/** 무게 손잡이 하나. 올리면 그 수준의 칸이 더해지고, 드는 품이 함께 보인다. */
function Knob({ title, field, knob, send, busy }: { title: string; field: 'spec_level' | 'verify_level'; knob: Data['spec']; send: Send; busy: boolean }) {
  const move = (level: number | null) => send({ [field]: level })
  const now = knob.steps.find((step) => step.level === knob.level)!
  const next = knob.steps.find((step) => step.level === knob.level + 1)
  const wait = busy ? '바꾸는 중' : null
  return (
    <section className="panel" style={{ marginTop: 0 }} aria-label={`${title}의 무게`}>
      <h3 style={{ marginTop: 0 }}>{title}의 무게: {now.name}</h3>
      <div className="acts">
        <ActionButton className="btn small" aria-label={`${title} 낮추기`} lockedReason={wait ?? (knob.level === 1 ? '가장 낮은 무게입니다' : null)} onClick={() => move(knob.level - 1)}>낮추기</ActionButton>
        <ActionButton className="btn small" aria-label={`${title} 올리기`} lockedReason={wait ?? (next ? null : '가장 높은 무게입니다')} onClick={() => move(knob.level + 1)}>올리기</ActionButton>
        {knob.level !== knob.recommended && <ActionButton className="btn small" aria-label={`${title} 추천으로`} lockedReason={wait} onClick={() => move(null)}>추천({knob.steps[knob.recommended - 1]!.name})으로</ActionButton>}
      </div>
      <p>지금 드는 품(어림): {now.effort}</p>
      {next && <p className="hint">올리면 더해지는 것: {next.adds.join(', ')}. 드는 품(어림): {next.effort}</p>}
      <details><summary>추천이 {knob.steps[knob.recommended - 1]!.name}인 까닭</summary><ul>{knob.why.map((why) => <li key={why}>{why}</li>)}</ul></details>
    </section>
  )
}

function View({ data, send, busy }: { data: Data; send: Send; busy: boolean }) {
  const shown = data.stages.filter((stage) => stage.key !== 'study' || stage.chosen)
  const study = data.stages.find((stage) => stage.key === 'study' && !stage.chosen)
  const { name: domain, items } = data.domain
  const near = items.filter((option) => option.score > 0 && !option.unfits.some((fit) => fit.mine))
  const far = items.filter((option) => !near.includes(option))
  const inDomain = (option: Option) => <li key={option.key}><div><Method option={option} /><div className="hint">쓰는 단계: {option.stage}</div></div></li>
  return (
    <>
      <p>일을 단계로 나눠, 단계마다 하나씩 추천합니다. 다른 것으로 바꾸거나 안 써도 됩니다.</p>
      <p className="hint"><Form form="방법" /> {FORM['방법']} <Form form="틀" /> {FORM['틀']} <Guess /> 원전이 아니라 우리가 이끌어 낸 말</p>
      <Conditions data={data} send={send} busy={busy} />
      {shown.map((stage, index) => <StageCard key={stage.key} stage={stage} number={index + 1} send={send} busy={busy} said={(fit) => mineText(data, fit.name)} />)}
      {study && <p className="hint">아직 답이 없는 것을 새로 알아내는 일이면 '내 조건'의 '묻는 것'을 바꿔 주세요. 연구 방법 {study.total}개에서도 하나를 추천합니다.</p>}

      {(items.length > 0 || data.found.length > 0) && (
        <section className="mextra" aria-label="이 도메인의 방법">
          <div><h2>{domain ? `${domain}에서는 이렇게도 함` : '조사에서 찾은 방법'}</h2><p className="hint">위의 추천에 곁들여 볼 것. 순위는 매기지 않음</p></div>
          <div>
          <ul className="mlist">
            {data.found.map((each) => (
              <li key={each.page_url}><div>
                <div><b>{each.name}</b> <span className="mtag best">이번 조사에서 찾음</span> <a href={each.page_url} target="_blank" rel="noreferrer" aria-label={`${each.name} 이번 조사에서 연 쪽`}>연 쪽</a></div>
                <div>{each.summary}</div>
                <When label="모델이 짐작한 맞는 때" fits={each.fits} />
              </div></li>
            ))}
            {near.map(inDomain)}
          </ul>
          {far.length > 0 && <details><summary>{near.length ? '그 밖에' : '내 조건에 바로 맞는 것은 없음.'} {domain}에서 쓰는 방법 {far.length}개 보기</summary><ul className="mlist">{far.map(inDomain)}</ul></details>}
          </div>
        </section>
      )}

      {data.books.length > 0 && (
        <section className="mextra" aria-label="참고할 책">
          <div><h2>참고할 책</h2><p className="hint">방법이 아니라 읽을거리</p></div>
          <ul className="mlist">{data.books.map((each) => <li key={each.page_url}><div><b>{each.name}</b><div>{each.summary}</div><a href={each.page_url} target="_blank" rel="noreferrer" aria-label={`${each.name} 열기`}>열기</a></div></li>)}</ul>
        </section>
      )}

      <details>
        <summary>따라 할 칸과 지시문 {data.cells.length}칸</summary>
        {!data.cells.some((cell) => cell.group === 'method') && <p className="hint">고른 방법만의 칸은 아직 없습니다. 아래는 꼼꼼함에서 나온 칸입니다.</p>}
        <div className="scroll">
          <table className="plain" aria-label="따라 할 틀">
            <thead><tr><th scope="col">칸</th><th scope="col">지시문</th><th scope="col">기록 칸</th><th scope="col">검사</th><th scope="col">측정</th><th scope="col">도구의 예</th></tr></thead>
            <tbody>
              {data.cells.map((cell) => (
                <tr key={cell.cell_name}>
                  <th scope="row">{cell.cell_name}<div className="hint" style={{ fontWeight: 400 }}>{GROUP[cell.group]}{cell.of}</div></th>
                  <td>{cell.instruction}</td><td>{cell.record_field}</td><td>{cell.check_rule}</td><td>{cell.measure}</td><td>{cell.tool}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </details>
      <details>
        <summary>얼마나 꼼꼼하게 할지 정하기</summary>
        <div style={{ display: 'grid', gap: 'var(--s-3)', gridTemplateColumns: 'repeat(auto-fit, minmax(300px, 1fr))', alignItems: 'start' }}>
          <Knob title="명세와 설계" field="spec_level" knob={data.spec} send={send} busy={busy} />
          <Knob title="검증" field="verify_level" knob={data.verify} send={send} busy={busy} />
        </div>
      </details>
      <details>
        <summary>견해가 갈리는 곳 {data.disagreements.length}</summary>
        <ul>
          {data.disagreements.map((each) => (
            <li key={each.topic}><b>{each.topic}</b><br />{each.one} (<a href={each.one_source} target="_blank" rel="noreferrer">근거</a>)<br />{each.other} (<a href={each.other_source} target="_blank" rel="noreferrer">근거</a>)</li>
          ))}
        </ul>
      </details>
    </>
  )
}

/** 단계마다 방법론 하나씩(결정 067·083). 계산은 서버가 하고, 화면은 바꾼 칸만 보낸 뒤 돌아온 답을 그린다. */
export default function MethodCompare({ id }: { id: number }) {
  const client = useQueryClient()
  const tour = useTour()
  const key = [...caseKey(id), 'methods']
  const query = useQuery({ queryKey: key, queryFn: () => call(api.GET('/cases/{case_id}/methods', { params: { path: { case_id: id } } })) })
  const change = useMutation({
    mutationFn: (body: Change) => call(api.PUT('/cases/{case_id}/methods', { params: { path: { case_id: id } }, body })),
    onSuccess: (next) => client.setQueryData(key, next),
  })
  return (
    <>
      <ErrorNote error={change.error} />
      {tour && <p className="hint">{ONLY_LOOK}</p>}
      <Loaded query={query} missing={<p>견줄 방법론을 찾을 수 없습니다.</p>}>{(data) => <View data={data} send={change.mutate} busy={change.isPending || tour} />}</Loaded>
    </>
  )
}
