import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import type { KnownItems } from '../api/types'
import { api, call } from '../api/client'
import ActionButton from './ActionButton'
import { caseKey, isRunning } from './cases'
import { ErrorNote } from './Loaded'

type Item = KnownItems['items'][number]

/** 자리를 찾아본 것과 그 이름을 찾아본 것은 다르다. looked 가 없으면 옛 서버의 답이라 찾아봤다고만 적는다. */
const LOOKED = {
  found: '이름이 같은 것이 나왔지만 아직 열어 보지 않음',
  limited: '사이트 제한에 걸려 이 이름으로는 못 찾음',
  by_name: '이 이름으로 찾아봤지만 같은 이름이 없음',
  by_place: '이 자리에서 다른 말로만 찾아봄. 이 이름으로는 아직 찾지 않음',
}

/** 이 이름으로 아직 찾지 못해 확인을 맡길 수 있는 것 */
const canCheck = (item: Item) => item.state === 'unchecked' || item.looked === 'by_place' || item.looked === 'limited'

function State({ item, label }: { item: Item; label: string }) {
  if (item.state === 'opened') return <>이름이 같은 쪽을 열어 봄 {item.page_url && <a href={item.page_url} target="_blank" rel="noreferrer" aria-label={`${item.name} 열어 본 쪽`}>보기</a>}</>
  if (item.state === 'searched') return <>{item.looked ? LOOKED[item.looked] : '찾아봄. 열어 본 쪽은 없음'}{item.limited_why && <div className="hint">{item.limited_why}</div>}</>
  if (item.state === 'queued') return <>확인할 차례를 기다림</>
  return <span className="b b-mem">{label}</span>
}

function Similar({ item }: { item: Item }) {
  if (!item.similar?.length) return null
  return (
    <ul className="hint" aria-label={`${item.name}와 이름이 같거나 비슷한 것`} style={{ margin: 'var(--s-2) 0 0', paddingLeft: 'var(--s-4)' }}>
      {item.similar.map(({ name, url, official, same_name }) => (
        <li key={url}>{official ? '확인해 둔 공식 사이트' : '찾다가 나온 것'}, {same_name ? '이름이 같음' : '이름이 비슷함(같은 것인지는 모름)'}: <a href={url} target="_blank" rel="noreferrer">{name}</a></li>
      ))}
    </ul>
  )
}

/** 모델이 아는 것으로 채운 항목(결정 063). 후보가 아니라서 고르거나 셋업에 넣을 수 없고, [이것도 확인]을 누르면 조사로 넘어간다. */
export default function Known({ id, status }: { id: number; status: string | undefined }) {
  const client = useQueryClient()
  const running = isRunning(status)
  const known = useQuery({
    queryKey: [...caseKey(id), 'known', status], retry: false, refetchInterval: running ? 10_000 : false,
    queryFn: () => call(api.GET('/cases/{case_id}/known', { params: { path: { case_id: id } } })),
  })
  const check = useMutation({
    mutationFn: (known_nos: number[]) => call(api.POST('/cases/{case_id}/known/check', { params: { path: { case_id: id } }, body: { known_nos } })),
    onSettled: () => client.invalidateQueries({ queryKey: caseKey(id) }),
  })
  if (known.error) return <ErrorNote error={known.error} />
  if (!known.data?.items.length) return null
  const { items, label } = known.data
  const left = items.filter(canCheck).map((item) => item.known_no)
  const locked = check.isPending ? '보내는 중' : ['shelf', 'selected', 'setup'].includes(status ?? '') ? null : '조사가 끝난 뒤에 누를 수 있습니다'
  return (
    <section aria-label="모델이 아는 것">
      <h2>모델이 아는 것 {items.length}</h2>
      <p className="hint">찾아보기 전에 언어 모델이 적은 것입니다. 확인하지 않은 것은 {left.length}개이고, 고르거나 셋업에 넣을 수 없습니다. 확인을 맡기면 추가 조사가 시작됩니다.</p>
      <div className="scroll">
        <table className="plain stack">
          <thead><tr><th scope="col">자리</th><th scope="col">항목</th><th scope="col">나눈 까닭</th><th scope="col">상태</th></tr></thead>
          <tbody>
            {items.map((item) => (
              <tr key={item.known_no}>
                <td>{item.slot}</td>
                <td><b>{item.name}</b><div className="hint">{item.note}</div></td>
                <td data-label="나눈 까닭">{item.needs_check ? '확인 필요' : '잘 알려진 것'}<div className="hint">{item.why}</div></td>
                <td data-label="상태">
                  <State item={item} label={label} />
                  <Similar item={item} />
                  {canCheck(item) && <div style={{ marginTop: 'var(--s-2)' }}><ActionButton className="btn small" needsEngine aria-label={`${item.name} 이것도 확인`} lockedReason={locked} onClick={() => check.mutate([item.known_no])}>이것도 확인</ActionButton></div>}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <ErrorNote error={check.error} />
      {left.length > 1 && <div className="acts" style={{ marginTop: 'var(--s-3)' }}><ActionButton className="btn" needsEngine lockedReason={locked} onClick={() => check.mutate(left)}>확인 안 한 것 모두 확인</ActionButton></div>}
    </section>
  )
}
