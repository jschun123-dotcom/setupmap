import { useState, type MouseEvent, type ReactNode } from 'react'
import { Link } from 'react-router'
import { BRAND } from '../brand'
import ExploreBoard, { AREAS } from './ExploreBoard'
import InYourAi, { InstallLine } from './InYourAi'
import landing from './landing.json'
import { shortName } from './map/islands'
import Tabs from './Tabs'

/**
 * 실제 실행 한 번. 2026-12-29 00:55~01:01 의 조사 기록(iss-tracker, 조사 도구 0.9.0). 영역마다의 이름과 까닭은 board.json(eval/home_run/board.py)에 있다.
 * 수는 eval/home_run/counts.json 과 같아야 한다(tests/test_home_intro.py). 고칠 때는 다른 실행의 기록으로 통째로 바꾼다.
 */
export const RUN = {
  asked: '국제우주정거장이 지금 어디에 있는지 3D 지구 위에 보여 주는 웹을 만들고 싶다.', // 기록의 첫 줄. 실제로 넣은 글에는 조건이 더 있어 화면에 함께 적는다
  found: 29, read: 24, picked: 18, unquoted: 7,
}

const FILES = [
  ['GUIDE.md', '설치 순서와 첫 작업'],
  ['AGENTS.md, CLAUDE.md', '쓰던 AI가 자동으로 읽는 안내'],
  ['PROOF.md', '선택 이유와 확인한 범위'],
  ['.env.example', '필요한 설정의 이름. 값은 비어 있음'],
  ['docker-compose.yml', '함께 띄울 것이 있을 때 쓰는 파일'],
] as const

/** 이 장의 구간. 위쪽 띠(AppShell)와 아래 띠가 함께 쓴다 */
export const SECTIONS = [['#features', '핵심 기능'], ['#how', '동작 과정'], ['#records', '탐색 기록']] as const

interface Named { name: string; reason: string }
const { counts } = landing
const runs = landing.runs as (Omit<(typeof landing.runs)[number], 'out' | 'picks' | 'lost'> & { picks: { slot: string; items: (Named & { quoted: boolean })[] }[]; lost: Named[]; out: Record<string, number> })[]
const comma = (n: number) => n.toLocaleString('ko-KR')

/** 수는 모두 landing.json(eval/home_run/landing.py 가 저장소에서 셈)에서 온다. 38,094 는 라벨 0 도 든 배운 자료의 줄 수라 '선택 기록'이라 하지 않는다 */
const NUMBERS: [number, string][] = [
  [counts.slots, '탐색 영역'], [counts.kinds, '프로젝트 유형'], [counts.places, '등록된 출처'], [counts.fields, '출처를 갖춘 분야'],
  [counts.studies, '학습한 연구'], [counts.rows, '학습 데이터 행'],
]

/** 잰 값이 없는 효과('인지부채를 줄여 줍니다', '시간 단축')는 적지 않고, 하는 일만 적는다 */
const FEATURES: [string, string][] = [
  ['무엇을 왜 골랐는지 보이는 지도', 'AI가 환경만 만들고 끝내지 않습니다. 어떤 기준으로 도구와 자료를 골랐는지를 영역마다 적어, 셋업이 왜 이렇게 되었는지 읽을 수 있습니다.'],
  ['열여덟 영역 탐색', '데이터부터 라이선스까지 영역별로 조사합니다. 영역마다 선택한 항목이나 제외한 이유가 기록되어야 조사가 끝나고, 찾지 못한 영역은 찾지 못했다고 기록합니다.'],
  ['선택·제외 근거와 원문 표시', '선택한 항목 옆에 제외한 후보와 이유를 함께 보여 줍니다. 원문을 확인하지 못한 항목은 ‘원문 미확인’으로 표시합니다.'],
  ['바로 쓰는 셋업 파일', '버전을 확인한 도구, 설치 순서, 첫 작업 예제를 작업 폴더에 만듭니다.'],
  ['대화 옆 진행 지도', 'Claude Code에서는 조사하는 동안 진행 상황이 대화 옆 패널에 표시됩니다.'],
  ['판정 모델', '후보를 읽을 순서를 제안합니다. 데이터를 보내기 전에 동의를 구하고, 동의하지 않아도 조사는 진행됩니다.'],
]

