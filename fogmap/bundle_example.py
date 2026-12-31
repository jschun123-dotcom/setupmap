"""셋업 묶음의 첫 작업 예제 칸(형식 3, 이슈 #206). fogmap.bundle이 부른다.

묶음이 '설치됨'에서 멈추지 않고 첫 작업(조사에서 고른 자료·방법·지표로 한 번 돌려 기대 결과를 냄)까지
담게 한다. 묶음 정의 맨 위 "format": 3 과 "example" 칸(형식 2의 칸은 모두 그대로 받음):

    "example": {
      "title": "위성 원격 측정 이상 탐지 기준선 한 번",
      "dir": "example",                          정의 파일 폴더 기준 상대 경로(그 폴더 안만)
      "files": ["esa_adb_baseline.py", "README.md"],   dir 기준 상대 경로. 묶음 files/example/ 아래로 복사
      "service": "python-runtime",              돌릴 바탕: 구성의 run.service(그 이미지에서 돌림)
      "packages": ["scikit-learn", "pandas"],   먼저 깔 것: 구성의 package.name(pypi만, 판은 구성에 고정된 것)
      "command": ["python", "esa_adb_baseline.py", "--out", "./work"],   files 가운데 하나를 실행하는 꼴
      "data": [{"pick": {"seq": 548, "item": 40}, "url": "https://…", "max_mb": 100}],
      "method": [{"seq": 551, "item": 63}],     고른 방법(pick 사건, slot method)
      "metric": [{"seq": 549, "item": 42}],     고른 지표(pick 사건, slot metric)
      "expect": [{"key": "windowed_iforest.F0.5_e", "min": 0.10, "max": 0.13}],
      "seconds": 1800                           한 번 돌리는 시간 한도(1~3600초)
    }

검사(문제 하나라도 있으면 거부)
- method·metric·data의 pick: 그 조사 기록의 고름 사건(pick/picked)이고 항목이 맞으며, 그 항목의 마지막 고름 결정이
  picked이고, 그 사건의 slot이 각각 method·metric·data여야 함. 고르지 않은 방법·지표·자료는 넣을 수 없음(G7)
  여러 기록 묶음(runs)이면 pick.run(구성의 pick.run과 같은 규칙)
- data.url: 그 자료 항목의 기록 출처(모으기·되살림·읽음) 주소와 같거나 그 주소 아래(주소 뒤에 /…)여야 하고,
  다른 항목의 출처 주소가 아니어야 함. max_mb는 0보다 크고 100 이하(방향 문서 6절: 내려받는 원자료는 한 번에 약
  100 MB까지)이며 data 전체 합도 100 이하
- files: dir 아래의 받는 종류 글 파일(점으로 시작하지 않는 .py .md .txt .json …, 확장자 목록은 bundle.COPY_EXTS),
  링크 없음, 실제 경로가 dir 안, UTF-8 글, 파일 하나 256 KB 이하. 비밀값 모양은 만든 파일 전체를 bundle이 다시 봄
- command: 구성의 run.command와 같은 규칙(셸을 거치는 꼴·인터프리터 한 줄 실행·비밀 인자 거부)에 더해,
  인자 가운데 하나가 files의 파일이어야 함(묶음에 든 스크립트를 실행)
- service: 이미지가 있는 구성의 run.service. packages: 그 이름의 pypi 패키지 구성이 있어야 함
- expect: 하나 이상, key는 점으로 이은 이름(결과 JSON 안 경로), min ≤ max인 수

연습 예제(형식 4, 이슈 #295): example에 service·data·method·metric이 하나도 없는 것. 쓰던 AI가 셋업을 만들며 쓰는 짧은 코드로,
우리는 돌리지 않고 가이드에 돌리는 줄만 적음. 칸은 title·explain·dir·files(하나)·packages·uses·command·expect·seconds(60까지).
- packages: 이 셋업의 꾸러미 가운데 예제가 쓰는 것(하나 이상, 한 등록소만)
- uses: 코드에서 부르는 이름과 꾸러미 이름이 다르거나 함께 깔리는 꾸러미인 것({"PIL": "pillow", "numpy": "numpy"})
- 코드 글에서 보는 것: 표준 라이브러리, packages, uses 밖의 것을 부르지 않음 / 인터넷, 키(환경 변수), 입력 받기, 다른 프로그램 실행,
  코드 글 실행이 없음 / packages를 실제로 부름. 글로만 보므로 꾸러미가 안에서 하는 일과 일부러 숨긴 것은 보지 못함

결과 읽기(띄우기 검사가 씀, 이슈 #207): 예제는 결과를 JSON 객체로 표준 출력에 찍는다. read_result는 출력에서
줄 머리의 { 로 시작하는 마지막 JSON 객체를 결과로 읽고, judge는 expect의 칸마다 범위 안인지 본다.
"""

import ast
import json
import math
import os
import re
import sys
from pathlib import Path

DATA_MB_LIMIT = 100          # 방향 문서 6절 '어디까지': 내려받는 원자료는 한 번에 약 100 MB
FILE_KB_LIMIT = 256          # 예제 파일 하나(글 파일만)
SECONDS_LIMIT = 3600         # 방향 문서 6절: 세션 하나 분량(약 1시간)
EXAMPLE_KEYS = {"title", "dir", "files", "service", "packages", "command", "data", "method", "metric",
                "expect", "seconds"}
