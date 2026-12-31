import { expect, test } from 'vitest'
import { requestBytes, TooLongLine, uploads } from '../../src/components/trainingFile'

const HEAD = '목적 글,쓴 것\n'
const KEY = '00000000-0000-4000-8000-000000000000'
const cut = (name: string, text: string, limit: number) => uploads(name, text, limit, KEY)
/** 줄 하나만 담은 요청의 크기(숫자 칸은 가장 길 때) */
const holding = (name: string, text: string) => requestBytes({ file_name: name, text, line_offset: 999_999_999, upload_key: KEY, part: 9999, parts: 9999 })

test('작은 파일은 그대로 한 조각', () => {
  expect(cut('a.csv', `\ufeff${HEAD}가,나\n`, 1000)).toEqual([{ file_name: 'a.csv', text: `${HEAD}가,나\n`, line_offset: 0, upload_key: KEY, part: 1, parts: 1 }])
})

test('CSV 는 따옴표 안의 줄바꿈에서 끊지 않고, 조각마다 칸 이름과 앞에 있던 줄 수를 갖는다', () => {
  const rows = ['"가\n나\n다",a\n', '"라\n마\n""바""",b\n', '사,c\n']
  const got = cut('a.CSV', HEAD + rows.join(''), holding('a.CSV', HEAD + rows[1]))
  expect(got.map((each) => each.text)).toEqual(rows.map((row) => HEAD + row))
  // 서버는 '조각의 줄 번호 + line_offset' 으로 말한다. 둘째 줄은 파일의 5번째 줄에서 시작하고 조각에서는 2번째
  expect(got.map((each) => [each.line_offset, each.part, each.parts])).toEqual([[0, 1, 3], [3, 2, 3], [6, 3, 3]])
})

test('JSONL 은 칸 이름 없이 줄로만 나눈다', () => {
  const rows = ['{"a":"\\""}\n', '{"b":1}\n', '{"c":1}']
  const got = cut('a.jsonl', rows.join(''), holding('a.jsonl', rows[0]!))
  expect(got.map((each) => [each.text, each.line_offset])).toEqual(rows.map((row, n) => [row, n]))
})

test('나눈 것을 이으면 처음과 같고 조각은 늘 새 줄에서 시작한다', () => {
  const body = Array.from({ length: 200 }, (_, n) => `"글 ${n}\n둘\n셋",이름${n}\n`).join('')
  const got = cut('a.csv', HEAD + body, 1100)
  expect(got.length).toBeGreaterThan(5)
  expect(got.map((each) => each.text.slice(HEAD.length)).join('')).toBe(body)
  expect(got.every((each) => /^"글 \d+\n둘\n셋",/.test(each.text.slice(HEAD.length)))).toBe(true)
})

// 원문은 한도 안이어도 JSON 으로 적으면 두 배쯤 늘어나는 글
test.each(['""""\\\\\\\\', '\\\n\\\n', '""\t\t'])('따옴표와 역슬래시가 많아도 실제 요청의 크기가 한도를 넘지 않는다 %j', (cell) => {
  const body = Array.from({ length: 300 }, () => `"${cell.repeat(6)}",가\n`).join('')
  const got = cut('a.csv', HEAD + body, 3000)
  expect(got.length).toBeGreaterThan(5)
  expect(Math.max(...got.map(requestBytes))).toBeLessThanOrEqual(3000)
  expect(got.map((each) => each.text.slice(HEAD.length)).join('')).toBe(body)
})

test('원문은 한도 안이지만 요청이 넘으면 나눈다', () => {
  const body = `${'"""\\\\"""",가\n'.repeat(60)}`
  const limit = new TextEncoder().encode(HEAD + body).length + 200
  expect(requestBytes({ file_name: 'a.csv', text: HEAD + body, line_offset: 0, upload_key: KEY, part: 1, parts: 1 })).toBeGreaterThan(limit)
  expect(cut('a.csv', HEAD + body, limit).length).toBeGreaterThan(1)
})

test('경계: 딱 맞으면 한 조각에 들고, 1바이트 모자라면 나뉜다', () => {
  const rows = ['"가""\\",a\n', '"나""\\",b\n']
  const both = holding('a.csv', HEAD + rows.join('')), last = `${'다'.repeat(5)},c\n`, text = HEAD + rows.join('') + last
  expect(cut('a.csv', text, both).map((each) => each.text)).toEqual([HEAD + rows.join(''), HEAD + last])
  expect(cut('a.csv', text, both - 1)[0]!.text).toBe(HEAD + rows[0])
})

test('한 줄이 혼자 한도를 넘으면 몇 번째 줄인지 알리고 보내지 않는다', () => {
  expect(() => cut('a.csv', `${HEAD}가,나\n"${'다'.repeat(500)}",라\n`, 600)).toThrow(TooLongLine)
  expect(() => cut('a.csv', `${HEAD}가,나\n"${'다'.repeat(500)}",라\n`, 600)).toThrow('3번째 줄')
})
