import { useEffect, useRef, type ComponentProps } from 'react'
import { Link, useLocation } from 'react-router'
import type { ModelVersion } from '../api/types'
import { dataName, dataPlace } from './dataName'
import { useModels } from './models'
import { dateTime } from './time'

/** 데이터, 모델, 교체의 화면을 잇는 이름과 길(이슈 #657). 이름은 어디서나 같은 꼴: 번호와 괄호 안의 해시 */

/** 0.1.7 (4d4d4d4d) · R4. 해시와 릴리스 이름은 기록에 있을 때만. 교체하는 동안 옛 서버는 이 칸들을 주지 않는다 */
export const modelName = ({ label, hash, release }: { label: string } & Partial<Pick<ModelVersion, 'hash' | 'release'>>) =>
  `${label}${hash ? ` (${hash})` : ''}${release ? ` · ${release}` : ''}`

/** 모델 관리에서 그 판의 줄로 가는 이름. 목록에 없는 판은 갈 줄이 없으므로 이름만 */
export function ModelLink({ label }: { label: string | null | undefined }) {
  const found = useModels().data?.versions.find((each) => each.label === label)
  if (!label) return <>없음</>
  return found ? <Link className="num" to={`/ops/models#v${label}`}>{modelName(found)}</Link> : <span className="num">{label}</span>
}

/** 데이터 변화에서 그 판의 줄로 가는 이름 */
export function DataLink({ version_no, hash, rows }: { version_no: number | null; hash?: string | null; rows?: number | null }) {
  const [name, place] = [dataName(version_no, hash, rows), dataPlace(version_no, hash)]
  return place ? <Link to={`/ops/training#${place}`}>{name}</Link> : <>{name}</>
}

/** 그 데이터로 배운 모델들. 게이트에서 떨어진 판도 적는다 */
export function LearnedBy({ version_no, hash }: { version_no: number | null; hash: string }) {
  const models = useModels()
  if (!models.data) return <>{models.isError ? '읽지 못함' : '읽는 중'}</>
  const mine = models.data.versions.filter(({ data }) => data && (version_no ? data.version_no === version_no : !data.version_no && data.hash === hash.slice(0, 8)))
  // 목록은 최근 것까지다. 더 앞의 판이 있으면(옛 서버라 모를 때도) 없다고 하지 않는다
  const all = models.data.more === false
  if (mine.length === 0) return <>{all ? '아직 없음' : '최근 모델 목록에 없음'}</>
  return <>{!all && <div className="hint">최근 모델 목록에서</div>}{mine.map((each) => <div key={each.engine_version_id}><ModelLink label={each.label} />{each.state === '탈락' && <span className="hint"> 탈락</span>}</div>)}</>
}

/** 다른 화면에서 #이름으로 찾아올 수 있는 표의 줄. 줄은 자료를 받은 뒤에 생기므로 브라우저가 저절로 찾아가지 못한다 */
export function Place({ id, className, ...rest }: ComponentProps<'tr'> & { id: string }) {
  const { hash, key } = useLocation()
  const here = hash === `#${id}`
  const row = useRef<HTMLTableRowElement>(null)
  useEffect(() => {
    if (!here) return
    // 화면이 바뀔 때 본문으로 옮기는 초점(AppShell)보다 뒤에
    const frame = requestAnimationFrame(() => { row.current?.scrollIntoView({ block: 'center' }); row.current?.focus({ preventScroll: true }) })
    return () => cancelAnimationFrame(frame)
  }, [here, key])
  return <tr ref={row} id={id} tabIndex={here ? -1 : undefined} className={[className, here && 'is-here'].filter(Boolean).join(' ') || undefined} {...rest} />
}

/** 분류기, 피처의 수와 이름, 임베딩 */
export function Made({ made }: { made: ModelVersion['made'] | undefined }) {
  if (!made) return <span className="hint">기록 없음</span>
  return (
    <details className="made">
      <summary>{made.learner} · 피처 {made.features.length}개</summary>
      <p className="hint">피처: {made.features.join(', ')}. 글은 {made.encoder}로 임베딩</p>
    </details>
  )
}

/** 다섯 화면의 위에 같은 줄: 지금 답하는 모델, 그 모델이 배운 데이터, 시험 묶음. 다시 읽지 못하면 앞의 값을 '지금'이라고 하지 않는다 */
export function NowState() {
  const { data, isError, dataUpdatedAt } = useModels()
  if (!data) return <p className="now-state" aria-label="지금 상태">{isError ? '지금 상태를 읽지 못했습니다.' : '지금 상태를 읽는 중'}</p>
  const { serving, rollout } = data
  // 답이 없으면 이름표가 가리키는 판을 보이되, 답하지 않는다고 적는다
  const now = data.versions.find((each) => (serving.label ? each.label === serving.label : each.is_champion))
  const moving = rollout?.step != null && rollout.step < 4 ? rollout : null
  return (
    <dl className="now-state" aria-label="지금 상태">
      {isError && <div className="error"><dt>지금 상태를 다시 읽지 못함</dt><dd>{dateTime(new Date(dataUpdatedAt).toISOString())}에 읽은 것</dd></div>}
      <div><dt>{serving.label ? (isError ? '그때 답하던 모델' : '지금 답하는 모델') : '답이 없음. 이름표의 모델'}</dt><dd><ModelLink label={serving.label ?? now?.label} />{moving && <span className="hint"> ({moving.kind === 'rollback' ? '되돌리는 중' : '교체 중'}: {moving.before ?? '없음'} → {moving.after ?? '없음'})</span>}</dd></div>
      <div><dt>배운 데이터</dt><dd>{now?.data ? <DataLink version_no={now.data.version_no} hash={now.data.hash} /> : '기록 없음'}</dd></div>
      <div><dt>시험 묶음</dt><dd className="num">{now?.exam ?? '기록 없음'}</dd></div>
    </dl>
  )
}
