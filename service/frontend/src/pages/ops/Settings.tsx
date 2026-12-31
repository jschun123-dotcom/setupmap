import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useState, type FormEvent } from 'react'
import type { ServiceSettings } from '../../api/types'
import { api, call } from '../../api/client'
import ActionButton from '../../components/ActionButton'
import ConfirmButton from '../../components/ConfirmButton'
import EmptyValue from '../../components/EmptyValue'
import Loaded, { ErrorNote } from '../../components/Loaded'

// 키와 비었을 때의 동작은 data-model 3-2. 단위가 정해지지 않은 메모리는 단위를 지어내지 않는다
const GROUPS: { title: string; empty: string; keys: [key: string, label: string][] }[] = [
  {
    title: '체험 제한값', empty: '하나라도 비면 체험 실행이 잠기고 내려받기만 됩니다.',
    keys: [['trial.max_concurrent', '동시에 띄우는 수'], ['trial.expire_seconds', '만료 시간(초)'], ['trial.cpu', 'CPU 한도'], ['trial.memory', '메모리 한도']],
  },
  {
    title: '수집 간격', empty: '비면 간격을 알려 주는 사이트만 수집하고 나머지는 못 본 곳이 됩니다.',
    keys: [['crawl.min_interval_ms', '같은 사이트에 다시 묻는 간격(밀리초)']],
  },
  {
    title: '조사와 서가', empty: '비면 범위 확인을 건너뛰지 않고, 서가의 표본 확인 칸을 숨깁니다.',
    keys: [['scope.skip_confidence', '범위 확인을 건너뛰는 확신(0~1)'], ['shelf.sample_size', '표본 확인 수']],
  },
  {
    title: '조사 엔진 관문', empty: '비면 새 엔진 판은 모두 보류됩니다.',
    keys: [['gate.engine.min_gain', '나아져야 하는 최소 차이'], ['gate.engine.missed_ask_max', '묻지 않은 실수의 상한']],
  },
  {
    title: '저절로 승격', empty: '비면 저절로 올리지 않고, 운영자가 [승격 진행]을 눌러야 합니다. 바꾸면 기다리던 판은 그때부터 다시 셉니다.',
    keys: [['ops.promote_wait_minutes', '통과한 뒤 기다리는 시간(10~60분)']],
  },
  {
    title: '판정 모델 감시', empty: '비면 실패율은 기록만 합니다.',
    keys: [['judge.watch_window_s', '보는 시간(초)'], ['judge.min_calls', '최소 호출 수'], ['judge.error_rate_max', '실패율 상한(0~1)']],
  },
  {
    title: '언어 모델', empty: '비면 조사 한 건이 쓰는 토큰에 상한이 없습니다.',
    keys: [['llm.case_token_max', '조사 한 건의 토큰 상한']],
  },
  {
    title: '에이전트', empty: '비면 호출 제한이 없고 범위 확인을 계속 기다립니다.',
    keys: [['agent.rate_limit', '호출 한도'], ['agent.scope_wait_seconds', '범위 확인을 기다리는 시간(초)']],
  },
  {
    title: '로그인 없이 쓰는 기기 토큰', empty: '쓰던 AI의 도구가 읽을 차례를 물을 때만 씁니다. 비면 200, 50, 100, 2000입니다. 0이면 멈춥니다.',
    keys: [['device.per_day', '하루에 새로 잇는 기기 수'], ['device.per_address', '한 인터넷 주소에서 하루에 새로 잇는 수'], ['device.calls_each', '기기 하나가 하루에 묻는 수'], ['device.calls_all', '모두 합쳐 하루에 묻는 수']],
  },
  {
    title: '공개 체험 계정', empty: '비면 한 번에 1건, 하루 10건입니다. 켜고 끄기와 비밀번호는 서버 명령(guest_user)으로만 바꿉니다.',
    keys: [['guest.max_running', '한 번에 도는 조사 수'], ['guest.per_day', '하루에 모두 합쳐 할 수 있는 조사 수']],
  },
]
const NUMBER = /^\d+(\.\d+)?$/
// 서버는 메모리를 단위와 함께 저장해 돌려준다(512 → 512Mi). CPU 는 500m 꼴도 받는다
const UNIT: Record<string, RegExp> = { 'trial.cpu': /^\d+(\.\d+)?m?$/, 'trial.memory': /^\d+(Mi|Gi)?$/ }
const fits = (key: string, value: string) => (UNIT[key] ?? NUMBER).test(value)

