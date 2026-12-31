import type { On } from 'claude-code'
import { expect, mock, test } from 'claude-code/testing'

import { cell, DIM, perLine, TEXT } from './draw'
import { cells, chart, count, fit, NAMES, parse, rowsOf, stops, unseen, whose, type Event } from './map'
import { register } from './register'

const PANE = { plugin: 'setupmap', component: 'Pane', requestId: 'setupmap', surface: 'terminal' } as const
const props = { title: '셋업 지도', isFocused: false, bodyColumns: 72, placement: 'dock', scroll: { offset: 0, bodyRows: 40 }, view: {} } as const

/** 자리가 열둘이던 때의 작은 기록(묶음을 적지 않음) */
const NEW: Event[] = [
  { step: 'scope', run: 'small' },
  { step: 'collect', item: 1, name: '별 목록', slot: 'data', source: 'https://a.example/stars' },
  { step: 'collect', item: 2, name: '칸반', slot: 'process', source: 'https://a.example/list' },
  { step: 'collect', item: 3, name: '그림 도구', slot: 'tool', source: 'https://a.example/list' },
  { step: 'read', item: 1, result: 'read' },
  { step: 'read', item: 3, result: 'open-failed' },
  { step: 'read', item: 2, result: 'read' },
  { step: 'pick', item: 1, result: 'picked', slot: 'data', reason: '첫째: 바로 씀' },
  { step: 'pick', item: 2, result: 'picked', slot: 'process', reason: '첫째: 혼자 씀' },
  { step: 'pick', item: 2, result: 'unpicked', reason: '바꿈' },
  { step: 'stop', closed: { model: '필요 없음: 계산으로 됨' } },
]
const text = NEW.map(e => JSON.stringify(e)).join('\n')

test('읽은 수와 고른 수는 fogmap count 와 같은 규칙', () => {
  const map = chart(NEW, NEW.length, false)
  expect([map.read, map.picked, map.nowhere]).toEqual([2, 1, 0]) // 열지 못한 것은 읽음이 아니고, 뺀 것은 고름이 아님
  expect(map.slots.data).toEqual({ found: 1, read: 1, picks: [{ item: 1, name: '별 목록', why: '첫째: 바로 씀' }], others: [], closed: '' })
  expect(map.slots.process!.others).toEqual([{ item: 2, name: '칸반', why: '바꿈' }]) // 골랐다가 뺀 것은 뺀 까닭과 함께
  expect(map.slots.tool!.others).toEqual([]) // 열지 못한 것은 읽은 것이 아님
  expect(map.slots.model!.closed).toBe('필요 없음: 계산으로 됨')
  expect(unseen(map)).toBe(9) // 열둘에서 데이터, 진행 방법론, 필요 없는 모델을 뺌. 못 연 도구는 그대로 못 본 곳
})

/** 열네 자리이던 때 시작한 기록 */
const FOURTEEN: Event[] = [
  { step: 'scope', run: 'new', slot_set: 14 },
  { step: 'collect', item: 1, name: '칸반', slot: 'practice' },
  { step: 'collect', item: 2, name: '작업 큐', slot: 'architecture' },
  { step: 'read', item: 2, result: 'read' },
  { step: 'stop', closed: { standard: '필요 없음: 파일을 내지 않음' } },
]

test('열넷이던 때의 조사는 열네 자리이고, 새 자리 셋도 걷히고 끝맺는다', () => {
  const map = chart(FOURTEEN, FOURTEEN.length, false)
  expect([count(map), unseen(map), 'process' in map.slots]).toEqual([14, 12, false])
  expect([map.slots.practice!.found, map.slots.architecture!.read, map.slots.standard!.closed]).toEqual([1, 1, '필요 없음: 파일을 내지 않음'])
})

/** 지금의 열여덟 자리로 시작한 기록 */
const EIGHTEEN: Event[] = [
  { step: 'scope', run: 'now', slot_set: 18 },
  { step: 'collect', item: 1, name: '리눅스', slot: 'platform' },
  { step: 'read', item: 1, result: 'read' },
  { step: 'stop', closed: { outside: '필요 없음: 인터넷에 닿지 않음' } },
]

