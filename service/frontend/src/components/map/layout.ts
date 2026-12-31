import type { Stage } from '../stages'

/** 지도의 자리와 그림 조각의 자리. 그림을 만드는 스크립트(scripts/map_art.mjs)와 화면이 함께 쓴다. 단위는 도트 하나. */

/** 섬 바깥으로 더 그려 둔 바다. 확대했을 때 가장자리가 드러나지 않게 */
export const PAD = 90

export interface Layout {
  w: number
  h: number
  /** 흐름 단계마다 섬이 몇 개인가. 차례는 STAGES */
  counts: number[]
  /** 섬마다 [가운데 x, 가운데 y, 가로 반지름, 세로 반지름]. 차례는 서버가 준 자리의 흐름 차례 */
  isles: [x: number, y: number, rx: number, ry: number][]
  /** 흐름 단계 이름표. 차례는 STAGES */
  stages: [x: number, y: number][]
  /** 섬을 잇는 점선이 지나는 곳 */
  route: [x: number, y: number][]
  /** 이름표가 섬 가운데에서 내려가는 만큼 */
  label: number
  /** 막힌 곳 울타리의 자리(섬 가운데에서) */
  fence: [dx: number, dy: number]
}

const WIDE_12: Layout = {
  counts: [2, 1, 3, 3, 1, 2],
  w: 460, h: 268, label: 13, fence: [38, 17],
  isles: [[56, 58, 43, 30], [66, 130, 34, 26], [160, 48, 53, 35], [266, 40, 35, 26], [340, 66, 52, 36], [417, 46, 32, 25],
    [400, 146, 49, 33], [326, 192, 39, 29], [412, 220, 36, 25], [238, 144, 44, 32], [178, 214, 47, 30], [82, 216, 38, 28]],
  stages: [[56, 17], [160, 98], [384, 11], [326, 148], [238, 101], [126, 176]],
  route: [[56, 58], [66, 130], [112, 92], [160, 48], [216, 70], [266, 40], [340, 66], [422, 46], [448, 98], [400, 146], [412, 220],
    [326, 192], [276, 190], [238, 144], [232, 196], [178, 214], [82, 216]],
}

const NARROW_12: Layout = {
  counts: [2, 1, 3, 3, 1, 2],
  w: 224, h: 492, label: 11, fence: [-25, -9],
  isles: [[60, 46, 45, 28], [162, 56, 38, 25], [152, 122, 50, 31], [54, 166, 40, 26], [62, 232, 47, 29], [164, 200, 38, 25],
    [160, 275, 48, 29], [56, 306, 40, 25], [166, 336, 37, 24], [58, 384, 43, 27], [160, 415, 45, 28], [58, 450, 39, 24]],
  stages: [[112, 10], [50, 110], [172, 166], [176, 245], [50, 352], [166, 382]],
  route: [[60, 46], [162, 56], [212, 90], [152, 122], [54, 166], [62, 232], [164, 200], [214, 238], [160, 275], [56, 306], [166, 336],
    [112, 364], [58, 384], [108, 404], [160, 415], [58, 450]],
}
const WIDE_14: Layout = {
  counts: [2, 1, 4, 4, 1, 2],
  w: 460, h: 304, label: 13, fence: [38, 17],
  isles: [[56, 60, 43, 30], [62, 132, 36, 26], [158, 50, 50, 33], [256, 42, 36, 26], [330, 66, 48, 34], [412, 46, 36, 26], [410, 114, 38, 26],
    [398, 196, 44, 30], [412, 264, 38, 26], [322, 254, 42, 28], [316, 184, 40, 28], [232, 146, 42, 30], [170, 234, 46, 30], [78, 226, 40, 28]],
  stages: [[56, 17], [158, 98], [371, 11], [316, 148], [232, 107], [124, 188]],
  route: [[56, 60], [62, 132], [110, 94], [158, 50], [212, 70], [256, 42], [330, 66], [412, 46], [410, 114], [398, 196], [412, 264],
    [322, 254], [316, 184], [232, 146], [220, 196], [170, 234], [78, 226]],
}
const NARROW_14: Layout = {
  counts: [2, 1, 4, 4, 1, 2],
  w: 224, h: 576, label: 11, fence: [-25, -9],
  isles: [[60, 46, 45, 28], [162, 56, 38, 25], [152, 122, 50, 31], [54, 166, 40, 26], [62, 232, 47, 29], [164, 200, 38, 25], [166, 266, 38, 25],
    [58, 318, 46, 28], [162, 342, 42, 26], [56, 390, 40, 26], [164, 414, 42, 26], [62, 466, 43, 27], [160, 500, 45, 28], [58, 534, 39, 24]],
  stages: [[112, 10], [50, 110], [172, 166], [50, 278], [50, 431], [166, 461]],
  route: [[60, 46], [162, 56], [212, 90], [152, 122], [54, 166], [62, 232], [164, 200], [166, 266], [112, 296], [58, 318], [162, 342],
    [56, 390], [164, 414], [112, 440], [62, 466], [112, 484], [160, 500], [58, 534]],
}
/** 인프라 아래에 넷을 더한 열여덟(결정 132). 위쪽은 열넷과 같고 아래로만 늘어난다 */
const WIDE_18: Layout = {
  counts: [2, 1, 4, 4, 1, 6],
  w: 460, h: 382, label: 13, fence: [38, 17],
  isles: [...WIDE_14.isles, [60, 316, 38, 26], [156, 328, 42, 27], [252, 322, 40, 27], [350, 338, 40, 26]],
  stages: WIDE_14.stages,
  route: [...WIDE_14.route, [60, 316], [156, 328], [252, 322], [350, 338]],
}
const NARROW_18: Layout = {
  counts: [2, 1, 4, 4, 1, 6],
  w: 224, h: 726, label: 11, fence: [-25, -9],
  isles: [...NARROW_14.isles, [164, 574, 42, 26], [56, 610, 40, 26], [164, 648, 42, 26], [58, 684, 40, 25]],
  stages: NARROW_14.stages,
  route: [...NARROW_14.route, [164, 574], [56, 610], [164, 648], [58, 684]],
}