DATA_KEYS = {"pick", "url", "max_mb"}
EXPECT_KEYS = {"key", "min", "max"}
KEY_RE = re.compile(r"^[A-Za-z0-9_][A-Za-z0-9_.-]*(?:\.[A-Za-z0-9_][A-Za-z0-9_.-]*)*$")
SLOT_OF = {"data": "data", "method": "method", "metric": "metric"}
SLOT_NAMES = {"data": "자료", "method": "방법", "metric": "지표"}


def _num(x):
    return isinstance(x, (int, float)) and not isinstance(x, bool) and math.isfinite(x)


def _rel_ok(p):
    """정의 폴더(또는 dir) 기준 상대 경로: / 구분, 빈 칸·.·.. 없음, 절대·드라이브 아님."""
    return (isinstance(p, str) and p != "" and "\\" not in p and not p.startswith("/") and ":" not in p
            and all(x not in ("", ".", "..") for x in p.split("/")))


def check_example(defn, ctx, base):
    """형식 3 예제 칸 검사: 문제 목록. ctx는 bundle.check_definition의 것, base는 정의 파일 폴더."""
    from . import bundle as b
    ex = defn.get("example")
    if "example" not in defn:
        return ["\"format\": 3 정의에는 첫 작업 예제 칸(example)이 꼭 있어야 함"]
    if not isinstance(ex, dict):
        return ["example이 객체가 아님"]
    who = "예제"
    if defn.get("format", 1) >= 4 and not set(ex) & {"service", "data", "method", "metric"}:
        return _check_practice(who, ex, defn, base)
    out = [f"{who}: 모르는 칸 {k}" for k in sorted(set(ex) - EXAMPLE_KEYS)]
    for k in sorted(EXAMPLE_KEYS - set(ex)):
        out.append(f"{who}: {k} 칸이 없음")
    if "title" in ex and not b._text(ex["title"]):
        out.append(f"{who}: title이 비어 있지 않은 글이 아님")

    # 고른 방법·지표·자료: 고름 사건이고 자리(slot)가 맞아야 함
    used = {}
    for field in ("method", "metric"):
        picks = ex.get(field)
        if field not in ex:
            continue
        if not isinstance(picks, list) or not picks:
            out.append(f"{who}: {field}가 고름 사건(seq·item) 하나 이상 든 목록이 아님")
            continue
        for i, pick in enumerate(picks, 1):
            out += _slot_pick(f"{who} {field}[{i}]", field, pick, ctx, used)
    out += _data_problems(who, ex, ctx, used)

    files, p = example_files(ex, base)
    out += p
    names = set(ex["files"]) if not p and isinstance(ex.get("files"), list) else set()
    out += _command_problems(who, ex, names)
    out += _runtime_problems(who, ex, defn)
    out += _expect_problems(who, ex)
    if "seconds" in ex and not (b._pos_int(ex["seconds"]) and ex["seconds"] <= SECONDS_LIMIT):
        out.append(f"{who}: seconds(시간 한도)가 1~{SECONDS_LIMIT} 사이 정수가 아님")
    return out


def _slot_pick(who, field, pick, ctx, used):
    from . import bundle as b
    run, events, p = b._pick_run(who, pick, ctx)
    if p:
        return p
    out = b._pick_problems(who, who, pick, events, used, run)
    ev = events.get(pick.get("seq")) if isinstance(pick, dict) and isinstance(pick.get("seq"), int) else None
    if not ev or ev.get("step") != "pick" or ev.get("result") != "picked" or ev.get("item") != pick.get("item"):
        return out                                 # 고름 사건이 아님은 _pick_problems가 알림
    want = SLOT_OF[field]
    if ev.get("slot") != want:
        out.append(f"{who}: seq {pick['seq']} 고름 사건의 자리(slot)가 {want}({SLOT_NAMES[field]})가 아니라 "
                   f"{ev.get('slot')}(고르지 않은 {SLOT_NAMES[field]}는 넣지 않음, G7)")
    return out


def _data_problems(who, ex, ctx, used):
    from . import bundle as b
    data = ex.get("data")
    if "data" not in ex:
        return []
    if not isinstance(data, list) or not data:
        return [f"{who}: data가 받을 자료 하나 이상 든 목록이 아님"]
    out, total = [], 0
    for i, d in enumerate(data, 1):
        w = f"{who} data[{i}]"
        if not isinstance(d, dict) or set(d) != DATA_KEYS:
            out.append(f"{w}: {{\"pick\": 고름 사건, \"url\": 받을 주소, \"max_mb\": 크기 한도}} 꼴이어야 함")
            continue
        p = _slot_pick(w, "data", d["pick"], ctx, used)
        out += p
        url = d["url"]
        if not (isinstance(url, str) and b.URL_RE.match(url)):
            out.append(f"{w}: url이 http(s) 주소가 아님(사용자 정보·공백·괄호·꺾쇠 없이)")
        elif url_path_problem(url):
            out.append(f"{w}: url 경로에 {url_path_problem(url)}(출처 밖을 가리킬 수 있음)")
        elif not p:
            _, events, _ = b._pick_run(w, d["pick"], ctx)
            out += _data_url_problems(w, url, d["pick"]["item"], events)
        mb = d["max_mb"]
        if not (_num(mb) and 0 < mb <= DATA_MB_LIMIT):
            out.append(f"{w}: max_mb(받는 크기 한도, MB)가 0보다 크고 {DATA_MB_LIMIT} 이하인 수가 아님(방향 문서 6절)")
        else:
            total += mb
    if total > DATA_MB_LIMIT:
        out.append(f"{who}: data의 max_mb 합 {total:g}MB가 {DATA_MB_LIMIT}MB를 넘음(방향 문서 6절: 한 번에 약 100 MB)")
    return out


