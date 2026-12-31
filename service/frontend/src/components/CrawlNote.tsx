import { Link } from 'react-router'
import { useHealth, useMe } from './session'

/** 사이트를 여는 간격이 비어 있으면 조사를 시작하기 전에 알린다. 정하는 사람은 운영자다. */
export default function CrawlNote() {
  const me = useMe().data
  const ready = useHealth().data?.crawl?.ready
  if (ready !== false || !me || me.tour) return null
  return (
    <p className="hold" role="note">
      {me.user_role === 'operator'
        ? <><b>사이트를 여는 간격이 비어 있습니다.</b> 지금 시작하면 대부분 못 본 곳으로 남습니다. <Link to="/ops/settings">설정 값에서 간격을 정해 주세요</Link></>
        : <><b>지금은 사이트를 열 수 없습니다.</b> 시작하면 대부분 못 본 곳으로 남습니다. 운영자가 설정을 마치면 열립니다.</>}
    </p>
  )
}