/** 끼우는 부품이나 명령줄 도구에서만 찾는 셋을 더한 것(21)과, 둘을 함께 골라 넷을 더한 것(22)(결정 138). 열여덟에서 아래로만 늘어난다 */
const WIDE_KINDS: Layout['isles'] = [[392, 414, 40, 27], [290, 404, 41, 27], [186, 412, 42, 27], [84, 402, 41, 27]]
const NARROW_KINDS: Layout['isles'] = [[164, 722, 42, 26], [56, 758, 40, 26], [164, 796, 42, 26], [58, 832, 40, 25]]
const withKinds = (base: Layout, isles: Layout['isles'], h: number): Layout => ({
  ...base, h, counts: [...base.counts.slice(0, -1), base.counts.at(-1)! + isles.length], isles: [...base.isles, ...isles],
  route: [...base.route, ...isles.map(([x, y]): [number, number] => [x, y])],
})
// 좁은 21 은 맨 아래 섬이 오른쪽이라, 그 아래에 [움직임 멈추기] 단추의 자리를 더 둔다
const WIDE_21 = withKinds(WIDE_18, WIDE_KINDS.slice(0, 3), 458), WIDE_22 = withKinds(WIDE_18, WIDE_KINDS, 458)
const NARROW_21 = withKinds(NARROW_18, NARROW_KINDS.slice(0, 3), 862), NARROW_22 = withKinds(NARROW_18, NARROW_KINDS, 874)

/** 그림을 그려 둔 배치. 처음의 자리 열둘, 그다음 열넷(결정 096), 지금의 열여덟(결정 132), 그 위에 종류의 자리를 얹은 스물하나와 스물둘(결정 138). 새 묶음이 생기면 여기에 더하고 그림을 다시 만든다 */
export const LAYOUTS = { 'wide-12': WIDE_12, 'narrow-12': NARROW_12, 'wide-14': WIDE_14, 'narrow-14': NARROW_14, 'wide-18': WIDE_18, 'narrow-18': NARROW_18,
  'wide-21': WIDE_21, 'narrow-21': NARROW_21, 'wide-22': WIDE_22, 'narrow-22': NARROW_22 }
export type LayoutName = keyof typeof LAYOUTS
export const NEWEST = 18 as const
/** 단계마다의 자리 수가 꼭 맞는 배치. 그려 둔 것이 없으면(두 묶음이 섞인 조사 등) undefined 이고 화면은 그림 없이 단추만 늘어놓는다 */
export const layoutFor = (counts: readonly number[], narrow: boolean) =>
  (Object.keys(LAYOUTS) as LayoutName[]).find((name) => name.startsWith(narrow ? 'narrow' : 'wide') && LAYOUTS[name].counts.join() === counts.join())