# 경로 우회(검토 2/2 지적 2): 글자 앞부분만 보면 출처/../다른곳 이 통과함. 점 경로·인코딩된 점·빗금·역빗금은 받지 않음
_DOTTY = re.compile(r"%2e|%2f|%5c|\\", re.I)


def url_path_problem(url):
    """받을 주소의 경로가 우회 꼴이면 까닭, 아니면 None."""
    from urllib.parse import urlsplit
    path = urlsplit(url).path
    if _DOTTY.search(path):
        return "인코딩된 점·빗금(%2e %2f %5c)이나 역빗금이 있음"
    segs = path.split("/")[1:]
    if any(x in (".", "..") for x in segs):
        return "점 경로(. ..)가 있음"
    if any(x == "" for x in segs[:-1]):
        return "빈 경로 토막(//)이 있음"
    return None


def _under(url, src):
    """url이 src와 같거나 그 아래인지: 방식·호스트(대소문자 무시)가 같고, 경로 토막이 src의 토막으로 시작하며,
    아래 주소에는 물음표·# 뒤 글이 없음. 경로 우회 꼴은 url_path_problem이 먼저 거름."""
    from urllib.parse import urlsplit
    if url == src:
        return True
    u, s = urlsplit(url), urlsplit(src)
    if (u.scheme.lower(), u.netloc.lower()) != (s.scheme.lower(), s.netloc.lower()) or u.query or u.fragment:
        return False
    us, ss = u.path.split("/"), s.path.rstrip("/").split("/")
    return len(us) > len(ss) and us[:len(ss)] == ss


def _data_url_problems(who, url, item, events):
    """받을 주소가 그 자료 항목의 기록 출처(같거나 그 아래)이고, 다른 항목의 출처 주소는 아닌지."""
    from .bundle import ITEM_STEPS
    own = {e.get("source") for e in events.values() if e.get("item") == item and e.get("step") in ITEM_STEPS}
    own = {s for s in own if isinstance(s, str) and s.startswith(("http://", "https://"))}
    if not any(_under(url, s) for s in own):
        return [f"{who}: url이 자료 항목 {item}의 기록(모으기·되살림·읽음) 출처 주소나 그 아래가 아님(기록에 없는 곳에서 받지 않음)"]
    other = sorted({e.get("item") for e in events.values() if e.get("item") != item
                    and e.get("step") in ITEM_STEPS and e.get("source") == url}, key=str)
    if other:
        return [f"{who}: url이 다른 항목({', '.join(map(str, other))})의 기록 출처이기도 해 자료 항목 {item}만 가리키지 못함"]
    return []


def example_files(ex, base):
    """예제 파일 ([(묶음 안 경로, 실제 경로)], 문제). 검사를 통과한 것만 make_files가 읽음."""
    from . import bundle as b
    who = "예제"
    d, files = ex.get("dir"), ex.get("files")
    if "dir" not in ex or "files" not in ex:
        return [], []                              # 칸 없음은 이미 알림
    if not _rel_ok(d):
        return [], [f"{who}: dir이 정의 파일 폴더 안 상대 경로(/로 구분, 빈 칸·.·.. 없이)가 아님"]
    if not isinstance(files, list) or not files:
        return [], [f"{who}: files가 예제 파일 경로 하나 이상 든 목록이 아님"]
    if base is None:
        return [], [f"{who}: 정의 파일 폴더를 몰라 예제 파일을 찾을 수 없음(명령은 정의 파일 경로로 알아냄)"]
    out, found = [], []
    base_real = os.path.realpath(base)
    parts = d.split("/")
    for i in range(1, len(parts) + 1):
        if b._is_link(os.path.join(base, *parts[:i])):
            return [], [f"{who}: dir {d}의 {'/'.join(parts[:i])}가 링크(링크는 묶음에 넣지 않음)"]
    root = os.path.join(base, *parts)
    root_real = os.path.realpath(root)
    if os.path.commonpath([root_real, base_real]) != base_real or not os.path.isdir(root):
        return [], [f"{who}: dir {d}가 정의 파일 폴더 안의 폴더가 아님"]
    if not all(isinstance(f, str) for f in files) or len(set(files)) != len(files):
        return [], [f"{who}: files가 겹치지 않는 경로(글) 목록이 아님"]
    for f in files:
        w = f"{who}: 파일 {f}"
        if not _rel_ok(f):
            out.append(f"{w}가 dir 안 상대 경로(/로 구분, 빈 칸·.·.. 없이)가 아님")
            continue
        if not b._copyable(f.split("/")[-1]) or any(x.startswith(".") for x in f.split("/")):
            out.append(f"{w}가 받는 종류(점으로 시작하지 않는 글·문서·스크립트 파일)가 아님")
            continue
        fp = root
        link = False
        for x in f.split("/"):
            fp = os.path.join(fp, x)
            if b._is_link(fp):
                link = True
                break
        if link:
            out.append(f"{w}에 링크가 있음(링크는 묶음에 넣지 않음)")
            continue
        real = os.path.realpath(fp)
        if os.path.commonpath([real, root_real]) != root_real or not os.path.isfile(fp):
            out.append(f"{w}가 dir 안에 없음")
            continue
        if os.path.getsize(fp) > FILE_KB_LIMIT * 1024:
            out.append(f"{w}가 {FILE_KB_LIMIT}KB를 넘음(자료는 묶음에 넣지 않고 data로 받음)")
            continue
        try:
            with open(fp, encoding="utf-8") as fh:
                fh.read()
        except (UnicodeDecodeError, OSError):
            out.append(f"{w}가 UTF-8 글 파일이 아님(묶음에는 글 파일만 넣음)")
            continue
        found.append((f"files/example/{f}", fp))
    return found, out


