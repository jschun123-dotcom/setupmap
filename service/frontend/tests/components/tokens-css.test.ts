import { readFileSync } from 'node:fs'
import { expect, test } from 'vitest'

const read = (path: string) => readFileSync(new URL(path, import.meta.url), 'utf-8').replace(/\r\n/g, '\n')
const block = (css: string, head: RegExp) => {
  const body = new RegExp(`${head.source}\\s*\\{([\\s\\S]*?)\\n\\}`).exec(css)?.[1] ?? ''
  return Object.fromEntries([...body.matchAll(/(--[\w-]+):\s*([^;]+);/g)].map(([, name, value]) => [name!, value!]))
}
const dark = (css: string) => block(css, /:root/)
const light = (css: string) => block(css, /:root\[data-look="light"\]/)
const tokens = read('../../src/styles/tokens.css')
const isColor = (value: string | undefined) => /^#[0-9a-f]{6}$/.test(value ?? '')

test('색·글자·간격 값이 스타일 가이드와 같다', () => {
  const guide = read('../../../design/00_스타일가이드.html')
  expect(Object.keys(dark(guide)).length).toBeGreaterThan(30)
  expect(dark(tokens)).toEqual(dark(guide))
  expect(light(tokens)).toEqual(light(guide))
})

test('라이트 모드가 다크 모드의 색을 빠짐없이 바꾼다', () => {
  const colors = Object.entries(dark(tokens)).filter(([, value]) => isColor(value)).map(([name]) => name)
  expect(colors.length).toBeGreaterThan(25)
  expect(Object.keys(light(tokens)).sort()).toEqual(colors.sort())
})

/** WCAG 2.2 의 대비 */
const bright = (hex: string) => {
  const [r, g, b] = [1, 3, 5].map((at) => parseInt(hex.slice(at, at + 2), 16) / 255).map((v) => (v <= 0.04045 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4))
  return 0.2126 * r! + 0.7152 * g! + 0.0722 * b!
}
const contrast = (a: string, b: string) => {
  const [low, high] = [bright(a), bright(b)].sort((x, y) => x - y)
  return (high! + 0.05) / (low! + 0.05)
}
const TEXT = ['ink', 'ink-2', 'haze', 'pine', 'indigo', 'rust', 'violet', 'amber', 'slate']
const PAIRS = [
  ...TEXT.flatMap((text) => ['fog', 'paper', 'mist-2', 'flash'].map((back) => [text, back])),
  ...['ink', 'pine', 'go', 'rust', 'amber', 'slate'].map((back) => [`on-${back}`, back]),
  ['on-go', 'go-deep'], ['pine-3', 'pine'], ['pine', 'pine-2'], ['ink', 'pine-2'], ['ink-2', 'pine-2'], ['rust', 'rust-2'], ['ink', 'rust-2'], ['amber', 'amber-2'], ['ink', 'amber-2'], ['ink-2', 'amber-2'], ['slate', 'slate-2'],
  ...['ink', 'ink-2', 'haze'].flatMap((text) => [1, 2, 3].map((zone) => [text, `zone-${zone}-2`])),
]
test.each([['다크 모드', dark(tokens)], ['라이트 모드', light(tokens)]])('%s 의 글과 면의 대비가 4.5 이상', (_, color) => {
  const low = PAIRS.map(([text, back]) => [text, back, contrast(color[`--${text}`]!, color[`--${back}`]!)] as const).filter(([, , ratio]) => !(ratio >= 4.5))
  expect(low).toEqual([])
})

/** 글이 아닌 띠와 테두리는 맞닿는 면에서 3 이상: 구역의 띠는 자기 옅은 면, 세 상태의 테두리는 칸의 흰 면과 모든 구역의 옅은 면.
 * 사람이 준 주황 #d97706 은 다른 구역의 면에서 2.93 이라, 구역 3의 띠에만 쓰고 찾는 중의 테두리는 조금 짙은 #cc7006 이다(PR #706 검토 1) */
test.each([['다크 모드', dark(tokens)], ['라이트 모드', light(tokens)]])('%s 의 지도에서 세 구역의 띠와 세 상태의 테두리가 면과 갈린다', (_, color) => {
  const pairs = [...[1, 2, 3].flatMap((zone) => [[`zone-${zone}`, `zone-${zone}-2`], ...['won', 'going', 'left'].map((state) => [state, `zone-${zone}-2`])]), ['won', 'paper'], ['going', 'paper'], ['left', 'paper']]
  const low = pairs.map(([line, back]) => [line, back, contrast(color[`--${line}`]!, color[`--${back}`]!)] as const).filter(([, , ratio]) => !(ratio >= 3))
  expect(low).toEqual([])
  expect(new Set(['zone-1', 'zone-2', 'zone-3'].map((zone) => color[`--${zone}`])).size).toBe(3)
  expect(new Set(['won', 'going', 'left'].map((state) => color[`--${state}`])).size).toBe(3)
})

test('라이트 모드는 화이트와 네이비이고, 적는 칸의 테두리가 갈린다', () => {
  const color = light(tokens)
  expect([color['--fog'], color['--paper'], color['--ink'], color['--go']]).toEqual(['#f6f8fa', '#ffffff', '#18212b', '#18212b'])
  for (const back of ['--fog', '--paper']) expect(contrast(color['--edge']!, color[back]!)).toBeGreaterThanOrEqual(3)
  expect(['--zone-1', '--zone-2', '--zone-3', '--won', '--going', '--left'].map((name) => color[name])).toEqual(['#1f9d78', '#2563eb', '#d97706', '#1f9d78', '#cc7006', '#64748b']) // 사람이 준 값(이슈 #690). 찾는 중만 대비 때문에 조금 짙게
})
