import { readFileSync } from 'node:fs'
import { expect, test } from 'vitest'
import { GATE_TEXT } from '../../src/components/gates'

const read = (path: string) => readFileSync(new URL(path, import.meta.url), 'utf-8')

test('화면이 들고 있는 게이트 문구가 DB 의 문구와 글자 그대로 같다', () => {
  const defaults = [...read('../../../db/fogmap_ddl.sql').matchAll(/SELECT '(G\d)','[^']*','([^']*)'/g)].map(([, id, text]) => [id!, text!] as const)
  const variants = [...read('../../../specs/001-fogmap-web-service/data-model.md').matchAll(/^\| (G\d) \| (S\d) \| (\w+) \| (.+?) \|$/gm)]
    .map(([, id, screen, variant, text]) => [`${id} ${screen} ${variant}`, text!] as const)
  expect(defaults).toHaveLength(9)
  expect(variants).toHaveLength(6)
  const known = Object.fromEntries([...defaults, ...variants])
  for (const [key, text] of Object.entries(GATE_TEXT)) expect(text, key).toBe(known[key])
})
