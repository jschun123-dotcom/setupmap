import { keepPreviousData, useQuery } from '@tanstack/react-query'
import { useState, type FormEvent, type ReactNode } from 'react'
import { api, call } from '../../api/client'
import type { LearningTable as Whole } from '../../api/types'
import ActionButton from '../../components/ActionButton'
import { dataName } from '../../components/dataName'
import Loaded, { ErrorNote } from '../../components/Loaded'
import { dateTime } from '../../components/time'
import { TABLE_KEY } from './trainingShared'

const KIND = { package: '도구', method: '방법', task: '과제' } as const
const STATE = { base: '바탕', added: '더함', augmented: '증강' } as const
const ROLE = { taught: '', record: '기록으로만 셈', left: '가르치지 않음' } as const
const count = (n: number) => n.toLocaleString('ko-KR')
type Row = Whole['rows'][number]
type Doubt = Row['doubts'][number]
interface Filter { kind?: keyof typeof KIND; label?: 0 | 1; state?: keyof typeof STATE; domain?: string; fold?: number; since?: string; until?: string; blank?: string; doubt?: Doubt; q?: string }
interface Order { sort?: string; down?: boolean }
const DOMAIN: Record<string, string> = { space: '우주', bio: '생명과학', traffic: '교통', language: '자연어 처리', medical: '의료 영상', other: '프로젝트' }
/** 라벨을 다시 볼 까닭. 라벨 0은 '쓴 기록 없음'이라, 점수가 높은데 0인 줄이 라벨을 고칠 후보다 */
const DOUBT: Record<Doubt, string> = { high0: '점수는 높은데 라벨 0', low1: '점수는 낮은데 라벨 1', split: '같은 글에 라벨이 갈림', short: '목적 글이 아주 짧음' }
const FOLDS = [0, 1, 2, 3, 4]
const percent = (part: number, whole: number) => `${(whole ? part / whole * 100 : 0).toFixed(1)}%`

/** 열 이름을 누를 때마다: 큰 것부터 → 작은 것부터 → 줄 차례 */
function Head({ by, name, meaning, order, onOrder }: { by: string; name: string; meaning?: string; order: Order; onOrder?: (next: Order) => void }) {
  const on = order.sort === by
  const next = !on ? { sort: by, down: true } : order.down ? { sort: by } : {}
  return (
    <th scope="col" className={meaning ? 'feature' : undefined} aria-sort={on ? (order.down ? 'descending' : 'ascending') : undefined}>
      {onOrder ? <button type="button" className="sorter" onClick={() => onOrder(next)}>{name}<span aria-hidden="true">{on ? (order.down ? ' ▼' : ' ▲') : ' ↕'}</span></button> : name}
      {meaning && <small>{meaning}</small>}
    </th>
  )
}

function Shares({ title, list, names }: { title: string; list: { key: string; ones: number; zeros: number }[]; names: Record<string, string> }) {
  const whole = list.reduce((sum, each) => sum + each.ones + each.zeros, 0)
  const most = Math.max(1, ...list.map((each) => each.ones + each.zeros))
  return (
    <ul className="shares" aria-label={`${title}마다의 줄 수`}>
      {list.map((each) => {
        const all = each.ones + each.zeros
        return (
          <li key={each.key}>
            <span>{names[each.key] ?? each.key}</span>
            <span className="track" aria-hidden="true"><i style={{ width: `${all / most * 100}%` }}><b style={{ width: `${each.ones / all * 100}%` }} /></i></span>
            <span className="num">{count(all)}줄 ({percent(all, whole)}) · 라벨 1 {percent(each.ones, all)}</span>
          </li>
        )
      })}
    </ul>
  )
}

