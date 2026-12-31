#!/usr/bin/env bash
# 비밀값이 샜는지 본다 (I-03, FR-121). 찾은 값은 찍지 않고 자리만 알린다.
#
# 사용: bash scripts/secret_scan.sh [--env 이름]... 볼곳
#   repo [git 경로 조건 ...]   git이 아는 파일(조건이 없으면 저장소 전체)
#   image 이미지               이미지 파일 전체와 이미지 설정·지은 기록
#   files 파일|폴더 ...        받아 둔 파드 로그, API 응답 표본
#   db                         DB의 자유 글 칸. 접속값은 환경 변수 FOGMAP_DB_HOST·PORT·USER·PASSWORD·NAME
#   --env 이름                 그 환경 변수의 값도 찾는다. 값이 아니라 이름만 받는다.
#     예: bash scripts/secret_scan.sh --env FOGMAP_DB_PASSWORD files pod.log
#
# 찾는 꼴: sk- 키 · AKIA 키 · 개인 키(-----BEGIN ... PRIVATE KEY-----와 그 내용) · password=값
#   공개 인증서, 키 머리글만 있는 코드, password=$변수 처럼 값이 아닌 것은 세지 않는다. 압축 파일 안은 보지 못한다.
#   설치된 라이브러리 폴더(site-packages·dist-packages·node_modules)의 password= 꼴은 건너뛰고,
#   건너뛴 파일과 건수를 표준 오류로 보인다(끝 코드는 그대로). 키 꼴과 --env 값은 거기서도 찾는다.
# 끝 코드: 0 없음 · 1 하나라도 있음 · 2 볼 수 없음(이미지·표·변수가 없음, 접속 안 됨, 볼 파일이 0개)
#   일부를 못 봤어도 찾은 것이 있으면 1이다.
set -euo pipefail
command -v python3 >/dev/null || { echo "python3가 없음" >&2; exit 2; }
root="$(cd "$(dirname "$0")/.." && pwd)"
py=(python3)
# pymysql은 db를 볼 때만 필요하다. 없으면 이 프로젝트의 환경으로 돌린다
if [[ " $* " == *" db "* ]] && ! python3 -c 'import pymysql' 2>/dev/null; then
  command -v uv >/dev/null || { echo "볼 수 없음: pymysql도 uv도 없음" >&2; exit 2; }
  py=(uv run --quiet --project "$root" python)
fi
exec "${py[@]}" - "$@" <<'PY'
import sys
sys.path[:] = [p for p in sys.path if p]  # 지금 폴더의 파일을 모듈로 읽지 않음
import json
import os
import re
import signal
import subprocess
import tarfile
import urllib.parse

# 소문자만인 sk- 값과 네 글자 미만 password는 일부러 뺀다: 진짜 키는 길고 섞여 있고, 잡으면 sk-container 같은 화면 이름이 걸린다. 우리 값은 --env로 값 자체를 찾는다
SHAPES = [
    # 대문자나 숫자가 하나는 있어야 한다. sk-estimator-doc-link 같은 화면 이름을 거른다
    ("sk- 꼴", re.compile(rb"(?<![A-Za-z0-9_-])sk-(?=[a-z_-]*[A-Z0-9])[A-Za-z0-9_-]{20,}")),
    ("AKIA 꼴", re.compile(rb"(?<![A-Za-z0-9])AKIA[A-Z0-9]{16}(?![A-Za-z0-9])")),
    # 머리글 뒤에 키 내용이 이어질 때만. 라이브러리 코드에는 머리글만 상수로 들어 있다
    ("-----BEGIN 개인 키 꼴", re.compile(
        rb"-----BEGIN (?:[A-Z0-9]+ )*PRIVATE KEY(?: BLOCK)?-----[\s\S]{0,200}?[A-Za-z0-9+/=]{40}")),
]
QUOTED = re.compile(rb"""(?i)password["']?[ \t]*=[ \t]*(["'])(?![$<{%*])[^"'\s]{4,}\1""")
BARE = re.compile(rb"""(?i)password=(?![$<{%*\\])[^\s"'`&;,)(\[\]<>|]{4,}(?![(\[\w])""")
# 코드에서 따옴표 없는 password=x 는 변수 이름이라 따옴표 안의 값만 본다
CODE = (".py", ".pyi", ".js", ".mjs", ".cjs", ".jsx", ".ts", ".tsx", ".map", ".c", ".h", ".pl", ".pm", ".so", ".pyc")
# 공개 라이브러리의 설명서에는 비밀번호를 적은 예가 들어 있다(pydantic·pymysql·pip에서 확인).
# 막으면 배포가 늘 멈추므로 여기서는 password= 꼴만 건너뛰고 알린다. 우리 코드는 저장소 검사가 본다
PACKAGES = re.compile(r"(^|/)(site-packages|dist-packages|node_modules)/")

