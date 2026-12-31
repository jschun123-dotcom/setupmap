import { useQuery } from '@tanstack/react-query'
import { api, call } from '../../api/client'
import type { Rolls as Whole } from '../../api/types'
import Loaded from '../../components/Loaded'
import { dateTime } from '../../components/time'

const count = (n: number) => n.toLocaleString('ko-KR')
const TARGET = { web: '웹', judge: '판정 모델' } as const
type Roll = Whole['rolls'][number]

/** 41초, 3분 5초, 2시간 10분 */
function long(seconds: number): string {
  const [h, m, s] = [Math.floor(seconds / 3600), Math.floor(seconds / 60) % 60, seconds % 60]
  return h ? `${h}시간${m ? ` ${m}분` : ''}` : m ? `${m}분${s ? ` ${s}초` : ''}` : `${s}초`
}

function did({ kind, result }: Roll): string {
  if (result === 'restored') return '배포 실패, 앞 판으로 저절로 되돌림'
  if (result === 'failed') return kind === 'rollback' ? '되돌리지 못함' : '배포 실패'
  return kind === 'rollback' ? '되돌리기' : '배포'
}

function cases({ cases: got }: Roll): string {
  if (!got) return '재지 않음'
  return [got.went_on && `${count(got.went_on)}건 이어짐${got.finished ? `(마침 ${count(got.finished)})` : ''}`, got.stuck && `${count(got.stuck)}건 멈춤`,
    got.unsure && `${count(got.unsure)}건 확인 못 함`].filter(Boolean).join(', ') || '도는 조사 없음'
}

function Uptime({ of }: { of: Whole['uptime'] }) {
  if (!of) return <p>아직 이어서 잰 것이 없습니다.</p>
  return (
    <p role="status">
      {dateTime(of.since)}부터 {count(of.total)}번 불러 <b className={of.failed ? 'down' : undefined}>실패 {count(of.failed)}</b>, 1초를 넘긴 것 {count(of.over_1s)}. 그 사이 교체 {count(of.rolls)}번.
      {' '}재지 못한 시간 {of.gap_s ? long(of.gap_s) : '없음'}.
      {of.last_failed_at && <> 마지막 실패 {dateTime(of.last_failed_at)}.</>}
    </p>
  )
}

/** 무중단의 증거(이슈 #662): 이어서 잰 가용률 한 줄과, 교체마다 부른 수와 실패 수. */
export default function Rolls() {
  const rolls = useQuery({ queryKey: ['ops', 'rolls'], queryFn: () => call(api.GET('/ops/rolls')), refetchInterval: 30_000 })
  return (
    <section aria-label="교체의 기록">
      <h2>교체의 기록</h2>
      <Loaded query={rolls}>
        {({ rolls: rows, uptime }) => (
          <>
            <Uptime of={uptime} />
            {rows.length === 0 ? <p>아직 기록된 교체가 없습니다.</p> : (
              <div className="scroll">
                <table className="plain" aria-label="교체마다 잰 값">
                  <thead><tr>{['때', '무엇', '앞 → 뒤', '한 일', '부른 수', '실패', '1초 넘음', '되돌린 시간', '도는 중이던 조사'].map((name) => <th key={name} scope="col">{name}</th>)}</tr></thead>
                  <tbody>{rows.map((row) => (
                    <tr key={row.key}>
                      <td className="num">{dateTime(row.began_at)}</td>
                      <td>{TARGET[row.target]}</td>
                      <th scope="row" className="num">{row.before_label ?? '없음'} → {row.after_label ?? '없음'}</th>
                      <td>{did(row)}</td>
                      {row.total === null ? <td colSpan={3}>재지 못함</td> : <>
                        <td className="num">{count(row.total)}</td>
                        <td className="num"><b className={row.failed ? 'down' : undefined}>{count(row.failed ?? 0)}</b></td>
                        <td className="num">{count(row.over_1s ?? 0)}</td>
                      </>}
                      <td className="num">{row.back_s === null ? '' : long(row.back_s)}</td>
                      <td>{cases(row)}</td>
                    </tr>
                  ))}</tbody>
                </table>
              </div>
            )}
            <details>
              <summary>어떻게 재나</summary>
              <ul>
                <li>교체: 판을 바꾸는 동안 배포 작업이 사용자와 같은 주소로 화면, /health, API의 GET과 POST를 1초에 하나씩 부릅니다. 하나라도 실패하면 앞 판으로 되돌립니다. 1초를 넘긴 것은 느린 것이고 실패로 세지 않습니다.</li>
                <li>판정 모델의 교체: 웹의 작업자가 교체하는 동안 1초마다 모델의 /health를 물은 수입니다. 물은 적이 없는 교체는 재지 못함으로 적습니다.</li>
                <li>되돌린 시간: 앞 판이 답할 때까지입니다. 판정 모델은 화면에서 누른 때부터, 웹은 되돌리는 작업이 시작된 때부터 잽니다(누르고 작업을 기다린 시간은 들지 않습니다).</li>
                <li>도는 중이던 조사: 교체 바로 앞 2분 안에 기록이 있던 조사입니다. 교체가 끝나고 10분 안에 다시 기록이 있으면 이어진 것(그 10분 안에 끝까지 갔으면 마침), 없고 아직 조사 중이면 멈춘 것으로 셉니다. 나머지(교체하는 사이나 10분 뒤에 마쳤거나, 아직 10분이 지나지 않은 것)는 확인 못 함으로 적습니다.</li>
                <li>이어서 재기: 웹의 작업자가 30초마다 한 번 부릅니다. 웹이 통째로 멈추면 재는 것도 함께 멈추므로, 재지 못한 시간을 따로 적습니다.</li>
              </ul>
            </details>
          </>
        )}
      </Loaded>
    </section>
  )
}
