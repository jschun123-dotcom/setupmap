import { useQuery } from '@tanstack/react-query'
import type { ReactNode } from 'react'
import { Link } from 'react-router'
import { api, call } from '../../api/client'
import type { ServiceState } from '../../api/types'
import Loaded from '../../components/Loaded'
import { dateTime } from '../../components/time'
import Rolls from './Rolls'

type Pod = ServiceState['pods'][number]
type Use = ServiceState['uses'][number]

/** 쿠버네티스가 적은 까닭을 말로. 모르는 것은 그 낱말 그대로 보인다 */
const WHY: Record<string, string> = {
  ErrImagePull: '이미지를 받지 못함', ImagePullBackOff: '이미지를 받지 못해 다시 시도하는 중', ErrImageNeverPull: '서버에 이미지가 없음', InvalidImageName: '이미지 이름이 틀림',
  CrashLoopBackOff: '뜨자마자 멈추기를 되풀이함', OOMKilled: '메모리 한도를 넘어 멈춤', Error: '오류로 멈춤', CreateContainerConfigError: '설정이나 비밀값을 찾지 못함', CreateContainerError: '컨테이너를 만들지 못함',
  Unschedulable: '놓을 자리가 없음', FailedScheduling: '놓을 자리가 없음', Evicted: '서버의 자원이 모자라 내보내짐', Unhealthy: '준비나 생존 확인에 실패함', BackOff: '다시 뜨기를 미룸', Failed: '실패함', ProgressDeadlineExceeded: '정한 시간을 넘김', Unknown: '까닭을 알 수 없음', FailedMount: '볼륨을 붙이지 못함',
}
const PHASE: Record<string, string> = { Running: '도는 중', Pending: '뜨는 중', Succeeded: '마침', Failed: '실패', Terminating: '내려가는 중', Unknown: '모름' }
const ENTRY: Record<string, string> = { web: '웹', mcp: 'MCP', agent: '에이전트' }
const count = (n: number) => n.toLocaleString('ko-KR')
const why = (reason: string) => WHY[reason] ?? reason

/** 화면이 물을 때마다 서버가 '보는 중'으로 적는다. 아직 읽은 것이 없으면 자주, 있으면 10초마다 */
const useServiceState = () => useQuery({
  queryKey: ['ops', 'state'], queryFn: () => call(api.GET('/ops/state')),
  refetchInterval: ({ state }) => (state.data?.is_old ? 3_000 : 10_000),
})

function age(from: string | null, now: string | null): string {
  if (!from || !now) return '모름'
  const minutes = Math.max(0, Math.floor((Date.parse(now) - Date.parse(from)) / 60_000))
  return minutes < 60 ? `${minutes}분` : minutes < 60 * 48 ? `${Math.floor(minutes / 60)}시간` : `${Math.floor(minutes / 1440)}일`
}

const broken = ({ pods, deployments }: ServiceState) => [
  ...pods.filter((pod) => pod.trouble).map((pod) => ({ key: pod.name, name: pod.name, what: why(pod.trouble!.reason), more: [pod.images.join(', '), pod.trouble!.box && `컨테이너 ${pod.trouble!.box}`, pod.trouble!.message].filter(Boolean).join(' · ') })),
  ...deployments.filter((each) => each.stuck).map((each) => ({ key: `d-${each.name}`, name: `배포 ${each.name}`, what: '교체가 정한 시간 안에 끝나지 않음', more: why(each.stuck!) })),
]

/** 고장 난 것만 말로. 다른 운영 화면의 맨 위에도 놓는다. 고장이 없거나 모르면 아무것도 보이지 않는다 */
export function Trouble() {
  const { data } = useServiceState()
  const rows = data ? broken(data) : []
  if (!data || rows.length === 0) return null
  return (
    <div className="wall" role="alert">
      <p><b>뜨지 못한 것이 {count(rows.length)}개 있습니다.</b> {rows.map((each) => `${each.name}: ${each.what}`).join('. ')}. <Link to="/ops/service">서비스 상태</Link>에서 봅니다.{data.is_old && ' (지금 모습이 아닐 수 있습니다.)'}</p>
    </div>
  )
}

