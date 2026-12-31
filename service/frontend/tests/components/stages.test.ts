import { readFileSync } from 'node:fs'
import { expect, test } from 'vitest'
import { slotsOf, STAGES } from '../../src/components/stages'

const read = (path: string) => readFileSync(new URL(path, import.meta.url), 'utf-8')

test('흐름 여섯 단계가 서버의 약속과 같다. 찾는 자리의 목록은 화면에 두지 않고 서버가 준다', () => {
  const contract = read('../../../specs/001-fogmap-web-service/contracts/openapi.yaml')
  const shelf = contract.slice(contract.indexOf('\n    Shelf:'))
  const stages = /slots:[\s\S]*?flow_stage: \{enum: \[([^\]]*)\]/.exec(shelf)![1]!.split(', ')
  expect(STAGES.map(([key]) => key)).toEqual(stages)
})

test('자리 칸이 없을 때만 옛 열둘로 읽는다. 이름은 서버의 처음 자리 열둘과 같다', () => {
  const names = [...read('../../../db/seed/0003_seed.sql').matchAll(/SELECT (\d+), '([^']+)', NULL FROM/g)].map(([, , name]) => name)
  expect(slotsOf({}).map(({ slot }) => slot).sort()).toEqual(names.sort())
  expect(slotsOf({ slots: [] })).toEqual([])
})