/** 거른 것 모두의 요약. 균형이 무너진 곳과 빈칸이 눈에 보이게 */
function Summary({ of, total, tools, doubt, onDoubt }: { of: NonNullable<Whole['summary']>; total: number; tools: boolean; doubt?: Doubt; onDoubt: (doubt?: Doubt) => void }) {
  const ones = of.kinds.reduce((sum, each) => sum + each.ones, 0)
  return (
    <section className="summary" aria-label="거른 줄의 요약">
      <p>{count(total)}줄 · 라벨 1 {percent(ones, total)} · 피처의 빈칸 {of.blank_rate === null ? '모름' : percent(of.blank_rate, 1)} <span className="hint">막대의 길이는 줄 수, 진한 부분은 라벨 1</span></p>
      <div className="both"><Shares title="종류" list={of.kinds} names={KIND} /><Shares title="도메인" list={of.domains} names={DOMAIN} /></div>
      {tools ? (
        <div className="acts filters" role="group" aria-label="의심 줄 보기">
          {(Object.keys(DOUBT) as Doubt[]).map((key) => (
            <button key={key} type="button" className="btn small" aria-pressed={doubt === key} disabled={doubt !== key && of.doubts[key] === 0} onClick={() => onDoubt(doubt === key ? undefined : key)}>{DOUBT[key]}: {count(of.doubts[key])}줄</button>
          ))}
        </div>
      ) : <p className="hint">이 표에는 모델의 점수가 없어 세우기와 의심 줄 보기를 할 수 없습니다. 표를 다시 올리면 됩니다.</p>}
    </section>
  )
}

function Line({ row, tools, hasGoal }: { row: Row; tools: boolean; hasGoal: boolean }) {
  return (
    <tr>
      <th scope="row" className="num">{row.row_no}</th>
      {hasGoal && <td className="goal"><details><summary>{row.purpose.split('\n')[0]}</summary><p>{row.purpose.split('\n').slice(1).join('\n')}</p><p className="hint">{row.repo} · {row.domain} · {row.month || '달 모름'}</p></details></td>}
      <td className="item">{row.item_name}</td>
      <td>{KIND[row.kind as keyof typeof KIND] ?? row.kind}</td>
      <td><b className={row.label ? 'one' : 'zero'}>{row.label}</b>{ROLE[row.role] && <span className="hint"> {ROLE[row.role]}</span>}</td>
      {tools && <td className="num">{row.score === null ? <span className="hint">모름</span> : row.score.toFixed(3)}{row.doubts.map((each) => <span key={each} className="doubt">{DOUBT[each]}</span>)}</td>}
      <td>학습 <span className="hint">{row.fold + 1}묶음</span></td>
      <td>{STATE[row.state]}</td>
      <td className="num">{row.month || <span className="hint">모름</span>}</td>
      {row.values.map((value, n) => <td key={n} className="num">{value === null ? <span className="hint">모름</span> : value.toFixed(3)}</td>)}
    </tr>
  )
}

type Features = Whole['features']

/** hasGoal: 목적 글의 열을 두나. 묶어 볼 때는 위에 한 번만 적는다 */
function Rows({ rows, features, tools, order, onOrder, busy, hasGoal = true }: { hasGoal?: boolean; rows: Row[]; features: Features; tools: boolean; order: Order; onOrder?: (next: Order) => void; busy?: boolean }) {
  const turn = tools ? onOrder : undefined
  return (
    <table className="plain" aria-busy={busy}>
      <thead><tr>
        <th scope="col">줄</th>{hasGoal && <th scope="col">목적 글</th>}<th scope="col" className="item">쓴 것</th><th scope="col">종류</th><th scope="col">라벨</th>
        {tools && <Head by="score" name="모델의 점수" order={order} onOrder={turn} />}
        <th scope="col">나눔</th><th scope="col">상태</th><Head by="month" name="공개된 달" order={order} onOrder={turn} />
        {features.map((each) => <Head key={each.key} by={each.key} name={each.name} meaning={each.meaning} order={order} onOrder={turn} />)}
      </tr></thead>
      <tbody>{rows.map((row) => <Line key={row.row_no} row={row} tools={tools} hasGoal={hasGoal} />)}</tbody>
    </table>
  )
}

function Pages({ name, page, last, says, onPage }: { name: string; page: number; last: number; says: string; onPage: (page: number) => void }) {
  return (
    <div className="acts" role="group" aria-label={name}>
      <ActionButton className="btn small" lockedReason={page === 1 ? '첫 쪽입니다' : null} onClick={() => onPage(page - 1)}>앞쪽</ActionButton>
      <span>{count(page)}/{count(last)}쪽 · {says}</span>
      <ActionButton className="btn small" lockedReason={page >= last ? '마지막 쪽입니다' : null} onClick={() => onPage(page + 1)}>뒤쪽</ActionButton>
    </div>
  )
}

