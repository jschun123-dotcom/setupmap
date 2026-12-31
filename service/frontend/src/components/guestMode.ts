import { createContext, useContext } from 'react'

/** AppShell 이 채운다. true 면 여럿이 함께 쓰는 공개 체험 계정(결정 073). 막는 일은 서버(auth/guest.py)가 하고, 여기서는 까닭을 보인다. */
export const GuestContext = createContext(false)

export const useGuest = () => useContext(GuestContext)

export const SEEN_BY_OTHERS = '적은 내용은 다른 사람도 볼 수 있습니다'

export const GUEST_WHY = {
  trial: '체험 계정에서는 셋업을 띄울 수 없습니다. 함께 쓰는 서버의 자원을 아끼려고 막아 두었습니다. 내려받기는 됩니다',
  token: '체험 계정에서는 토큰을 만들 수 없습니다. 로그인 화면을 본 누구나 쓸 수 있게 되기 때문입니다',
  consent: '체험 계정의 답은 학습에 쓰지 않습니다. 여러 사람의 답이 섞여 있기 때문입니다',
  gloss: '체험 계정에서는 옛 조사의 풀이를 만들 수 없습니다. 함께 쓰는 언어 모델을 아끼려고 막아 두었습니다. 새 조사의 풀이는 저절로 채워집니다',
  reason: '체험 계정에서는 고른 이유를 고칠 수 없습니다. 적은 글이 함께 쓰는 다른 사람에게 보이기 때문입니다',
  card: '체험 계정에서는 내 도구를 고칠 수 없습니다. 함께 쓰는 다른 사람의 셋업까지 바뀌기 때문입니다',
}
