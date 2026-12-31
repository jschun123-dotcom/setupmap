import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useState } from 'react'
import { Link } from 'react-router'
import { api, call } from '../../api/client'
import type { Drift as Whole } from '../../api/types'
import ActionButton from '../../components/ActionButton'
import Loaded, { ErrorNote } from '../../components/Loaded'
import ScoreCurve from '../../components/ScoreCurve'
import { ModelLink } from '../../components/stateLinks'
import { dateTime } from '../../components/time'
import { shortVersion } from '../../components/version'

const STATE: Record<Whole['state'], [text: string, look: string, says: string]> = {
  normal: ['정상', 'ok', '요즘 답이 학습 때와 비슷합니다'],
  warning: ['주의', 'wait', '요즘 답이 학습 때와 달라지고 있습니다'],
  danger: ['위험', 'stop', '요즘 답이 학습 때와 많이 다릅니다'],
  unknown: ['아직 모름', 'held', ''],
}
const ANSWER: Record<Whole['shares'][number]['answer'], string> = { use: '쓸모 있음', unclear: '뚜렷하지 않음', irrelevant: '무관' }
const percent = (value: number | null) => (value === null ? '아직 모름' : `${(value * 100).toFixed(1)}%`)
const count = (value: number) => value.toLocaleString('ko-KR')

function whyUnknown({ why_unknown: why, answers, limits }: Pick<Whole, 'why_unknown' | 'answers' | 'limits'>): string {
  if (why === 'no_model') return '배포된 판정 모델이 없습니다'
  if (why === 'no_base') return '이 모델로 잰 학습 때의 답이 없어 견줄 수 없습니다'
  return `답이 ${limits.least}건 모이면 알 수 있습니다. 지금 ${count(answers)}건`
}

const SENT = { calm: '평소 요청', leaning: '쏠린 요청' } as const

/** 운영자가 진짜 모델에 시험용 요청을 보낸다. 실제 요청의 수에는 섞이지 않는다(수업의 '평소 손님', '새 장비 손님' 단추). */
function Practice({ practice, watching, onWatch }: { practice: Whole['practice']; watching: boolean; onWatch: (practice: boolean) => void }) {
  const client = useQueryClient()
  const send = useMutation({
    mutationFn: (kind: 'calm' | 'leaning') => call<Whole>(api.POST('/ops/drift/practice', { body: { kind } })),
    onSuccess: (data) => { client.setQueryData(['ops', 'drift'], data); onWatch(true) },
  })
  const busy = send.isPending ? '보내고 답을 받는 중' : null
  return (
    <section className="panel practice" aria-label="시험용 요청">
      <h2>시험용 요청</h2>
      <div className="acts">
        <ActionButton className="btn" lockedReason={busy} onClick={() => send.mutate('calm')}>평소 요청 보내기</ActionButton>
        <ActionButton className="btn" lockedReason={busy} onClick={() => send.mutate('leaning')}>쏠린 요청 보내기</ActionButton>
        {practice && <button type="button" className="btn small quiet" aria-pressed={watching} onClick={() => onWatch(!watching)}>{watching ? '실제 요청 보기' : '시험용 요청 보기'}</button>}
      </div>
      <p className="hint" role="status">{busy ?? (practice ? `${dateTime(practice.sent_at)} ${practice.sent_by ?? ''} ${SENT[practice.kind]} ${practice.requests}번, 답 ${count(practice.answers)}건` : '진짜 모델에 물어보고, 실제 요청의 수에는 섞지 않습니다.')}</p>
      <ErrorNote error={send.error} />
    </section>
  )
}

function Status({ data, practice }: { data: Pick<Whole, 'state' | 'why_unknown' | 'psi' | 'limits' | 'answers'>; practice: boolean }) {
  const [state, look, says] = STATE[data.state]
  const text = data.why_unknown === 'no_base' ? '기준 없음' : state
  const { warning, danger } = data.limits
  return (
    <section className="panel drift-state" aria-label="상태">
      <span className={`stt ${look}`}>{text}</span>{practice && <span className="tag">시험용</span>}
      <p className="says">{data.state === 'unknown' ? whyUnknown(data) : says}</p>
      <p className="psi"><span>PSI</span> <b className="num">{data.psi === null ? '없음' : data.psi.toFixed(2)}</b></p>
      <p className="hint">정상 &lt; {warning} ≤ 주의 &lt; {danger} ≤ 위험</p>
    </section>
  )
}