type Group = NonNullable<Whole['groups']>['list'][number]

/** 목적 글 하나의 후보들. 펼 때 받는다. 거른 것이 그대로 걸린다 */
function Inside({ group, table_no, filter }: { group: Group; table_no: number; filter: Filter }) {
  const [page, setPage] = useState(1)
  const query = { table_no, ...filter, goal: group.goal, page }
  const rows = useQuery({ queryKey: [...TABLE_KEY, query], placeholderData: keepPreviousData, queryFn: () => call<Whole>(api.GET('/ops/training/table', { params: { query } })) })
  return (
    <Loaded query={rows}>
      {(got) => (
        <>
          <div className="scroll" tabIndex={0} role="group" aria-label="이 목적 글의 후보. 옆으로 밀어 볼 수 있음"><Rows rows={got.rows} features={got.features} tools={got.table?.tools ?? false} order={{}} busy={rows.isPlaceholderData} hasGoal={false} /></div>
          {got.total > got.size && <Pages name="후보의 쪽" page={page} last={Math.ceil(got.total / got.size)} says={`후보 ${count(got.total)}`} onPage={setPage} />}
        </>
      )}
    </Loaded>
  )
}

/** 같은 목적 글이 후보 수만큼 되풀이되는 표를 글마다 하나로 접은 것(이슈 #657) */
function Groups({ list, table_no, filter }: { list: Group[]; table_no: number; filter: Filter }) {
  const [open, setOpen] = useState<string>()
  return (
    <ul className="goals" aria-label="목적 글마다의 후보">
      {list.map((each) => {
        const [first, ...rest] = each.purpose.split('\n')
        const on = open === each.goal
        return (
          <li key={each.goal}>
            <button type="button" aria-expanded={on} onClick={() => setOpen(on ? undefined : each.goal)}>
              <b>{first}</b><span className="num">후보 {count(each.count)} · 라벨 1 <strong>{count(each.ones)}</strong> · 라벨 0 {count(each.count - each.ones)}</span>
            </button>
            <p className="hint">{rest.join(' / ')}{rest.length > 0 && ' · '}{each.repo} · {DOMAIN[each.domain] ?? each.domain} · {each.month || '달 모름'}</p>
            {on && <Inside group={each} table_no={table_no} filter={filter} />}
          </li>
        )
      })}
    </ul>
  )
}

