import { useQuery } from '@tanstack/react-query'
import { api, call, type GateBlock } from '../api/client'

type GateId = GateBlock['gate_id']
type Screen = 'S0' | 'S1' | 'S2' | 'S4' | 'S5' | 'S6-M'

// 문구의 주인은 서버(gate_message·gate_def)다. 이 표는 서버의 문구를 받기 전이나 받지 못했을 때만 쓰고,
// 글자가 DB 와 같은지는 시험이 견준다. 화면마다 다른 문구는 '게이트 화면 변형' 열쇠로 둔다.
export const GATE_TEXT: Record<string, string> = {
  G1: '범위안을 확인해야 조사를 시작합니다',
  'G1 S4 default': '바뀐 범위안을 확인해야 추가 조사를 시작합니다',
  G2: '근거 없는 항목이 선택에 섞여 있습니다',
  G3: '수집하지 않음 - robots 또는 요청 속도',
  G4: '되돌릴 수 없는 일은 운영자 승인 뒤에만 진행합니다',
  G5: '띄워 보기 검사를 통과하지 못한 부품은 배포할 수 없습니다',
  'G6 S5 resource': '지금은 체험 실행을 띄울 수 없습니다 - 자원 부족',
  'G6 S5 unset': '지금은 체험 실행을 띄울 수 없습니다 - 제한값 자료 없음',
  G7: '볼 권한이 없거나 보관 기간이 지난 서가가 있습니다',
  G8: '재지 못한 관문이 있어 승격을 보류합니다',
  'G9 S0 not_deployed': '관문을 통과하지 못해 배포하지 않았습니다 - 현행 판 유지',
  'G9 S0 rolled_back': '배포 뒤 문제로 이전 판으로 되돌렸습니다',
}
/** 목록에서 게이트를 부르는 짧은 이름. G1 같은 부호는 화면에 내지 않는다. */
export const GATE_NAME: Record<string, string> = {
  G1: '범위안 확인', G2: '근거 없는 항목', G3: '못 본 곳', G4: '운영자 승인', G5: '부품 검사', G6: '체험 실행', G7: '가려진 서가', G8: '관문 측정', G9: '관문 불통과',
}
const RELEASED_BY: Record<GateId, string> = {
  G1: '의뢰한 사람', G2: '의뢰한 사람', G3: '수집기', G4: '서비스 운영자', G5: '의뢰한 사람',
  G6: '의뢰한 사람', G7: '서가의 주인', G8: '서비스 운영자', G9: '서비스 운영자',
}

/** 화면이 미리 잠가 보일 때 쓰는 차단 블록. 최종 판정은 서버의 409 다(FR-107). */
export function useGate(gate_id: GateId, screen: Screen, next_actions: GateBlock['next_actions'], variant = 'default'): GateBlock {
  const { data } = useQuery({
    queryKey: ['gate', gate_id, screen, variant],
    queryFn: () => call(api.GET('/gates/{gate_id}', { params: { path: { gate_id }, query: { screen, variant } } })),
    staleTime: Infinity,
    retry: false,
  })
  return {
    gate_id, variant, next_actions,
    message: data?.message ?? GATE_TEXT[`${gate_id} ${screen} ${variant}`] ?? GATE_TEXT[gate_id] ?? '',
    release_subject: data?.release_subject ?? RELEASED_BY[gate_id],
  }
}
