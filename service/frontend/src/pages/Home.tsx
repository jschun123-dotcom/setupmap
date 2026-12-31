import { useQuery } from '@tanstack/react-query'
import { Link } from 'react-router'
import { api, call } from '../api/client'
import CaseCard from '../components/CaseCard'
import { isExample } from '../components/examples'
import InYourAi from '../components/InYourAi'
import { Pitch, Steps } from '../components/Intro'
import Loaded from '../components/Loaded'
import SkillIntro from '../components/SkillIntro'
import { useMe } from '../components/session'
import { IdeaForm } from './cases/NewCase'

const RECENT = 3

/** 첫 화면. 로그인하지 않았으면 스킬 소개와 설치, 로그인했으면 새 조사. */
export default function Home() {
  const me = useMe().data
  return me ? <Start tour={me.tour === true} /> : <SkillIntro />
}

/** 바로 적고 시작한다. 목록을 받지 못해도 적을 수 있게 글 칸은 목록을 기다리지 않는다. */
function Start({ tour }: { tour: boolean }) {
  const cases = useQuery({ queryKey: ['cases'], queryFn: () => call(api.GET('/cases')), refetchInterval: 30_000 })
  const mine = cases.data?.filter((each) => tour || !isExample(each.case_id))
  const examples = !tour && !!cases.data?.some((each) => isExample(each.case_id))
  return (
    <>
      {tour ? (
        <section className="start" aria-label="소개">
          <Pitch />
          <Steps />
          <p><Link className="btn go" to="/login">로그인하고 시작</Link></p>
        </section>
      ) : (
        <section className="start" aria-label="새 조사">
          <IdeaForm />
          {mine?.length === 0 && <Steps />}
        </section>
      )}
      <Loaded query={cases}>
        {() => (
          <>
            {!!mine?.length && (
              <section aria-labelledby="recent">
                <div className="sechead">
                  <h2 id="recent">{tour ? '예시 조사' : '최근 조사'}</h2>
                  <Link to="/cases">모두 보기{mine.length > RECENT && ` (${mine.length})`}</Link>
                </div>
                <ul className="cases three" aria-label={tour ? '예시 조사' : '최근 조사'}>{mine.slice(0, RECENT).map((each) => <CaseCard key={each.case_id} item={each} level={3} />)}</ul>
              </section>
            )}
            {examples && <p><Link className="btn" to="/cases?show=examples">예시 보기</Link> <span className="hint">다 끝난 조사가 어떤 모습인지 미리 볼 수 있습니다.</span></p>}
          </>
        )}
      </Loaded>
      <div style={{ marginTop: 'var(--s-6)' }}><InYourAi /></div>
    </>
  )
}
