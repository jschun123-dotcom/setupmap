import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import type { CellResult, EngineKind, EngineVersion, OpsNotification, VersionStatus } from '../../api/types'
import { api, call } from '../../api/client'
import ConfirmButton from '../../components/ConfirmButton'
import EmptyValue from '../../components/EmptyValue'
import { isExample } from '../../components/examples'
import GateBlock from '../../components/GateBlock'
import Loaded, { ErrorNote } from '../../components/Loaded'
import { dateTime } from '../../components/time'
import { useTour } from '../../components/tourMode'
import { shortVersion } from '../../components/version'
import VersionBadge from '../../components/VersionBadge'

type Action = 'promote' | 'stop' | 'rollback' | 'remeasure'

const KINDS: [EngineKind, string][] = [['engine', '조사 엔진'], ['judge_model', '판정 모델']]
const STATUS: Record<VersionStatus, [text: string, look: string]> = {
  scored: ['채점됨', 'wait'], held: ['보류', 'held'], failed: ['불통과', 'stop'], passed: ['통과', 'ok'],
  awaiting_approval: ['승인 대기', 'wait'], promoted: ['승격됨', 'live'], stopped: ['멈춤', 'paused'],
  rolled_back: ['되돌림', 'stop'], aborted: ['중단', 'stop'],
}
const DONE: Record<Action, string> = {
  promote: '승격을 적었습니다. 판정 모델은 GitLab의 judge-release 작업이 배포를 끝내야 현행 판이 바뀝니다.',
  stop: '멈춤을 적었습니다. 배포 중이었으면 배포 작업이 되돌린 뒤 멈춥니다.',
  rollback: '되돌리기를 적었습니다. 판정 모델은 되돌리기가 끝나야 현행 판이 바뀝니다.',
  remeasure: '재측정을 지시했습니다. 새로 잰 결과가 오면 채점표가 바뀝니다.',
}

// 종류마다 빠지면 안 되는 관문 칸(data-model 4-1·4-2). 서버가 보내지 않은 칸도 '못 잼'으로 보인다(FR-091)
export const CELLS: Record<EngineKind, [cell: string, label: string][]> = {
  engine: [
    ['general_acc', '범용 정답률'], ['domain_acc', '고유 정답률'], ['domains', '도메인마다 낮지 않음'], ['process_scores', '과정 여섯 칸'],
    ['usage_cost', '쓴 양'], ['asks_per_case', '조사당 사람에게 물은 횟수'], ['redirects_per_case', '사람이 다시 시킨 횟수'], ['missed_ask_rate', '물어야 했는데 묻지 않은 실수'], ['understanding', '이해 재료의 비율'],
  ],
  judge_model: [
    ['random', '단순 규칙보다 나음'], ['champion', '현행 판보다 나음'], ['domain_values', '분야별 값'], ['domain_champion', '분야별 현행 판 대비'], ['slices', '부분마다 현행 판 대비'], ['unseen', '처음 보는 분야에서 현행 판 대비'],
    ['recall', '위에서 고른 것 안에서 찾은 비율'], ['p95', '응답 시간'], ['rank200', '후보 200개를 한 번에 물은 응답 시간'], ['memory', '메모리'], ['image', '이미지 크기'], ['train_seconds', '학습 시간'], ['leak', '시험 자료 새어 듦'],
  ],
}
export const RESULT: Record<CellResult, [text: string, look: string]> = {
  pass: ['통과', 'ok'], fail: ['불통과', 'stop'], not_measured: ['못 잼', 'held'], not_applicable: ['해당 없음', 'paused'],
}

type Understanding = { new: number; base: number; diff: { mean: number; lo: number; hi: number } }
/** 이해 재료의 비율(결정 111): 새 판과 앞 판의 값, 차이와 95% 구간 */
const ratioText = (r: Understanding | null | undefined) =>
  r ? `${percent(r.new)}%, 앞 판 ${percent(r.base)}%, 차이 ${signed(r.diff.mean)}%포인트 (95% 구간 ${signed(r.diff.lo)}~${signed(r.diff.hi)})` : null