function Head({ data }: { data: ServiceState }) {
  const rows = broken(data)
  if (!data.read_at) return <p role="status">{data.why_not ?? '작업자가 읽기를 기다리는 중입니다. 몇 초 걸립니다.'}</p>
  return (
    <>
      <p role="status" className={data.is_old || data.why_not ? 'error' : 'hint'}>
        {dateTime(data.read_at)}에 읽음{data.is_old && '. 지금 모습이 아닙니다: 작업자가 새로 읽지 못하고 있습니다'}{data.why_not && `. ${data.why_not}`}
      </p>
      {rows.length === 0 ? <p>{data.is_old ? '그때 뜨지 못한 것은 없었습니다.' : '뜨지 못한 것이 없습니다.'}</p> : (
        <ul className="error" aria-label="고장 난 것">{rows.map((each) => <li key={each.key}><b>{each.name}: {each.what}</b><br /><span className="hint">{each.more}</span></li>)}</ul>
      )}
    </>
  )
}

function Table({ name, heads, children }: { name: string; heads: string[]; children: ReactNode }) {
  return (
    <section aria-label={name}>
      <h2>{name}</h2>
      <div className="scroll"><table className="plain" aria-label={name}><thead><tr>{heads.map((each) => <th key={each} scope="col">{each}</th>)}</tr></thead><tbody>{children}</tbody></table></div>
    </section>
  )
}

function podSays(pod: Pod) {
  if (pod.check) return <span className="hint">확인용(옛 판의 이미지가 있는지 보는 것)</span>
  if (pod.trouble) return <b className="down">{why(pod.trouble.reason)}</b>
  return <>{PHASE[pod.phase] ?? pod.phase}{pod.phase === 'Running' && pod.ready < pod.want && ', 아직 준비 안 됨'}</>
}

const part = (value: number | null, limit: number | null, unit: string) =>
  value === null ? '재지 못함' : `${count(value)}${unit}${limit === null ? ' (한도는 재지 못함)' : limit === 0 ? ' (한도 없음)' : ` / ${count(limit)}${unit} (${Math.round(value / limit * 100)}%)`}`

function Uses({ uses, pods }: { uses: Use[]; pods: Pod[] }) {
  // 한 Pod 에서 일부 컨테이너만 스스로 잰다. 나머지도 줄로 남겨 재지 못했다고 적는다
  const silent = pods.filter((pod) => pod.phase === 'Running' && !pod.check).flatMap((pod) => pod.boxes.filter((box) => !uses.some((use) => use.pod_name === pod.name && use.box_name === box)).map((box) => [pod.name, box] as const))
  return (
    <Table name="CPU와 메모리" heads={['Pod', '컨테이너', 'CPU (1,000 = 하나)', '메모리']}>
      {uses.map((use) => (
        <tr key={`${use.pod_name} ${use.box_name}`}><th scope="row">{use.pod_name}</th><td>{use.box_name}</td><td className="num">{part(use.cpu_milli, use.cpu_limit, '')}</td><td className="num">{part(use.mem_mib, use.mem_limit, 'MiB')}</td></tr>
      ))}
      {silent.map(([pod, box]) => <tr key={`${pod} ${box}`}><th scope="row">{pod}</th><td>{box}</td><td colSpan={2}>재지 못함</td></tr>)}
    </Table>
  )
}

