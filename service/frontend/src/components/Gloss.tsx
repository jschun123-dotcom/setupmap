import { useMutation, useQueryClient } from '@tanstack/react-query'
import { useEffect, useRef } from 'react'
import { api, call } from '../api/client'
import type { Shelf } from '../api/types'
import ActionButton from './ActionButton'
import { GUEST_WHY, useGuest } from './guestMode'
import { ErrorNote } from './Loaded'
import { shelfKey } from './shelf'
import { ONLY_LOOK, useTour } from './tourMode'

/** 영어 이름 바로 밑의 우리말 한 줄. 없으면 원문만 보인다. */
export function Gloss({ text }: { text: string | null | undefined }) {
  return text ? <span className="gloss">{text}</span> : null
}

/** 저절로 만든 풀이라는 표시(화면에 한 번)와 채우는 중이라는 알림. 옛 조사에는 [우리말로 보기]가 있다. 서버는 한 번에 한 묶음만 만들어 남은 수가 0 이 될 때까지 부른다. */
export default function GlossBar({ id, shelf }: { id: number; shelf: Shelf }) {
  const client = useQueryClient()
  const tour = useTour()
  const guest = useGuest()
  const stop = useRef(false)
  useEffect(() => () => { stop.current = true }, []) // 화면을 떠나면 더 부르지 않는다
  const make = useMutation({
    mutationFn: async () => {
      stop.current = false
      for (let left = 1; left > 0 && !stop.current;) {
        ({ left } = await call(api.POST('/cases/{case_id}/gloss', { params: { path: { case_id: id } } })))
        await client.invalidateQueries({ queryKey: shelfKey(id) })
      }
    },
  })
  const left = shelf.gloss_left ?? 0
  const some = shelf.items?.some((item) => item.gloss)
  if (!some && left === 0) return null
  return (
    <div className="gloss-bar">
      {some && <span className="hint">이름 밑의 작은 우리말은 저절로 만든 풀이라 틀릴 수 있습니다. 찾을 때는 원래 이름을 쓰세요.</span>}
      {shelf.gloss_filling ? <span className="hint" role="status">나머지 이름의 우리말 풀이를 채우는 중입니다. 기다리지 않고 써도 됩니다.</span> : make.isPending
        ? <><span role="status">우리말 풀이를 만드는 중, 남은 이름 {left}개</span> <button type="button" className="btn small" onClick={() => { stop.current = true }}>그만</button></>
        : left > 0 && <><ActionButton className="btn small" lockedReason={tour ? ONLY_LOOK : guest ? GUEST_WHY.gloss : null} onClick={() => make.mutate()}>우리말로 보기</ActionButton> <span className="hint">풀이가 없는 영어 이름 {left}개</span></>}
      <ErrorNote error={make.error} />
    </div>
  )
}
