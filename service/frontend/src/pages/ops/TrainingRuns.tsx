import { useQuery, useQueryClient } from '@tanstack/react-query'
import { useEffect, useRef, useState } from 'react'
import { api, call } from '../../api/client'
import type { TrainingRetrain, TrainingRun } from '../../api/types'
import ActionButton from '../../components/ActionButton'
import ConfirmButton from '../../components/ConfirmButton'
import { dataName } from '../../components/dataName'
import { ErrorNote } from '../../components/Loaded'
import { dateTime } from '../../components/time'
import { KEY, TABLE_KEY, useChange } from './trainingShared'

const STATE: Record<TrainingRun['state'], string> = { asked: '부르는 중', called: '시작을 기다림', running: '도는 중', passed: '게이트 통과', failed: '멈춤', lost: '소식 끊김' }
const STAGE = { check: '점검', train: '학습과 게이트', smoke: '이미지 확인', record: '기록' }
const DEPLOY = { asked: '배포를 부르는 중', called: '배포를 기다림', running: '배포하는 중', done: '배포함', failed: '배포하지 못함', lost: '배포의 소식이 끊김' }
const ENGINE: Record<string, string> = { promoted: '배포함', rolled_back: '배포한 뒤 되돌림', stopped: '운영자가 멈춤' }
const CELL: Record<string, string> = { pass: '통과', fail: '탈락', not_measured: '못 잼', not_applicable: '해당 없음' }
const CELLS: Record<string, string> = {
  random: '단순 규칙보다 나음', recall: '최소 점수', champion: '지금 판과 견줌', domain_values: '분야마다 잼', domain_champion: '분야마다 지금 판과 견줌', slices: '부분별 하락', unseen: '처음 보는 분야에서 지금 판과 견줌',
  p95: '응답 시간', rank200: '후보 200개의 응답 시간', memory: '메모리', image: '이미지 크기', train_seconds: '학습 시간', leak: '누수',
}
const MOVING = ['asked', 'called', 'running']
const POLL_MS = 5000
const percent = (n: number | null) => n === null ? '못 잼' : (n * 100).toFixed(1)

function Run({ run }: { run: TrainingRun }) {
  const deploy = useChange(() => call<unknown>(api.POST('/ops/training/runs/{run_no}/deploy', { params: { path: { run_no: run.run_no } } })))
  const ended = (run.engine_status && ENGINE[run.engine_status]) || (run.deploy.state && DEPLOY[run.deploy.state])
  const { gate } = run
  return (
    <tr>
      <th scope="row">{run.release_name ?? '이름 전'}<br /><span className="hint">{dataName(run.version_no)}, {run.version_label.replace('judge@', '')}</span></th>
      <td>{STATE[run.state]}{run.state === 'running' && run.stage ? `: ${STAGE[run.stage]}` : ''}<br /><span className="hint">{dateTime(run.asked_at)} {run.asked_by}</span>
        {run.reason && <p className="error">{run.reason}</p>}
        {run.pipeline_url && <a href={run.pipeline_url} target="_blank" rel="noreferrer">GitLab에서 보기</a>}</td>
      <td>{gate ? (
        <>recall@3 {percent(gate.score)} <span className="hint">({percent(gate.lo)}~{percent(gate.hi)})</span><br /><span className="hint">지금 판 {percent(gate.champion)}, 누수 {gate.leaks ?? '못 잼'}</span>
          <details><summary>게이트 {gate.cells.filter((c) => c.state === 'pass').length}칸 통과, {gate.cells.filter((c) => c.state !== 'pass' && c.state !== 'not_applicable').length}칸 걸림</summary>
            <ul>{gate.cells.map((c) => <li key={c.name}>{CELLS[c.name] ?? c.name}: {CELL[c.state] ?? c.state}</li>)}</ul></details></>
      ) : '아직 없음'}</td>
      <td>
        {ended && <p>{ended}</p>}
        {run.deploy.reason && <p className="error">{run.deploy.reason}</p>}
        {run.deploy.url && <a href={run.deploy.url} target="_blank" rel="noreferrer">배포 작업 보기</a>}
        {run.state === 'passed' && !(run.engine_status && ENGINE[run.engine_status]) && (
          <ConfirmButton className="btn small primary" subject={run.release_name ?? undefined} warning="지금 쓰는 판정 모델을 이 판으로 바꿉니다. 바꾸는 동안에도 서비스는 이어지고, 실패하면 앞 판으로 돌아갑니다."
            lockedReason={deploy.isPending ? '처리하는 중' : run.deploy.why_not} onConfirm={() => deploy.mutate(undefined)}>배포</ConfirmButton>
        )}
        <ErrorNote error={deploy.error} />
        {run.line && <details><summary>판 기록 한 줄</summary><code style={{ overflowWrap: 'anywhere' }}>{run.line}</code></details>}
      </td>
    </tr>
  )
}