function Form({ saved }: { saved: ServiceSettings }) {
  const client = useQueryClient()
  // 고친 칸만 들고 있다. 고치지 않은 칸은 서버 값이 바뀌면 따라 바뀐다
  const [edits, setEdits] = useState<Record<string, string>>({})
  const save = useMutation({
    mutationFn: (body: ServiceSettings) => call<unknown>(api.PUT('/admin/settings', { body })),
    onSuccess: async () => {
      await Promise.all([client.invalidateQueries({ queryKey: ['settings'] }), client.invalidateQueries({ queryKey: ['health'] })])
      setEdits({})
    },
  })
  const changes = Object.fromEntries(
    Object.entries(edits).map(([key, value]) => [key, value.trim() || null] as const).filter(([key, value]) => value !== (saved[key] ?? null)),
  )
  const wrong = Object.entries(changes).some(([key, value]) => value !== null && !fits(key, value))
  const locked = save.isPending ? '저장하는 중' : wrong ? '숫자만 넣을 수 있습니다' : Object.keys(changes).length === 0 ? '바뀐 값이 없습니다' : null
  const submit = (event: FormEvent) => {
    event.preventDefault()
    if (!locked) save.mutate(changes)
  }
  return (
    <form onSubmit={submit}>
      {GROUPS.map(({ title, empty, keys }) => (
        <section className="panel" key={title} aria-label={title} style={{ marginBottom: 'var(--s-4)' }}>
          <h2 style={{ marginTop: 0 }}>{title}</h2>
          <p className="hint">{empty}</p>
          {keys.map(([key, label]) => {
            const value = edits[key] ?? saved[key] ?? ''
            const invalid = value.trim() !== '' && !fits(key, value.trim())
            return (
              <div key={key}>
                <label className="f" htmlFor={key}>{label} {!saved[key] && <EmptyValue kind="unset" />}</label>
                <input id={key} type="text" inputMode="decimal" value={value} aria-invalid={invalid || undefined}
                  onChange={(event) => setEdits({ ...edits, [key]: event.target.value })} />
              </div>
            )
          })}
        </section>
      ))}
      <ErrorNote error={save.error} />
      <div role="status">{save.isSuccess && Object.keys(changes).length === 0 && <p>저장했습니다.</p>}</div>
      <ActionButton type="submit" className="btn go" lockedReason={locked}>설정 저장</ActionButton>
    </form>
  )
}

/** 기기 토큰이 얼마나 쓰이나(이슈 #607). 토큰, 주소, 물은 글은 서버가 주지 않는다. */
function Devices() {
  const client = useQueryClient()
  const seen = useQuery({ queryKey: ['devices'], queryFn: () => call(api.GET('/ops/devices')) })
  const revoke = useMutation({
    mutationFn: (device_id: number) => call(api.DELETE('/ops/devices/{device_id}', { params: { path: { device_id } } })),
    onSettled: () => client.invalidateQueries({ queryKey: ['devices'] }),
  })
  return (
    <section className="panel" aria-label="기기 토큰의 수" style={{ marginBottom: 'var(--s-4)' }}>
      <h2 style={{ marginTop: 0 }}>기기 토큰의 수</h2>
      <Loaded query={seen}>{(now) => (
        <>
          <p>이어진 기기 {now.devices}대. 오늘 새로 이은 것 {now.made_today}대, 물은 기기 {now.used_today}대, 물은 수 {now.calls_today}번(한도 {now.limits['device.calls_all']}번).</p>
          {now.most_used.length > 0 && (
            <table className="plain" aria-label="오늘 많이 물은 기기">
              <thead><tr><th scope="col">기기 번호</th><th scope="col">오늘</th><th scope="col">모두</th><th scope="col">할 일</th></tr></thead>
              <tbody>
                {now.most_used.map((row) => (
                  <tr key={row.device_id}>
                    <th scope="row">{row.device_id}</th><td className="num">{row.used_today}</td><td className="num">{row.used_total}</td>
                    <td><ConfirmButton subject={`${row.device_id}번 기기`} warning="이 기기는 판정 모델 없이 돌게 됩니다." onConfirm={() => revoke.mutate(row.device_id)}>폐기</ConfirmButton></td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
          <ErrorNote error={revoke.error} />
        </>
      )}</Loaded>
    </section>
  )
}

export default function Settings() {
  const settings = useQuery({ queryKey: ['settings'], queryFn: () => call(api.GET('/admin/settings'))})
  return (
    <section>
      <h1>설정 값</h1>
      <Devices />
      <Loaded query={settings}>{(saved) => <Form saved={saved} />}</Loaded>
    </section>
  )
}
