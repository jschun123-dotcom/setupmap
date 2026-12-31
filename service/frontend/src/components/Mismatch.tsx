import { api, call } from '../api/client'
import type { ModelScreens } from '../api/types'
import ConfirmButton from './ConfirmButton'
import { ErrorNote } from './Loaded'
import { usePress } from './models'

/** 현행 판의 이름표가 지금 답하는 모델과 다를 때만 보인다. */
export default function Mismatch({ data }: { data: ModelScreens }) {
  const realign = usePress((serving: string) => call<unknown>(api.POST('/ops/models/realign', { body: { serving } })))
  const { mismatch } = data
  if (!mismatch) return <ErrorNote error={realign.error} />
  return (
    <div className="wall" role="alert">
      <p><b>현행 판이 다릅니다.</b> 이름표는 {mismatch.champion}, 지금 답하는 모델은 {mismatch.serving}입니다.</p>
      <ConfirmButton className="btn" lockedReason={realign.isPending ? '맞추는 중' : mismatch.why_not}
        warning={`이름표(champion)를 ${mismatch.champion}에서 ${mismatch.serving}로 옮깁니다. 지금 답하는 모델은 그대로입니다.`}
        onConfirm={() => realign.mutate(mismatch.serving)}>다시 맞추기</ConfirmButton>
      <ErrorNote error={realign.error} />
    </div>
  )
}