def _command_problems(who, ex, names):
    from . import bundle as b
    cmd = ex.get("command")
    if "command" not in ex:
        return []
    if not (isinstance(cmd, list) and cmd and all(b._text(x) for x in cmd)):
        return [f"{who}: command가 비어 있지 않은 글 목록이 아님"]
    out = []
    shell, code = b._shell_inline(cmd), b._inline_code(cmd)
    if shell:
        out.append(f"{who}: command가 셸({shell})을 거쳐 명령 글을 돌리는 꼴. 프로그램과 인자를 목록으로 바로 적을 것")
    elif code:
        out.append(f"{who}: command가 인터프리터({code})에 코드 글을 인자로 넘기는 꼴. files의 스크립트를 실행할 것")
    for x in cmd:
        for tok in x.split():
            if b.SECRET_FLAG_RE.match(tok):
                out.append(f"{who}: command에 비밀값 인자 {tok.split('=')[0]}")
    if names and not shell and not code:
        target, why = run_target(cmd)
        if target is None:
            out.append(f"{who}: command의 실행 대상을 알 수 없음({why}). 받는 꼴: 인터프리터 [옵션] 스크립트 [인자]")
        elif target not in names:
            out.append(f"{who}: command가 실행하는 {target}이 files의 파일이 아님(묶음에 든 스크립트를 실행하는 꼴만)")
    return out


# 실행 대상 찾기(검토 1/2 지적 4): 인자 아무 데나 파일 이름이 있으면 통과하던 길(python other.py 예제.py)을 막음.
# 인터프리터 뒤 옵션을 건너뛴 첫 인자가 실행 대상. 값을 받는 옵션은 그 값도 건너뜀. 모듈·코드 실행(-m 등)은 대상 아님
# 인터프리터마다 (값을 받는 옵션, 값 없이 받는 옵션, 짧은 옵션을 붙여 쓸 때 받는 글자). 목록에 없는 옵션은 거부:
# --version·--help·-V·node --check처럼 예제를 돌리지 않고 끝나는 옵션이 통과하던 길(검토 3/3 지적 2)을 막으려고
# 막을 것을 하나씩 적지 않고 받을 것만 적음. 모듈·코드 실행(-m -c -e …)도 목록에 없어 거부됨
INTERPRETERS = {
    "python": ({"-W", "-X"}, {"-u", "-B", "-O", "-OO", "-E", "-s", "-S", "-I", "-P", "-q", "-b", "-bb"}, set("uBOEsSIPqb")),
    "node": ({"--require", "-r", "--import"}, {"--no-warnings", "--enable-source-maps", "--max-old-space-size"}, set()),
    "rscript": (set(), {"--vanilla", "--no-save", "--no-restore", "--quiet"}, set()),
    "ruby": ({"-I", "-r"}, {"-w", "-W"}, set()),
    "perl": ({"-I", "-M"}, {"-w", "-W", "-T", "-t"}, set()),
    "julia": ({"--project", "-t", "--threads"}, {"-q", "--quiet", "--startup-file"}, set()),
}
PY_RE = re.compile(r"^python(?:\d+(?:\.\d+)?)?$")