DB_COLUMNS = [  # 표, 행을 가리키는 열, 볼 칸
    ("research_event", ["event_id"], ["query_text", "title_line", "reason"]),
    ("case_input", ["case_id", "field"], ["value"]),
    ("clarify_question", ["question_id"], ["question", "suggested_answer", "user_answer"]),
    ("human_intervention", ["hi_id"], ["reason"]),
    ("ops_notification", ["note_id"], ["message"]),
]


class CannotLook(Exception):
    """볼 수 없음. 문구에 값을 넣지 않는다."""


class Scan:
    def __init__(self, names):
        self.found = 0
        self.looked = 0
        self.blocked = 0
        self.values = []  # (이름, 값의 여러 꼴)
        for name in names:
            value = os.environ.get(name, "").strip()
            if not value:
                raise CannotLook(f"환경 변수 {name}가 비었거나 없음")
            # 응답(JSON)과 주소 안에서는 특수 문자가 바뀌어 적힌다
            forms = {value, json.dumps(value)[1:-1], json.dumps(value, ensure_ascii=False)[1:-1],
                     urllib.parse.quote(value, safe=""), urllib.parse.quote_plus(value)}
            self.values.append((name, [f.encode("utf-8", "surrogateescape") for f in forms]))

    @staticmethod
    def passwords(data, place):
        for rx in [QUOTED] if place.lower().endswith(CODE) else [QUOTED, BARE]:
            for m in rx.finditer(data):
                yield m.start(), m.end()

    def hits(self, data, place=""):
        """(시작, 끝, 종류)를 낸다. 값은 내지 않는다."""
        for kind, rx in SHAPES:
            for m in rx.finditer(data):
                yield m.start(), m.end(), kind
        if not PACKAGES.search(place):
            for a, b in self.passwords(data, place):
                yield a, b, "password= 꼴"
        for name, forms in self.values:
            for form in forms:
                at = data.find(form)
                while at >= 0:
                    yield at, at + len(form), f"환경 변수 {name}의 값"
                    at = data.find(form, at + len(form))

    def safe(self, place):
        """자리 이름에 값이 들어 있으면 가린다."""
        raw = place.encode("utf-8", "surrogateescape")
        spans = sorted((a, b) for a, b, _ in self.hits(raw))
        out, end = b"", 0
        for a, b in spans:
            if b > end:
                out += raw[end:max(a, end)] + "[가림]".encode()
                end = b
        return (out + raw[end:]).decode("utf-8", "backslashreplace").replace("\n", "\\n").replace("\r", "\\r")

    def look(self, place, data, where=None):
        """where가 있으면 그 말(행 번호)로, 없으면 줄 번호로 자리를 알린다."""
        self.looked += 1
        seen = []
        for at, _, kind in self.hits(data, place):
            seen.append((data.count(b"\n", 0, at) + 1, kind))
        for line, kind in sorted(set(seen)):
            self.report(f"{place} {where}" if where else f"{place}:{line}", kind)
        if PACKAGES.search(place):
            skipped = {data.count(b"\n", 0, at) for at, _ in self.passwords(data, place)}
            if skipped:
                print(f"건너뜀: {self.safe(place)} — 라이브러리 폴더의 password= 꼴 {len(skipped)}건", file=sys.stderr)

    def look_name(self, place):
        for kind in sorted({k for _, _, k in self.hits(place.encode("utf-8", "surrogateescape"))}):
            self.report(place, f"{kind}(파일 이름)")

    def report(self, place, kind):
        self.found += 1
        print(f"찾음: {self.safe(place)} — {kind}")

    def cannot(self, why):
        self.blocked += 1
        print(f"볼 수 없음: {self.safe(why)}", file=sys.stderr)

    def look_file(self, path, shown=None):
        shown = shown or path
        self.look_name(shown)
        try:
            if os.path.islink(path):
                data = os.fsencode(os.readlink(path))
            else:
                with open(path, "rb") as f:
                    data = f.read()
        except OSError as e:
            self.cannot(f"{shown} ({type(e).__name__})")
            return
        self.look(shown, data)