const moving = (told?: TrainingRetrain) => told?.runs.some((r) => MOVING.includes(r.state) || MOVING.includes(r.deploy.state ?? '')) ?? false

/** 도는 학습. 도는 동안에만 되풀이해 묻고, 끝나면 잠겼던 저장이 풀리게 자료를, CI 가 새로 올린 것이 보이게 배우는 데이터의 표를 다시 받는다. */
export function useRuns(first: TrainingRetrain) {
  const query = useQuery({
    queryKey: [...KEY, 'runs'], initialData: first,
    queryFn: () => call<TrainingRetrain>(api.GET('/ops/training/runs')),
    refetchInterval: ({ state }) => moving(state.data) ? POLL_MS : false,
  })
  const client = useQueryClient()
  const busy = moving(query.data)
  const wasBusy = useRef(busy)
  useEffect(() => {
    if (wasBusy.current && !busy) for (const queryKey of [KEY, TABLE_KEY]) void client.invalidateQueries({ queryKey })
    wasBusy.current = busy
  }, [busy, client])
  return query
}

/** 저장한 데이터로 다시 학습하고, 게이트를 지난 판을 눌러 배포한다. 모델 쪽 화면의 것이다(이슈 #657: 데이터 변화 화면에서 걷어 냄). */
export default function TrainingRuns({ first }: { first: TrainingRetrain }) {
  const [picked, setPicked] = useState<number | null>(null)
  const query = useRuns(first)
  const ask = useChange((version_no: number) => call<unknown>(api.POST('/ops/training/versions/{version_no}/retrain', { params: { path: { version_no } } })))
  const { data } = query
  const chosen = data.versions.find((v) => v.version_no === picked) ?? data.versions[0]
  const locked = ask.isPending ? '적는 중' : !data.ready ? '열쇠가 등록되지 않음' : !chosen ? '저장한 판이 없습니다' : chosen.why_not
  return (
    <section aria-label="학습의 기록">
      <p className="hint">{data.message}</p>
      <div className="acts">
        {chosen && (
          <select aria-label="학습할 데이터" value={chosen.version_no} onChange={(event) => setPicked(Number(event.target.value))}>
            {data.versions.map((v) => <option key={v.version_no} value={v.version_no}>{dataName(v.version_no)}</option>)}
          </select>
        )}
        <ActionButton className="btn primary" lockedReason={locked} onClick={() => chosen && ask.mutate(chosen.version_no)}>다시 학습</ActionButton>
      </div>
      <ErrorNote error={ask.error ?? query.error} />
      {data.runs.length > 0 && (
        <div className="scroll">
          <table className="plain">
            <thead><tr><th scope="col">릴리스</th><th scope="col">진행</th><th scope="col">점수와 게이트</th><th scope="col">배포</th></tr></thead>
            <tbody>{data.runs.map((run) => <Run key={run.run_no} run={run} />)}</tbody>
          </table>
        </div>
      )}
    </section>
  )
}