/** 칸의 값. 없으면 null */
function valueOf({ gate, scorecard }: EngineVersion, cell: string): string | number | null {
  const unit = (value: number | null | undefined, name: string) => (typeof value === 'number' ? `${value}${name}` : null)
  switch (cell) {
    case 'recall': return typeof gate?.miss10 === 'number' ? (1 - gate.miss10).toFixed(2) : null
    case 'p95': return unit(gate?.p95_ms, 'ms')
    case 'rank200': return typeof gate?.parts?.rank200_p95_ms === 'number' ? `${Math.round(gate.parts.rank200_p95_ms)}ms` : null
    case 'memory': return unit(gate?.memory_mb, 'MB')
    case 'image': return unit(gate?.image_mb, 'MB')
    case 'leak': return unit(gate?.leak_overlap, '건')
    case 'understanding': return ratioText(scorecard?.understanding as Understanding | null | undefined)
    case 'domains': return typeof scorecard?.domains_total === 'number' ? `${scorecard.domains_measured ?? 0} / ${scorecard.domains_total}` : null
    default: return (scorecard as Record<string, string | number | null> | null | undefined)?.[cell] ?? null
  }
}

type Parts = NonNullable<NonNullable<EngineVersion['gate']>['parts']>
const PART_NAMES: Record<string, string> = {
  space: '우주', bio: '생명과학', traffic: '교통', language: '언어', medical: '의료', task: '과제', package: '도구', method: '방법',
}
const PART_RESULT: Record<Parts['rows'][number]['state'], [text: string, look: string]> = {
  ...RESULT, pass: ['통과', 'ok'], warn: ['경고', 'held'], fail: ['불통과', 'stop'],
}
const percent = (value: number | null) => (value === null ? '없음' : (value * 100).toFixed(1))
const signed = (value: number) => `${value > 0 ? '+' : ''}${(value * 100).toFixed(1)}`

/** 부분(도메인, 종류)마다의 값과 현행 판과의 차이(결정 100). 재지 않은 판에는 없음 */
function PartTable({ label, parts }: { label: string; parts: Parts }) {
  return (
    <table className="plain" aria-label={`${label} 부분마다의 값`}>
      <thead><tr><th scope="col">부분</th><th scope="col">문제 수</th><th scope="col">recall@3(%), 95% 구간</th><th scope="col">현행 판</th><th scope="col">차이(%포인트){parts.interval !== null && `, ${(parts.interval * 100).toFixed(1)}% 구간`}</th><th scope="col">판정</th></tr></thead>
      <tbody>
        {parts.rows.map((row) => {
          const [text, look] = PART_RESULT[row.state]
          return (
            <tr key={`${row.part}-${row.name}`}>
              <th scope="row">{PART_NAMES[row.name] ?? row.name}</th>
              <td className="num">{row.questions ?? '없음'}</td>
              <td className="num">{percent(row.recall)}{row.lo !== null && row.hi !== null && ` (${percent(row.lo)}~${percent(row.hi)})`}</td>
              <td className="num">{percent(row.champion_recall)}</td>
              <td className="num">{row.diff ? `${signed(row.diff.mean)} (${signed(row.diff.lo)}~${signed(row.diff.hi)})` : '없음'}</td>
              <td><span className={`stt ${look}`}>{text}</span></td>
            </tr>
          )
        })}
      </tbody>
    </table>
  )
}

function Scorecard({ version }: { version: EngineVersion }) {
  return (
    <details>
      <summary>{version.version_label} 채점표</summary>
      <table className="plain" aria-label={`${version.version_label} 채점표`}>
        <thead><tr><th scope="col">칸</th><th scope="col">값</th><th scope="col">판정</th></tr></thead>
        <tbody>
          {CELLS[version.kind].map(([cell, label]) => {
            const result = version.gate?.cells?.[cell] ?? 'not_measured'
            const [text, look] = RESULT[result]
            const value = valueOf(version, cell)
            return (
              <tr key={cell}>
                <th scope="row">{label}</th>
                <td className="num">{value ?? (result === 'pass' || result === 'fail' ? '판정만 있음' : text)}</td>
                <td><span className={`stt ${look}`}>{text}</span>{value !== null && result === 'not_measured' && <div className="hint">견줄 기준이나 값이 없음</div>}</td>
              </tr>
            )
          })}
        </tbody>
      </table>
      {version.gate?.parts && <PartTable label={version.version_label} parts={version.gate.parts} />}
    </details>
  )
}

/** 보류(G8)와 불통과·되돌림(G9). 닫기 없이 그 종류의 새 판이 나올 때까지 남는다(FR-092·096). */
function Blocks({ rows, onRemeasure }: { rows: EngineVersion[]; onRemeasure: (id: number) => void }) {
  const newest = [...rows].sort((a, b) => b.engine_version_id - a.engine_version_id)[0]
  return rows.map((row) => {
    const { blocked, version_label: label } = row
    const held = blocked?.gate_id === 'G8'
    if (!blocked || !(held || (blocked.gate_id === 'G9' && row === newest))) return null
    return (
      <GateBlock key={row.engine_version_id} gate={{ ...blocked, next_actions: held ? [{ action: `${label} 재측정 지시`, kind: 'self' }] : [] }}
        locks={[`${label} 승격 진행`]} onAction={() => onRemeasure(row.engine_version_id)}>
        <p>{[label, ...(row.gate?.reasons ?? [])].join(' · ')}</p>
        {!held && <p>다음 판이 관문을 통과해야 배포합니다.</p>}
      </GateBlock>
    )
  })
}

