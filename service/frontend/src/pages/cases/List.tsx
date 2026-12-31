import { useQuery } from '@tanstack/react-query'
import type { ReactNode } from 'react'
import { Link, useSearchParams } from 'react-router'
import { api, call } from '../../api/client'
import CaseCard from '../../components/CaseCard'
import { isRunning } from '../../components/cases'
import type { CaseSummary } from '../../components/caseWords'
import CrawlNote from '../../components/CrawlNote'
import EmptyValue from '../../components/EmptyValue'
import { isExample, readTitle } from '../../components/examples'
import Loaded from '../../components/Loaded'
import { useHealth, useMe } from '../../components/session'
import { shortVersion } from '../../components/version'

function Metric({ name, children }: { name: string; children: ReactNode }) {
  return <div><div className="k">{name}</div><div className="v" data-testid={name}>{children}</div></div>
}

/** 내 건의 합. 서버가 수를 주지 않은 건이 섞이면 0 으로 치지 않고 자료 없음으로 둔다(FR-104). */
function total(cases: CaseSummary[], read: (rail: NonNullable<CaseSummary['rail']>) => number | undefined): ReactNode {
  const values = cases.map((each) => (each.rail ? read(each.rail) : undefined))
  return values.some((value) => value === undefined) ? <EmptyValue kind="unset" /> : values.reduce<number>((sum, value) => sum + value!, 0)
}

/** 숫자 지표 줄(IMPL 7-3). 운영자에게만 보인다. 값은 서버가 준 내 조사 건에서만 센다. */
function Metrics({ rows }: { rows: CaseSummary[] }) {
  const health = useHealth()
  const approvals = useQuery({ queryKey: ['ops', 'approvals'], queryFn: () => call(api.GET('/ops/approvals')) })
  const version = health.data?.engine?.version_label
  return (
    <section className="tally metrics" aria-label="한눈에">
      <Metric name="찾는 중인 조사">{rows.filter((each) => isRunning(each.status)).length}</Metric>
      <Metric name="탐색 범위 확인을 기다림">{rows.filter((each) => each.blocked_gates?.includes('G1')).length}</Metric>
      <Metric name="열지 못한 곳">{total(rows, (rail) => rail.research?.unseen)}</Metric>
      <Metric name="어디서 봤는지 모르는 것">{total(rows, (rail) => rail.shelf?.no_evidence)}</Metric>
      <Metric name="검사를 통과 못 한 부품">{total(rows, (rail) => rail.setup?.scan_failed)}</Metric>
      <Metric name="지금 쓰는 조사 엔진">{version ? <span className="label">{shortVersion(version)}</span> : <EmptyValue kind="unset" />}</Metric>
      <Metric name="내 승인을 기다림">{approvals.data ? <Link to="/ops/approvals">{approvals.data.filter((each) => each.status === 'pending').length}</Link> : <EmptyValue kind="unset" />}</Metric>
    </section>
  )
}

/** 내 조사. 조사마다 카드 하나. 예시는 따로 눌러 볼 때만 보이고, 둘러보기에서는 예시가 곧 보여 줄 조사다. */
export default function List() {
  const me = useMe().data
  const tour = me?.tour === true
  const wantExamples = useSearchParams()[0].get('show') === 'examples'
  const cases = useQuery({ queryKey: ['cases'], queryFn: () => call(api.GET('/cases')), refetchInterval: 30_000 })
  return (
    <Loaded query={cases}>
      {(all) => {
        const examples = all.filter((each) => isExample(each.case_id))
        const showing = tour || (wantExamples && examples.length > 0)
        const rows = showing ? examples : all.filter((each) => !isExample(each.case_id))
        return (
          <>
            <div className="sechead">
              <h1>{showing ? '예시 조사' : '내 조사'}</h1>
              {tour ? null : showing ? <Link to="/cases">내 조사 보기</Link> : <Link className="btn go" to="/">새 조사</Link>}
            </div>
            {showing && <p className="hint">단계마다 어떤 모습인지 보여 주려고 넣어 둔 조사입니다.</p>}
            {!showing && <CrawlNote />}
            {me?.user_role === 'operator' && !showing && <Metrics rows={rows} />}
            {rows.some((each) => readTitle(each.title).practice) && <p className="hold" role="note"><b>지금은 준비 중인 답입니다.</b> 언어 모델이 붙기 전에 맡긴 조사는 AI가 적는 글이 연습용입니다.</p>}
            {rows.length > 0
              ? <ul className="cases" aria-label="조사 목록">{rows.map((each) => <CaseCard key={each.case_id} item={each} />)}</ul>
              : <p>아직 맡긴 조사가 없습니다. <Link to="/">만들고 싶은 것을 적어 시작해 보세요.</Link></p>}
            {!showing && examples.length > 0 && <p><Link className="btn" to="/cases?show=examples">예시 보기</Link></p>}
          </>
        )
      }}
    </Loaded>
  )
}