/** 안개 모양 한 칸의 크기(섬보다 조금 큼). 조각 그림(fog-*.png)에는 한 줄에 네 개씩 놓인다 */
export const fogSize = ([, , rx, ry]: Layout['isles'][number]): [w: number, h: number] => [2 * rx + 24, 2 * ry + 26]
export const FOG_COLS = 4
export function fogCell(layout: Layout, index: number): [x: number, y: number] {
  const sizes = layout.isles.map(fogSize)
  return [(index % FOG_COLS) * Math.max(...sizes.map(([w]) => w)), Math.floor(index / FOG_COLS) * Math.max(...sizes.map(([, h]) => h))]
}
/** 흐르는 안개 무늬. 이어 붙여도 티가 나지 않는 정사각형 */
export const TILE = 160

export const ICON = 24
/** 아이콘이 있는 자리. 차례는 조각 그림에 놓인 차례이고, 뒤에만 더한다 */
export const ICONS = [
  '평가지표·기준선', '꼭 알아야 할 개념', '데이터', '진행 방법론·표준', '알고리즘·모델·연구 방법', '다른 분야의 같은 원리·비AI 해결책',
  '라이브러리', '사전학습 모델', '스킬·MCP', '비슷한 서비스·선례', '인프라', '라이선스·비용·보안', '아키텍처', '일하는 방식', '표준과 파일 형식',
  '도는 바탕', '바깥 서비스', '설정과 비밀값의 이름', '남겨 둘 곳', '붙는 프로그램', '끼워 넣는 법', '주고받는 방식', '명령과 선택지',
]
/** 조각 그림(sprites.png). 첫 줄 아이콘, 둘째 줄 안개 속 윤곽, 셋째 줄 물건. [x, y, 너비, 높이, 발 디딘 점 x, y] */
export const THINGS = {
  book0: [0, 48, 22, 6, 11, 5], book1: [22, 48, 22, 6, 11, 5], book2: [44, 48, 22, 6, 11, 5], book3: [66, 48, 22, 6, 11, 5],
  flag: [88, 48, 16, 22, 1, 20], fence: [104, 48, 20, 9, 10, 7], boat: [124, 48, 32, 26, 16, 24],
} as const satisfies Record<string, readonly [number, number, number, number, number, number]>
export const SHEET: [w: number, h: number] = [ICON * ICONS.length, 74]

/** 자리가 든 흐름 단계. 조직 서가의 답에는 단계가 없어 이름으로 정한다(#411). 서버의 것(m03_scope/draft.py STAGE_OF)과 같은지는 orgRooms.test.ts 가 본다 */
export const STAGE_BY_SLOT: Record<string, Stage> = {
  '평가지표·기준선': 'goal', '꼭 알아야 할 개념': 'goal', '데이터': 'data', '진행 방법론·표준': 'method', '알고리즘·모델·연구 방법': 'method', '다른 분야의 같은 원리·비AI 해결책': 'method',
  '라이브러리': 'build', '사전학습 모델': 'build', '스킬·MCP': 'build', '비슷한 서비스·선례': 'verify', '인프라': 'release', '라이선스·비용·보안': 'release',
  '아키텍처': 'build', '일하는 방식': 'method', '표준과 파일 형식': 'method',
  '도는 바탕': 'release', '바깥 서비스': 'release', '설정과 비밀값의 이름': 'release', '남겨 둘 곳': 'release',
  '붙는 프로그램': 'release', '끼워 넣는 법': 'release', '주고받는 방식': 'release', '명령과 선택지': 'release',
}
/** 조직 서가의 방 하나(rooms.png 의 한 칸, 테두리까지). 차례는 ICONS, 맨 뒤는 이름을 모르는 자리의 빈 방. 방의 수가 바뀌어도 되게 한 장에 방 하나씩 둔다 */
export const ROOM: [w: number, h: number] = [70, 106]
export const ROOM_SHEET: [w: number, h: number] = [ROOM[0] * (ICONS.length + 1), ROOM[1]]
/** 방에 놓는 것(room-things.png). 사람은 뒷모습이고 얼굴이 없다. [x, y, 너비, 높이] */
export const ROOM_THINGS = { man0: [0, 0, 20, 30], man1: [20, 0, 20, 30], man2: [40, 0, 20, 30], lock: [60, 0, 18, 22] } as const satisfies Record<string, readonly [number, number, number, number]>
export const ROOM_THINGS_SHEET: [w: number, h: number] = [78, 30]

/** 같은 자리면 늘 같은 0~1 의 수. 그림과 안개가 걷히는 차례에 쓴다 */
export function rnd(x: number, y: number, seed = 0) {
  let h = (x * 374761393 + y * 668265263 + seed * 1274126177) | 0
  h = Math.imul(h ^ (h >>> 13), 1274126177)
  return ((h ^ (h >>> 16)) >>> 0) / 4294967296
}
