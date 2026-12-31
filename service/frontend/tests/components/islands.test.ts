import { readFileSync, readdirSync } from 'node:fs'
import { expect, test } from 'vitest'
import type { Shelf } from '../../src/api/types'
import { rowsOf } from '../../src/components/map/Board'
import { islandsOf, spoken, stateText } from '../../src/components/map/islands'
import { fogCell, fogSize, ICONS, layoutFor, LAYOUTS, NEWEST } from '../../src/components/map/layout'
import { slotsOf, STAGES } from '../../src/components/stages'

const item = (candidate_id: number, slot: string, has_evidence: boolean) => ({ candidate_id, name: `${candidate_id}`, slot, has_evidence, selected: false })
const source = (field: string, blocked: { site: string; reason: string }[] = []) => ({ source_no: 1, kind: 'search' as const, text: '가', field, site: '나', blocked })
const flowOf = (...sources: ReturnType<typeof source>[]) => ({ collected: 0, discarded: 0, not_selected: 0, selected: 0, reopened: 0, items: [], sources })
const row = (item_no: number, slot: string, included = true) => ({ item_no, slot, flow_stage: 'data' as const, included, reason: '이유' })
const at = (slot: string, input: Partial<Parameters<typeof islandsOf>[0]>) => islandsOf({ picked: new Set(), ...input }).find((each) => each.slot === slot)!
const shelf: Shelf = { items: [item(1, '데이터', true), item(2, '데이터', true), item(3, '데이터', false), item(4, '인프라', false)] }

/** 서버가 주는 자리, 흐름 차례(m08_shelf/read.py slots_in_flow). 인프라 아래의 넷은 결정 132 */
const UNDER = ['도는 바탕', '바깥 서비스', '설정과 비밀값의 이름', '남겨 둘 곳']
const EIGHTEEN = ([
  ['평가지표·기준선', 'goal'], ['꼭 알아야 할 개념', 'goal'], ['데이터', 'data'],
  ['일하는 방식', 'method'], ['알고리즘·모델·연구 방법', 'method'], ['다른 분야의 같은 원리·비AI 해결책', 'method'], ['표준과 파일 형식', 'method'],
  ['라이브러리', 'build'], ['사전학습 모델', 'build'], ['스킬·MCP', 'build'], ['아키텍처', 'build'],
  ['비슷한 서비스·선례', 'verify'], ['인프라', 'release'], ['도는 바탕', 'release'], ['바깥 서비스', 'release'], ['설정과 비밀값의 이름', 'release'], ['남겨 둘 곳', 'release'], ['라이선스·비용·보안', 'release'],
] as const).map(([slot, flow_stage]) => ({ slot, flow_stage }))
const FOURTEEN = EIGHTEEN.filter(({ slot }) => !UNDER.includes(slot)) // 그 전에 만든 조사
/** 끼우는 부품이나 명령줄 도구를 고르면 셋, 둘을 함께 고르면 넷이 뒤에 붙는다(결정 138) */
const withKinds = (more: number) => [...EIGHTEEN, ...['붙는 프로그램', '끼워 넣는 법', '주고받는 방식', '명령과 선택지'].slice(0, more).map((slot) => ({ slot, flow_stage: 'release' as const }))]
const countsOf = (slots: readonly { flow_stage: string }[]) => STAGES.map(([key]) => slots.filter(({ flow_stage }) => flow_stage === key).length)

test('섬은 서버가 준 그 조사의 자리 그대로이고, 자리 칸이 없으면 옛 열둘이다', () => {
  expect(islandsOf({ picked: new Set(), shelf: { slots: FOURTEEN } }).map(({ slot, stage }) => ({ slot, flow_stage: stage }))).toEqual(FOURTEEN)
  expect(islandsOf({ picked: new Set() }).map(({ slot }) => slot)).toEqual(slotsOf({}).map(({ slot }) => slot))
  expect(at('아키텍처', { shelf: { slots: FOURTEEN, items: [item(1, '아키텍처', true)] } })).toMatchObject({ fog: 'clear', stage: 'build', read: 1 })
})

