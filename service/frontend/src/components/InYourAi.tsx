import { useQuery } from '@tanstack/react-query'
import { useState } from 'react'
import { BRAND } from '../brand'
import Line from './CopyLine'
import Loaded from './Loaded'
import Tabs from './Tabs'

interface File { path: string; sha256: string; bytes: number }
/** 화면 이미지에 든 /install/install.json (service/scripts/install_files.py). 이름과 판을 화면에 박지 않고 여기서 읽는다. former: 이름을 바꾸기 전의 이름, catalog: Claude Code 가 읽는 목록 파일, module: pip 로 깔았을 때 도구를 띄우는 모듈 */
interface Install { name: string; former: string; catalog: string; version: string; command: string; module: string; wheel: File; skill: File }

async function load(): Promise<Install> {
  const reply = await fetch('/install/install.json')
  // 설치 파일 없이 띄운 개발 서버는 이 주소에 첫 화면(HTML)을 준다
  if (!reply.ok || !reply.headers.get('content-type')?.includes('json')) throw new Error('설치 파일이 없음')
  return reply.json()
}

const useInstall = (enabled: boolean) => useQuery({ queryKey: ['install'], queryFn: load, enabled, retry: false })

const at = (path: string) => new URL(`/install/${path}`, window.location.origin).href

/** Claude Code 에 넣는 줄 */
const claudeCode = ({ name, catalog }: Install) => `claude plugin marketplace add ${at(catalog)}\nclaude plugin install ${name}@${name}`

/** 넣는 세 방법. 여기 적는 줄은 모두 실제로 돌려 본 것이다(이슈 #671): Codex 0.171.0 에 등록하고 도구가 뜨는 것까지.
 * "--" 의 따옴표: npm 으로 깐 codex 를 PowerShell 에서 부르면 따옴표 없는 -- 가 사라진다. bash, zsh 에서도 같은 줄이 된다.
 * pip 는 등록에 도구를 깐 파이썬의 온전한 자리가 적히게 한다(Windows 는 $(…), 나머지는 껍데기가 ~ 를 펴 준다). 그냥 python 이라고 적으면 가상환경 밖에서 연 AI 에서는 뜨지 않는다.
 * macOS 와 리눅스에는 python 이라는 명령이 없는 곳이 많고(python3 만), 시스템의 파이썬에 바로 까는 것도 막혀 있어 처음부터 가상환경에 깐다 */
const WAYS = [
  { tab: 'Claude Code', lines: (info: Install) => [['Claude Code', claudeCode(info)]], hint: 'uv가 필요합니다. 조사 절차, 도구, 대화 옆 진행 지도, 판정 모델 연결이 모두 포함됩니다.' },
  { tab: 'uv', lines: ({ name, wheel, command }: Install) => [['Codex (uv)', `codex mcp add ${name} "--" uvx --from ${at(wheel.path)} ${command}`]],
    hint: 'uv가 필요합니다. 도구만 설치됩니다. 조사 절차는 도구가 안내하고, 대화 옆 진행 지도는 제공되지 않습니다.' },
  { tab: 'pip', lines: ({ name, wheel, module }: Install) => [
    ['Codex (pip, Windows PowerShell)', `python -m pip install ${at(wheel.path)}\ncodex mcp add ${name} "--" "$(python -c 'import sys;print(sys.executable)')" -m ${module}`],
    ['Codex (pip, macOS와 Linux)', `python3 -m venv ~/.${name}-python && ~/.${name}-python/bin/python -m pip install ${at(wheel.path)}\ncodex mcp add ${name} "--" ~/.${name}-python/bin/python -m ${module}`]],
    hint: 'Python 3.11 이상이 필요하고 uv는 없어도 됩니다. Windows와 Ubuntu에서 확인했고, macOS에서는 아직 확인하지 못했습니다. 도구만 설치됩니다. 조사 절차는 도구가 안내하고, 대화 옆 진행 지도는 제공되지 않습니다.' },
] satisfies { tab: string; lines: (info: Install) => [name: string, text: string][]; hint: string }[]

/** id: 한 화면에 여럿이 놓이므로 탭과 내용을 잇는 이름이 달라야 한다 */
function Ways({ info, id, title = (name) => name }: { info: Install; id: string; title?: (name: string) => string }) {
  const [way, setWay] = useState(0)
  const { lines, hint } = WAYS[way]!
  return (
    <>
      <Tabs id={id} label="설치 방법" names={WAYS.map(({ tab }) => tab)} at={way} onPick={setWay} />
      <div role="tabpanel" id={id} aria-labelledby={`${id}-tab-${way}`}>
        {lines(info).map(([name, text]) => <Line key={name} name={title(name)} text={text} />)}
        <p className="hint">{hint}</p>
      </div>
    </>
  )
}

/** 첫 화면 맨 위와 맨 아래의 설치 줄 */
export function InstallLine({ id, again }: { id: string; again?: boolean }) {
  return <Loaded query={useInstall(true)}>{(info) => <Ways info={info} id={id} title={(name) => `${name} 설치${again ? ', 한 번 더' : ''}`} />}</Loaded>
}

const size = (bytes: number) => `${Math.ceil(bytes / 1024)}KB`

