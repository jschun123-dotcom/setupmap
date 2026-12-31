import { readFileSync, readdirSync } from 'node:fs'
import { expect, test } from 'vitest'
import type { Overlay } from '../../src/api/types'
import { ICONS, ROOM, ROOM_THINGS, ROOM_THINGS_SHEET, ROOM_SHEET, STAGE_BY_SLOT } from '../../src/components/map/layout'
import { pickedIn, roomsOf, spokenRoom } from '../../src/components/map/orgRooms'

type Slot = Overlay['slots'][number]
const members = [{ owner_id: 11, name: '김**' }, { owner_id: 12, name: '박**' }]
const slot = (slot_id: number, slot_name: string, cells: Slot['cells'], parts: Slot['parts'] = []): Slot => ({ slot_id, slot_name, cells, parts })
const chosen = (owner_id: number, chosen_count: number) => ({ owner_id, state: 'chosen' as const, chosen_count })
const empty = (owner_id: number) => ({ owner_id, state: 'empty' as const, chosen_count: null })
const hidden = (owner_id: number) => ({ owner_id, state: 'hidden' as const, chosen_count: null })

test('방은 흐름 차례이고, 같은 단계 안은 서버의 차례 그대로, 단계를 모르는 자리는 맨 뒤다', () => {
  const names = ['새 자리', '일하는 방식', '알고리즘·모델·연구 방법', '데이터', '평가지표·기준선', '표준과 파일 형식']
  expect(roomsOf({ members, slots: names.map((name, i) => slot(i + 1, name, [])) }).map((room) => room.slot))
    .toEqual(['평가지표·기준선', '데이터', '일하는 방식', '알고리즘·모델·연구 방법', '표준과 파일 형식', '새 자리'])
})

test('방의 상태 셋과 낭독: 조사됨, 빈 곳, 가려진 서가 있음', () => {
  const rooms = roomsOf({ members, slots: [slot(1, '데이터', [chosen(11, 2), hidden(12)]), slot(2, '인프라', [empty(11), hidden(12)]), slot(3, '새 자리', [empty(11), empty(12)])] })
  expect(rooms.map(({ state }) => state)).toEqual(['chosen', 'hidden', 'empty'])
  expect(rooms.map(spokenRoom)).toEqual(['데이터, 조사됨, 김** 조사가 고른 것 2, 박** 가려짐', '인프라, 가려진 서가 있음, 박** 가려짐', '새 자리, 빈 곳'])
})

test('가려진 칸에 수나 부품이 딸려 와도 그림의 자료에 들어가지 않는다', () => {
  const [room] = roomsOf({ members, slots: [slot(1, '인프라', [empty(11), { ...hidden(12), chosen_count: 7 }], [{ candidate_id: 5, name: '비밀 부품', owner_id: 12 }])] })
  expect(room).toEqual({ slot_id: 1, slot: '인프라', stage: 'release', state: 'hidden', chosen: [], hidden: [{ name: '박**', seat: 1 }] })
  expect(pickedIn(room!)).toBe(0)
  expect(JSON.stringify(room)).not.toMatch(/7|비밀/)
})

test('자리의 단계가 서버와 같고, DB 의 모든 자리에 방이 있다', () => {
  const read = (path: string) => readFileSync(new URL(path, import.meta.url), 'utf-8')
  const migrations = '../../../db/migrations/'
  const sql = ['../../../db/seed/0003_seed.sql', ...readdirSync(new URL(migrations, import.meta.url)).filter((name) => name.endsWith('.sql')).map((name) => migrations + name)].map(read).join('\n')
  const names = Object.fromEntries([...sql.matchAll(/INSERT INTO taxonomy_slot[^;]*?SELECT (\d+), '([^']+)', (?:NULL|\d+) FROM/g)].map(([, id, name]) => [id, name!]))
  const dict = /STAGE_OF: dict\[int, Stage\] = \{([^}]+)\}/.exec(read('../../../backend/src/fogmap_web/modules/m03_scope/draft.py'))![1]!
  const server = Object.fromEntries([...dict.matchAll(/(\d+): "(\w+)"/g)].map(([, id, stage]) => [names[id!], stage]))
  expect(Object.keys(server)).toHaveLength(ICONS.length)
  expect(STAGE_BY_SLOT).toEqual(server)
  expect(Object.keys(STAGE_BY_SLOT).sort()).toEqual([...ICONS].sort())
})

test('그림 파일의 크기가 조각의 자리와 맞는다', () => {
  const size = (name: string) => { const path = `../../src/components/map/art/${name}.png`, file = readFileSync(new URL(path, import.meta.url)); return [file.readUInt32BE(16), file.readUInt32BE(20)] }
  expect(size('rooms')).toEqual(ROOM_SHEET)
  expect(ROOM_SHEET).toEqual([ROOM[0] * (ICONS.length + 1), ROOM[1]])
  expect(size('room-things')).toEqual(ROOM_THINGS_SHEET)
  for (const [x, y, w, h] of Object.values(ROOM_THINGS)) expect(x + w <= ROOM_THINGS_SHEET[0] && y + h <= ROOM_THINGS_SHEET[1]).toBe(true)
})