test('열둘, 열넷, 열여덟과 종류의 자리를 얹은 스물하나, 스물둘은 단계마다의 수가 맞는 배치로 그리고, 섞인 조사는 맞지 않는 그림에 놓지 않는다', () => {
  for (const [slots, size] of [[slotsOf({}), 12], [FOURTEEN, 14], [EIGHTEEN, 18], [withKinds(3), 21], [withKinds(4), 22]] as const) {
    expect([layoutFor(countsOf(slots), false), layoutFor(countsOf(slots), true)]).toEqual([`wide-${size}`, `narrow-${size}`])
  }
  expect(NEWEST).toBe(EIGHTEEN.length)
  expect(layoutFor(countsOf([...slotsOf({}), { flow_stage: 'build' }]), false)).toBeUndefined()
})

test('판은 여섯 칸씩 세 줄이고, 어느 조사의 자리도 빠지거나 겹치지 않는다', () => {
  const counts = (slots: Shelf['slots']) => rowsOf(islandsOf({ picked: new Set(), shelf: { slots } })).map(([, here]) => here.length)
  expect(counts(EIGHTEEN)).toEqual([6, 6, 6])
  expect(counts(withKinds(4))).toEqual([10, 6, 6]) // 종류의 자리는 첫 줄 뒤에
  for (const slots of [slotsOf({}), FOURTEEN, EIGHTEEN, withKinds(3), [...EIGHTEEN, { slot: '새 자리', flow_stage: 'goal' as const }]]) {
    const placed = rowsOf(islandsOf({ picked: new Set(), shelf: { slots } })).flatMap(([, here]) => here.map(({ slot }) => slot))
    expect(placed.sort()).toEqual(slots.map(({ slot }) => slot).sort())
  }
})

test('배치마다 섬, 단계 이름표, 안개 조각이 수대로 있고 서로 겹치지 않는다', () => {
  for (const [name, layout] of Object.entries(LAYOUTS)) {
    expect([name, layout.isles.length, layout.stages.length]).toEqual([name, layout.counts.reduce((a, b) => a + b, 0), STAGES.length])
    layout.isles.forEach(([x, y, rx, ry]) => expect(x - rx >= 0 && y - ry >= 0 && x + rx <= layout.w && y + ry <= layout.h, `${name} ${x},${y}`).toBe(true))
    const cells = layout.isles.map((isle, index) => [...fogCell(layout, index), ...fogSize(isle)] as const)
    const covered = cells.flatMap(([x, y, w, h], i) => cells.slice(i + 1).filter(([X, Y, W, H]) => x < X + W && X < x + w && y < Y + H && Y < y + h))
    expect(covered).toEqual([])
  }
})

test('DB 의 모든 자리에 아이콘이 있고, 자리 묶음마다 그려 둔 배치가 있다', () => {
  const here = (path: string) => new URL(path, import.meta.url)
  const migrations = '../../../db/migrations/'
  const sql = ['../../../db/seed/0003_seed.sql', ...readdirSync(here(migrations)).filter((name) => name.endsWith('.sql')).map((name) => migrations + name)]
    .map((path) => readFileSync(here(path), 'utf-8')).join('\n')
  const names = [...sql.matchAll(/INSERT INTO taxonomy_slot[^;]*?SELECT \d+, '([^']+)', (?:NULL|\d+) FROM/g)].map(([, name]) => name)
  expect([...new Set(names)].sort()).toEqual([...ICONS].sort())
  const sets = new Set([...sql.matchAll(/INSERT INTO slot_set[^;]*?SELECT (\d+),/g)].map(([, set]) => set))
  // 종류마다의 자리 수(0047 의 짝)와, 모두 함께 고른 수
  const pairs = [...sql.matchAll(/SELECT (\d+)(?: AS a)?, '(plugin|cli)'(?: AS b)?, \d/g)].map(([, slot, kind]) => ({ slot, kind }))
  const kinds = new Set([...new Set(pairs.map(({ kind }) => kind))].map((kind) => pairs.filter((pair) => pair.kind === kind).length).concat(new Set(pairs.map(({ slot }) => slot)).size))
  expect([...kinds].sort()).toEqual([3, 4])
  expect((sets.size + kinds.size) * 2).toBe(Object.keys(LAYOUTS).length) // 새 묶음을 더하면 여기서 걸린다: layout.ts 에 배치를 더하고 scripts/map_art.mjs 를 다시 돌린다
})

