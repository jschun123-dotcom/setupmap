import type { ModelScreens } from '../../api/types'
import Loaded, { ErrorNote } from '../../components/Loaded'
import Mismatch from '../../components/Mismatch'
import { BackButton, score, useModels, useRollback } from '../../components/models'
import { ModelLink } from '../../components/stateLinks'
import { Trouble } from './Service'

const STEPS = ['대기', '새 Pod 준비', '새 판이 답함', '서비스 중']

function Progress({ rollout }: { rollout: NonNullable<ModelScreens['rollout']> }) {
  const { step } = rollout
  return (
    <>
      <div className="rollhead">
        <h2>{rollout.kind === 'rollback' ? '되돌리기 진행' : '배포 진행'}</h2>
        <span className="num"><ModelLink label={rollout.before} /> → <ModelLink label={rollout.after} /></span>
      </div>
      <ol className="rollsteps" aria-label="진행">
        {STEPS.map((name, i) => {
          const at = step === null ? '' : i + 1 < step || step === 4 ? 'done' : i + 1 === step ? 'now' : ''
          return (
            <li key={name} className={at} aria-current={at === 'now' ? 'step' : undefined}>
              <b>{i + 1} {name}</b><span>{at === 'done' ? '완료' : at === 'now' ? '진행 중' : ''}</span>
            </li>
          )
        })}
      </ol>
      {step === null && <p className="hint">새 판이 아직 답하지 않아 '서비스 중'이 아닙니다.</p>}
    </>
  )
}

function Screen({ data }: { data: ModelScreens }) {
  const back = useRollback()
  const { rollout, serving } = data
  const failed = data.history[0]?.kind === 'rollback_failed' && (rollout?.step ?? 4) === 4 ? data.history[0] : null
  const now = data.versions.find((each) => each.is_champion)
  // 돌아갈 판은 바로 앞 판 하나. 잠겼으면 서버가 말하는 까닭을 그대로 보인다
  const before = data.versions.find((each) => each.engine_version_id === data.previous_id)
  return (
    <>
      <Mismatch data={data} />
      {failed && <div className="wall" role="alert"><p><b>{failed.after} 판으로 되돌리지 못했습니다.</b> {failed.why}</p></div>}
      <section className="panel" aria-label="배포 진행">
        {rollout ? <Progress rollout={rollout} /> : <p>아직 배포한 모델이 없습니다.</p>}
        <div className="answering" role="status">
          <b>지금 답하는 모델: {serving.label ? <ModelLink label={serving.label} /> : '답이 없음'}</b>
          <span className="num">{rollout?.checks ? `확인 ${rollout.checks.count}번 · 실패 ${rollout.checks.failed}` : '확인한 기록 없음'}</span>
        </div>
        <div className="before" role="group" aria-label="앞의 판">
          {now && before ? (
            <>
              <span>앞의 판 <b><ModelLink label={before.label} /></b> <span className="num">점수 {score(before.score)}</span></span>
              <BackButton now={now} to={before} back={back} className="btn">이 버전으로 되돌리기</BackButton>
            </>
          ) : <span>돌아갈 앞의 판이 없습니다.</span>}
        </div>
        <ErrorNote error={back.error} />
      </section>
    </>
  )
}

/** 수업의 화면 3. 멈추지 않고 바뀌는지 보고, 나쁘면 앞 판으로 되돌린다(이슈 #637). */
export default function Rollout() {
  const models = useModels()
  return (
    <section className="ops-screen">
      <h1>롤백과 Pod 상태</h1>
      <Trouble />
      <Loaded query={models}>{(data) => <Screen data={data} />}</Loaded>
      <details>
        <summary>어디서 읽나</summary>
        <ul>
          <li>지금 답하는 모델은 판정 모델의 /health가 말하는 판입니다. 배포 작업이 성공해도 이 판이 바뀌어야 '서비스 중'입니다.</li>
          <li>'새 판이 답함'은 /health가 새 판을 말하기 시작했고 배포 작업의 확인이 아직 끝나지 않은 때입니다. 옛 Pod가 끝났는지는 이 화면이 읽지 않습니다.</li>
          <li>확인은 교체하는 동안 1초쯤마다 /health를 물은 수이고, 실패는 그 가운데 답이 없던 수입니다.</li>
          <li>점수는 recall@3(%)입니다.</li>
          <li>지워 달라는 요청을 들어주기 전의 판은 되돌리기가 잠깁니다.</li>
        </ul>
      </details>
    </section>
  )
}