function Shares({ rows }: { rows: Whole['shares'] }) {
  const bar = (value: number | null, look: 'train' | 'recent') => (
    <span className={`drift-bar ${look}`}><i style={{ width: `${(value ?? 0) * 100}%` }} /><span className="num">{look === 'train' && value === null ? '기준 없음' : percent(value)}</span></span>
  )
  return (
    <section className="panel" aria-label="답의 비율">
      <h2>답의 비율</h2>
      <table className="plain drift-shares">
        <thead><tr><th scope="col">답</th><th scope="col">학습 때</th><th scope="col">요즘</th></tr></thead>
        <tbody>{rows.map((row) => (
          <tr key={row.answer}><th scope="row">{ANSWER[row.answer]}</th><td>{bar(row.train, 'train')}</td><td>{bar(row.recent, 'recent')}</td></tr>
        ))}</tbody>
      </table>
    </section>
  )
}

const SIGNAL = {
  error_rate: ['에러율', (v: number) => percent(v)], latency: ['지연', (v: number) => `${Math.round(v)}ms`], drift: ['드리프트(PSI)', (v: number) => v.toFixed(2)],
} as const
const WHY: Record<string, string> = { no_model: '배포된 모델 없음', no_base: '학습 때의 기준 없음', no_limit: '기준을 정하지 않음', few: '부름이나 답이 모자람', not_yet: '아직 재지 않음' }

/** 수업의 세 신호. 기준에 닿으면 켜지고 내려가면 꺼진다. */
type Signalled = Whole['watch']['signals'][number]

function Signals({ signals, practice }: { signals: Signalled[]; practice: Signalled | null }) {
  return (
    <section className="panel" aria-label="세 신호">
      <h2>세 신호</h2>
      <ul className="watch">{[...signals, ...(practice ? [practice] : [])].map((one) => {
        const [name, say] = SIGNAL[one.signal]
        return (
          <li key={one === practice ? 'practice' : one.signal} className={one.on ? 'on' : undefined}>
            <span className={`stt ${one.on ? 'stop' : one.value === null ? 'held' : 'ok'}`}>{one.on ? '경보' : one.value === null ? '모름' : '정상'}</span>
            <b>{name}{one === practice && <span className="tag">시험용</span>}</b><span className="big num">{one.value === null ? WHY[one.why_not ?? ''] ?? '아직 모름' : say(one.value)}</span>
            <span className="hint">{one.limit === null ? '' : `기준 ${say(one.limit)}`}</span>
          </li>
        )
      })}</ul>
    </section>
  )
}

function Alarms({ rows }: { rows: Whole['watch']['alarms'] }) {
  return (
    <section className="panel" aria-label="경보 기록">
      <h2>경보 기록</h2>
      {rows.length === 0 ? <p>아직 켜진 적이 없습니다.</p> : (
        <div className="scroll"><table className="plain">
          <thead><tr>{['신호', '켜짐', '꺼짐', '모델'].map((name) => <th key={name} scope="col">{name}</th>)}</tr></thead>
          <tbody>{rows.map((one) => {
            const [name, say] = SIGNAL[one.signal]
            return (
              <tr key={`${one.signal} ${one.practice} ${one.on_at}`}>
                <th scope="row">{name}{one.practice && <span className="tag">시험용</span>}</th>
                <td className="num">{dateTime(one.on_at)} · {say(one.on_value)} (기준 {say(one.limit)})</td>
                <td className="num">{one.off_at === null ? <b>켜져 있음</b> : `${dateTime(one.off_at)} · ${one.off_value === null ? one.practice ? '시험을 마침' : '모델이 바뀜' : say(one.off_value)}`}</td>
                <td className="num">{shortVersion(one.version_label).replace(/^judge@/, '')}</td>
              </tr>
            )
          })}</tbody>
        </table></div>
      )}
    </section>
  )
}