const AUDIENCE = [
  ['비전공자·입문', '“왜 설치했는지” 알고 시작', '처음 해 보는 분야에서도 도구마다 고른 이유와 쓰임을 지도와 안내 글로 함께 봅니다.'],
  ['전문가·낯선 분야', '대안과 제약을 한곳에서 확인', '다른 분야의 표준, 제약, 라이선스와 제외한 대안을 이유와 함께 보고, 읽은 원문으로 바로 갑니다.'],
] as const

/** 고른 것도 이유를 보인 것도 아닌 후보가 어디서 빠졌나(landing.json 의 out) */
const OUT: Record<string, string> = { unpicked: '비교한 뒤 제외', useless: '읽은 뒤 관련 없음으로 판단', failed: '본문을 읽지 못함', skipped: '읽지 않음', dropped: '제목과 요약에서 제외' }

function Row({ n, name, children }: { n: number; name: string; children: ReactNode }) {
  return <li><span className="no num" aria-hidden="true">{String(n).padStart(2, '0')}</span><div><h3>{name}</h3>{children}</div></li>
}

function How() {
  const lit = AREAS.filter(({ items }) => items.length > 0).length
  return (
    <section id="how" aria-labelledby="how-title">
      <div className="sec"><h2 id="how-title">동작 과정</h2><p>위 지도를 만든 실제 실행입니다. 2026년 12월 29일, Claude Code와 Sonnet 5.6, 판정 모델 없이 조사에 6분 걸렸습니다.</p></div>
      <ol className="index" aria-label="동작 과정">
        <Row n={1} name="입력"><div><blockquote>{RUN.asked}</blockquote><p className="with">함께 넣은 조건: 시간, 비용, 완료 조건 일곱</p></div></Row>
        <Row n={2} name="범위 설정"><p>{AREAS.length}개 영역을 조사해 {lit}곳에서 항목을 선택하고, {AREAS.length - lit}곳은 필요 없는 이유를 기록했습니다.</p></Row>
        <Row n={3} name="수집과 선별"><p>후보 <b className="num">{RUN.found}</b>개를 모아 <b className="num">{RUN.read}</b>개를 읽고 <b className="num">{RUN.picked}</b>개를 선택했습니다. 그중 {RUN.unquoted}개는 근거 문장을 기록하지 못해 ‘원문 미확인’으로 남았습니다.</p></Row>
        <Row n={4} name="셋업 생성">
          <p>설치할 도구는 둘입니다. <code>satellite.js 6.0.2</code> <code>globe.gl 2.46.2</code></p>
          <ul className="files">{FILES.map(([name, text]) => <li key={name}><code>{name}</code><span>{text}</span></li>)}</ul>
        </Row>
        <Row n={5} name="첫 작업 실행"><p>함께 만든 예제로 우주정거장의 93분 궤도를 계산해 평균 고도 <b className="num">423km</b>를 얻었습니다. 미리 정한 기대 범위 안입니다.</p></Row>
      </ol>
    </section>
  )
}

function Records() {
  const [at, setAt] = useState(0)
  const run = runs[at]!
  return (
    <section id="records" aria-labelledby="records-title">
      <div className="sec"><h2 id="records-title">실제 탐색 기록</h2><p>이전 버전으로 실행한 조사 4건입니다. 이름을 누르면 이유가 표시됩니다. 내용은 기록 원문 그대로이고, 기록 안의 번호만 자료 이름으로 바꿨습니다. 이전 버전은 근거 문장을 기록하지 않아 선택한 항목이 ‘원문 미확인’으로 남아 있습니다.</p></div>
      <Tabs id="record" label="탐색 기록" names={runs.map((each) => each.title)} at={at} onPick={setAt} />
      <div className="record" role="tabpanel" id="record" aria-labelledby={`record-tab-${at}`}>
        <p className="meta"><span>{run.date}</span><span>{run.model}</span><span>{Math.round(run.seconds / 60)}분</span><span>후보 {run.found} → 읽음 {run.read} → 선택 {run.picked}</span></p>
        <div className="pair" key={at}>
          <section className="won" aria-label="선택한 것">
            <h3><span className="tag-won">선택</span> {run.picked}개</h3>
            {run.picks.map(({ slot, items }, first) => (
              <section key={slot} aria-label={shortName(slot)}>
                <h4>{shortName(slot)}</h4>
                {items.map(({ name, reason, quoted }, n) => <details key={name} open={first === 0 && n === 0}><summary>{name}{!quoted && <em> 원문 미확인</em>}</summary><p>{reason}</p></details>)}
              </section>
            ))}
          </section>
          <section className="lost" aria-label="제외한 것">
            <h3><span className="tag-lost">제외</span> {run.found - run.picked}개</h3>
            <ul>{run.lost.map(({ name, reason }) => <li key={name}><b>{name}</b><p>{reason}</p></li>)}</ul>
            <dl aria-label="나머지">{Object.entries(run.out).map(([why, n]) => <div key={why}><dt>{OUT[why]}</dt><dd className="num">{n}</dd></div>)}</dl>
          </section>
        </div>
        <details className="said" key={`said-${at}`}><summary>입력한 글 보기</summary><blockquote>{run.asked}</blockquote></details>
      </div>
    </section>
  )
}