def run_target(cmd):
    """(실행하는 파일의 files 안 경로, 모를 때 까닭). 인터프리터 뒤 옵션을 건너뛴 첫 인자.
    ./파일 직접 실행은 받지 않음(검토 2/2 지적 3): 묶음은 파일 글만 옮겨 실행 권한·shebang을 보존하지 않아 새 묶음에서 실패함."""
    from .bundle import _exe_name
    head = cmd[0]
    if head.startswith("./"):
        return None, f"{head}를 직접 실행하는 꼴. 묶음은 실행 권한·shebang을 보존하지 않으니 인터프리터로 실행할 것(python {head.removeprefix('./')})"
    exe = _exe_name(head)
    kind = "python" if PY_RE.match(exe) else exe
    if kind not in INTERPRETERS or "/" in head:
        return None, f"{head}는 아는 인터프리터가 아니고 ./로 시작하는 파일도 아님"
    takes_value, plain, letters = INTERPRETERS[kind]
    i = 1
    while i < len(cmd):
        x = cmd[i]
        if x == "--":
            i += 1
            break
        if not x.startswith("-") or x == "-":
            break
        flag = x.split("=", 1)[0]
        bundled = letters and not x.startswith("--") and len(x) > 2 and set(x[1:]) <= letters
        if flag not in takes_value and flag not in plain and not bundled:
            return None, (f"{exe}의 옵션 {flag}는 받지 않음(받는 옵션: "
                          f"{', '.join(sorted(takes_value | plain))}). 예제를 돌리지 않고 끝나거나 파일이 아닌 것을 실행할 수 있음")
        i += 2 if flag in takes_value and "=" not in x else 1
    if i >= len(cmd) or cmd[i] == "-":
        return None, "실행할 스크립트가 없음"
    t = cmd[i]
    return (t[2:] if t.startswith("./") else t), ""


def _runtime_problems(who, ex, defn):
    comps = [c for c in defn.get("components") or [] if isinstance(c, dict)]
    out = []
    if "service" in ex:
        svcs = {(c.get("run") or {}).get("service") for c in comps if isinstance(c.get("run"), dict)}
        if not (isinstance(ex["service"], str) and ex["service"] in svcs):
            out.append(f"{who}: service가 이 묶음 구성의 run.service가 아님(예제를 돌릴 이미지)")
    if "packages" in ex:
        pk = ex["packages"]
        have = {(c.get("package") or {}).get("name"): (c.get("package") or {}).get("registry")
                for c in comps if isinstance(c.get("package"), dict)}
        if not isinstance(pk, list) or not all(isinstance(x, str) for x in pk) or len(set(pk)) != len(pk):
            out.append(f"{who}: packages가 겹치지 않는 패키지 이름 목록이 아님(깔 것이 없으면 빈 목록)")
        else:
            for x in pk:
                if x not in have:
                    out.append(f"{who}: 패키지 {x}가 이 묶음 구성의 package.name이 아님(고른 판 고정 패키지만 깖)")
                elif have[x] != "pypi":
                    out.append(f"{who}: 패키지 {x}가 pypi가 아님(예제 설치는 지금 pypi만)")
    return out


def _expect_problems(who, ex):
    exp = ex.get("expect")
    if "expect" not in ex:
        return []
    if not isinstance(exp, list) or not exp:
        return [f"{who}: expect가 기대 결과(key·min·max) 하나 이상 든 목록이 아님"]
    out, keys = [], set()
    for i, e in enumerate(exp, 1):
        w = f"{who} expect[{i}]"
        if not isinstance(e, dict) or set(e) != EXPECT_KEYS:
            out.append(f"{w}: {{\"key\": 결과 칸 이름, \"min\": 수, \"max\": 수}} 꼴이어야 함")
            continue
        if not (isinstance(e["key"], str) and KEY_RE.match(e["key"])):
            out.append(f"{w}: key가 점으로 이은 칸 이름(영문·숫자·_.-)이 아님")
        elif e["key"] in keys:
            out.append(f"{w}: key {e['key']}가 두 번")
        else:
            keys.add(e["key"])
        if not (_num(e["min"]) and _num(e["max"])) or e["min"] > e["max"]:
            out.append(f"{w}: min·max가 수가 아니거나 min이 max보다 큼")
    return out


# ---------------------------------------------------------------- 연습 예제(형식 4)

PRACTICE_KEYS = {"title", "explain", "dir", "files", "packages", "uses", "command", "expect", "seconds"}
PRACTICE_SECONDS = 60
LANG = {"pypi": (".py", "python"), "npm": (".mjs", "node")}
NODE_BUILTINS = {"assert", "buffer", "crypto", "events", "fs", "module", "os", "path", "perf_hooks", "querystring", "readline", "stream",
                 "string_decoder", "timers", "url", "util", "v8", "zlib"}
# 표준 라이브러리지만 인터넷, 다른 프로그램, 화면 창, 코드 글 실행으로 나가는 것
PY_BANNED = {"socket", "ssl", "socketserver", "http", "ftplib", "smtplib", "poplib", "imaplib", "telnetlib", "nntplib", "xmlrpc", "webbrowser",
             "subprocess", "pty", "ctypes", "importlib", "runpy", "tkinter", "turtle", "getpass"}
PY_CALLS = {"input", "eval", "exec", "__import__", "compile"}
PY_OS = {"environ", "environb", "getenv", "system", "popen", "startfile"}
URL_IN_CODE = re.compile(r"(?:https?|wss?|ftp)://(?!(?:www\.)?(?:example\.(?:com|org|net)|w3\.org)(?:[/:?#\"'\s]|$))", re.I)
NODE_IMPORT = re.compile(r"""(?:\bfrom\s*|\bimport\s*\(?\s*|\brequire\s*\(\s*)(["'])([^"']+)\1""")
NODE_BANNED = re.compile(r"\bfetch\s*\(|\bWebSocket\b|\bXMLHttpRequest\b|\bprocess\s*\.\s*env\b|\beval\s*\(|\bnew\s+Function\b")