function Scores({ scores, least }: { scores: Whole['scores']; least: number }) {
  const { train, recent } = scores
  return (
    <section className="panel" aria-label="점수의 분포">
      <h2>점수의 분포</h2>
      {!train && !recent ? <p>답이 {least}건 모이면 보입니다.</p> : <ScoreCurve train={train} recent={recent} />}
      {(train || recent) && (
        <details><summary>표로 보기</summary>
          <p>왜도: 학습 때 {train?.skew ?? '모름'}, 요즘 {recent?.skew ?? '모름'}. 꼬리의 방향입니다. 0이면 좌우가 같고, 0보다 크면 높은 점수 쪽으로, 작으면 낮은 점수 쪽으로 꼬리가 깁니다.</p>
          <div className="scroll"><table className="plain">
            <thead><tr><th scope="col">점수</th><th scope="col">학습 때</th><th scope="col">요즘</th></tr></thead>
            <tbody>{(recent ?? train)!.bins.map((_, i, all) => (
              <tr key={i}><th scope="row" className="num">{(i / all.length).toFixed(2)}~{((i + 1) / all.length).toFixed(2)}</th>
                <td className="num">{train ? percent(train.bins[i]!) : '기준 없음'}</td><td className="num">{recent ? percent(recent.bins[i]!) : '아직 모름'}</td></tr>
            ))}</tbody>
          </table></div>
        </details>
      )}
    </section>
  )
}

/** 날마다의 막대 일곱. 값은 막대 위에 적고, 기준 둘은 가로줄로 긋는다. */
function Daily({ days, limits }: { days: Whole['daily']; limits: Whole['limits'] }) {
  const top = Math.max(limits.danger * 1.2, ...days.map((day) => (day.psi ?? 0) * 1.15))
  const at = (value: number) => `${(value / top) * 100}%`
  return (
    <section className="panel" aria-label="날마다 PSI">
      <h2>날마다 PSI</h2>
      <div className="drift-days">
        {([['주의', limits.warning], ['위험', limits.danger]] as const).map(([name, value]) => (
          <div key={name} className="line" style={{ bottom: at(value) }} aria-hidden="true"><span>{name} {value}</span></div>
        ))}
        <ol>
          {days.map(({ day, psi }) => {
            const date = `${Number(day.slice(5, 7))}/${Number(day.slice(8))}`
            const says = psi === null ? '아직 모름' : psi.toFixed(2)
            return (
              <li key={day} title={`${date} PSI ${says}`}>
                <span className="plot"><i style={{ height: psi === null ? 0 : at(psi) }}><b className="num">{psi === null ? '' : says}</b></i></span>
                <span className="date">{date}{psi === null && <span className="sr"> 아직 모름</span>}</span>
              </li>
            )
          })}
        </ol>
      </div>
    </section>
  )
}

function Signal({ name, value, note }: { name: string; value: string; note: string }) {
  return <div className="panel"><h2>{name}</h2><p className="big num">{value}</p><p className="hint">{note}</p></div>
}

function Alarm({ what, psi, limit }: { what: string; psi: number | null; limit: number }) {
  return (
    <div className="wall" role="alert">
      <p><b>{what}: 들어온 요청이 학습 때와 많이 다릅니다.</b> {psi !== null && `PSI ${psi.toFixed(2)}, `}기준 {limit}. 데이터를 고쳐 저장하면 다시 학습합니다.</p>
      <Link className="btn go" to="/ops/training">데이터 고치러 가기</Link>
    </div>
  )
}