test('새 조사는 열여덟 자리이고, 인프라의 아래 항목 넷도 걷히고 끝맺는다', () => {
  const map = chart(EIGHTEEN, EIGHTEEN.length, false)
  expect([count(map), unseen(map), 'process' in map.slots, 'settings' in map.slots]).toEqual([18, 16, false, true])
  expect([map.slots.platform!.read, map.slots.outside!.closed]).toEqual([1, '필요 없음: 인터넷에 닿지 않음'])
})

test('옛 기록의 자리는 열둘이고, 앞에서부터 넘길수록 못 본 곳이 늘지 않는다', () => {
  expect(count(chart(NEW, 1, true))).toBe(12) // 다시 보기의 첫 줄부터
  const all = stops(NEW)
  expect(all[all.length - 1]).toBe(NEW.length)
  const left = all.map(n => unseen(chart(NEW, n, true)))
  expect(left.every((n, i) => i === 0 || n <= left[i - 1]!)).toBe(true)
})

test('여는 주소로 후보를 알아보고, 여럿이 같은 주소면 어느 것이라고 말하지 않는다', () => {
  expect(whose(NEW, 'http://www.a.example/stars/#top')).toEqual({ slot: 'data', name: '별 목록' })
  expect(whose(NEW, 'https://a.example/list')).toEqual({ slot: '', name: 'a.example/list' })
  expect(whose(NEW, 'https://b.example/x')).toEqual({ slot: '', name: 'b.example/x' })
})

test('다시 보기는 그때까지의 기록만으로 자리를 정한다', () => {
  const moved: Event[] = [
    { step: 'collect', item: 1, name: '별 목록', slot: 'data' },
    { step: 'read', item: 1, result: 'read' },
    { step: 'pick', item: 1, result: 'picked', slot: 'tool', reason: '첫째: 도구로 씀' },
  ]
  const before = chart(moved, 2, true)
  expect([before.slots.data!.read, before.slots.tool!.found, before.slots.tool!.read, before.now?.slot]).toEqual([1, 0, 0, 'data'])
  const after = chart(moved, 3, true)
  expect([after.slots.data!.read, after.slots.tool!.read, after.slots.tool!.picks.length]).toEqual([0, 1, 1])
})

test('적힌 일은 하는 중으로 남지 않는다', () => {
  const half = NEW.slice(0, 5)
  expect(chart(half, half.length, false).now).toBe(null)
  expect(chart(half, half.length, true).now?.name).toBe('별 목록')
})

test('덜 적힌 마지막 줄은 건너뛴다', () => {
  expect(parse(`${text}\n{"step":"re`).length).toBe(NEW.length)
})

test('한글은 두 칸으로 세어 폭이 늘 같다', () => {
  expect(cells('별 목록')).toBe(7)
  for (const word of ['데이터', '아주 긴 이름의 라이브러리', 'x']) expect(cells(fit(word, 11))).toBe(11)
})

function engine(on: On, record: string | (() => string) | null, filled: string[], isPlaced = true, opened: string[] = []) {
  on('command.register', () => ({ value: { command: 'x' } }))
  on('ui.open', (_, e) => {
    opened.push(e.id)
    return { value: isPlaced ? { isPlaced } : { isPlaced, reason: 'narrow' } }
  })
  on('session.start', (_, e) => ({ cwd: e.cwd }))
  on('tool.call', () => ({ result: {} }))
  on('fs.exists', () => ({ value: true }))
  on('fs.list', () => ({ value: [{ name: 'small', kind: 'dir', size: 0, mtimeMs: 0, isLink: false }] }))
  on('fs.stat', () => ({ value: { kind: 'file', size: 1, mtimeMs: 5, isLink: false, version: 1 } }))
  on('fs.read', () => record === null ? { deny: '읽지 못함' } : ({ value: typeof record === 'string' ? record : record() }))
  on('prompt.fill', (_, e) => {
    filled.push(e.text)
    return { isFilled: true }
  })
}

test('조사 도구가 돌면 안개가 걷히고, 누르면 부탁하는 글이나 고른 까닭이 나온다', async ($, on) => {
  const filled: string[] = []
  const clock = mock.clock(on)
  engine(on, text, filled)
  await $.session.start({ cwd: '/', surface: 'terminal', isInteractive: true })
  const ui = await $.ui.mount({ ...PANE, props })
  expect((await ui.find({ type: 'Text', text: /조사를 시작하면/ })) !== undefined).toBe(true)
  await $.tool.call({ tool: 'mcp__fogmap__fogmap_add', events: [] } as never)
  await clock.advance(20000)
  expect((await ui.find({ type: 'Text', text: /못 본 곳 9\/12/ })) !== undefined).toBe(true)

  await ui.press({ key: 'principle' })
  expect(filled).toEqual(["'다른 분야의 원리' 자리도 조사해 줘"])
  await ui.press({ key: 'data' })
  expect((await ui.find({ type: 'Text', text: /첫째: 바로 씀/ })) !== undefined).toBe(true)
  expect(filled.length).toBe(1)
  await ui.unmount()
})

