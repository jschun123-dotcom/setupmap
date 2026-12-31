import { createContext, useContext } from 'react'

/** 엔진·실행 기반에 닿지 않을 때의 문구. 전역 블록과 잠긴 단추가 같은 글자를 쓴다(FR-102·105). */
export const ENGINE_DOWN_MESSAGE = '지금은 조사 엔진에 닿지 않습니다 - 기록은 보존됨'

/** AppShell 이 채운다. true 면 닿지 않는 중. */
export const EngineDownContext = createContext(false)

export const useEngineDown = () => useContext(EngineDownContext)