def _same(a, b):
    return re.sub(r"[-_.]+", "-", a).lower() == re.sub(r"[-_.]+", "-", b).lower()


def imports(code, registry):
    """코드가 부르는 바깥 이름(맨 앞 이름만, 표준 라이브러리와 막는 것 포함). 파이썬 문법이 틀리면 SyntaxError."""
    if registry == "npm":
        names = [m[2].removeprefix("node:") if m[2].startswith("node:") else m[2] for m in NODE_IMPORT.finditer(code)]
        return {"/".join(n.split("/")[:2 if n.startswith("@") else 1]) for n in names}
    out = set()
    for node in ast.walk(ast.parse(code)):
        if isinstance(node, ast.Import):
            out |= {a.name.split(".")[0] for a in node.names}
        elif isinstance(node, ast.ImportFrom):
            out.add("." if node.level else node.module.split(".")[0])
    return out


def outside(code, registry):
    """표준 라이브러리가 아닌 이름들."""
    return imports(code, registry) - (NODE_BUILTINS if registry == "npm" else set(sys.stdlib_module_names))


def _reaches_out(code, registry):
    """인터넷, 키, 사람 입력, 다른 프로그램으로 나가는 곳. 파이썬은 문법 나무로, 노드는 글로 봄."""
    if registry == "npm":
        node_all = {"http", "https", "http2", "net", "tls", "dgram", "dns", "child_process", "cluster", "vm", "worker_threads", "repl", "inspector"}
        found = {m[0].strip() for m in NODE_BANNED.finditer(code)} | (imports(code, registry) & node_all)
        return sorted(found | ({"인터넷 주소"} if URL_IN_CODE.search(code) else set()))
    found, tree = imports(code, registry) & PY_BANNED, ast.parse(code)
    docs = {id(n.value) for n in ast.walk(tree) if isinstance(n, ast.Expr)}          # 설명 글의 주소는 여는 것이 아님
    for n in ast.walk(tree):
        if isinstance(n, ast.Name) and n.id in PY_CALLS and isinstance(n.ctx, ast.Load):
            found.add(n.id)
        elif isinstance(n, ast.Attribute) and isinstance(n.value, ast.Name) and n.value.id == "os" and n.attr in PY_OS:
            found.add(f"os.{n.attr}")
        elif isinstance(n, ast.ImportFrom) and n.module == "os":
            found |= {f"os.{a.name}" for a in n.names if a.name in PY_OS}
        elif isinstance(n, ast.ImportFrom) and n.module == "urllib":
            found |= {f"urllib.{a.name}" for a in n.names if a.name != "parse"}
        elif isinstance(n, (ast.Import, ast.ImportFrom)):
            names = [n.module or ""] if isinstance(n, ast.ImportFrom) else [a.name for a in n.names]
            found |= {x for x in names if x.split(".")[0] == "urllib" and x != "urllib.parse"}
        elif isinstance(n, ast.Constant) and isinstance(n.value, str) and id(n) not in docs and URL_IN_CODE.search(n.value):
            found.add("인터넷 주소")
    return sorted(found)


def _check_practice(who, ex, defn, base):
    from . import bundle as b
    out = [f"{who}: 모르는 칸 {k}" for k in sorted(set(ex) - PRACTICE_KEYS)]
    out += [f"{who}: {k} 칸이 없음" for k in sorted(PRACTICE_KEYS - {"uses"} - set(ex))]
    out += [f"{who}: {k}이 비어 있지 않은 글이 아님" for k in ("title", "explain") if k in ex and not b._text(ex[k])]
    if "seconds" in ex and not (b._pos_int(ex["seconds"]) and ex["seconds"] <= PRACTICE_SECONDS):
        out.append(f"{who}: seconds(시간 한도)가 1~{PRACTICE_SECONDS} 사이 정수가 아님")
    out += _expect_problems(who, ex)
    found, p = example_files(ex, base)
    out += p
    have = {c["package"]["name"]: c["package"].get("registry") for c in defn.get("components") or []
            if isinstance(c, dict) and isinstance(c.get("package"), dict) and isinstance(c["package"].get("name"), str)}
    pk, uses = ex.get("packages"), ex.get("uses", {})
    if not isinstance(pk, list) or not pk or not all(isinstance(x, str) and x in have for x in pk):
        return out + [f"{who}: packages는 이 셋업의 꾸러미 이름 하나 이상이어야 함. 있는 것: {', '.join(have) or '없음'}"]
    if not isinstance(uses, dict) or not all(b._text(v) for v in uses.values()):
        return out + [f"{who}: uses는 {{\"코드에서 부르는 이름\": \"꾸러미 이름\"}} 꼴이어야 함"]
    registries = {have[x] for x in pk}
    if len(registries) != 1 or not registries <= set(LANG):
        return out + [f"{who}: packages가 한 등록소(pypi 또는 npm)의 것이 아님"]
    registry = registries.pop()
    ending, program = LANG[registry]
    if len(found) != 1 or not found[0][0].endswith(ending):
        return out + ([] if p else [f"{who}: 연습 예제의 파일은 {ending} 하나여야 함"])
    if ex.get("command") != [program, found[0][0]]:
        out.append(f"{who}: command는 [\"{program}\", \"{found[0][0]}\"] 이어야 함")
    with open(found[0][1], encoding="utf-8") as f:
        code = f.read()
    try:
        names = outside(code, registry)
        reach = _reaches_out(code, registry)
    except (SyntaxError, ValueError) as e:
        return out + [f"{who}: 코드를 파이썬으로 읽을 수 없음({getattr(e, 'lineno', None) or '?'}줄)"]
    if reach:
        out.append(f"{who}: 인터넷, 키, 입력, 다른 프로그램 없이 돌아야 하는데 코드에 있음: {', '.join(reach)}. 자료는 코드 안에서 작게 만들 것")
    of = {n: uses.get(n) or next((x for x in pk if _same(n, x)), None) for n in names - set(reach)}
    if lost := sorted(n for n, x in of.items() if x is None):
        out.append(f"{who}: 셋업의 꾸러미인지 알 수 없는 이름을 부름: {', '.join(lost)}. 셋업의 꾸러미거나 그것과 함께 깔리는 것이면 "
                   "uses에 {\"부르는 이름\": \"꾸러미 이름\"}으로 적고, 아니면 쓰지 말 것")
    if idle := [x for x in pk if not any(v and _same(v, x) for v in of.values())]:
        out.append(f"{who}: packages에 적은 꾸러미를 코드가 부르지 않음: {', '.join(idle)}")
    return out


