import { useMutation, useQueryClient } from '@tanstack/react-query'
import { useState } from 'react'
import type { CaseLevel, Level, Shelf, ShelfItem } from '../api/types'
import { api, call } from '../api/client'
import ActionButton from './ActionButton'
import { caseKey } from './cases'
import { ErrorNote } from './Loaded'
import { ONLY_LOOK, useTour } from './tourMode'

/** 어느 정도로 만들지(결정 078). 무엇을 빼지 않고 고르는 차례만 바꾼다. */
export const LEVELS: { level: Level; name: string; hint: string; order: string }[] = [
  { level: 'light', name: '체험·발표용', hint: '쉽고 바로 써 볼 수 있는 것을 먼저 보여 드립니다. 설치가 가볍고 가입이나 결제가 필요 없는 것', order: '쉽고 바로 써 볼 수 있는 것부터 정렬했습니다.' },
  { level: 'service', name: '실제 서비스용', hint: '꾸준히 관리되는 것을 먼저 보여 드립니다. 최근에도 업데이트되고 라이선스가 분명한 것', order: '꾸준히 관리되는 것부터 정렬했습니다.' },
  { level: 'expert', name: '전문가·연구용', hint: '정확도가 높은 것을 먼저 보여 드립니다. 어렵거나 설치 용량이 클 수 있습니다', order: '정확도가 높은 것부터 정렬했습니다. 어려운 것도 앞에 올 수 있습니다.' },
]
export const levelText = (level: Level) => LEVELS.find((each) => each.level === level)!.name

/** 셋 가운데 하나. 미리 눌러 두지 않고, 모르는 사람에게 '모르면 이것'만 알린다. */
export function LevelChoice({ name, value, onChange, disabled }: { name: string; value: Level | undefined; onChange: (level: Level) => void; disabled?: boolean }) {
  return (
    <div className="level-choice">
      {LEVELS.map(({ level, name: text, hint }) => (
        <label key={level}>
          <input type="radio" name={name} checked={value === level} disabled={disabled} onChange={() => onChange(level)} /> <b>{text}</b>
          {level === 'light' && <> <span className="stt">모르면 이것</span></>}
          <span className="hint">{hint}</span>
        </label>
      ))}
    </div>
  )
}

function useSetLevel(id: number, done: () => void) {
  const client = useQueryClient()
  return useMutation({
    mutationFn: (level: Level) => call(api.PUT('/cases/{case_id}/level', { params: { path: { case_id: id } }, body: { level } })),
    // caseKey 는 범위안과 서가를 모두 포함한다
    onSuccess: async () => {
      await client.invalidateQueries({ queryKey: caseKey(id) })
      done()
    },
  })
}

/** 범위안의 '내 구상'에 보이는 수준. 고르지 않았으면 짐작으로 보이고, 누르면 바꾼다. */
export function LevelInput({ id, level, lockedReason }: { id: number; level: CaseLevel; lockedReason: string | null }) {
  const [open, setOpen] = useState(false)
  const set = useSetLevel(id, () => setOpen(false))
  if (!level) return null
  const guess = level.source === 'guess'
  return (
    <div>
      <dt className="hint">어느 정도로</dt>
      <dd style={{ margin: '0 0 var(--s-2)' }}>
        {lockedReason ? <span>{levelText(level.level)}{guess && ' (짐작)'}</span> : (
          <>
            <button type="button" className={guess ? 'guess' : 'btn quiet'} aria-expanded={open} aria-label={`어느 정도로 고치기: ${levelText(level.level)}`} onClick={() => setOpen(!open)}>{levelText(level.level)}</button>{' '}
            <span className="hint" role="status">{set.isPending ? '볼 곳을 다시 고르는 중입니다. 1분 남짓 걸릴 수 있습니다.' : `${guess ? '고르지 않아 짐작함. ' : ''}바꾸면 볼 곳을 다시 고릅니다`}</span>
            {open && <LevelChoice name="level-input" value={level.level} disabled={set.isPending} onChange={(next) => set.mutate(next)} />}
          </>
        )}
        <ErrorNote error={set.error} />
      </dd>
    </div>
  )
}

/** 서가 맨 위: 무엇을 앞에 놓았나와 [수준 바꾸기]. 묻기 전의 조사에는 [수준 정하기]. */
export default function LevelBar({ id, shelf }: { id: number; shelf: Shelf }) {
  const tour = useTour()
  const [open, setOpen] = useState(false)
  const set = useSetLevel(id, () => setOpen(false))
  if (shelf.bundle_version === undefined) return null
  const now = shelf.level
  const back = shelf.items?.filter((item) => item.put_back).length ?? 0
  const about = now && LEVELS.find((each) => each.level === now.level)!
  return (
    <section className="level-bar" aria-label="사용 난이도의 차례">
      <b>{about ? about.name : '수준을 정하지 않은 조사'}</b>
      <span className="hint">{about ? `${about.order}${back > 0 ? ` 뒤로 미룬 것 ${back}개, 뺀 것 없음` : ''}` : '예전 차례 그대로 보입니다.'}</span>
      <ActionButton className="btn small" aria-expanded={open} lockedReason={tour ? ONLY_LOOK : null} onClick={() => setOpen(!open)}>{now ? '수준 바꾸기' : '수준 정하기'}</ActionButton>
      {shelf.load_filling && <span className="hint" role="status">사용 난이도를 확인하는 중입니다. 끝날 때까지 차례가 바뀔 수 있습니다.</span>}
      {open && (
        <div className="open">
          <LevelChoice name="level-bar" value={now?.level} disabled={set.isPending} onChange={(next) => set.mutate(next)} />
          <p className="hint">정해도 다시 조사하지 않습니다. 이미 찾은 것의 차례만 바뀝니다.</p>
        </div>
      )}
      <ErrorNote error={set.error} />
    </section>
  )
}

const size = (mb: number) => (mb >= 1000 ? `${(mb / 1000).toFixed(1)}GB` : `${mb}MB`)
const NEED = { needed: '꼭 필요', none: '필요 없음' }

/** 후보의 사용 난이도 한 줄. 아는 만큼만 적고 나머지는 '모름'. 수준에 걸린 것은 ▲. */
export function Load({ load }: { load: ShelfItem['load'] }) {
  if (!load) return null
  const { size_mb, part_count, gpu, access_need, over } = load
  if (size_mb === null && part_count === null && gpu === null && access_need === null) return <div className="load"><span className="unknown">사용 난이도 모름</span></div>
  const cells: [key: string, text: string, known: boolean][] = [
    ['size', size_mb === null ? '크기 모름' : `${part_count === null ? '내려받기' : '설치'} ${size(size_mb)}`, size_mb !== null],
    ['gpu', `그래픽카드 ${gpu ? NEED[gpu] : '모름'}`, gpu !== null],
    ['parts', part_count === null ? '함께 까는 부품 모름' : `함께 까는 부품 ${part_count}개`, part_count !== null],
    ['access', `가입과 돈 ${access_need === 'needed' ? '필요' : access_need ? NEED.none : '모름'}`, access_need !== null],
  ]
  return (
    <div className="load">
      {cells.map(([key, text, known]) => {
        const hit = over.some((each) => each === key)
        return <span key={key} className={hit ? 'over' : known ? undefined : 'unknown'}>{hit && <span aria-hidden="true">▲ </span>}{text}</span>
      })}
    </div>
  )
}
