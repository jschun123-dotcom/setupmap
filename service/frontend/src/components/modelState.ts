import type { EngineVersion, OpsVersions, Training, TrainingRetrain, TrainingRun, VersionStatus } from '../api/types'
import { isExample } from './examples'

/** 화면이 쓰는 상태 말은 이 여섯뿐이다(12-29 수업의 화면 2, 이슈 #637). 안쪽 이름을 옮기는 표는 이 파일에만 둔다. */
export const MODEL_STATES = ['저장됨', '학습 중', '탈락', '배포 대기', '배포 중', '서비스 중'] as const
export type ModelState = (typeof MODEL_STATES)[number]
/** note: 여섯 말로 다 하지 못하는 한마디 */
export interface Told { state: ModelState; note?: string }

/** 아직 판이 되지 않은 학습 */
const OF_RUN: Record<TrainingRun['state'], Told> = {
  asked: { state: '학습 중', note: '부르는 중' }, called: { state: '학습 중', note: '시작을 기다림' }, running: { state: '학습 중' },
  passed: { state: '배포 대기' }, failed: { state: '탈락' }, lost: { state: '탈락', note: '소식이 끊김' },
}
/** 채점을 마친 판 */
const OF_VERSION: Record<VersionStatus, Told> = {
  scored: { state: '학습 중', note: '점수를 재는 중' }, failed: { state: '탈락' }, held: { state: '탈락', note: '재지 못한 칸이 있음' },
  passed: { state: '배포 대기' }, awaiting_approval: { state: '배포 대기', note: '운영자 승인이 먼저 필요함' }, promoted: { state: '서비스 중' },
  stopped: { state: '탈락', note: '운영자가 멈춤' }, rolled_back: { state: '탈락', note: '배포한 뒤 되돌림' }, aborted: { state: '탈락', note: '중단함' },
}
const OPEN = ['asked', 'called', 'running']

export function stateOf(version: EngineVersion | null, run: TrainingRun | null, deploying: OpsVersions['deploying'], waiting = false): Told {
  if (!version) return run ? OF_RUN[run.state] : { state: '저장됨' }
  if (deploying?.version_id === version.engine_version_id) {
    return { state: '배포 중', note: deploying.step === 'rolling_back' ? '이전 판으로 되돌리는 중' : deploying.stop_requested ? '멈추는 중' : undefined }
  }
  const told = OF_VERSION[version.status]
  if (told.state !== '배포 대기') return told
  if (run?.deploy.state) {
    if (OPEN.includes(run.deploy.state)) return { state: '배포 중' }
    return run.deploy.state === 'done' ? told : { ...told, note: '앞서 누른 배포가 되지 않음' }
  }
  if (waiting) return { state: '배포 중', note: '배포 작업을 기다림' }
  return version.release?.promote_requested ? { ...told, note: '앞서 누른 배포가 되지 않음' } : told
}

type Saved = Training['versions'][number]
/** 표의 한 열 */
export interface Model { version: EngineVersion | null; run: TrainingRun | null; saved: Saved | null }
/** busy: 눌러 둔 배포가 끝나지 않음 */
export interface Pair { busy: boolean; before: Model | null; next: (Model & Told) | null }

/** 나란히 놓을 둘: 가장 나중에 저장했거나 학습한 것과, 그것이 바꾸는(바꾼) 모델 */
export function pairOf({ versions, deploying, waiting = [] }: OpsVersions, savedVersions: Saved[], runs: TrainingRetrain['runs']): Pair {
  const judges = versions.filter((v) => v.kind === 'judge_model' && !isExample(v.engine_version_id))
  const runOf = (v: EngineVersion) => runs.find((r) => r.version_label === v.version_label) ?? null
  const savedOf = (run: TrainingRun | null) => savedVersions.find((s) => s.version_no === run?.version_no) ?? null
  const model = (version: EngineVersion | undefined): Model | null => {
    if (!version) return null
    const run = runOf(version)
    return { version, run, saved: savedOf(run) }
  }
  const current = judges.find((v) => v.is_current)

  const found: { at: string; model: Model }[] = []
  const [saved] = savedVersions
  if (saved && !runs.some((r) => r.version_no === saved.version_no)) found.push({ at: saved.saved_at, model: { version: null, run: null, saved } })
  const [run] = runs
  if (run && !judges.some((v) => v.version_label === run.version_label)) found.push({ at: run.asked_at, model: { version: null, run, saved: savedOf(run) } })
  // 한때 서비스했고 지금은 아닌 판은 새 모델이 아니다
  const judged = judges.filter((v) => v.status !== 'promoted' || v.is_current || deploying?.version_id === v.engine_version_id)
    .sort((a, b) => b.engine_version_id - a.engine_version_id)[0]
  if (judged) found.push({ at: judged.created_at ?? '', model: model(judged)! })
  // 도는 배포가 있으면 그 판이 먼저다
  const moving = judges.find((v) => v.engine_version_id === deploying?.version_id)
  const newest = moving ? model(moving) : found.sort((a, b) => Date.parse(b.at || '1970') - Date.parse(a.at || '1970'))[0]?.model
  const busy = waiting.length > 0 || runs.some((r) => OPEN.includes(r.deploy.state ?? ''))
  if (!newest) return { busy, before: model(current), next: null }
  const next = { ...newest, ...stateOf(newest.version, newest.run, deploying, !newest.run && waiting.includes(newest.version?.engine_version_id ?? 0)) }
  const base = newest.version?.is_current ? judges.find((v) => v.engine_version_id === newest.version!.base_version_id) : current
  return { busy, before: model(base), next }
}
