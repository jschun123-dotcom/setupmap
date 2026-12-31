import { Link } from 'react-router'
import type { ModelScreens, ModelVersion } from '../../api/types'
import Loaded, { ErrorNote } from '../../components/Loaded'
import Mismatch from '../../components/Mismatch'
import { BackButton, score, useModels, useRollback } from '../../components/models'
import { DataLink, Made, modelName, ModelLink, Place } from '../../components/stateLinks'
import { dateTime } from '../../components/time'

const WHAT = { deploy: '배포', rollback: '되돌리기', rollback_failed: '되돌리기 실패' } as const
const GATE = { pass: '합격', fail: '탈락', held: '보류' } as const


function State({ each }: { each: ModelVersion }) {
  return (
    <>
      {each.state ? <b>{each.state}</b> : <span className="hint">{each.note}</span>}
      {each.is_champion && <span className="champion"> · champion</span>}
      {each.state && each.note && <span className="hint"> {each.note}</span>}
      {each.reasons.length > 0 && <details><summary>기록 보기</summary><ul>{each.reasons.map((why) => <li key={why}>{why}</li>)}</ul></details>}
    </>
  )
}

function Versions({ data }: { data: ModelScreens }) {
  const back = useRollback()
  const now = data.versions.find((each) => each.is_champion)
  return (
    <section className="panel" aria-label="모델 버전">
      <div className="sechead"><h2>모델 버전</h2><span>서비스 중: <b className="num">{data.serving.label ?? '답이 없음'}</b></span></div>
      <ErrorNote error={back.error} />
      {data.versions.length === 0 ? <p>아직 모델이 없습니다.</p> : (
        <div className="scroll">
          <table className="plain">
            <thead><tr>{['판', '바뀐 것', '모델', '배운 데이터', '점수', '게이트', '상태'].map((name) => <th key={name} scope="col">{name}</th>)}</tr></thead>
            <tbody>
              {data.versions.map((each) => (
                <Place key={each.engine_version_id} id={`v${each.label}`} className={each.is_champion ? 'is-now' : undefined}>
                  <th scope="row" className="num">{modelName(each)}</th>
                  <td>{each.changed ?? <span className="hint">기록 없음</span>}</td>
                  <td><Made made={each.made} /></td>
                  <td>{each.data ? <DataLink {...each.data} /> : '없음'}</td>
                  <td className="num">{score(each.score)}</td>
                  <td>{each.gate ? GATE[each.gate] : '없음'}</td>
                  <td>{each.back && now ? <BackButton now={now} to={each} back={back}>되돌리기</BackButton> : <State each={each} />}</td>
                </Place>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </section>
  )
}

function History({ rows }: { rows: ModelScreens['history'] }) {
  return (
    <section className="panel" aria-label="이력">
      <h2>이력</h2>
      {rows.length === 0 ? <p>아직 배포한 적이 없습니다.</p> : (
        <div className="scroll">
          <table className="plain">
            <thead><tr>{['때', '한 일', '앞 → 뒤', '누가', '왜'].map((name) => <th key={name} scope="col">{name}</th>)}</tr></thead>
            <tbody>
              {rows.map((each) => (
                <tr key={`${each.at} ${each.kind} ${each.before} ${each.after}`}>
                  <td className="num">{dateTime(each.at)}</td>
                  <td>{WHAT[each.kind]}</td>
                  <td className="num"><ModelLink label={each.before} /> → <ModelLink label={each.after} /></td>
                  <td>{each.who ?? '저절로'}</td>
                  <td>{each.why ?? ''}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </section>
  )
}

/** 수업의 화면 4. 어떤 모델이 있었고 지금 누가 일하는지 한 표로 본다(이슈 #637). */
export default function Models() {
  const models = useModels()
  return (
    <section className="ops-screen">
      <h1>모델 관리</h1>
      <Loaded query={models}>{(data) => <><Mismatch data={data} /><Versions data={data} /><History rows={data.history} /></>}</Loaded>
      <details>
        <summary>표 읽는 법</summary>
        <ul>
          <li>점수는 recall@3(%)입니다.</li>
          <li>바뀐 것은 앞 판과 견준 것입니다. 장애 연습은 일부러 고장 낸 판을 올려 저절로 되돌리는지 본 것이라, 모델과 데이터와 점수가 앞 판과 같습니다.</li>
          <li>판 옆의 괄호는 모델 파일의 해시 앞 여덟 글자입니다. 해시가 같으면 같은 모델입니다.</li>
          <li>모델은 분류기와 피처입니다. 데이터나 코드만 바뀐 판은 견준 판과 같은 짜임입니다.</li>
          <li>D1과 D2는 웹에서 저장하기 전의 데이터, D3부터는 데이터 변화 화면에서 저장한 차례입니다. 줄 수는 모델이 배운 줄이고, 표가 남아 있지 않은 옛 데이터는 적지 않습니다.</li>
          <li>champion은 지금 서비스 중인 모델의 이름표입니다. 다음 새 모델은 이 모델의 점수와 겨룹니다. 배포하거나 되돌리면 저절로 옮겨집니다.</li>
          <li>되돌리기는 서비스한 적 있는 앞 판 어느 것으로나 됩니다. 그 판이 답하는 것을 본 뒤에 champion을 옮깁니다.</li>
          <li>칸마다의 채점표와 조사 엔진의 판은 <Link to="/ops">판과 채점표</Link>에 있습니다.</li>
        </ul>
      </details>
    </section>
  )
}