/** 판정 모델이 실제로 배우는 학습 데이터 그 자체. 한 줄이 후보 하나이고 라벨과 피처의 값이 열로 있다(이슈 #636). */
export default function LearningTable({ table: shown = true, versions = [], actions, views, children }: {
  /** 저장한 데이터. 이름의 해시를 여기서 찾는다 */
  versions?: { version_no: number; data_hash: string }[]
  /** 거짓이면 제목만 두고 표 자리에 children 을 보인다 */
  table?: boolean
  actions?: ReactNode; views?: ReactNode; children?: ReactNode
}) {
  const [table_no, setTable] = useState<number>()
  const [filter, setFilter] = useState<Filter>({})
  const [order, setOrder] = useState<Order>({})
  const [typed, setTyped] = useState('')
  const [page, setPage] = useState(1)
  const [grouped, setGrouped] = useState(false)
  const query = { table_no, ...filter, ...order, ...(grouped && { group: true }), page }
  const table = useQuery({
    queryKey: [...TABLE_KEY, query], placeholderData: keepPreviousData,
    queryFn: () => call<Whole>(api.GET('/ops/training/table', { params: { query } })),
  })
  const top = table.data?.table
  const [seen, setSeen] = useState<number>()
  if (top && !table.isPlaceholderData && seen !== top.table_no) { // 새 표가 올라와 바뀌면 첫 쪽부터
    setSeen(top.table_no)
    if (seen !== undefined && page !== 1) setPage(1)
  }
  // 표의 해시는 바탕과 합친 뒤의 것이라, 저장한 데이터의 것과 다르다. 이름에는 저장한 것의 해시를 쓴다
  const nameOf = ({ version_no, hash, row_count }: { version_no: number | null; hash: string; row_count: number }) =>
    dataName(version_no, version_no ? versions.find((v) => v.version_no === version_no)?.data_hash : hash, row_count)
  const pick = (more: Filter) => { setFilter({ ...filter, ...more }); setPage(1) }
  const turn = (next: Order) => { setOrder(next); setPage(1) }
  const clear = () => { setFilter({}); setOrder({}); setTyped(''); setPage(1) }
  const narrowed = Object.values({ ...filter, ...order }).some((each) => each !== undefined)
  // 점수가 없는 옛 표에는 세우기, 빈칸, 의심 줄이 없어 함께 비운다
  const turnTable = (no: number) => { setTable(no); setFilter({ ...filter, blank: undefined, doubt: undefined }); turn({}) }
  const find = (event: FormEvent) => { event.preventDefault(); pick({ q: typed.trim() || undefined }) }
  return (
    <section className="learning" aria-label="학습 데이터">
      {/* 표를 받지 못해도 만들기와 고치기는 되게 제목과 단추를 따로 둔다 */}
      <div className="sechead">
        <h2>학습 데이터{top && <> <span>{nameOf(top)}</span></>}</h2>
        <div className="acts">{actions}</div>
      </div>
      {top && (
        <p className="hint">
          라벨 1(실제로 씀) {count(top.ones)} · 라벨 0(쓴 기록 없음) {count(top.zeros)} · 연구 {count(top.study_count)}곳 · 웹에서 더함 {count(top.added_count)} · 시험셋 {count(top.exam_count)}문제(잠김)
        </p>
      )}
      {views}
      {children}
      {shown && <Loaded query={table}>
        {({ table: head, tables, features, rows, groups, total, size, summary }) => {
          if (!head) return <p>아직 올라온 표가 없습니다. 다시 학습하거나 GitLab에서 표만 올리는 작업을 돌리면 여기에 나옵니다.</p>
          const last = Math.max(1, Math.ceil((groups ? groups.total : total) / size))
          return (
            <>
              <form className="acts filters" onSubmit={find}>
                <select aria-label="종류" value={filter.kind ?? ''} onChange={(event) => pick({ kind: (event.target.value || undefined) as Filter['kind'] })}>
                  <option value="">종류 모두</option>{Object.entries(KIND).map(([key, name]) => <option key={key} value={key}>{name}</option>)}
                </select>
                <select aria-label="라벨" value={filter.label ?? ''} onChange={(event) => pick({ label: event.target.value === '' ? undefined : Number(event.target.value) as 0 | 1 })}>
                  <option value="">라벨 모두</option><option value="1">1 실제로 씀</option><option value="0">0 쓴 기록 없음</option>
                </select>
                <select aria-label="상태" value={filter.state ?? ''} onChange={(event) => pick({ state: (event.target.value || undefined) as Filter['state'] })}>
                  <option value="">상태 모두</option>{Object.entries(STATE).map(([key, name]) => <option key={key} value={key}>{name}</option>)}
                </select>
                <select aria-label="도메인" value={filter.domain ?? ''} onChange={(event) => pick({ domain: event.target.value || undefined })}>
                  <option value="">도메인 모두</option>{Object.entries(DOMAIN).map(([key, name]) => <option key={key} value={key}>{name}</option>)}
                </select>
                <select aria-label="나눔" value={filter.fold ?? ''} onChange={(event) => pick({ fold: event.target.value === '' ? undefined : Number(event.target.value) })}>
                  <option value="">나눔 모두</option>{FOLDS.map((n) => <option key={n} value={n}>{n + 1}묶음</option>)}
                </select>
                {head.tools && (
                  <select aria-label="빈칸인 피처" value={filter.blank ?? ''} onChange={(event) => pick({ blank: event.target.value || undefined })}>
                    <option value="">빈칸 상관없음</option>{features.map((each) => <option key={each.key} value={each.key}>{each.name} 빈칸</option>)}
                  </select>
                )}
                <label>공개된 달 <input type="month" aria-label="이 달부터" value={filter.since ?? ''} onChange={(event) => pick({ since: event.target.value || undefined })} /></label>
                <label>~ <input type="month" aria-label="이 달까지" value={filter.until ?? ''} onChange={(event) => pick({ until: event.target.value || undefined })} /></label>
                <input type="search" aria-label="글로 찾기" placeholder="목적 글, 쓴 것, 저장소" maxLength={100} value={typed} onChange={(event) => setTyped(event.target.value)} />
                <button type="submit" className="btn">찾기</button>
                {narrowed && <button type="button" className="btn quiet" onClick={clear}>거르기 지우기</button>}
                {tables.length > 1 && (
                  <select aria-label="자료 판" value={head.table_no} onChange={(event) => turnTable(Number(event.target.value))}>
                    {tables.map((each) => <option key={each.table_no} value={each.table_no}>{nameOf(each)} · {dateTime(each.made_at)}</option>)}
                  </select>
                )}
              </form>
              <ErrorNote error={table.error} />
              {summary && <Summary of={summary} total={total} tools={head.tools} doubt={filter.doubt} onDoubt={(doubt) => pick({ doubt })} />}
              <div className="acts views" role="group" aria-label="표의 보기">
                <button type="button" className="btn small" aria-pressed={!grouped} onClick={() => { setGrouped(false); setPage(1) }}>한 줄씩</button>
                <button type="button" className="btn small" aria-pressed={grouped} onClick={() => { setGrouped(true); turn({}) }}>목적 글별로 묶어 보기</button>
                <span className="hint">한 줄은 목적 글 하나와 후보 하나의 짝이라, 같은 목적 글이 후보 수만큼 되풀이됩니다.{groups && ` 목적 글, 종류, 쓴 것이 모두 같은 진짜 중복은 ${count(groups.repeats)}줄입니다.`}</span>
              </div>
              {total === 0 ? <p>맞는 줄이 없습니다.</p> : groups ? <Groups key={`${head.table_no} ${page} ${JSON.stringify(filter)}`} list={groups.list} table_no={head.table_no} filter={filter} /> : (
                <div className="scroll" tabIndex={0} role="group" aria-label="학습 데이터의 표. 옆으로 밀어 볼 수 있음">
                  <Rows rows={rows} features={features} tools={head.tools} order={order} onOrder={turn} busy={table.isPlaceholderData} />
                </div>
              )}
              <Pages name="학습 데이터의 쪽" page={page} last={last} says={groups ? `목적 글 ${count(groups.total)} · ${count(total)}줄` : `${count(total)}줄`} onPage={setPage} />
              <details>
                <summary>표를 읽는 법</summary>
                <p>한 줄이 후보 하나입니다. 판정 모델은 피처 {features.length}개의 값을 보고 라벨을 맞히도록 배웁니다. 값은 가르칠 때와 같은 코드로 셌고, 자기 묶음과 나중에 나온 연구는 보지 않은 값입니다. 다섯 묶음이 돌아가며 한 번씩 검증(validation)에 쓰입니다. 표는 {dateTime(head.made_at)}에 CI가 올렸습니다{head.record_only > 0 && `. 너무 흔한 것 ${count(head.record_only)}줄은 가르치지 않고 쓴 기록으로만 셉니다`}{head.left_out > 0 && `. 쓴 기록은 없지만 조건에 맞는 대안 ${count(head.left_out)}줄은 틀린 답으로 가르치지 않습니다`}.</p>
                {head.tools && <p>모델의 점수는 그 줄이 든 묶음을 빼고 같은 설정으로 가르친 모델이 매긴 확신도입니다. 라벨 0은 '안 씀'이 아니라 '쓴 기록 없음'이라, 점수가 0.8 이상인데 라벨이 0인 줄은 라벨을 다시 볼 후보입니다. 반대로 점수가 0.3 이하인데 라벨이 1인 줄도 모읍니다. 목적 글은 100자보다 짧으면 짧다고 봅니다.</p>}
              </details>
            </>
          )
        }}
      </Loaded>}
    </section>
  )
}