/** 로그인하지 않은 사람의 첫 화면(이슈 #614, #633, #669): 스킬 소개와 설치. 조사 자료는 부르지 않는다. */
export default function SkillIntro() {
  // 접힌 설치 순서를 펴면서 그리로 간다
  const showGuide = (event: MouseEvent) => {
    const guide = document.querySelector<HTMLDetailsElement>('#install details')
    if (!guide) return
    event.preventDefault()
    guide.open = true
    guide.querySelector('summary')?.focus()
    guide.scrollIntoView?.({ block: 'start' })
  }
  return (
    <div className="landing">
      <div className="hero">
        <section aria-label="소개">
          <h1><span className="name">{BRAND}</span> <span>만들고 싶은 것에서 셋업까지, 이유까지 보이는 지도</span></h1>
          <p className="lead">만들고 싶은 것을 적으면 처음 보는 분야라도 쓰던 AI가 필요한 방법, 데이터, 도구를 찾아 셋업을 만들고, 무엇을 왜 골랐고 뺐는지 지도로 보여 줍니다. 가진 것과 조건을 함께 적으면 더 맞게 고릅니다. 이유를 모른 채 쓰게 되는 <strong>인지부채</strong>를 줄이려고 만들었습니다.</p>
          <div className="install"><InstallLine id="ways-top" /></div>
          <ul className="fits" aria-label="지원하는 AI">
            <li><b>Claude Code</b> 플러그인</li>
            <li><b>Codex, MCP를 쓰는 다른 AI</b> 도구만</li>
          </ul>
          <p className="hint"><a href="#install" onClick={showGuide}>uv 설치와 다른 AI에 설치하는 법</a></p>
        </section>
        <ExploreBoard />
      </div>
      <dl className="numbers" aria-label="저장소에서 센 수">
        {NUMBERS.map(([n, name]) => <div key={name}><dt>{name}</dt><dd className="num">{comma(n)}</dd></div>)}
      </dl>
      <section id="features" aria-labelledby="features-title">
        <div className="sec"><h2 id="features-title">핵심 기능</h2></div>
        <ol className="index" aria-label="핵심 기능">{FEATURES.map(([name, text], n) => <Row key={name} n={n + 1} name={name}><p>{text}</p></Row>)}</ol>
        <ul className="audience" aria-label="대상 사용자">{AUDIENCE.map(([tag, title, text]) => <li key={tag}><span className="tag-lost">{tag}</span><h3>{title}</h3><p>{text}</p></li>)}</ul>
      </section>
      <How />
      <Records />
      <section id="install" aria-labelledby="install-title">
        <div className="sec"><h2 id="install-title">설치</h2><p>설치한 뒤 작업할 폴더에서 AI를 새로 열고 “동아리 회의록에서 할 일을 뽑고 싶어. 필요한 것을 찾아 줘”처럼 말합니다.</p></div>
        <div className="install"><InstallLine id="ways-end" again /></div>
        <InYourAi />
        <p className="web">설치하지 않고 이 사이트에서 조사를 맡길 수도 있습니다. 계정이 있어야 합니다. <Link className="btn go" to="/login">로그인하고 해 보기</Link></p>
      </section>
      <footer><b>{BRAND}</b><span>공개된 자료만 읽고, 어디까지 확인했는지 함께 남깁니다.</span><nav aria-label="아래 띠">{SECTIONS.map(([to, name]) => <a key={to} href={to}>{name}</a>)}</nav></footer>
    </div>
  )
}
