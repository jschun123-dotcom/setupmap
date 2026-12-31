import { useQuery } from '@tanstack/react-query'
import { api, call } from '../api/client'
import ActionButton from './ActionButton'
import { SEEN_BY_OTHERS } from './guestMode'

/** 로그인 칸 아래의 체험 계정(결정 073). 운영자가 켜 두지 않았으면 아무것도 보이지 않는다. */
export default function GuestStart({ busy, onStart }: { busy: boolean; onStart: (account: { login_id: string; password: string }) => void }) {
  const guest = useQuery({ queryKey: ['guest'], retry: false, queryFn: () => call(api.GET('/auth/guest')) })
  const { open, login_id, password } = guest.data ?? {}
  if (!open || !login_id || !password) return null
  return (
    <section className="guest" aria-label="수업용 체험 계정">
      <h3>수업용 체험 계정</h3>
      <dl>
        <div><dt>아이디</dt><dd><code>{login_id}</code></dd></div>
        <div><dt>비밀번호</dt><dd><code>{password}</code></dd></div>
      </dl>
      <p className="hint"><b>{SEEN_BY_OTHERS}.</b> 이름이나 회사 일처럼 알려지면 안 되는 것은 적지 마세요. 적은 글은 저장되고, 지우는 단추는 아직 없습니다. 발표 뒤에 넣을 예정입니다.</p>
      <ActionButton inTour className="btn" lockedReason={busy ? '로그인하는 중' : null} onClick={() => onStart({ login_id, password })}>체험 계정으로 시작</ActionButton>
    </section>
  )
}