function Notifications({ rows }: { rows: OpsNotification[] }) {
  return (
    <section aria-label="알림">
      <h2>알림</h2>
      {rows.length === 0 ? <p>새 알림이 없습니다.</p> : <ul>{rows.map((row) => <li key={row.note_id}>{row.message} <span className="hint">{dateTime(row.created_at)}</span></li>)}</ul>}
    </section>
  )
}

export const CHANGE_KIND: Record<string, string> = {
  baseline: '첫 판', redeploy: '다시 배포', code: '코드', data: '자료', model: '모델', mixed: '여럿', incident: '장애 연습',
}

function Releases() {
  const releases = useQuery({ queryKey: ['ops', 'releases'], queryFn: () => call(api.GET('/ops/releases'))})
  return (
    <section aria-label="릴리스 기록">
      <h2>릴리스 기록</h2>
      <Loaded query={releases}>
        {(rows) => rows.length === 0 ? <p>릴리스 기록이 없습니다.</p> : (
          <div className="scroll">
            <table className="plain">
              <thead><tr><th scope="col">이름</th><th scope="col">바뀐 것</th><th scope="col">모델 판</th><th scope="col">코드</th><th scope="col">배포</th><th scope="col">때</th></tr></thead>
              <tbody>{rows.map((row) => (
                <tr key={row.release_id}><th scope="row">{row.release_name}{isExample(row.release_id) && <> <span className="reuse">예시</span></>}</th><td>{CHANGE_KIND[row.change_kind] ?? row.change_kind}</td><td>{row.model_version || <EmptyValue kind="unset" />}</td><td><code>{row.code_commit.slice(0, 8)}</code></td><td>{row.deployed ? '배포함' : '배포 안 함'}</td><td>{dateTime(row.created_at)}</td></tr>
              ))}</tbody>
            </table>
          </div>
        )}
      </Loaded>
    </section>
  )
}

/** 판정 모델의 판마다 답이 어떻게 나뉘었나(결정 121). 보이기만 하고, 좋고 나쁨이나 경보는 붙이지 않는다. */
function AnswerRates() {
  const answers = useQuery({ queryKey: ['ops', 'judge-answers'], queryFn: () => call(api.GET('/ops/judge-answers')) })
  const rate = (value: number | null, count: number) => (value === null ? '값 없음' : `${percent(value)}% (${count}개)`)
  return (
    <section aria-label="판마다의 답 분포">
      <h2>판마다의 답 분포</h2>
      <p className="hint">판정 모델에게 물은 후보 가운데 '쓸모 있음'이나 '무관'으로 뚜렷하게 답한 비율과, '쓸모 있음'으로 답한 비율입니다. 둘 다 물은 후보 수로 나눕니다. 모델에게서 답을 받지 못한 조사는 세지 않습니다.</p>
      <Loaded query={answers}>
        {(rows) => rows.length === 0 ? <p>등록된 판이 없습니다.</p> : (
          <div className="scroll">
            <table className="plain" aria-label="판마다의 답 분포">
              <thead><tr><th scope="col">판</th><th scope="col">물은 후보</th><th scope="col">뚜렷한 답의 비율</th><th scope="col">'쓸모 있음'의 비율</th></tr></thead>
              <tbody>{rows.map((row) => (
                <tr key={row.engine_version_id}>
                  <th scope="row">{shortVersion(row.version_label)}{isExample(row.engine_version_id) && <> <span className="reuse">예시</span></>}</th>
                  <td className="num">{row.asked}개</td>
                  <td className="num">{rate(row.said_rate, row.said)}</td>
                  <td className="num">{rate(row.use_rate, row.use)}</td>
                </tr>
              ))}</tbody>
            </table>
          </div>
        )}
      </Loaded>
    </section>
  )
}

/** 승격을 잠그는 까닭. 통과한 판만 열린다(FR-092·095). 문구는 서버가 준 차단 정보 그대로다. */
function lockOf(version: EngineVersion): string | null {
  if (version.is_current) return '지금 쓰는 판입니다'
  if (version.blocked) return version.blocked.message
  if (version.status !== 'passed') return '관문을 통과한 판만 승격합니다'
  return version.release?.promote_requested ? '승격을 적었습니다. 배포를 기다리는 중입니다' : null
}