test('범위 확인 때 더해진 자리의 섬만 그렇다고 알린다', () => {
  const late_slots = { label: '범위 확인 때 종류를 고쳐 더해진 자리', slots: ['주고받는 방식'] }
  const of = (slot: string, more: Partial<Shelf>) => at(slot, { shelf: { slots: withKinds(3), ...more } }).late
  expect([of('주고받는 방식', { late_slots }), of('붙는 프로그램', { late_slots }), of('주고받는 방식', { late_slots: null }), of('주고받는 방식', {})]).toEqual([late_slots.label, undefined, undefined, undefined])
})

test('섬 상태 다섯: 걷힘, 옅은 안개, 조사 중, 못 본 곳, 깃발', () => {
  expect(at('데이터', { shelf })).toMatchObject({ fog: 'clear', read: 2, picked: 0 })
  const looked = flowOf(source('인프라', [{ site: 'x.org', reason: 'robots' }]))
  expect(at('인프라', { shelf, flow: looked })).toMatchObject({ fog: 'thin', read: 0, blocked: [{ site: 'x.org', reason: 'robots' }] })
  const plan = { items: [row(1, '라이브러리'), row(2, '스킬·MCP', false)] }
  expect(at('라이브러리', { plan, status: 'researching' }).fog).toBe('searching')
  expect(at('스킬·MCP', { plan, status: 'researching' })).toMatchObject({ fog: 'unseen', skipped: '이유' }) // 안 보기로 한 자리
  expect(at('데이터', { shelf, picked: new Set([1, 9]) }).picked).toBe(1)
})

test('돌지 않는 조사를 조사 중이라 하지 않고, 찾아본 곳을 못 본 곳이라 하지 않는다', () => {
  const plan = { items: [row(1, '라이브러리'), row(2, '인프라')], diff: [{ item_no: 1, change: 'kept' as const }, { item_no: 2, change: 'added' as const }] }
  for (const status of ['scope_pending', 'shelf', 'selected', 'setup', 'aborted', 'extra_scope_pending']) expect(at('라이브러리', { plan, status }).fog).toBe('unseen')
  expect(at('라이브러리', { plan, status: 'extra_researching' }).fog).toBe('unseen') // 앞 판에서 온 줄
  expect(at('인프라', { plan, status: 'extra_researching' }).fog).toBe('searching')
  expect(at('라이브러리', { plan, status: 'shelf', flow: flowOf(source('라이브러리')) }).fog).toBe('thin')
  expect(at('라이브러리', { plan, status: 'researching', flow: flowOf(source('라이브러리')) }).fog).toBe('searching') // 도는 중이면 아직 끝나지 않았다
})

test('상태는 글로도 적고, 낭독은 온전한 이름을 읽는다', () => {
  const data = at('데이터', { shelf, picked: new Set([1]) })
  expect([stateText(data), spoken(data)]).toEqual(['원문 2 · 고른 것 1', '데이터, 읽은 원문 2, 고른 것 1'])
  expect(spoken(at('비슷한 서비스·선례', {}))).toBe('비슷한 서비스·선례, 못 본 곳')
  expect(stateText(at('인프라', { shelf, picked: new Set([4]) }))).toBe('못 본 곳 · 고른 것 1') // 읽지 않고 고른 것도 드러난다
})

test('놓친 것은 적어 둔 자리의 섬에만 보이고, 값이 없는 조사의 섬은 그대로다', () => {
  const here = (slot: string, listed: number, found: number) => ({ slot, listed, found, not_found: listed - found, line: '줄' })
  const missed = { status: 'compared' as const, listed: 6, found: 3, not_found: 3, percent: 50, line: '전체', note: '확신과 다름', slots: [here('데이터', 3, 1), here('인프라', 2, 2)], slot_unknown: 1 }
  expect(spoken(at('데이터', { shelf, missed, picked: new Set([1]) }))).toBe('데이터, 읽은 원문 2, 고른 것 1, 놓침 2')
  expect(stateText(at('인프라', { shelf, missed }))).toBe('못 본 곳') // 놓친 것이 없으면 붙이지 않는다
  for (const none of [{ ...missed, slots: null, slot_unknown: null }, undefined]) expect(at('데이터', { shelf, missed: none })).toEqual(at('데이터', { shelf }))
})