function Guide({ info }: { info: Install }) {
  const { name, former, command, version, wheel, skill } = info
  const others = JSON.stringify({ mcpServers: { [name]: { command: 'uvx', args: ['--from', at(wheel.path), command] } } }, null, 2)
  return (
    <>
      <ol>
        <li>
          터미널에서 uv를 설치합니다. 도구를 내려받아 실행하는 패키지 관리자입니다. 이미 있거나 pip를 사용한다면 건너뜁니다.
          <Line name="Windows" text={'powershell -ExecutionPolicy ByPass -c "irm https://astral.sh/uv/install.ps1 | iex"'} />
          <Line name="macOS, Linux" text="curl -LsSf https://astral.sh/uv/install.sh | sh" />
        </li>
        <li>
          터미널을 새로 열고, 방법을 하나 선택해 명령을 실행합니다. 한 번 설치하면 모든 폴더에서 사용할 수 있습니다. 명령은 Windows, macOS, Linux에서 같습니다.
          <Ways info={info} id="ways-guide" />
        </li>
        <li>작업할 폴더에서 AI를 새로 열고 “동아리 회의록에서 할 일을 뽑고 싶어. 필요한 것을 찾아 줘”처럼 요청합니다. 도구 사용 권한을 물으면 허용합니다. 결과는 그 폴더에 저장됩니다.</li>
      </ol>
      <details>
        <summary>다른 AI에 설치</summary>
        <p>2번 대신 MCP 설정 파일에 추가합니다. uv가 필요하고 도구만 설치됩니다. 설정 파일의 위치는 AI마다 다릅니다.</p>
        <Line name="MCP 설정" text={others} />
      </details>
      <details>
        <summary>문제 해결과 업데이트</summary>
        <ul>
          <li><b>uvx를 찾을 수 없음</b> uv를 설치한 뒤 터미널과 AI를 모두 닫고 새로 엽니다.</li>
          <li><b>첫 연결 실패</b> 처음에는 다운로드 때문에 오래 걸립니다. 아래 명령을 한 번 실행하고 AI를 새로 엽니다.
            <Line name="미리 다운로드" text={`uvx --from ${at(wheel.path)} ${name}-steps --help`} />
          </li>
          <li><b>pip에서 ensurepip 오류</b> Ubuntu와 Debian에는 가상환경을 만드는 패키지가 빠져 있습니다. 오류에 적힌 대로 <code>python3-venv</code>를 먼저 설치하고 다시 실행합니다.</li>
          <li><b>업데이트</b> 최신 버전은 {version}입니다. 두 명령을 실행하고 AI를 새로 엽니다.
            <Line name="Claude Code 업데이트" text={`claude plugin marketplace update ${name}\nclaude plugin update ${name}@${name}`} />
            Codex는 제거한 뒤 2번을 다시 실행합니다.
            <Line name="Codex에서 제거" text={`codex mcp remove ${name}`} />
          </li>
          <li><b>이전에 claude mcp add로 설치함</b> 아래 명령으로 제거하고 2번을 실행합니다. 진행하던 조사는 작업 폴더에 남아 있어 이어서 할 수 있습니다.
            <Line name="이전 설치 제거" text={`claude mcp remove --scope user ${former}`} />
          </li>
          <li><b>이전 이름 {former}으로 설치함</b> 그대로 사용해도 됩니다. 아래 두 명령으로 업데이트합니다.
            <Line name="이전 이름으로 업데이트" text={`claude plugin marketplace update ${former}\nclaude plugin update ${former}@${former}`} />
            새 이름으로 바꾸려면 이전 것을 먼저 제거합니다. 둘 다 설치하면 도구와 지도가 중복됩니다. 진행하던 조사와 기기 토큰은 그대로 유지됩니다.
            <Line name="새 이름으로 변경" text={`claude plugin uninstall ${former}@${former}\nclaude plugin marketplace remove ${former}\n${claudeCode(info)}`} />
          </li>
          <li><b>지도만 있고 셋업이 없음</b> 셋업 도구는 패키지 버전을 인터넷에서 확인하므로 권한이 필요합니다. <code>codex exec</code>처럼 비대화형으로 실행하면 권한을 물을 수 없어 거부됩니다. 같은 폴더에서 AI를 대화형으로 열고 “하던 조사를 이어서 셋업까지 만들어 줘”라고 요청합니다. 조사를 처음부터 다시 하지는 않습니다.</li>
        </ul>
        <p className="hint">플러그인 {size(skill.bytes)}, sha256 <code>{skill.sha256}</code>. 설치할 때 Claude Code가 이 값을 확인합니다.</p>
      </details>
    </>
  )
}

/** 쓰던 AI 안에서 쓰는 길(결정 069·075). 로그인하지 않아도 보이고 받을 수 있다. 펼칠 때 설치 파일의 주소를 읽는다. */
export default function InYourAi() {
  const [open, setOpen] = useState(false)
  const install = useInstall(open)
  return (
    <details className="panel in-ai" onToggle={(event) => { if (event.target === event.currentTarget) setOpen(event.currentTarget.open) }}>
      <summary><b>쓰던 AI에서 바로 쓰기</b> <span className="hint">한 번 설치하면 모든 폴더에서</span></summary>
      <p>사용 중인 AI가 작업 폴더에서 바로 조사하고 지도와 셋업을 만듭니다. 자료를 읽고 판단하는 것도 그 AI이고, 읽을 순서는 {BRAND}의 판정 모델이 제안합니다(데이터를 보내기 전에 동의를 구합니다). 로그인하지 않아도 됩니다.</p>
      {open && <Loaded query={install}>{(info) => <Guide info={info} />}</Loaded>}
    </details>
  )
}
