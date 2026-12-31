import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { api, call } from '../api/client'
import { caseKey } from './cases'
import { GUEST_WHY, useGuest } from './guestMode'
import { ErrorNote } from './Loaded'

/** 내 답을 판정 모델 학습에 써도 되는지(FR-019). 구상 글이 함께 가므로 처음에는 꺼져 있다. */
export default function TrainingConsent({ id, always = false }: { id: number; always?: boolean }) {
  const guest = useGuest()
  const client = useQueryClient()
  const key = [...caseKey(id), 'training-consent']
  const consent = useQuery({
    queryKey: key, retry: false,
    queryFn: () => call(api.GET('/cases/{case_id}/training-consent', { params: { path: { case_id: id } } })),
  })
  const save = useMutation({
    mutationFn: (agreed: boolean) => call<unknown>(api.PUT('/cases/{case_id}/training-consent', { params: { path: { case_id: id } }, body: { agreed } })),
    onSettled: () => client.invalidateQueries({ queryKey: key }),
  })
  if (!consent.data || !(always || consent.data.agreed || consent.data.answers > 0)) return null
  if (guest) return <p className="hint">{GUEST_WHY.consent}.</p>
  return (
    <div>
      <label>
        <input type="checkbox" checked={save.isPending ? save.variables : consent.data.agreed} disabled={save.isPending} onChange={(event) => save.mutate(event.target.checked)} />
        {' '}내 답을 판정 모델 학습에 써도 됩니다
      </label>
      <p className="hint">켜면 이 조사에서 답한 후보와 함께 구상에 적은 상황·하려는 것·바라는 모습 글이 학습 자료로 갑니다. 끄면 다음 학습부터 빠지고, 이미 끝난 학습은 되돌리지 못합니다.</p>
      <ErrorNote error={save.error} />
    </div>
  )
}