test('열네 자리의 판에는 새 자리 셋이 보이고 눌린다', async ($, on) => {
  const filled: string[] = []
  const clock = mock.clock(on)
  engine(on, FOURTEEN.map(e => JSON.stringify(e)).join('\n'), filled)
  const ui = await $.ui.mount({ ...PANE, props })
  await $.tool.call({ tool: 'mcp__fogmap__fogmap_add', events: [] } as never)
  await clock.advance(20000)
  for (const word of [/12\/14/, /일하는 방식/, /아키텍처/, /표준/]) expect((await ui.find({ type: 'Text', text: word })) !== undefined).toBe(true)
  expect((await ui.find({ type: 'Text', text: /진행 방법론/ })) === undefined).toBe(true)
  await ui.press({ key: 'practice' })
  expect(filled).toEqual(["'일하는 방식' 자리도 조사해 줘"])
  await ui.unmount()
})

test('열여덟 자리의 판에는 새 자리 넷이 잘리지 않은 이름으로 보이고 눌린다', async ($, on) => {
  const filled: string[] = []
  const clock = mock.clock(on)
  engine(on, EIGHTEEN.map(e => JSON.stringify(e)).join('\n'), filled)
  const ui = await $.ui.mount({ ...PANE, props })
  await $.tool.call({ tool: 'mcp__fogmap__fogmap_add', events: [] } as never)
  await clock.advance(20000)
  for (const word of [/16\/18/, /도는 바탕/, /바깥 서비스/, /설정/, /남겨 둘 곳/]) expect((await ui.find({ type: 'Text', text: word })) !== undefined).toBe(true)
  await ui.press({ key: 'kept_at' })
  expect(filled).toEqual(["'남겨 둘 곳' 자리도 조사해 줘"])
  await ui.unmount()
})

test('여섯 칸씩 세 줄이다. 앞의 기록의 자리도 빠지지 않는다', () => {
  const rows = (all: Event[]) => rowsOf(chart(all, all.length, false)).map(row => row.keys.length)
  expect([rows(EIGHTEEN), rows(FOURTEEN), rows(NEW)]).toEqual([[6, 6, 6], [6, 2, 6], [5, 1, 6]])
})

test('읽은 칸과 못 본 칸은 색과 말로 갈리고, 폭은 늘 같다', () => {
  const now = chart(NEW, NEW.length, false)
  const said = (key: string, isShort = false) => cell(key, now.slots[key]!, 12, '', isShort).map(run => run[0]!.text.trim())
  expect([said('data'), said('process'), said('tool'), said('model'), said('metric')]).toEqual([
    ['데이터', '읽음 1', '고름 1'], ['진행 방법론', '읽음 1', ''], ['라이브러리', '후보 1', ''], ['모델', '필요 없음', ''], ['평가지표', '못 본 곳', ''],
  ])
  const face = (key: string) => cell(key, now.slots[key]!, 12, '')[1]![0]!.back
  expect(new Set([face('data'), face('tool'), face('metric')]).size).toBe(3)
  expect(face('process')).toBe(face('data'))
  for (const width of [12, 15, 26]) for (const key of Object.keys(NAMES)) for (const isShort of [true, false]) {
    const rows = cell(key, { found: 9, read: 8, picks: [{ item: 1, name: 'a', why: '' }], others: [], closed: '' }, width, '', isShort)
    expect(rows.every(run => cells(run.map(r => r.text).join('')) === width)).toBe(true)
    expect(rows[0]![0]!.text.includes('…')).toBe(false) // 이름이 잘리지 않음
  }
  expect(cell('data', now.slots.data!, 18, '', true)[1]![0]!.text.trim()).toBe('읽음 1, 고름 1')
  expect([perLine(72), perLine(71)]).toEqual([6, 3])
})