def run_line(row):
    """연습 예제를 셋업 폴더에서 돌리는 줄."""
    program, path = row["command"]
    return f".venv\\Scripts\\python {path}" if program == "python" else f"node {path}"


def service_line(row, comps):
    """바탕(service)이 있는 예제를 셋업 폴더에서 돌리는 줄(형식 7부터). 그 서비스의 컨테이너를 하나 띄워 그 안에서 깔고 돌린다: 도구가 이미지에만 있을 수 있다.
    명령은 이미지의 시작 프로그램을 거치지 않고 그대로 돈다(up_k8s 와 같음). 한 번 쓰고 지우는 컨테이너라 까는 것과 돌리는 것이 한 줄이다."""
    from .bundle import _pkg_spec
    pkgs = {x["package"]["name"]: x["package"] for x in comps if x.get("package")}
    program, *rest = row["command"]
    if row["packages"]:
        install = ["python", "-m", "pip", "install", "-q", *(_pkg_spec(pkgs[n], 3) for n in row["packages"])]
        program, rest = "sh", ["-c", " && ".join(" ".join(map(_shell_word, x)) for x in (install, row["command"]))]
    return " ".join(['docker compose run --rm -v "${PWD}/files/example:/example" -w /example --entrypoint', *map(_shell_word, [program, row["service"], *rest])])


def practice_lines(row):
    """가이드의 '처음 해 볼 것' 절(연습 예제). 까는 법 뒤에 옴."""
    from .bundle import _code, _md
    program, path = row["command"]
    out = ["", "## 처음 해 볼 것", "", f"**{_md(row['title'])}**", "", _md(row["explain"]), "",
           "위의 '까는 법'대로 깐 뒤 이 폴더에서:", "", "```", run_line(row), "```", ""]
    if program == "python":
        out += ["macOS와 Linux에서는 `.venv\\Scripts\\python` 자리에 `.venv/bin/python`.", ""]
    out += [f"{row['seconds']}초 안에 끝나고, 마지막에 나오는 결과가 아래와 맞으면 된 것. 자료는 예제가 스스로 만든 작은 연습 자료라 인터넷과 키가 필요 없음.",
            "", "| 결과 칸 | 기대 범위 |", "|---|---|"]
    out += [f"| {_code(e['key'])} | {e['min']:g} ~ {e['max']:g} |" for e in row["expect"]]
    return out + ["", f"AI가 쓴 코드({_code(path)})이고 아직 돌려 보지 않음. 내 자료에 쓰기 전에 읽어 볼 것."
                  " 안 돌면 쓰던 AI에게 고쳐 달라고 하면 됨(세 번까지, 고친 것은 `FIXES.md`)."]


# ---------------------------------------------------------------- 만들기에 쓰는 것

def example_row(defn, ctx_events):
    """묶음 파일에 쓸 예제 정리: 정의 칸 + 고름 사건마다 항목 이름·이유. ctx_events는 조사 이름 → 사건."""
    ex = defn["example"]
    if "service" not in ex:
        return {k: ex[k] for k in ("title", "explain", "packages", "uses", "command", "expect", "seconds") if k in ex} | {
            "files": [f"files/example/{f}" for f in ex["files"]]}
    multi = "runs" in defn
    first = next(iter(ctx_events.values()))

    def picked(pick):
        events = ctx_events[pick["run"]] if multi else first
        names = {ev["item"]: ev["name"] for ev in events.values()
                 if ev["step"] in ("collect", "rescue") and ev.get("name")}
        ev = events[pick["seq"]]
        return ({"run": pick["run"]} if multi else {}) | {
            "seq": ev["seq"], "item": ev["item"], "item_name": names.get(ev["item"]),
            "reason": ev["reason"], "by": ev["by"], "at": ev["at"], "source": ev["source"]}

    row = {k: ex[k] for k in ("title", "service", "packages", "command", "seconds")}
    row["files"] = [f"files/example/{f}" for f in ex["files"]]
    row["data"] = [{"url": d["url"], "max_mb": d["max_mb"], "picked": picked(d["pick"])} for d in ex["data"]]
    row["method"] = [picked(p) for p in ex["method"]]
    row["metric"] = [picked(p) for p in ex["metric"]]
    row["expect"] = ex["expect"]
    return row


