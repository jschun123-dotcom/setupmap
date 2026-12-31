import { Link } from 'react-router'
import { STEPS, tell, type CaseSummary } from './caseWords'
import { isExample } from './examples'
import { day } from './time'

/** 지금까지(다섯 점). at 이 없으면 멈춘 조사라 말하기만 끝난 것으로 둔다. */
function Dots({ at }: { at?: number }) {
  return (
    <ol className="dots" aria-label="지금까지">
      {STEPS.map((name, index) => {
        const state = index === at ? 'now' : index < (at ?? 1) ? 'done' : 'todo'
        return (
          <li key={name} className={state} aria-current={state === 'now' ? 'step' : undefined}>
            {name}<span className="sr">{{ now: ' 지금', done: ' 끝남', todo: ' 아직' }[state]}</span>
          </li>
        )
      })}
    </ol>
  )
}

/** 조사 하나. 무엇을 부탁했고, 어디까지 왔고, 지금 무엇을 하면 되는지. */
export default function CaseCard({ item, level = 2 }: { item: CaseSummary; level?: 2 | 3 }) {
  const { name, practice, asked, at, result, todo, go, to } = tell(item)
  const Title = `h${level}` as const
  return (
    <li className="case" data-band={at === undefined ? 'stopped' : at >= STEPS.length ? 'done' : 'now'}>
      <Title><Link to={to}>{name}</Link></Title>
      <p className="when">
        {isExample(item.case_id) && <span className="reuse">예시</span>}
        {practice && <span className="reuse">연습용 답</span>}
        {item.updated_at && <time dateTime={item.updated_at}>{day(item.updated_at)}</time>}
      </p>
      {asked && <p className="asked"><b>부탁한 것</b> {asked}</p>}
      <Dots at={at} />
      {result && <p className="got">{result}</p>}
      <div className={go ? 'next' : 'next idle'}>
        <p>{todo}</p>
        {go && <Link className="btn primary" to={go.to} aria-label={`${go.label}: ${name}`}>{go.label}</Link>}
      </div>
    </li>
  )
}