/** 한 자리에서 n 개를 읽고 둘째만 고른 기록 */
const many = (n: number): Event[] => [
  { step: 'scope', run: 'many', slot_set: 18 },
  ...Array.from({ length: n }, (_, i): Event[] => [
    { step: 'collect', item: i + 1, name: `후보${i + 1}`, slot: 'data' },
    { step: 'read', item: i + 1, result: 'read' },
    { step: 'judge', item: i + 1, reason: `판단${i + 1}` },
  ]).flat(),
  { step: 'pick', item: 2, result: 'picked', slot: 'data', reason: '첫째: 바로 씀' },
  { step: 'pick', item: 1, result: 'unpicked', reason: '2번 대신 쓰지 않음' },
]

test('읽은 것을 모두 보인다. 고른 것이 먼저고 진하며, 나머지는 연하고 까닭이 붙는다', async ($, on) => {
  const clock = mock.clock(on)
  engine(on, many(3).map(e => JSON.stringify(e)).join('\n'), [])
  const ui = await $.ui.mount({ ...PANE, props })
  await $.tool.call({ tool: 'mcp__fogmap__fogmap_add', events: [] } as never)
  await clock.advance(20000)
  await ui.press({ key: 'data' })
  const color = async (text: RegExp) => (await ui.find({ type: 'Text', text }))?.props.color
  expect([await color(/^고름 후보2$/), await color(/^후보1$/), await color(/^후보3$/)]).toEqual([TEXT, DIM, DIM])
  for (const why of [/^첫째: 바로 씀$/, /^2번 대신 쓰지 않음$/, /^판단3$/]) expect(await color(why)).toBe(DIM)
  const isBold = async (text: RegExp) => (await ui.find({ type: 'Text', text }))?.props.bold === true
  expect([await isBold(/^후보2$/), await isBold(/^후보1$/), await isBold(/^후보3$/)]).toEqual([true, false, false])
  await ui.unmount()
})

for (const [rows, size] of [[60, 8], [24, 4]] as const) test(`읽은 것이 열이고 판이 ${rows}줄이면 ${size}개씩 넘겨, 마지막 후보의 이름과 까닭까지 닿는다`, async ($, on) => {
  const clock = mock.clock(on)
  engine(on, [...many(10), { step: 'collect', item: 11, name: '다른 것', slot: 'tool' }, { step: 'read', item: 11, result: 'read' }].map(e => JSON.stringify(e)).join('\n'), [])
  const ui = await $.ui.mount({ ...PANE, props: { ...props, scroll: { offset: 0, bodyRows: rows } } })
  const has = async (text: RegExp) => (await ui.find({ type: 'Text', text })) !== undefined
  await $.tool.call({ tool: 'mcp__fogmap__fogmap_add', events: [] } as never)
  await clock.advance(20000)
  await ui.press({ key: 'data' })
  const order = [2, 1, 3, 4, 5, 6, 7, 8, 9, 10] // 고른 것이 먼저
  const why = (n: number) => (n === 2 ? '첫째: 바로 씀' : n === 1 ? '2번 대신 쓰지 않음' : `판단${n}`)
  const shown = async () => {
    const out: number[] = []
    for (const n of order) if (await has(new RegExp(`^(고름 )?후보${n}$`)) && await has(new RegExp(`^${why(n)}$`))) out.push(n)
    return out
  }
  for (let i = 0; i < order.length; i += size) {
    expect(await shown()).toEqual(order.slice(i, i + size))
    await ui.press({ key: 'more' })
  }
  expect(await shown()).toEqual(order.slice(0, size)) // 끝에서 누르면 처음으로
  await ui.press({ key: 'more' })
  await ui.press({ key: 'tool' })
  expect(await has(/^다른 것$/)).toBe(true)
  await ui.press({ key: 'data' })
  expect(await shown()).toEqual(order.slice(0, size)) // 다른 자리를 보고 오면 처음부터
  await ui.unmount()
})

