import { useLayoutEffect, useState } from 'react'

type Look = 'dark' | 'light'
const KEY = 'fogmap.look'

/** 첫 화면의 글씨 크기를 골라 보는 주소 옵션(이슈 #669): /?size=1(작게), 2(기본), 3(더 크게). 사람이 하나로 정할 때까지만 둔다. 다른 화면에는 걸리지 않는다 */
const size = () => new URLSearchParams(window.location.search).get('size') ?? ''

/** 고른 적이 없으면 라이트 모드(화이트와 네이비, 이슈 #690). 저장이 막힌 브라우저에서도 화면은 열린다 */
function kept(): Look {
  try {
    return localStorage.getItem(KEY) === 'dark' ? 'dark' : 'light'
  } catch {
    return 'light'
  }
}

export function applyLook(look: Look = kept(), preview = false) {
  const { dataset } = document.documentElement
  dataset.look = look
  if (preview && ['1', '3'].includes(size())) dataset.size = size()
  else delete dataset.size
}

/** 라이트 모드와 다크 모드를 오가는 단추. 이 브라우저에만 남는다. preview: 글씨 크기 옵션을 보일 화면인가 */
export default function LookButton({ preview = false }: { preview?: boolean }) {
  const [look, setLook] = useState(kept)
  useLayoutEffect(() => applyLook(look, preview), [look, preview])
  const next: Look = look === 'dark' ? 'light' : 'dark'
  const change = () => {
    setLook(next)
    try {
      localStorage.setItem(KEY, next)
    } catch { /* 이번에만 바뀐다 */ }
  }
  return <button type="button" className="btn small quiet" onClick={change}>{next === 'light' ? '라이트 모드' : '다크 모드'}</button>
}
