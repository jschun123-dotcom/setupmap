import { keepPreviousData, useQuery } from '@tanstack/react-query'
import { useEffect, useState } from 'react'
import { api, call } from '../api/client'
import type { ProjectType } from '../api/types'

/** 만들려는 것의 종류 열. 이름은 DB 의 project_type 과 같다(결정 099, 134). */
export const TYPES: { type: ProjectType; name: string }[] = [
  { type: 'web', name: '웹 서비스' }, { type: 'desktop', name: '설치형 프로그램' }, { type: 'mobile', name: '휴대전화 앱' },
  { type: 'library', name: '라이브러리' }, { type: 'research', name: '연구 코드' }, { type: 'data', name: '자료 처리' },
  { type: 'cli', name: 'CLI 도구' }, { type: 'plugin', name: '플러그인·MCP' }, { type: 'server', name: '서버와 API' }, { type: 'notebook', name: '분석 노트북' },
]
const WAIT_MS = 400
type Text = { want?: string; situation?: string; outcome?: string }

/** 적는 글에서 짐작한 종류. 사람이 고른 뒤(stop)에는 묻지 않는다. 배포하는 동안의 옛 서버처럼 답을 못 받으면 비워 둔다. */
export function useGuess({ want, situation, outcome }: Text, stop: boolean): ProjectType[] {
  const now = JSON.stringify({ want, situation, outcome })
  const [text, setText] = useState(now)
  useEffect(() => {
    const timer = setTimeout(() => setText(now), WAIT_MS)
    return () => clearTimeout(timer)
  }, [now])
  const empty = !(want || situation || outcome)
  const guess = useQuery({
    queryKey: ['guess-types', text], enabled: !stop && !empty && text !== '{}', retry: false, staleTime: Infinity, placeholderData: keepPreviousData,
    queryFn: () => call(api.POST('/project-types/guess', { body: JSON.parse(text) as Text })),
  })
  return empty || guess.isError ? [] : guess.data?.types ?? []
}

/** 첫 화면의 물음(결정 110). 짐작을 미리 골라 두고, 다른 것을 누르면 바뀌고, 고른 것을 다시 누르면 비운다. picked 가 없으면 아직 손대지 않은 것. */
export function TypeAsk({ guess, picked, onPick }: { guess: ProjectType[]; picked: ProjectType[] | undefined; onPick: (types: ProjectType[]) => void }) {
  const chosen = picked ?? guess
  return (
    <fieldset className="level-ask">
      <legend>무엇에 가까운가요?</legend>
      <p className="hint">
        <span role="status">{picked ? (picked.length ? '직접 선택했습니다.' : '비워 두었습니다.') : guess.length ? '적어 주신 내용에 맞춰 미리 선택했습니다. 다르면 눌러서 바꿔 주세요.' : '적어 주신 내용에서 알 수 있으면 미리 선택합니다. 비워 두어도 됩니다.'}</span>
        {' '}플러그인·MCP나 CLI 도구를 선택하면 연결할 프로그램, 연결 방법처럼 그 종류에 필요한 항목도 함께 찾습니다. 플러그인·MCP에는 확장 프로그램과 스킬도 포함됩니다.
      </p>
      <div className="acts">
        {TYPES.map(({ type, name }) => {
          const on = chosen.includes(type)
          return <button type="button" key={type} className={on ? 'btn small primary' : 'btn small'} aria-pressed={on} onClick={() => onPick(on ? [] : [type])}>{name}</button>
        })}
      </div>
    </fieldset>
  )
}
