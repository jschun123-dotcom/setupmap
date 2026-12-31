import type { components } from '../api/schema'

const TEXT = {
  same: '견준 목록은 조사를 한 것과 같은 AI에게 따로 물은 목록입니다. 같은 것을 함께 놓쳤을 수 있어 못 찾았을 수가 실제보다 적게 나올 수 있습니다.',
  both: '견준 목록은 조사를 한 것과 같은 AI와 다른 AI에게 따로 물은 목록을 합친 것입니다.',
  other: '견준 목록은 조사를 한 것과 다른 AI에게 물은 목록입니다.',
}

/** 견준 목록을 누구에게 물었나(FR-039). 모르면(옛 조사) 아무 말도 하지 않는다. */
export default function ComparedWith({ asked }: { asked: components['schemas']['Proof']['compared_with'] }) {
  return asked ? <p>{TEXT[asked]}</p> : null
}
