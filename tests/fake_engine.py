"""MCP 테스트용 가짜 엔진: 조사 대신 예시 기록(examples/record.jsonl)을 기록 파일로 옮기고 found.md를 쓴다.

환경 변수: FOGMAP_RECORD·FOGMAP_FOUND(실행기가 줌), FAKE_SLEEP(초, 기록 절반을 쓴 뒤 기다림),
FAKE_EXIT(끝 코드), FAKE_FOUND_CHARS(found.md 글자 수, 응답 길이 시험용), FAKE_RECORD(옮길 기록, 응답 시간 재기용),
FAKE_BAD_RECORD(1이면 기록 끝에 검사에 걸리는 사건 한 줄), FAKE_NO_FOUND(1이면 found.md를 쓰지 않음),
FAKE_SKIP_BY(범위안 뒤 확인 건너뜀의 by, 없으면 에이전트 입구 표시 rule:agent-entry),
FAKE_CHILD(1이면 오래 자는 아래 프로세스를 띄우고 그 번호를 작업 폴더 child.pid에),
FAKE_PROBE(파일 경로. 테스트 임시 폴더에 엔진이 받은 작업 폴더와 그 안의 파일 목록을 씀. 저장소·작업 폴더에는 쓰지 않음),
FAKE_SCOPE_BY(범위안의 by, 없으면 ai:fake-engine).

에이전트 입구 모양으로 바꿔 씀: 범위안 by를 ai:로, 범위안마다 바로 뒤에 확인 건너뜀 사건을 넣고 seq를 다시 매김.
"""
import json
import os
import sys
import time
from pathlib import Path

sys.stdin.read()  # 지시문(실행기가 표준 입력으로 줌)
if os.environ.get("FAKE_CHILD") == "1":
    import subprocess
    child = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(120)"])
    Path("child.pid").write_text(str(child.pid), encoding="utf-8")
if os.environ.get("FAKE_PROBE"):
    files = sorted(str(p.relative_to(Path.cwd())).replace(os.sep, "/") for p in Path.cwd().rglob("*") if p.is_file())
    Path(os.environ["FAKE_PROBE"]).write_text(json.dumps({"cwd": os.getcwd(), "files": files}), encoding="utf-8")
src = os.environ.get("FAKE_RECORD") or Path(__file__).resolve().parent.parent / "examples" / "record.jsonl"
events = []
for line in Path(src).read_text(encoding="utf-8").splitlines():
    if not line.strip():
        continue
    ev = json.loads(line)
    if ev["step"] == "scope":
        ev["by"] = os.environ.get("FAKE_SCOPE_BY") or "ai:fake-engine"
        events += [ev, {"seq": 0, "run": ev["run"], "step": "human", "result": "scope-unconfirmed",
                        "by": os.environ.get("FAKE_SKIP_BY") or "rule:agent-entry", "source": "MCP 지시문", "at": ev["at"],
                        "reason": "확인 없이 진행(에이전트 입구)"}]
    else:
        events.append(ev)
for n, ev in enumerate(events, 1):
    ev["seq"] = n
lines = [json.dumps(ev, ensure_ascii=False) + "\n" for ev in events]
rec = Path(os.environ["FOGMAP_RECORD"])
half = len(lines) // 2
rec.write_text("".join(lines[:half]), encoding="utf-8")
time.sleep(float(os.environ.get("FAKE_SLEEP", "0")))
if os.environ.get("FAKE_BAD_RECORD") == "1":     # 이유 없는 버림(검사 문제)
    lines.append('{"seq": %d, "run": "example", "step": "filter", "result": "drop", "by": "rule:x", "source": "s", '
                 '"at": "2026-12-15", "item": 1, "stage": 1}\n' % (len(lines) + 1))
rec.write_text("".join(lines), encoding="utf-8")
if os.environ.get("FAKE_NO_FOUND") == "1":
    sys.exit(int(os.environ.get("FAKE_EXIT", "0")))
n = int(os.environ.get("FAKE_FOUND_CHARS", "0"))
body = "# 찾은 것\n\n- 데이터: a\n- 방법·모델: e\n" + ("가" * n)
Path(os.environ["FOGMAP_FOUND"]).write_text(body, encoding="utf-8")
sys.exit(int(os.environ.get("FAKE_EXIT", "0")))