export default function OpsConsole() {
  const tour = useTour()
  const client = useQueryClient()
  const versions = useQuery({
    queryKey: ['ops', 'versions'],
    queryFn: async () => {
      const data = await call(api.GET('/ops/versions'))
      return { ...data, versions: data.versions.map((row) => ({ ...row, version_label: shortVersion(row.version_label) })) }
    },
    refetchInterval: 15_000, // 배포와 되돌리기는 다른 프로그램이 마친다
  })
  const act = useMutation({
    mutationFn: ({ id, action, reason }: { id: number; action: Action; reason?: string }) =>
      call<unknown>(api.POST('/ops/versions/{version_id}/{action}', { params: { path: { version_id: id, action } }, body: { reason } })),
    onSettled: () => client.invalidateQueries({ queryKey: ['ops'] }),
  })
  const run = (id: number, action: Action) => (reason?: string) => act.mutate({ id, action, reason })

  return (
    <section>
      <h1>판과 채점표</h1>
      <div role="status">{act.isSuccess && <p className="hold">{DONE[act.variables.action]}</p>}</div>
      <ErrorNote error={act.error} />
      <Loaded query={versions}>
        {({ versions: rows, deploying, notifications }) => (
          <>
          {deploying && <p className="hold" role="status">배포나 되돌리기가 도는 중입니다: {rows.find((row) => row.engine_version_id === deploying.version_id)?.version_label}{deploying.stop_requested && ' (멈춤 요청됨)'}</p>}
          {KINDS.map(([kind, name]) => {
          const mine = rows.filter((row) => row.kind === kind)
          const current = mine.find((row) => row.is_current)
          return (
            <section key={kind} className="panel" aria-label={name} style={{ marginTop: 'var(--s-5)' }}>
              <h2 style={{ marginTop: 0 }}>{name}</h2>
              <div className="acts">
                <span>현행 판</span>
                {current ? <VersionBadge label={name} version={current.version_label} /> : <EmptyValue kind="unset" />}
                {current && (
                  <ConfirmButton warning="직전 판으로 바꿉니다." askReason onConfirm={run(current.engine_version_id, 'rollback')}>
                    이전 판으로 되돌리기
                  </ConfirmButton>
                )}
              </div>
              <Blocks rows={mine} onRemeasure={(id) => run(id, 'remeasure')()} />
              {mine.length === 0 ? <p>등록된 판이 없습니다.</p> : (
                <div className="scroll">
                  <table className="plain">
                    <thead><tr><th scope="col">판</th><th scope="col">상태</th><th scope="col">등록한 때</th><th scope="col">할 일</th></tr></thead>
                    <tbody>
                      {mine.map((row) => {
                        const id = row.engine_version_id
                        const [text, look] = STATUS[row.status] ?? [row.status, 'held']
                        return (
                          <tr key={id}>
                            <th scope="row">{row.version_label}{isExample(id) && <> <span className="reuse">예시</span></>}</th>
                            <td>
                              <span className={`stt ${look}`}>{text}</span>
                              {row.irreversible && <div className="hint">되돌릴 수 없는 일 포함</div>}
                              {row.promote_at && <div className="hold">{dateTime(row.promote_at)}에 저절로 올라감</div>}
                              {!!row.gate?.reasons.length && <div className="hint">{row.gate.reasons.join(' · ')}</div>}
                            </td>
                            <td>{row.created_at ? dateTime(row.created_at) : <EmptyValue kind="unset" />}</td>
                            <td>
                              <div className="acts">
                                <ConfirmButton subject={row.version_label} warning="이 판을 현행 판으로 올립니다." lockedReason={lockOf(row)} onConfirm={run(id, 'promote')}>승격 진행</ConfirmButton>
                                <ConfirmButton subject={row.version_label} warning="이 판은 다시 배포되지 않습니다." askReason onConfirm={run(id, 'stop')}>승격 멈춤</ConfirmButton>
                              </div>
                            </td>
                          </tr>
                        )
                      })}
                    </tbody>
                  </table>
                </div>
              )}
              {mine.map((row) => <Scorecard key={row.engine_version_id} version={row} />)}
            </section>
          )
          })}
          <Notifications rows={notifications ?? []} />
          </>
        )}
      </Loaded>
      {!tour && <AnswerRates />}
      <Releases />
    </section>
  )
}
