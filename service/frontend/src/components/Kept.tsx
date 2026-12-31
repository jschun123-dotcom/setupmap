import { useGuest } from './guestMode'

/** 무엇을 저장하고 누가 보는지(이슈 #188). 지금 코드가 하는 그대로만 적는다: 보관 기간의 값은 운영자용 API 로만 읽을 수 있어 단정하지 않고, 지우는 길은 없다. */
export default function Kept() {
  const guest = useGuest()
  return (
    <div className="kept">
      {!guest && <p className="hint">적은 글은 저장되고, 화면에서는 나만 볼 수 있습니다. 이름이나 회사 일처럼 알려지면 안 되는 것은 적지 마세요.</p>}
      <details>
        <summary>저장하는 것과 지우는 법</summary>
        <dl>
          <div><dt>저장하는 것</dt><dd>적은 글과 질문에 한 답, 조사 기록, 고른 것, 셋업</dd></div>
          <div><dt>볼 수 있는 사람</dt><dd>{guest ? '체험 계정으로 들어온 누구나 볼 수 있습니다.' : '여기서 시작한 조사는 화면에서 나만 볼 수 있습니다.'} 서비스의 저장소를 관리하는 사람도 저장된 글을 열 수 있습니다.</dd></div>
          <div><dt>쓰는 곳</dt><dd>언어 모델과 판정 모델이 적은 글을 읽습니다. 글에서 뽑은 검색어는 GitHub 같은 바깥 사이트로 나갑니다.</dd></div>
          <div><dt>두는 기간</dt><dd>두는 기간은 운영 설정에 따릅니다. 정하지 않으면 계속 둡니다. 기간이 지나도 고른 것과 조사 기록의 일부는 남습니다.</dd></div>
          <div><dt>지우려면</dt><dd>지우는 단추는 아직 없습니다. 발표 뒤에 넣을 예정입니다.</dd></div>
        </dl>
      </details>
    </div>
  )
}