/** 드리프트 관제(이슈 #635, #675). 이 화면에는 학습이나 배포를 시작하는 단추가 없다. 시험용 요청만 보낸다. */
export default function Drift() {
  const drift = useQuery({ queryKey: ['ops', 'drift'], queryFn: () => call(api.GET('/ops/drift')), refetchInterval: 60_000 })
  const [watching, setWatching] = useState(true)
  return (
    <section className="drift">
      <h1>드리프트 관제</h1>
      <Loaded query={drift}>
        {(data) => {
          const practice = (watching ? data.practice : null) ?? null
          // 웹을 바꾸는 몇 초 동안은 새 화면이 옛 서버의 답을 받을 수 있다. 옛 답에는 아래 칸들이 없다
          const { signals, alarms } = (data.watch as Whole['watch'] | undefined) ?? { signals: [], alarms: [] }
          const scores = (data.scores as Whole['scores'] | undefined) ?? { train: null, recent: null }
          const now = practice ? { ...data, ...practice } : { ...data, scores }
          // 실제 신호와 경보는 시험용 요청과 상관없이 늘 그대로 보인다. 시험의 결과는 곁에 따로
          const alarm = signals.some((one) => one.signal === 'drift' && one.on)
          const tried: Signalled | null = practice && { signal: 'drift', value: practice.psi, limit: data.limits.danger, why_not: practice.why_unknown, on: alarms.some((one) => one.practice && one.off_at === null) }
          return (
          <>
            <p className="lead">{data.version_label && <>모델 <ModelLink label={shortVersion(data.version_label).replace(/^judge@/, '')} /> · </>}{practice ? `시험용 ${SENT[practice.kind]} · 답 ${count(practice.answers)}건` : `최근 ${data.limits.days}일 · 답 ${count(data.answers)}건`}</p>
            <Practice practice={data.practice ?? null} watching={watching} onWatch={setWatching} />
            {alarm && <Alarm what={practice ? '실제 요청의 경보' : '경보'} psi={data.psi} limit={data.limits.danger} />}
            {tried?.on && <Alarm what="시험용 요청으로 켜진 경보" psi={tried.value} limit={data.limits.danger} />}
            <div className="drift-grid">
              <Status data={now} practice={practice !== null} />
              <Shares rows={now.shares} />
            </div>
            {signals.length > 0 && <Signals signals={signals} practice={tried} />}
            <Scores scores={now.scores} least={data.limits.least} />
            <Daily days={data.daily} limits={data.limits} />
            <div className="drift-signals" role="group" aria-label="다른 신호">
              <Signal name="처음 보는 낱말" value={percent(data.new_words.recent)} note={`학습 때 ${percent(data.new_words.train)}`} />
              <Signal name="자신 없는 답" value={percent(data.unsure.recent)} note={`학습 때 ${data.base ? percent(data.unsure.train) : '기준 없음'}`} />
              <Signal name="사람이 고친 답" value={percent(data.corrected.rate)} note={`사람이 답한 ${count(data.corrected.answered)}건 가운데 ${count(data.corrected.changed)}건`} />
            </div>
            <Alarms rows={alarms} />
            <div className="acts"><Link className="btn go" to="/ops/training">요즘 자료 골라 라벨 붙이기</Link></div>
            <details>
              <summary>세는 법</summary>
              <ul>
                <li>답 한 건은 목적 글 하나와 후보 하나에 낸 답입니다. 최근 {data.limits.days}일의 요청은 {count(data.requests)}번입니다.</li>
                <li>확신이 0.8 이상이면 쓸모 있음, 0.2 이하면 무관, 그 사이는 뚜렷하지 않음입니다. 0.4와 0.6 사이는 자신 없는 답으로도 셉니다.</li>
                {data.base && <li>학습 때의 기준: {data.base.source}. 답 {count(data.base.answers)}건.</li>}
                <li>학습 때의 문제와 실제로 들어오는 후보는 고른 방법이 달라, 모델이 그대로여도 차이가 날 수 있습니다. 정말 틀리는지는 사람이 붙인 라벨로 확인합니다.</li>
                <li>날마다 PSI는 그날까지 {data.limits.days}일의 답으로 셉니다. 답이 {data.limits.least}건보다 적은 날은 비웁니다.</li>
                <li>처음 보는 낱말은 후보 이름의 낱말 가운데 학습 자료의 낱말 목록에 없는 것입니다. 목록은 학습 자료의 저장소 열에 아홉으로 만들고, 학습 때의 비율은 남은 하나를 같은 목록으로 셉니다.</li>
                <li>글의 원문은 저장하지 않고 수만 셉니다.{data.mean_chars.purpose !== null && ` 평균 글자 수: 목적 글 ${count(data.mean_chars.purpose)}자, 후보 이름 ${count(data.mean_chars.name ?? 0)}자.`}</li>
                <li>에러율은 최근 한 시간에 판정 모델을 부른 것 가운데 실패한 비율이고, 저절로 되돌리는 감시와 같은 기준을 씁니다. 신호는 1분마다 봅니다.</li>
                <li>점수의 분포는 0.05씩 스무 칸의 수입니다. 기계가 읽는 숫자는 <a href="/api/v1/ops/metrics/text">여기</a>에 있습니다.</li>
                <li>시험용 요청은 학습 데이터에서 무작위로 골라 진짜 모델에 묻습니다. 평소 요청은 목적 하나에 실제로 쓴 것 하나와 다른 연구의 것 열아홉, 쏠린 요청은 한 분야의 연구들이 실제로 쓴 것만입니다. 30분이 지나면 화면이 실제 요청으로 돌아갑니다.</li>
                <li>경보가 떠도 학습이나 배포는 저절로 시작되지 않습니다.</li>
              </ul>
            </details>
          </>
          )
        }}
      </Loaded>
    </section>
  )
}