test('이름이 길어도 까닭은 따로 줄에 있고, 이름을 누르면 둘 다 자르지 않고 보인다', async ($, on) => {
  const name = `${'아주 긴 논문 제목 '.repeat(20)}끝이름`
  const why = `${'고르지 않은 긴 까닭 '.repeat(30)}끝까닭`
  const clock = mock.clock(on)
  engine(on, many(3).map(e => (e.item === 3 && e.step === 'collect' ? { ...e, name } : e.item === 3 && e.step === 'judge' ? { ...e, reason: why } : e)).map(e => JSON.stringify(e)).join('\n'), [])
  const ui = await $.ui.mount({ ...PANE, props: { ...props, scroll: { offset: 0, bodyRows: 24 } } })
  const get = (text: string) => ui.find({ type: 'Text', text: new RegExp(`^${text}$`) })
  await $.tool.call({ tool: 'mcp__fogmap__fogmap_add', events: [] } as never)
  await clock.advance(20000)
  await ui.press({ key: 'data' })
  expect([(await get(name))?.props.wrap, ((await get(why))?.props.maxLines as number) >= 1]).toEqual(['truncate-end', true]) // 이름은 한 줄, 까닭은 제 줄

  await ui.press({ key: 'item-3' })
  for (const text of [name, why]) {
    const whole = await get(text)
    expect([whole !== undefined, whole?.props.maxLines, whole?.props.wrap]).toEqual([true, undefined, undefined])
  }
  expect([await get('데이터, 고르지 않음') !== undefined, await get('가져다 쓸 것') === undefined]).toEqual([true, true]) // 판을 접어 자리를 내줌
  await ui.press({ key: 'back' })
  expect([await get('고름 후보2') !== undefined, await get('가져다 쓸 것') !== undefined]).toEqual([true, true])
  await ui.unmount()
})

test('다른 도구에는 반응하지 않는다', async ($, on) => {
  engine(on, text, [])
  await $.tool.call({ tool: 'Bash', command: 'ls' })
  const ui = await $.ui.mount({ ...PANE, props })
  expect((await ui.find({ type: 'Text', text: /조사를 시작하면/ })) !== undefined).toBe(true)
  await ui.unmount()
})

for (const [where, isPlaced, word] of [['판이 못 뜨는 좁은 창에서는 입력창 위 한 줄로', false, /못 본 곳 9\/12/], ['판이 떠 있으면 한 줄은 그리지 않음', true, /engine/]] as const) test(where, async ($, on) => {
  const clock = mock.clock(on)
  engine(on, text, [], isPlaced)
  on('ui.render', ($, e) => {
    const { Text } = $.ui.resolve(e)
    return <Text>engine</Text>
  })
  await $.tool.call({ tool: 'mcp__fogmap__fogmap_map' } as never)
  await clock.advance(20000)
  const band = { hasSurvey: false, isCollapsed: false, isWorking: false, maxRows: 10, bodyColumns: 90, scroll: { offset: 0, bodyRows: 10 }, view: {} } as const
  const ui = await $.ui.mount({ plugin: 'setupmap', component: 'AbovePrompt', surface: 'terminal', props: band })
  expect((await ui.find({ type: 'Text', text: word })) !== undefined).toBe(true)
  await ui.unmount()
})

const lines = (n: number) => NEW.slice(0, n).map(e => JSON.stringify(e)).join('\n')

test('기록이 늘 때마다 고쳐지고, 여는 동안에는 이름만 보이고 안개는 그대로다', async ($, on) => {
  const clock = mock.clock(on)
  let n = 4
  let during = ''
  let has = async (_: RegExp) => false
  on('tool.call', { tool: 'WebFetch' }, async () => {
    during = [await has(/읽는 중 {2}데이터: 별 목록/), await has(/못 본 곳 12\/12/)].join()
    return { result: {} } as never
  })
  engine(on, () => lines(n), [])
  const ui = await $.ui.mount({ ...PANE, props })
  has = async text => (await ui.find({ type: 'Text', text })) !== undefined
  await $.tool.call({ tool: 'mcp__plugin_setupmap_tools__fogmap_next' } as never) // 이어 하는 조사도 뜸
  await clock.advance(5000)
  expect(await has(/못 본 곳 12\/12/)).toBe(true)

  await $.tool.call({ tool: 'WebFetch', url: 'https://a.example/stars', prompt: 'x' })
  expect(during).toBe('true,true')
  expect(await has(/읽는 중/)).toBe(false)

  n = 5
  await $.tool.call({ tool: 'mcp__plugin_fogmap_tools__fogmap_add', events: [] } as never)
  await clock.advance(5000)
  expect(await has(/못 본 곳 11\/12/)).toBe(true)
  await ui.unmount()
})

