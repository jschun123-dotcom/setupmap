/**
 * 고른 폴더에서 도구 목록 파일만 가려낸다. 가리는 일은 모두 브라우저 안에서 하고, 고르지 않은 파일은 이름도 보내지 않는다.
 * 아는 이름은 서버(integrations/sources/depfiles.py NAMES·ALIKE)와 같다.
 */
const NAMES = new Set(['pyproject.toml', 'requirements.txt', 'environment.yml', 'environment.yaml', 'Pipfile', 'setup.cfg', 'package.json', 'uv.lock',
  'go.mod', 'Cargo.toml', 'Gemfile', 'composer.json', 'pom.xml', 'build.gradle', 'build.gradle.kts', 'pubspec.yaml', 'Package.swift'])
const REQUIREMENTS = /^(?:[\w.-]*[-_.])?requirements[\w.-]*\.txt$/
/** 받아 온 남의 코드와 만들어진 것. 점으로 시작하는 폴더(.git, .venv)는 이름과 상관없이 들어가지 않는다. */
const NOT_MINE = new Set(['node_modules', 'venv', 'env', 'site-packages', '__pycache__', 'dist', 'build', 'target', 'vendor', 'Pods'])
const DEPTH = 3
const MAX_FILES = 20 // 서버가 한 번에 받는 수
const MAX_TEXT = 200_000

export const isToolFile = (name: string) => NAMES.has(name) || REQUIREMENTS.test(name)
export const opensFolder = (name: string) => !name.startsWith('.') && !NOT_MINE.has(name)

/** 주소 속 비밀번호(https://이름:암호@…), 알려진 열쇠 모양, "token = 긴 글". git@github.com 은 비밀이 아니다. */
const SECRET = [
  /:\/\/(?!git@)[^/\s"'@]+@/, /-----BEGIN [A-Z ]*PRIVATE KEY/, /\b(?:gh[pousr]_|github_pat_|glpat-|sk-|xox[abpr]-|npm_|hf_|pypi-)[A-Za-z0-9_-]{16,}/, /\bAKIA[0-9A-Z]{16}\b/,
  /(?:token|password|passwd|secret|api[_-]?key)["']?\s*[:=]\s*["']?[A-Za-z0-9_\-/+]{16,}/i,
]
export const hasSecret = (text: string) => SECRET.some((each) => each.test(text))

/** 고른 폴더 아래의 자리(폴더 이름은 뺌)와 파일 */
export interface Found { path: string; file: File }

const deep = (path: string) => path.split('/').length - 1

/** <input webkitdirectory> 가 준 파일 전부에서. */
export function fromList(files: Iterable<File>): Found[] {
  return [...files].map((file) => ({ file, path: file.webkitRelativePath.split('/').slice(1).join('/') || file.name }))
    .filter(({ path, file }) => isToolFile(file.name) && deep(path) <= DEPTH && path.split('/').slice(0, -1).every(opensFolder))
}

/** 폴더 하나를 읽는 브라우저의 손잡이. 타입스크립트의 기본 타입에 아직 없는 부분만 적는다. */
export interface Folder { kind: 'directory'; name: string; values(): AsyncIterable<Folder | { kind: 'file'; name: string; getFile(): Promise<File> }> }

/** 필요한 폴더만 열며 찾는다(크롬, 엣지). node_modules 처럼 큰 폴더에는 들어가지 않는다. */
export async function fromFolder(folder: Folder, at = '', level = 0): Promise<Found[]> {
  const out: Found[] = []
  for await (const each of folder.values()) {
    if (each.kind === 'file') {
      if (isToolFile(each.name)) out.push({ path: at + each.name, file: await each.getFile() })
    } else if (level < DEPTH && opensFolder(each.name)) out.push(...await fromFolder(each, `${at}${each.name}/`, level + 1))
  }
  return out
}

export interface Ready {
  /** 서버에 보내는 것. 이름은 폴더를 뺀 파일 이름만 */
  send: { name: string; text: string }[]
  /** 읽은 자리. 화면에만 보인다 */
  paths: string[]
  /** 비밀값으로 보이는 글이 있거나 너무 커서 보내지 않은 자리와 까닭. 화면에만 보인다 */
  kept: string[]
}

/** 얕은 폴더부터 스무 개까지 읽는다. */
export async function ready(found: Found[]): Promise<Ready> {
  const out: Ready = { send: [], paths: [], kept: [] }
  const has = new Set(found.map(({ path }) => path))
  const sorted = [...found].sort((a, b) => deep(a.path) - deep(b.path) || a.path.localeCompare(b.path))
  for (const { path, file } of sorted) {
    // uv.lock 에는 딸린 것까지 다 적혀 있다. 같은 폴더에 원래 목록이 있으면 그것만 본다
    if (file.name === 'uv.lock' && has.has(path.replace(/uv\.lock$/, 'pyproject.toml'))) continue
    if (out.send.length === MAX_FILES) break
    const text = file.size > MAX_TEXT * 4 ? null : await file.text()
    if (text === null || text.length > MAX_TEXT) out.kept.push(`${path} (너무 큼)`)
    else if (hasSecret(text)) out.kept.push(`${path} (비밀번호나 열쇠로 보이는 글이 있음)`)
    else {
      out.send.push({ name: file.name, text })
      out.paths.push(path)
    }
  }
  return out
}
