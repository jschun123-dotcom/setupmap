/**
 * 특허를 사람이 직접 찾아보는 길(결정 077). 우리 서버는 두 곳에 요청을 보내지 않는다.
 * 늘 첫 화면 주소만 쓴다: Google 도움말에 검색어를 담는 주소의 꼴이 없고, 그래서 이 조사의 낱말도 넘어가지 않는다.
 */
const PLACES = [
  { name: 'Google Patents', url: 'https://patents.google.com/', note: '가입 없이 볼 수 있음' },
  { name: '키워트', url: 'https://www.keywert.com/', note: '가입이 필요함' },
]

export default function PatentLinks() {
  return (
    <section aria-label="특허 직접 찾아보기">
      <h3>특허 직접 찾아보기</h3>
      <p>
        {PLACES.map(({ name, url, note }, index) => (
          <span key={url}>{index > 0 && ' · '}<a href={url} target="_blank" rel="noopener noreferrer">{name}</a> <span className="hint">{note}</span></span>
        ))}
      </p>
      <p className="hint">새 창으로 첫 화면이 열립니다. 이 조사의 내용은 넘어가지 않지만, 그곳에서 넣은 검색어는 그 회사로 갑니다. 구상 전체 대신 짧은 낱말만 넣어 주세요.</p>
    </section>
  )
}
