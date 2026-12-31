import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Link } from 'react-router'
import { ApiError, api, call } from '../../api/client'
import type { LearningTable, ModelVersion, OpsVersions, Training, TrainingRetrain } from '../../api/types'
import ActionButton from '../../components/ActionButton'
import ConfirmButton from '../../components/ConfirmButton'
import { dataName } from '../../components/dataName'
import Loaded, { ErrorNote } from '../../components/Loaded'
import { useModels } from '../../components/models'
import { pairOf, type Model, type Pair } from '../../components/modelState'
import { DataLink, Made, ModelLink } from '../../components/stateLinks'
import { dateTime } from '../../components/time'
import { CELLS, CHANGE_KIND, RESULT } from './OpsConsole'
import TrainingRuns from './TrainingRuns'
import { TABLE_KEY, useChange } from './trainingShared'

type Known = ModelVersion | undefined
const LOOK = { 저장됨: 'paused', '학습 중': 'wait', 탈락: 'stop', '배포 대기': 'wait', '배포 중': 'wait', '서비스 중': 'live' } as const
const count = (n: number) => n.toLocaleString('ko-KR')
const label = ({ version, run }: Model) => (version ?? run)?.version_label.replace('judge@', '') ?? '아직 없음'
const scoreOf = (model: Model | null) => (typeof model?.version?.gate?.miss10 === 'number' ? 1 - model.version.gate.miss10 : null)
const show = (score: number | null) => (score === null ? '아직 없음' : score.toFixed(3))
/** 0.853으로, 0.851로: 끝 숫자를 읽는 소리(영, 삼, 육)에 맞춘다 */
const to = (score: number | null) => `${show(score)}${/[036]$/.test(show(score)) ? '으로' : '로'}`

/** 판이 된 모델의 데이터는 모델 관리와 같은 서버의 것(record): 코드만 바꿔 올린 판도 본래 배운 저장 판을 서버가 찾아 준다. 여기서 해시로 다시 찾으면 화면마다 이름이 달라진다.
 * 아직 판이 되지 않았거나 목록에 없는 판만 저장한 것과 릴리스의 해시로 적는다. 줄 수는 모델이 배우는 줄이고, CI 가 올린 표에만 있다(화면 1의 표와 같은 열쇠라 한 번만 받는다) */
function Data({ model: { saved, version }, record, waiting }: { model: Model; record: Known; waiting: boolean }) {
  const learned = useQuery({ queryKey: [...TABLE_KEY, { page: 1 }], queryFn: () => call<LearningTable>(api.GET('/ops/training/table', { params: { query: { page: 1 } } })) })
  const hash = version?.release?.data_hash?.slice(0, 8)
  if (record?.data) return <DataLink {...record.data} />
  if (!saved && waiting) return <>읽는 중</>
  if (!saved && !hash) return <>모름</>
  const table = learned.data?.tables.find((each) => (saved ? each.version_no === saved.version_no : each.hash === hash))
  return <DataLink version_no={saved?.version_no ?? null} hash={saved ? saved.data_hash : hash} rows={table?.row_count} />
}

/** 저장했지만 배우지 않았거나 학습이 멈춘 데이터를 다시 돌린다. 잠긴 까닭은 서버의 것 */
function Again({ saved, learned }: { saved: NonNullable<Model['saved']>; learned: TrainingRetrain }) {
  const ask = useChange((version_no: number) => call<unknown>(api.POST('/ops/training/versions/{version_no}/retrain', { params: { path: { version_no } } })))
  const mine = learned.versions.find((v) => v.version_no === saved.version_no)
  return (
    <>
      <ActionButton className="btn" lockedReason={ask.isPending ? '적는 중' : !learned.ready ? '열쇠가 등록되지 않음' : mine ? mine.why_not : '이 데이터의 학습을 알 수 없습니다'}
        onClick={() => ask.mutate(saved.version_no)}>{`${dataName(saved.version_no)} 다시 학습`}</ActionButton>
      <ErrorNote error={ask.error} />
    </>
  )
}

function Gate({ model: { version }, name }: { model: Model; name: string }) {
  const cells = version?.gate?.cells
  if (!version?.gate || !cells) return <>아직 없음</>
  // 끝 판정은 서버의 것. 통과했어도 못 잰 칸이 있으면(칸이 생기기 전의 옛 판) 합격이라고 하지 않는다
  const missing = CELLS.judge_model.filter(([cell]) => (cells[cell] ?? 'not_measured') === 'not_measured').length
  const { verdict } = version.gate
  const [text, look] = verdict === 'failed' ? ['탈락', 'down'] : verdict !== 'passed' ? ['보류', 'down'] : missing ? [`못 잰 칸 ${missing}`, ''] : ['합격', 'up']
  return (
    <details className="gate">
      <summary aria-label={`${name}의 게이트: ${text}`}><b className={look}>{text}</b></summary>
      <ul>{CELLS.judge_model.map(([cell, what]) => {
        const [text, look] = RESULT[cells[cell] ?? 'not_measured']
        return <li key={cell}><span>{what}</span><span className={`stt ${look}`}>{text}</span></li>
      })}</ul>
    </details>
  )
}