function Tables({ data }: { data: ServiceState }) {
  return (
    <>
      {data.read_at && (
        <>
          <Table name="Pod" heads={['이름', '상태', '준비', '다시 뜸', '뜬 지', '이미지의 판']}>
            {data.pods.map((pod) => (
              <tr key={pod.name}><th scope="row">{pod.name}</th><td>{podSays(pod)}</td><td className="num">{pod.ready}/{pod.want}</td><td className="num">{count(pod.restarts)}</td><td className="num">{age(pod.started_at, data.read_at)}</td><td>{pod.images.join(', ')}</td></tr>
            ))}
          </Table>
          <Table name="배포" heads={['이름', '준비된 수', '교체', '이미지의 판']}>
            {data.deployments.map((each) => (
              <tr key={each.name}><th scope="row">{each.name}</th><td className="num">{each.ready}/{each.want}</td><td>{each.stuck ? <b className="down">멈춤</b> : each.moving ? `진행 중(새 판 ${each.updated}/${each.want})` : '끝남'}</td><td>{each.images.join(', ')}</td></tr>
            ))}
          </Table>
          {data.events.length === 0 ? <section aria-label="사건"><h2>사건</h2><p>최근 사건이 없습니다.</p></section> : (
            <Table name="사건" heads={['때', '무엇에', '까닭', '글', '횟수']}>
              {data.events.map((each, n) => (
                <tr key={n}><td className="num">{each.last_at ? dateTime(each.last_at) : '모름'}</td><td>{each.about}</td><td>{each.warning ? <b className="down">{why(each.reason)}</b> : each.reason}</td><td>{each.message}</td><td className="num">{count(each.count)}</td></tr>
              ))}
            </Table>
          )}
        </>
      )}
      <Uses uses={data.uses} pods={data.pods} />
      <Table name="요청" heads={['입구', '요청', '실패(5xx)', '평균', '가장 느린 것']}>
        {Object.entries(data.requests.entries).map(([key, each]) => (
          <tr key={key}><th scope="row">{ENTRY[key] ?? key}</th>{each ? <><td className="num">{count(each.count)}</td><td className="num"><b className={each.failed ? 'down' : undefined}>{count(each.failed)}</b></td><td className="num">{each.avg_s.toFixed(2)}초</td><td className="num">{each.max_s.toFixed(2)}초</td></> : <td colSpan={4}>아직 없음</td>}</tr>
        ))}
      </Table>
      <p className="hint">요청은 지금 답한 웹이 뜬 {dateTime(data.requests.since)}부터 센 것입니다. 판을 바꾸면 0부터 다시 셉니다.</p>
    </>
  )
}

/** 서비스 상태(이슈 #674). 고장 난 것을 맨 위에 말로, 그다음 무중단의 기록, 나머지는 표로. 보기만 한다 */
export default function Service() {
  const state = useServiceState()
  return (
    <section className="ops-screen">
      <h1>서비스 상태</h1>
      <Loaded query={state}>{(data) => <section className="panel" aria-label="지금"><Head data={data} /></section>}</Loaded>
      <Rolls />
      {state.data && <Tables data={state.data} />}
      <details>
        <summary>어디서 읽나</summary>
        <ul>
          <li>Pod, 배포, 사건: 이 화면이 열려 있는 동안만 웹의 작업자가 10초마다 쿠버네티스에서 읽습니다. 환경 변수와 비밀값은 옮기지 않고, 쿠버네티스가 적은 글에는 프로그램이 찍은 것이 섞일 수 있어 아는 까닭만 우리 말로 바꿔 보입니다. 글 전체는 서버에서 kubectl describe로 봅니다.</li>
          <li>CPU와 메모리: 클러스터에 재는 기능이 없어 웹의 api와 작업자가 스스로 잽니다. 판정 모델, 문, 화면 서버는 스스로 알리지 않아 '재지 못함'입니다.</li>
          <li>확인용 Pod: 되돌릴 옛 판의 이미지가 서버에 있는지 보려고 잠깐 띄웁니다. 이미지가 없으면 멈춘 채로 있다가 1분 안에 지워집니다. 고장이 아니라서 고장과 사건에 넣지 않습니다.</li>
          <li>디스크: 우리 방에는 붙여 둔 디스크가 없고, 서버 전체의 디스크는 Pod 안에서 볼 수 없어 재지 못합니다.</li>
        </ul>
      </details>
    </section>
  )
}