def run(*cmd, **kw):
    try:
        return subprocess.run(cmd, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                              stderr=subprocess.DEVNULL, **kw)
    except OSError:
        raise CannotLook(f"{cmd[0]} 명령을 쓸 수 없음")


def scan_repo(scan, specs):
    top = run("git", "rev-parse", "--show-toplevel")
    if top.returncode:
        raise CannotLook("git 저장소가 아님")
    top = os.fsdecode(top.stdout.rstrip(b"\n"))
    # 조건이 있으면 지금 폴더 기준, 없으면 저장소 전체
    listed = run("git", "ls-files", "-z", "--full-name", "--", *specs, cwd=None if specs else top)
    if listed.returncode:
        raise CannotLook("git 파일 목록을 읽지 못함")
    for name in sorted(set(os.fsdecode(listed.stdout).split("\0")) - {""}):
        scan.look_file(os.path.join(top, name), name)


def scan_files(scan, paths):
    if not paths:
        raise CannotLook("볼 파일이나 폴더를 주지 않음")
    for path in paths:
        if not os.path.isdir(path):
            scan.look_file(os.path.realpath(path), path)
            continue
        root, real = os.path.realpath(path), 0
        for folder, dirs, names in os.walk(path, onerror=lambda e: scan.cannot(f"{path} 안의 폴더")):
            dirs.sort()
            for name in sorted(names + dirs):
                item = os.path.join(folder, name)
                if os.path.islink(item):
                    scan.look_file(item)  # 링크 이름과 가리키는 주소
                    # 뿌리 안을 가리키면 그 내용은 제자리에서 한 번 본다(맴돌지 않음). 밖이거나 끊겼으면 못 본 것이다
                    to = os.path.realpath(item)
                    if not os.path.exists(to) or os.path.commonpath([root, to]) != root:
                        scan.cannot(f"{item} (폴더 밖을 가리키거나 끊긴 링크)")
                elif name in names:
                    scan.look_file(item)
                    real += 1
        if not real:
            scan.cannot(f"{path} (볼 파일이 0개)")


