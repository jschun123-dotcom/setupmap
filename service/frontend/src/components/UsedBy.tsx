import type { ShelfItem } from '../api/types'
import { webUrl } from './links'

/** 고른 근거의 수(결정 097). 글은 서버가 만든 그대로라 셋업의 고른 이유 문서, 에이전트의 답과 같다. */
export default function UsedBy({ of }: { of: ShelfItem['used_by'] }) {
  if (!of) return null
  return (
    <div className="hint used-by">
      {of.line}
      {of.nearest.length > 0 && <>. 가까운 곳: {of.nearest.map(({ name, url }, index) => {
        const to = webUrl(url)
        return <span key={url}>{index > 0 && ', '}{to ? <a href={to} target="_blank" rel="noopener noreferrer">{name}</a> : name}</span>
      })}</>}
    </div>
  )
}
