import { atom, read, update } from 'claude-code'
import type { EngineInterface, Register } from 'claude-code'

import { BACK, cell, DIM, MARK, perLine, strip, TEXT, type Run } from './draw'
import type { FogMap } from '../types'
import { chart, count, isUnseen, NAMES, parse, rowsOf, STAGES, stops, unseen, whose, type Event } from './map'

const PANE = 'setupmap'
/** 사람이 치는 명령. 앞의 것이 지금의 이름이고, 뒤의 것은 이름을 바꾸기 전의 것(이슈 #671) */
const SHOW = ['setupmap-pane', 'fogmap-pane'] as const
const REPLAY = ['setupmap-replay', 'fogmap-replay'] as const
const DOCK = 110 // 사람이 띄울 때, 이보다 좁으면 옆에 띄우지 않고 입력창 위 한 줄
const RUN = /^[0-9A-Za-z가-힣][0-9A-Za-z가-힣_-]{0,39}$/ // fogmap/toolbox.py 의 NAME_RE
const FOLDER = 'fogmap-runs'
const REPLAY_MS = 1500
const LIVE_MS = 350
const LIST = 8 // 누른 자리에 한 번에 보이는 것의 수. 고른 것이 먼저
const LANDS = Object.fromEntries(STAGES.flatMap(stage => stage.slots.map(([key]) => [key, stage.land])))

const map = atom({ plugin: 'setupmap', key: 'map' } as const, null, { shape: 'map-3' })
/** 판이 떠 있나. 떠 있으면 입력창 위의 한 줄은 그리지 않음 */
const isOpen = atom({ plugin: 'setupmap', key: 'isOpen' } as const, false)
/** 사람이 판을 닫았나. 닫았으면 저절로 다시 열지 않음 */
const isShut = atom({ plugin: 'setupmap', key: 'isShut' } as const, false)
const selected = atom({ plugin: 'setupmap', key: 'selected' } as const, '')
/** 누른 자리의 목록을 몇째부터 보이나. 다른 자리를 누르면 처음으로 */
const from = atom({ plugin: 'setupmap', key: 'from' } as const, 0)
/** 글 전체를 펴 본 항목의 번호. 0 이면 펴지 않음 */
const opened = atom({ plugin: 'setupmap', key: 'opened' } as const, 0)

// 도는 차례의 번호. 새로 시작하면 앞의 것은 스스로 멈춤
let turn = 0
let seen: { path: string; all: Event[] } = { path: '', all: [] }

/** 기록을 앞에서부터 조금씩 넘기며 지도를 고침 */
async function play($: EngineInterface, all: Event[], points: number[], ms: number, isReplay: boolean) {
  const mine = ++turn
  const step = async (i: number): Promise<void> => {
    if (mine !== turn || i >= points.length) return
    await update($, map, () => chart(all, points[i]!, isReplay))
    if (i + 1 < points.length) $.clock.after(ms, () => step(i + 1))
  }
  await step(0)
}

/** 한 줄로 줄인 지도 */
function line(now: FogMap): Run[] {
  const tail = now.now ? `, ${now.now.doing} ${NAMES[now.now.slot] ?? now.now.name}` : ''
  return [{ text: `못 본 곳 ${unseen(now)}/${count(now)} `, isBold: true }, ...strip(now, LANDS), { text: ` 읽음 ${now.read}, 고름 ${now.picked}${tail}` }]
}

async function open($: EngineInterface): Promise<boolean> {
  const { isPlaced } = await $.ui.open({ id: PANE, title: '셋업 지도', backgroundColor: BACK })
  await update($, isOpen, () => isPlaced)
  return isPlaced
}

/** 가장 나중에 쓴 기록, 또는 이름을 준 기록의 자리 */
async function find($: EngineInterface, run: string): Promise<string> {
  if (RUN.test(run)) return `${FOLDER}/${run}/record.jsonl`
  let best = { path: '', at: 0 }
  for (const entry of await $.fs.list(FOLDER)) {
    const path = `${FOLDER}/${entry.name}/record.jsonl`
    if (entry.kind !== 'dir' || !(await $.fs.exists(path))) continue
    const { mtimeMs } = await $.fs.stat(path)
    if (mtimeMs > best.at) best = { path, at: mtimeMs }
  }
  return best.path
}