test('여는 도구가 실패해도 그 실패를 그대로 넘기고 하는 중으로 남지 않는다', async ($, on) => {
  const clock = mock.clock(on)
  on('tool.call', { tool: 'WebSearch' }, () => ({ deny: '막힘' }))
  engine(on, lines(4), [])
  await $.tool.call({ tool: 'mcp__fogmap__fogmap_add', events: [] } as never)
  await clock.advance(5000)
  const got = await $.tool.call({ tool: 'WebSearch', query: '별' })
  expect(got.deny).toBe('막힘')
  const ui = await $.ui.mount({ ...PANE, props })
  expect((await ui.find({ type: 'Text', text: /찾는 중/ })) === undefined).toBe(true)
  await ui.unmount()
})

test('기록을 읽지 못해도 조사 도구의 결과는 그대로다', async ($, on) => {
  on('tool.call', { tool: 'mcp__fogmap__fogmap_add' }, () => ({ result: { ok: 1 } }) as never)
  engine(on, null, [])
  const got = await $.tool.call({ tool: 'mcp__fogmap__fogmap_add', events: [] } as never)
  expect(got.result as unknown).toEqual({ ok: 1 })
})

test('사람이 닫았을 때만 닫은 것으로 적는다', async () => {
  // 사람이 닫는 일은 시험에서 일으킬 수 없어, 그때 불리는 것을 꺼내 직접 부름
  type Close = ($: unknown, e: unknown, next: unknown) => Promise<unknown>
  let close: Close | undefined
  register(((event: string, _: unknown, hook: Close) => { if (event === 'ui.close') close = hook }) as never, {} as never)
  const shut = async (kind: string) => {
    const wrote: string[] = []
    const state = {
      get: async () => ({ value: undefined, version: 0 }),
      set: async (at: { key: string }) => { wrote.push(at.key); return { isSet: true, version: 1 } },
    }
    await close!({ state }, { id: 'setupmap', origin: { kind } }, async () => undefined)
    return wrote.includes('isShut')
  }
  expect([await shut('person'), await shut('unload')]).toEqual([true, false])
})

for (const isShut of [true, false]) test(isShut ? '사람이 닫은 판은 저절로 다시 열지 않는다' : '닫지 않았으면 저절로 열린다', async ($, on) => {
  const clock = mock.clock(on)
  const opened: string[] = []
  on('state.get', { key: 'isShut' }, () => ({ value: { value: isShut, version: 1 } }) as never)
  engine(on, text, [], true, opened)
  await $.tool.call({ tool: 'mcp__fogmap__fogmap_add', events: [] } as never)
  await clock.advance(5000)
  expect(opened.length).toBe(isShut ? 0 : 1)
})

for (const [where, tool, isPlaced, count] of [['좁은 창에서 시작하면 옆 판을 여는 명령을 한 번 알린다', 'start', false, 1], ['옆에 떴으면 알리지 않는다', 'start', true, 0], ['넣을 때마다 알리지는 않는다', 'add', false, 0]] as const) test(where, async ($, on) => {
  const clock = mock.clock(on)
  const told: string[] = []
  on('ui.toast', (_, e) => { told.push(e.text); return { value: undefined } })
  engine(on, text, [], isPlaced)
  await $.tool.call({ tool: `mcp__fogmap__fogmap_${tool}`, purpose: 'x', events: [] } as never)
  await clock.advance(5000)
  expect(told.length).toBe(count)
  if (count) expect(told[0]).toMatch(/\/setupmap-pane/)
})

for (const command of ['setupmap-pane', 'fogmap-pane', 'setupmap-replay', 'fogmap-replay']) test(`/${command} 이 된다(옛 이름은 이름을 바꾸기 전에 익힌 사람을 위해 남김)`, async () => {
  // 등록하는 것과 받는 것을 꺼내 직접 봄
  const heard: string[] = []
  let start: ((...all: unknown[]) => Promise<unknown>) | undefined
  register(((event: string, at: { command?: string } | typeof start, hook?: unknown) => {
    if (event === 'command.run') heard.push((at as { command: string }).command)
    if (event === 'session.start') start = (hook ?? at) as typeof start
  }) as never, {} as never)
  const listed: { name: string; description: string }[] = []
  await start!({ command: { register: async (one: { name: string; description: string }) => { listed.push(one) } } }, {}, async () => undefined)
  expect(heard.includes(command)).toBe(true)
  const mine = listed.find(one => one.name === command)
  expect(mine !== undefined).toBe(true)
  expect(mine!.description.includes('옛 이름')).toBe(command.startsWith('fogmap'))
})
