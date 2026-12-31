import { useMutation, useQueryClient } from '@tanstack/react-query'
import type { TrainingRow } from '../../api/types'

export const KEY = ['ops', 'training']
/** 배우는 데이터의 표. 고칠 때마다가 아니라 학습이 끝났을 때 바뀐다 */
export const TABLE_KEY = ['ops', 'learning-table']
/** 줄의 여섯 칸: 열쇠, 이름, 적는 법 */
export const CELLS: [keyof TrainingRow & string, string, string][] = [
  ['purpose', '목적 글', '상황\n하고 싶은 것\n바라는 결과'], ['item_name', '쓴 것', '예: numpy'], ['kind', '종류', ''],
  ['opened_on', '공개된 날', '예: 2023-05'], ['source', '출처', 'https://github.com/이름/저장소'], ['allowed', '써도 되는 자료', '예'],
]
export const count = (n: number) => n.toLocaleString('ko-KR')

/** 바꾼 뒤에는 자료와 줄 목록을 다시 받는다. */
export function useChange<T, R = unknown>(run: (value: T) => Promise<R>, done?: (result: R) => void) {
  const client = useQueryClient()
  return useMutation({
    mutationFn: run,
    onSuccess: (result) => done?.(result),
    onSettled: () => client.invalidateQueries({ queryKey: KEY }),
  })
}