/** 조사 도구가 돈 뒤 기록을 다시 읽어, 늘어난 만큼을 몇 번에 나눠 보임. 창이 좁아 판이 옆에 뜨지 못했으면 true */
async function follow($: EngineInterface, run: string): Promise<boolean> {
  if (!(await $.fs.exists(FOLDER))) return false
  const path = await find($, run)
  if (!path || !(await $.fs.exists(path))) return false
  const all = parse(await $.fs.read(path))
  const from = seen.path === path ? seen.all.length : 0
  if (seen.path === path && all.length === from) return false
  seen = { path, all }
  const points = stops(all).filter(n => n > from)
  const every = Math.ceil(points.length / 8)
  await play($, all, points.filter((n, i) => (i + 1) % every === 0 || n === all.length), LIVE_MS, false)
  return !(await read($, isShut)) && !(await open($))
}

/** 기록에 적히기 전, 지금 찾거나 여는 것을 한 줄로 보임. 안개는 기록에 적힌 뒤에만 걷힘 */
async function show($: EngineInterface, now: NonNullable<FogMap['now']>) {
  const before = await read($, map)
  if (!before || before.isReplay || before.isDone) return
  turn++ // 앞서 들어온 기록을 나눠 보이던 중이면 끝까지 넘김
  await update($, map, () => ({ ...chart(seen.all, seen.all.length, false), now }))
}

/** 끝난 일을 하는 중으로 남기지 않음. 그사이 다른 것을 보이고 있으면 그대로 둠 */
async function done($: EngineInterface, now: NonNullable<FogMap['now']>) {
  await update($, map, before => (before?.now?.name === now.name && before.now.doing === now.doing ? { ...before, now: null } : before))
}