/** 모델의 짜임이 달라졌으면 무엇이. 어느 한쪽이라도 기록이 없으면 말하지 않는다 */
function remade(was: Known, will: Known): string {
  if (!was?.made || !will?.made) return ''
  const [a, b] = [was.made, will.made]
  const parts = [a.learner !== b.learner && `${a.learner} → ${b.learner}`, a.features.join() !== b.features.join() && `피처 ${a.features.length}개 → ${b.features.length}개`, a.encoder !== b.encoder && `${a.encoder} → ${b.encoder}`].filter(Boolean)
  return parts.length ? ` · 모델의 짜임(${parts.join(', ')})` : ''
}

function changed({ saved, version }: Model): string {
  if (!saved) return CHANGE_KIND[version?.release?.change_kind ?? ''] ?? '모름'
  return `데이터(${[['더함', saved.added_count], ['바꿈', saved.edited_count], ['뺌', saved.removed_count]].filter(([what, n]) => n || what !== '뺌').map(([what, n]) => `${what} ${count(Number(n))}`).join(' · ')})`
}

/** [배포]가 잠긴 까닭. 서버도 같은 것을 다시 보고 거절한다 */
function lockOf(next: NonNullable<Pair['next']>, busy: boolean, deploying: OpsVersions['deploying']): string | null {
  if (next.state === '서비스 중') return '지금 서비스하는 모델입니다'
  if (next.state === '배포 중') return '배포하는 중입니다'
  if (next.state !== '배포 대기' || !next.version) return '게이트를 지난 뒤에 배포할 수 있습니다'
  if (deploying || busy) return '배포나 되돌리기가 진행 중입니다'
  if (!next.run && next.version.release?.promote_requested) return 'GitLab에서 배포 작업을 다시 돌려야 합니다'
  return next.run?.deploy.why_not ?? next.version.blocked?.message ?? null
}

function Compare({ pair: { before, next, busy }, deploying, learned }: { pair: Pair; deploying: OpsVersions['deploying']; learned: TrainingRetrain }) {
  const client = useQueryClient()
  const deploy = useMutation({
    mutationFn: (version_id: number) => call<unknown>(api.POST('/ops/versions/{version_id}/{action}', { params: { path: { version_id, action: 'promote' } }, body: {} })),
    onSettled: () => client.invalidateQueries({ queryKey: ['ops'] }),
  })
  const { data: screens, isPending } = useModels()
  const known = screens?.versions
  const recordOf = (model: Model | null): Known => known?.find((each) => each.engine_version_id === model?.version?.engine_version_id)
  const old = next?.state === '서비스 중' ? '앞 모델' : '지금 모델'
  const [was, will] = [scoreOf(before), scoreOf(next)]
  const gain = was !== null && will !== null ? will - was : null
  const why = next?.version?.gate?.reasons.length ? next.version.gate.reasons : next?.run?.reason ? [next.run.reason] : []
  const trouble = next?.run?.deploy.reason
  const { error } = deploy
  return (
    <section className="panel" aria-label="지금 모델과 새 모델">
      <table className="plain versus">
        <thead><tr><td /><th scope="col">{old}</th><th scope="col">새 모델</th></tr></thead>
        <tbody>
          <tr><th scope="row">판</th><td>{before ? <ModelLink label={label(before)} /> : '없음'}</td><td>{next ? <ModelLink label={label(next)} /> : '없음'}</td></tr>
          <tr><th scope="row">모델</th><td>{before ? <Made made={recordOf(before)?.made} /> : '없음'}</td><td>{!next ? '없음' : next.version ? <Made made={recordOf(next)?.made} /> : '아직 없음'}</td></tr>
          <tr><th scope="row">데이터</th><td>{before ? <Data model={before} record={recordOf(before)} waiting={isPending} /> : '없음'}</td><td>{next ? <Data model={next} record={recordOf(next)} waiting={isPending} /> : '없음'}</td></tr>
          <tr className="score"><th scope="row">recall@3</th><td className="num">{before ? show(was) : '없음'}</td>
            <td className="num">{next ? show(will) : '없음'}{gain !== null && <> <b className={gain < 0 ? 'down' : 'up'}>({gain < 0 ? '' : '+'}{gain.toFixed(3)})</b></>}</td></tr>
          <tr><th scope="row">게이트</th><td>{before ? <Gate model={before} name={old} /> : '없음'}</td><td>{next ? <Gate model={next} name="새 모델" /> : '없음'}</td></tr>
        </tbody>
      </table>
      {next ? (
        <>
          <p>바뀐 것: {changed(next)}{remade(recordOf(before), recordOf(next))}</p>
          {next.state === '탈락' && why.length > 0 && <ul className="error" aria-label="탈락한 까닭">{why.map((each) => <li key={each}>{each}</li>)}</ul>}
          {next.state === '배포 대기' && trouble && <p className="error">{trouble}</p>}
          {next.state === '배포 대기' && next.version?.promote_at && <p className="hold">누르지 않아도 {dateTime(next.version.promote_at)}에 배포됩니다(저장소에서 올린 판).</p>}
          <div className="foot">
            <p role="status">상태: <span className={`stt ${LOOK[next.state]}`}>{next.state}</span>{next.note && <span className="hint"> {next.note}</span>}</p>
            {next.saved && (next.state === '탈락' || next.state === '저장됨') && <Again saved={next.saved} learned={learned} />}
            <ConfirmButton className="btn go" warning={`recall@3이 ${show(was)}에서 ${to(will)} 바뀝니다. 판 ${before ? label(before) : '없음'} → ${label(next)}`}
              lockedReason={deploy.isPending ? '처리하는 중' : lockOf(next, busy, deploying)} onConfirm={() => deploy.mutate(next.version!.engine_version_id)}>배포</ConfirmButton>
          </div>
          {error instanceof ApiError && error.gate ? <p className="error" role="alert">{error.gate.message}</p> : <ErrorNote error={error} />}
        </>
      ) : <p>새 모델이 없습니다. <Link to="/ops/training">데이터를 고쳐 저장</Link>하면 여기에 나옵니다.</p>}
    </section>
  )
}