def guide_lines(row, comps, inside=False):
    """가이드의 '처음 해 볼 것' 절. inside: 바탕 컨테이너 안에서 돌리는 줄로 적나(형식 7부터)."""
    from .bundle import _code, _md, _pkg_spec
    img = next(x["run"]["image"] for x in comps if (x.get("run") or {}).get("service") == row["service"])
    pkgs = {x["package"]["name"]: x["package"] for x in comps if x.get("package")}
    out = ["## 처음 해 볼 것", "",
           f"**{_md(row['title'])}** — 조사에서 고른 자료·방법·지표로 한 번 돌려 아래 기대 결과가 나오면 셋업이 된 것.",
           "", "| 자리 | 고른 것 | 고른 이유(조사 기록 그대로) |", "|---|---|---|"]
    for label, ps in (("자료", [d["picked"] for d in row["data"]]), ("방법", row["method"]), ("지표", row["metric"])):
        for p in ps:
            out.append(f"| {label} | {_md(p['item_name'] or '항목 ' + str(p['item']))} | {_md(p['reason'])} |")
    out += ["", "받는 자료(크기 한도 안에서 일부만):", ""]
    out += [f"- [{_md(d['picked']['item_name'] or '자료')}](<{d['url']}>) 최대 {d['max_mb']:g}MB" for d in row["data"]]
    if inside:
        out += ["", f"돌리는 법(이 폴더에서. 서비스 {_code(row['service'])}의 이미지 {_code(img)} 안에서 돎):", "", "```", service_line(row, comps)]
    else:
        out += ["", f"돌리는 법(바탕 이미지 {_code(img)}, 또는 같은 판 파이썬이 있는 노트북):", "", "```",
                "cd files/example"]
        if row["packages"]:
            out.append("pip install " + " ".join(_pkg_spec(pkgs[n], 3) for n in row["packages"]))
        out.append(" ".join(_shell_word(x) for x in row["command"]))
    out += ["```", "",
            f"시간 한도 {row['seconds']:,}초. 끝나면 표준 출력 마지막의 JSON 결과에서 아래 칸을 봄:", "",
            "| 결과 칸 | 기대 범위 |", "|---|---|"]
    out += [f"| {_code(e['key'])} | {e['min']:g} ~ {e['max']:g} |" for e in row["expect"]]
    out += ["", "예제 파일: " + ", ".join(_code(f) for f in row["files"]), ""]
    return out


def proof_lines(row, head):
    from .bundle import _md
    out = ["## 첫 작업 예제의 근거", ""]
    for label, ps in (("자료", [d["picked"] for d in row["data"]]), ("방법", row["method"]), ("지표", row["metric"])):
        for p in ps:
            run = p.get("run", head.get("run"))
            out.append(f"- {label}: 고름 사건 {_md(run)}#{p['seq']}, 항목 {p['item']}({_md(p['item_name'])}), "
                       f"{_md(p['by'])}, {_md(p['at'])}. 이유: {_md(p['reason'])}")
    out.append("")
    return out


_SAFE = re.compile(r"^[A-Za-z0-9_./=:,@+-]+$")


def _shell_word(x):
    return x if _SAFE.match(x) else "'" + x.replace("'", "'\\''") + "'"


# ---------------------------------------------------------------- 결과 읽기(띄우기 검사)

def read_result(text):
    """출력에서 줄 머리 { 로 시작하는 마지막 JSON 객체. 없으면 None."""
    dec = json.JSONDecoder()
    found = None
    for m in re.finditer(r"(?m)^\{", text):
        try:
            obj, _ = dec.raw_decode(text, m.start())
        except json.JSONDecodeError:
            continue
        if isinstance(obj, dict):
            found = obj
    return found


def lookup(cur, key):
    """결과 JSON 안 값. key는 점으로 이은 경로이고, 칸 이름에 점이 들어도 됨(windowed_iforest.F0.5_e)."""
    if not isinstance(cur, dict):
        return None
    if key in cur:
        return cur[key]
    for k, v in cur.items():
        if isinstance(k, str) and key.startswith(k + "."):
            got = lookup(v, key[len(k) + 1:])
            if got is not None:
                return got
    return None


def judge(expect, result):
    """기대 결과 칸마다 [{key, min, max, value, ok, why}]. result가 None이면 모두 실패."""
    out = []
    for e in expect:
        v = lookup(result, e["key"]) if isinstance(result, dict) else None
        if not _num(v):
            out.append({**e, "value": v, "ok": False,
                        "why": "결과 JSON이 없음" if result is None else "결과에 그 칸이 없거나 수가 아님"})
        else:
            ok = e["min"] <= v <= e["max"]
            out.append({**e, "value": v, "ok": ok, "why": "" if ok else "기대 범위 밖"})
    return out