export const register: Register = on => {
  on('session.start', async ($, e, next) => {
    const was = (n: number, now: string) => (n ? `. /${now} 의 옛 이름` : '')
    for (const [n, name] of REPLAY.entries()) await $.command.register({ name, description: `끝난 조사의 기록을 다시 돌려 셋업 지도가 채워지는 모습을 봄 (기록 파일 자리를 적으면 그것을)${was(n, REPLAY[0])}` })
    for (const [n, name] of SHOW.entries()) await $.command.register({ name, description: `셋업 지도를 대화 옆에 띄움${was(n, SHOW[0])}` })
    return next(e)
  })

  for (const command of SHOW) on('command.run', { command }, async ($, e) => {
    if ((e.presentation.columns ?? DOCK) < DOCK) return { text: `창이 ${DOCK}칸보다 좁아 입력창 위에 한 줄로 보입니다.`, isTextDisplayOnly: true }
    await update($, isShut, () => false)
    await open($)
    return { text: '셋업 지도를 띄웠습니다.', isTextDisplayOnly: true }
  })

  for (const command of REPLAY) on('command.run', { command }, async ($, e) => {
    const path = e.args.trim() || ((await $.fs.exists(FOLDER)) ? await find($, '') : '')
    if (!path) return { text: '이 폴더에 조사 기록이 없습니다. 기록 파일의 자리를 적어 주세요.', isTextDisplayOnly: true }
    if (!(await $.fs.exists(path))) return { text: `기록 파일이 없습니다: ${path}`, isTextDisplayOnly: true }
    const all = parse(await $.fs.read(path))
    if (!all.length) return { text: '빈 기록입니다.', isTextDisplayOnly: true }
    await update($, selected, () => '')
    await update($, from, () => 0)
    await update($, opened, () => 0)
    seen = { path: '', all: [] }
    await play($, all, stops(all), REPLAY_MS, true)
    if ((e.presentation.columns ?? DOCK) >= DOCK) await open($)
    return { text: `기록 ${all.length}줄을 다시 돌립니다. 새로 조사하지 않습니다.`, isTextDisplayOnly: true }
  })

  on('ui.close', { id: PANE }, async ($, e, next) => {
    const closed = await next(e)
    await update($, isOpen, () => false)
    if (e.origin.kind === 'person') await update($, isShut, () => true)
    return closed
  })

  on('tool.call', async ($, e, next) => {
    // 지도가 안 되어도 조사는 그대로 돌게, 지도 쪽의 실패는 모두 여기서 삼킴
    const now = e.tool === 'WebFetch' ? { ...whose(seen.all, e.url), doing: '읽는 중' } : e.tool === 'WebSearch' ? { slot: '', name: e.query, doing: '찾는 중' } : null
    if (now) {
      await show($, now).catch(() => undefined)
      try {
        return await next(e)
      } finally {
        await done($, now).catch(() => undefined)
      }
    }
    const ran = await next(e)
    if (/fogmap_(start|next|add|map|setup)$/.test(e.tool) && ran.deny === undefined) {
      const run = 'run' in e && typeof e.run === 'string' ? e.run : ''
      const isNarrow = await follow($, run).catch(() => false) // 지도가 안 되어도 조사는 그대로
      // 시작할 때 한 번만. 넣을 때마다 알리면 조사를 가린다
      if (isNarrow && e.tool.endsWith('fogmap_start')) $.ui.toast(`창이 좁아 셋업 지도가 옆에 뜨지 않았습니다. 창을 ${DOCK}칸보다 넓히고 /${SHOW[0]} 을 치면 뜹니다.`)
    }
    return ran
  })

  on('ui.render', { component: 'Pane', requestId: PANE }, async ($, e) => {
    const { Box, Button, Text } = $.ui.resolve(e)
    const now = await read($, map)
    const at = await read($, selected)
    const width = e.props.bodyColumns
    const height = e.props.scroll.bodyRows
    if (!now) {
      return (
        <Box flexDirection="column" padding={1}>
          <Text bold color={TEXT}>셋업 지도</Text>
          <Text color={DIM}>조사를 시작하면 찾을 자리들이 나타나고, 읽은 자리부터 안개가 걷힙니다.</Text>
          <Text color={DIM}>/{REPLAY[0]} 로 이 폴더의 지난 조사를 다시 볼 수 있습니다.</Text>
        </Box>
      )
    }
    const paint = (run: Run) => <Text color={run.color} backgroundColor={run.back} bold={run.isBold}>{run.text}</Text>
    if (e.props.placement === 'inline') return <Text>{line(now).map(paint)}</Text> // 창을 좁혀 입력창 위로 옮겨 온 때
    const each = perLine(width)
    const size = Math.min(Math.floor(width / each), 26)
    const lines = rowsOf(now).map(row => ({ title: row.title, groups: Array.from({ length: Math.ceil(row.keys.length / each) }, (_, i) => row.keys.slice(i * each, (i + 1) * each)) }))
    const used = lines.reduce((sum, row) => sum + 1 + row.groups.length * 3, 0)
    const isShort = each < 6 && height < used + 6
    const isRoomy = height >= used + 10 // 줄 사이를 띄우고도 고른 까닭이 들어갈 때
    const press = async (key: string) => {
      if (isUnseen(now.slots[key]!)) {
        const { isFilled } = await $.prompt.fill({ text: `'${NAMES[key]}' 자리도 조사해 줘`, mode: 'append' })
        if (!isFilled) $.ui.toast('입력창에 넣지 못했습니다. 대화 상자를 닫고 다시 눌러 주세요.')
      }
      await update($, from, () => 0)
      await update($, selected, before => (before === key ? '' : key))
    }
    const shown = now.slots[at]
    const all = shown ? [...shown.picks.map(one => ({ ...one, isPicked: true })), ...shown.others.map(one => ({ ...one, isPicked: false }))] : []
    const free = height - used - (isRoomy ? lines.length + 1 : 0) - 4 // 판과 제목을 뺀, 목록이 쓸 줄
    const start = await read($, from)
    const first = start < all.length ? start : 0
    const listed = all.slice(first, first + Math.max(4, Math.min(LIST, Math.floor(free / 2))))
    const after = first + listed.length
    const tall = Math.max(1, Math.min(3, Math.floor(free / Math.max(1, listed.length)) - 1)) // 이름 한 줄을 뺀, 까닭의 줄
    const target = await read($, opened)
    const whole = all.find(one => one.item === target)
    return (
      <Box flexDirection="column">
        <Box justifyContent="space-between">
          <Text><Text bold color={TEXT}>못 본 곳 </Text><Text bold color={MARK}>{unseen(now)}</Text><Text color={TEXT}>/{count(now)}</Text></Text>
          <Text color={TEXT}>읽음 {now.read}  고름 {now.picked} </Text>
        </Box>
        <Text color={now.now ? MARK : DIM} wrap="truncate-end">
          {now.now ? `${now.now.doing}  ${now.now.slot ? `${NAMES[now.now.slot]}: ` : ''}${now.now.name}` : now.isDone ? `조사 끝  ${now.title}` : `조사 중  ${now.title}`}
        </Text>
        {!whole && lines.map(row => (
          <Box key={row.title} flexDirection="column">
            {isRoomy && <Text> </Text>}
            <Text color={DIM}>{row.title}</Text>
            {row.groups.map(keys => (
              <Box key={keys[0]!}>
                {keys.map(key => {
                  const [name, ...rest] = cell(key, now.slots[key]!, size, now.now?.slot === key ? now.now.doing : '', isShort)
                  return (
                    <Box key={key} flexDirection="column">
                      <Button key={key} plain onPress={() => press(key)}>{name!.map(paint)}</Button>
                      {rest.map(run => <Text>{run.map(paint)}</Text>)}
                    </Box>
                  )
                })}
              </Box>
            ))}
          </Box>
        ))}
        {whole && ( // 판을 접고 한 항목만. 이름과 까닭을 자르지 않음
          <Box flexDirection="column">
            <Text> </Text>
            <Text color={DIM}>{NAMES[at]}, {whole.isPicked ? '고름' : '고르지 않음'}</Text>
            <Text bold color={TEXT}>{whole.name}</Text>
            <Text color={TEXT}>{whole.why}</Text>
            <Text> </Text>
            <Button key="back" plain onPress={() => update($, opened, () => 0)}><Text color={MARK}>눌러서 목록으로</Text></Button>
          </Box>
        )}
        {shown && !whole && (
          <Box flexDirection="column">
            {isRoomy && <Text> </Text>}
            <Text><Text bold color={TEXT}>{NAMES[at]}</Text>{listed.length > 0 && <Text color={DIM}>  이름을 누르면 글 전체</Text>}</Text>
            {isUnseen(shown) && <Text color={DIM}>입력창에 부탁하는 글을 넣었습니다. 보내기는 직접 누릅니다.</Text>}
            {shown.closed !== '' && <Text color={TEXT} maxLines={2}>{shown.closed}</Text>}
            {!isUnseen(shown) && !shown.closed && !shown.picks.length && <Text color={DIM}>읽었지만 고른 것은 없습니다.</Text>}
            {listed.map(one => (
              <Box key={`row-${one.item}`} flexDirection="column">
                <Button key={`item-${one.item}`} plain onPress={() => update($, opened, () => one.item)}>
                  <Text color={one.isPicked ? TEXT : DIM} wrap="truncate-end">
                    {one.isPicked && <Text bold color={MARK}>고름 </Text>}
                    <Text bold={one.isPicked}>{one.name.split(' — ')[0]}</Text>
                  </Text>
                </Button>
                <Box paddingLeft={2}><Text color={DIM} maxLines={tall}>{one.why}</Text></Box>
              </Box>
            ))}
            {all.length > listed.length && (
              <Button key="more" plain onPress={() => update($, from, () => (after < all.length ? after : 0))}>
                <Text color={MARK}>{after < all.length ? `${all.length}개 중 ${first + 1}~${after}째. 눌러서 다음 보기` : `${all.length}개 중 ${first + 1}~${after}째. 눌러서 처음부터 보기`}</Text>
              </Button>
            )}
          </Box>
        )}
        {!shown && now.nowhere > 0 && <Text color={DIM} wrap="truncate-end">읽음 {now.nowhere}개는 어느 자리인지 기록에 없어 지도에 넣지 못함</Text>}
        {!shown && now.isReplay && <Text color={DIM} wrap="truncate-end">끝난 조사를 다시 보는 중. 자리를 누르면 읽은 것과 까닭</Text>}
      </Box>
    )
  })

  on('ui.render', { component: 'AbovePrompt' }, async ($, e, next) => {
    const now = await read($, map)
    if (!now || e.props.hasSurvey || (await read($, isOpen))) return next(e)
    const { Box, Text } = $.ui.resolve(e)
    return (
      <Box>
        <Text wrap="truncate-end">{line(now).map(run => <Text color={run.color} backgroundColor={run.back} bold={run.isBold}>{run.text}</Text>)}</Text>
      </Box>
    )
  })
}