/** 수업의 화면 2: 새 모델이 좋아졌는지 한눈에 보고, 사람이 배포를 정한다(이슈 #637). */
export default function ModelChange() {
  const client = useQueryClient()
  const training = useQuery({ queryKey: ['ops', 'training'], queryFn: () => call<Training>(api.GET('/ops/training')) })
  const pair = (told: OpsVersions, runs?: TrainingRetrain) => pairOf(told, training.data?.versions ?? [], runs?.runs ?? [])
  // 학습과 배포는 다른 프로그램이 마친다. 도는 동안에만 자주 묻는다
  const refetchInterval = () => {
    const told = client.getQueryData<OpsVersions>(['ops', 'versions'])
    const next = told && pair(told, client.getQueryData<TrainingRetrain>(['ops', 'training', 'runs'])).next
    // 학습은 게이트를 지났는데 판의 목록이 아직 옛것이면 [배포]가 잠겨 보인다. 그동안도 자주 묻는다
    const late = next?.state === '배포 대기' && !next.version
    return late || next?.state === '학습 중' || next?.state === '배포 중' ? 5_000 : 30_000
  }
  const runs = useQuery({ queryKey: ['ops', 'training', 'runs'], queryFn: () => call<TrainingRetrain>(api.GET('/ops/training/runs')), refetchInterval })
  const versions = useQuery({ queryKey: ['ops', 'versions'], queryFn: () => call<OpsVersions>(api.GET('/ops/versions')), refetchInterval })
  return (
    <section className="model-change">
      <h1>모델 변화</h1>
      <Loaded query={training}>{() => <Loaded query={runs}>{(learned) => <Loaded query={versions}>
        {(told) => (
          <>
            <Compare pair={pair(told, learned)} deploying={told.deploying} learned={learned} />
            <details className="panel">
              <summary>학습의 기록</summary>
              <TrainingRuns first={learned} />
            </details>
          </>
        )}
      </Loaded>}</Loaded>}</Loaded>
      <details>
        <summary>점수와 게이트와 상태의 뜻</summary>
        <ul>
          <li>recall@3: 위에서 고른 셋 안에 실제로 쓰인 것이 든 비율. 1에 가까울수록 좋습니다.</li>
          <li>게이트: 정한 점수보다 낮거나 지금 모델보다 나빠지면 멈추는 문. 탈락하면 옛 모델이 계속 답합니다.</li>
          <li>상태: 저장됨 → 학습 중 → 탈락 또는 배포 대기 → 배포 중 → 서비스 중. 저장하면 학습까지는 저절로 가고, 웹에서 저장한 데이터로 배운 모델은 [배포]를 눌러야 나갑니다.</li>
          <li>데이터: D1과 D2는 웹에서 저장하기 전의 데이터, D3부터는 데이터 변화 화면에서 저장한 차례입니다. 줄 수는 모델이 배우는 줄이고, 표가 올라온 뒤에만 보입니다.</li>
          <li>다시 학습: 저장한 데이터의 학습이 멈췄을 때 누릅니다. 도는 걸음과 GitLab으로 가는 길은 '학습의 기록'에 있습니다.</li>
        </ul>
      </details>
    </section>
  )
}