def scan_image(scan, args):
    if len(args) != 1 or args[0].startswith("-"):
        raise CannotLook("이미지 이름 하나를 주어야 함")
    image = args[0]
    # 먼저 있는지 본다. 없는 이미지를 create하면 바깥에서 받아 온다
    config = run("docker", "image", "inspect", image)
    if config.returncode:
        raise CannotLook("이미지가 없거나 docker에 닿지 않음")
    scan.look("이미지 설정", config.stdout)
    history = run("docker", "history", "--no-trunc", "--format", "{{.CreatedBy}}", image)
    if history.returncode:
        scan.cannot("이미지를 지은 기록")
    else:
        scan.look("이미지를 지은 기록", history.stdout)

    made = run("docker", "create", image, "true")  # 돌리지 않고 파일만 꺼낸다
    if made.returncode:
        raise CannotLook("이미지로 컨테이너를 만들지 못함")
    box = os.fsdecode(made.stdout.strip())
    before = scan.looked
    try:
        export = subprocess.Popen(["docker", "export", box], stdin=subprocess.DEVNULL,
                                  stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
        try:
            # 디스크에 풀지 않고 흘려 읽는다
            with tarfile.open(fileobj=export.stdout, mode="r|") as tar:
                for item in tar:
                    scan.look_name(item.name)
                    if item.isreg():
                        scan.look(item.name, tar.extractfile(item).read())
            while export.stdout.read(1 << 20):
                pass
        except (tarfile.TarError, OSError):
            scan.cannot("이미지 파일(중간에 끊김)")
        finally:
            export.stdout.close()
            if export.wait():
                scan.cannot("이미지 파일(docker export 실패)")
    finally:
        run("docker", "rm", "-f", "-v", box)
    if scan.looked == before:
        scan.cannot("이미지 파일(0개)")


def scan_db(scan, args):
    if args:
        raise CannotLook("db는 더 받는 것이 없음(접속값은 환경 변수로만)")
    env = os.environ
    missing = [k for k in ("FOGMAP_DB_HOST", "FOGMAP_DB_USER", "FOGMAP_DB_PASSWORD", "FOGMAP_DB_NAME") if not env.get(k)]
    if missing:
        raise CannotLook("환경 변수 없음: " + ", ".join(missing))
    import pymysql
    try:
        conn = pymysql.connect(host=env["FOGMAP_DB_HOST"], port=int(env.get("FOGMAP_DB_PORT") or 3306),
                               user=env["FOGMAP_DB_USER"], password=env["FOGMAP_DB_PASSWORD"],
                               database=env["FOGMAP_DB_NAME"], charset="utf8mb4", connect_timeout=15)
    except Exception as e:  # 오류 문구에는 주소와 계정이 들어 있어 종류만 알린다
        raise CannotLook(f"DB 접속 안 됨 ({type(e).__name__})")
    try:
        for table, keys, columns in DB_COLUMNS:
            try:
                cur = conn.cursor()
                cur.execute(f"SELECT {', '.join(keys + columns)} FROM {table}")
                rows = cur.fetchall()
            except Exception as e:
                scan.cannot(f"DB 표 {table} ({type(e).__name__})")
                continue
            scan.looked += 1  # 빈 표도 본 것이다
            for row in rows:
                where = " ".join(f"{k}={v}" for k, v in zip(keys, row))
                for column, text in zip(columns, row[len(keys):]):
                    if text is not None:
                        scan.look(f"{table}.{column}", str(text).encode("utf-8", "surrogateescape"), where)
    finally:
        conn.close()


def main(argv):
    names = []
    while argv[:1] == ["--env"] and len(argv) > 1:
        if not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", argv[1]):
            raise CannotLook("--env 뒤에는 환경 변수 이름을 적음(값이 아님)")
        names.append(argv[1])
        argv = argv[2:]
    places = {"repo": scan_repo, "image": scan_image, "files": scan_files, "db": scan_db}
    if not argv or argv[0] not in places:
        raise CannotLook("볼 곳은 repo · image · files · db 가운데 하나(사용법은 이 파일 머리말)")
    scan = Scan(names)
    try:
        places[argv[0]](scan, argv[1:])
        if not scan.looked and not scan.blocked:
            scan.cannot("볼 파일이 0개")
    except CannotLook as e:
        scan.cannot(str(e))
    print(f"{argv[0]}: 본 것 {scan.looked} · 찾은 곳 {scan.found} · 못 본 것 {scan.blocked}")
    return 1 if scan.found else 2 if scan.blocked else 0


sys.stdout.reconfigure(encoding="utf-8", errors="backslashreplace")
sys.stderr.reconfigure(encoding="utf-8", errors="backslashreplace")
signal.signal(signal.SIGTERM, lambda *_: sys.exit(2))  # 멈춰도 만든 컨테이너를 지우고 끝낸다
try:
    code = main(sys.argv[1:])
except CannotLook as e:
    print(f"볼 수 없음: {e}", file=sys.stderr)
    code = 2
except Exception as e:  # 오류 내용에 값이 섞일 수 있어 종류만
    print(f"볼 수 없음: 예상 못 한 오류 ({type(e).__name__})", file=sys.stderr)
    code = 2
sys.exit(code)
PY
