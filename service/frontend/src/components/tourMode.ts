import { createContext, useContext } from 'react'

/** 서버(auth/tour.py ONLY_LOOK)와 같은 글자. 단추를 잠그는 것은 안내이고, 막는 일은 서버가 한다. */
export const ONLY_LOOK = '둘러보기에서는 볼 수만 있습니다. 로그인하면 할 수 있습니다'

/** AppShell 이 채운다. true 면 로그인 없이 둘러보는 중. */
export const TourContext = createContext(false)

export const useTour = () => useContext(TourContext)
