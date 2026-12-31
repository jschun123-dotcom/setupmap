import { readFileSync } from 'node:fs'
import { expect, test } from 'vitest'
import { fromFolder, fromList, hasSecret, isToolFile, ready, type Folder } from '../../src/components/toolFiles'

const file = (path: string, text = 'x') => Object.defineProperty(new File([text], path.split('/').at(-1)!), 'webkitRelativePath', { value: `mine/${path}` })
const paths = (found: { path: string }[]) => found.map((each) => each.path)
/** 이름만 있는 폴더. 열면 opened 에 남는다 */
function folder(name: string, tree: Record<string, unknown>, opened: string[] = []): Folder {
  return { kind: 'directory', name, async *values() {
    opened.push(name)
    for (const [key, inside] of Object.entries(tree)) {
      yield typeof inside === 'object' ? folder(key, inside as Record<string, unknown>, opened) : { kind: 'file' as const, name: key, getFile: async () => new File([String(inside)], key) }
    }
  } }
}

test('도구 목록 파일만 고르고, 비밀 파일과 남의 폴더는 뺀다', () => {
  const all = ['pyproject.toml', 'requirements-dev.txt', 'dev-requirements.txt', 'web/package.json', '.env', '.env.local', 'secrets.json', 'requirements.md', 'src/a.py', 'node_modules/a/package.json', '.venv/requirements.txt', 'a/b/c/go.mod', 'a/b/c/d/go.mod']
  expect(paths(fromList(all.map((each) => file(each))))).toEqual(['pyproject.toml', 'requirements-dev.txt', 'dev-requirements.txt', 'web/package.json', 'a/b/c/go.mod'])
})

test('폴더를 직접 열 때는 남의 폴더에 들어가지도 않는다', async () => {
  const opened: string[] = []
  const got = await fromFolder(folder('mine', { 'pyproject.toml': '1', '.env': '2', '.git': { 'package.json': '3' }, node_modules: { x: { 'package.json': '4' } }, web: { 'package.json': '5' } }, opened))
  expect(paths(got)).toEqual(['pyproject.toml', 'web/package.json'])
  expect(opened).toEqual(['mine', 'web'])
})

test.each([
  ['--index-url https://me:pass@example.org/simple', true], ['lib @ git+https://abc123@github.com/a/b', true], ['"_authToken": "npm_abcdefghijklmnopqrst"', true],
  ['api_key = "0123456789abcdef0123"', true], ['-----BEGIN RSA PRIVATE KEY-----', true],
  ['lib @ git+ssh://git@github.com/a/b', false], ['"js-tokens": "^9.0.0"', false], ['"jsonwebtoken": "^9.0.2"', false], ['authors = [{email = "a@example.org"}]', false], ['numpy>=2', false],
])('비밀값으로 보이는 글: %s', (text, want) => expect(hasSecret(text)).toBe(want))

test('비밀값이 든 파일과 큰 파일은 보내지 않고, 보내는 이름에는 폴더가 없다', async () => {
  const got = await ready(fromList([file('b/requirements.txt', 'numpy'), file('requirements.txt', 'https://a:b@c.org'), file('package.json', 'x'.repeat(200_001)), file('pyproject.toml', '[project]'), file('uv.lock', 'v'), file('c/uv.lock', 'v')]))
  expect(got.send).toEqual([{ name: 'pyproject.toml', text: '[project]' }, { name: 'requirements.txt', text: 'numpy' }, { name: 'uv.lock', text: 'v' }])
  expect(got.paths).toEqual(['pyproject.toml', 'b/requirements.txt', 'c/uv.lock'])
  expect(got.kept).toEqual(['package.json (너무 큼)', 'requirements.txt (비밀번호나 열쇠로 보이는 글이 있음)'])
})

test('서버가 아는 이름은 화면도 안다', () => {
  const path = '../../../backend/src/fogmap_web/integrations/sources/depfiles.py' // 글자를 바로 넣으면 vite 가 웹 주소로 바꾼다
  const server = readFileSync(new URL(path, import.meta.url), 'utf-8')
  const block = server.slice(server.indexOf('PYTHON = '), server.indexOf('MAX_TEXT'))
  const names = [...block.matchAll(/"([\w-]+\.[\w.]+|Pipfile|Gemfile)"/g)].map(([, name]) => name!)
  expect(names.length).toBeGreaterThan(14)
  for (const name of names) expect(isToolFile(name), name).toBe(true)
})
