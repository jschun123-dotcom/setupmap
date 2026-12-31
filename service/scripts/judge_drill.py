"""판정 모델 릴리스 R1~R5 의 앞뒤를 견줘 증거를 남긴다 (I-22·I-23·I-33~I-37, quickstart §4). 순서는 deploy/judge_releases.md.

    python3 scripts/judge_drill.py access              worker 가 스스로 되돌릴 권한이 있는지 묻기만 함(첫 배포 전 한 번)
    python3 scripts/judge_drill.py start R2 증거폴더   판 번호를 올리기 전: 지금 상태를 before.json 으로
    python3 scripts/judge_drill.py watch R2 증거폴더   judge-release 를 누르기 바로 전: 사용자 요청을 재며 끝날 때까지 기다렸다 견줌
    python3 scripts/judge_drill.py check R2 증거폴더   재지 않고 견주기만. 관문에서 떨어져 배포하지 않은 판에 씀

- 서버의 로그인 셸에서 돌린다(kubectl·python3). 서버와 DB 를 바꾸지 않는다
- watch --no-token 은 토큰 없이 도메인의 화면과 API, worker 안의 판정만 잰다. 교체 중 실패 수는 남지만 판정 확인 주소는 "재지 않음"이라 모두 맞음이 되지 않는다
- watch 는 진짜 주소 GET /api/v1/judge/check 를 도메인으로 부른다. 토큰은 환경 변수 FOGMAP_CI_TOKEN 으로만 받고(사람이 넣음) 찍지도 남기지도 않는다
- 나오는 것: before.json · after.json · http_probe.json · probe.json · web_probe.json · evidence.md
- 끝 코드: 0 모두 맞음 · 1 하나라도 다름 · 2 재지 못함
"""
import argparse
import json
import os
import signal
import re
import subprocess
import sys
import threading
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from pipeline_api import Api, ApiError  # noqa: E402

NS, WEB, JUDGE = "my-namespace", "deploy/fogmap-web", "fogmap-judge"
BASE = os.environ.get("FOGMAP_BASE_URL", "https://setupmap.example.com")
KINDS = {"R1": "baseline", "R1b": "redeploy", "R2": "code", "R3": "data", "R4": "model", "R5a": "incident", "R5b": "incident"}
TRAINS = ("R1", "R3", "R4")
FAULTS = {"R5a": "ready_fail", "R5b": "first_try_500"}
POLL, SETTLE = 5, 10  # 끝났는지 보는 주기, 끝난 뒤에도 재는 시간(초). SETTLE 은 kube_lib.sh 와 같음


HTTP_EVERY = 1.0  # 진짜 주소를 부르는 간격(초). worker 안의 0.2초보다 뜸하게: 감시가 세는 수를 크게 바꾸지 않게
K = int(re.search(r"(?m)^k: (\d+)", (HERE.parent / "judge" / "gate.yaml").read_text(encoding="utf-8"))[1])


WHO = ("version", "model_version", "data_hash")  # 판정 확인 주소가 답하는, 무엇이 답했는지의 세 값


class Stop(Exception):
    pass


class HttpProbe(threading.Thread):
    """사용자가 닿는 진짜 길(도메인, 라우팅, 인증, 응답)로 판정 확인 주소를 되풀이해 부름"""

    def __init__(self, api, every=HTTP_EVERY):
        super().__init__(daemon=True)
        self.api, self.every, self.done = api, every, threading.Event()
        self.out = {"path": "/api/v1/judge/check", "total": 0, "failed": 0, "failed_after_first_ok": 0, "first_ok_at": None, "statuses": {}, "failures": [], "versions": [], "completed": False}

    def once(self):
        """돌려줌: (상태, 맞는 답이면 [판, 모델, 자료 해시])"""
        try:
            got = self.api.call("GET", "/judge/check", timeout=30)
        except ApiError as e:
            return e.status or "연결 실패", None
        order = got.get("order") if isinstance(got, dict) else None
        good = isinstance(order, list) and all(type(i) is int for i in order) and sorted(order) == list(range(5)) \
            and all(isinstance(got.get(k), str) and got[k] for k in WHO)
        return 200 if good else "200인데 꼴이 다름", [got[k] for k in WHO] if good else None

    def run(self):
        o = self.out
        while not self.done.is_set():
            began = time.monotonic()
            try:
                status, who = self.once()
            except Exception as e:  # 여기서 스레드가 죽으면 앞의 성공만 남아 그 뒤의 장애를 세지 못함
                status, who = f"재는 쪽 오류: {type(e).__name__}", None
            at = time.strftime("%Y-%m-%d %H:%M:%S", time.gmtime())
            o["total"] += 1
            o["statuses"][str(status)] = o["statuses"].get(str(status), 0) + 1
            if who:
                o["first_ok_at"] = o["first_ok_at"] or at
                if not o["versions"] or o["versions"][-1][1:] != who:  # 판 번호가 같아도 모델이나 자료가 다르면 다른 답
                    o["versions"].append([at, *who])
            else:
                o["failed"] += 1
                o["failed_after_first_ok"] += o["first_ok_at"] is not None
                if len(o["failures"]) < 20:
                    o["failures"].append([at, str(status)])
            self.done.wait(max(0.0, self.every - (time.monotonic() - began)))
        o["completed"] = True  # 멈추라고 할 때까지 돌았을 때만. 스레드가 죽거나 멈춰 있으면 False 로 남음

    def finish(self):
        self.done.set()
        self.join(60)
        return dict(self.out)


# ---------- 서버에서 읽기 ----------

def in_worker(mode):
    code = (HERE / "judge_pod.py").read_text(encoding="utf-8")
    return ["kubectl", "-n", NS, "exec", "-i", WEB, "-c", "worker", "--", "python", "-c", code, mode]


def run(args):
    try:
        p = subprocess.run(args, stdin=subprocess.DEVNULL, capture_output=True, timeout=90)
    except (OSError, subprocess.TimeoutExpired) as e:
        raise Stop(f"{args[0]} 를 돌리지 못함({type(e).__name__})") from None
    if p.returncode:
        raise Stop(f"{' '.join(args[:5])} … 실패(끝 코드 {p.returncode}): {p.stderr.decode(errors='replace').strip()[-300:]}")
    return p.stdout


def snapshot():
    got = json.loads(run(in_worker("snapshot")))
    text = run(["kubectl", "-n", NS, "get", "deploy", JUDGE, "-o", "json", "--ignore-not-found"])
    room = None
    if text.strip():
        d = json.loads(text)
        c = d["spec"]["template"]["spec"]["containers"][0]
        env = {e["name"]: e.get("value") for e in c["env"]}
        room = {"image": c["image"], "data_version": env.get("DATA_VERSION"), "fault": env.get("JUDGE_FAULT") or "",
                "ready": (d.get("status") or {}).get("readyReplicas", 0)}
    return {**got, "room": room}


# ---------- 견주기 ----------

def three(s):
    """배포한 이미지·MLflow 별칭·DB 현행 판. 셋이 같은 판이어야 한다"""
    champion = s["champion"] or {}
    return {"image": s["room"] and s["room"]["image"], "alias": s["mlflow"].get("alias"), "champion": champion.get("engine_version_id")}


def agree(s):
    c, t = s["champion"], three(s)
    if c is None:
        return t == {"image": None, "alias": None, "champion": None}
    tag = c["release"]["image_tag"]
    return t["image"] == tag and t["alias"] == c["alias"] and (s["health"] or {}).get("version") == tag.rpartition(":")[2] \
        and s["health"]["model_version"] == c["release"]["model_version"]


def rows(name, before, after, probe, web, http=None):
    """[(볼 것, 기대, 본 것, 맞음)]"""
    v, base = after["latest"] or {}, before["champion"]
    out = []

    def see(what, want, got, ok=None):
        out.append((what, want, got, bool(want == got if ok is None else ok)))

    old = (before["latest"] or {}).get("engine_version_id") or 0
    see("이번에 기록된 새 판", f"번호 {old} 보다 큼", v.get("engine_version_id"), (v.get("engine_version_id") or 0) > old)
    if not out[0][3]:
        return out  # 새 판이 없으면 아래는 앞 판을 보게 된다
    r, g = v["release"], v["gate"]
    b = base["release"] if base else {}
    see("변화 종류", KINDS[name], r["change_kind"])
    see("견준 현행 판", base and base["engine_version_id"], v["base_version_id"])
    new_runs = len(set(after["mlflow"].get("runs", [])) - set(before["mlflow"].get("runs", [])))
    known = "runs" in after["mlflow"] and "runs" in before["mlflow"]
    see("새 학습 기록 수", 1 if name in TRAINS else 0, new_runs if known else "MLflow 를 읽지 못함")
    if base:
        see("비교 묶음 해시가 앞과 같음", b["devset_sha"], r["devset_sha"])
        if name == "R3":
            see("자료 해시가 앞과 다름", f"{b['data_hash'][:8]} 아님", r["data_hash"][:8], r["data_hash"] != b["data_hash"])
        else:
            see("자료 해시가 앞과 같음", b["data_hash"], r["data_hash"])
        if name not in TRAINS:
            see("학습 기록 번호가 앞과 같음", b["mlflow_run_id"], r["mlflow_run_id"])
            see("모델 파일이 앞과 같음", base["gate"]["model_sha256"], g["model_sha256"])

    rejected = v["status"] in ("failed", "held")
    if rejected:
        see("떨어진 판의 최종 이미지 없음", None, r["image_tag"])
        see("배포하지 않음", False, bool(r["deployed"]))
        see("이미지·별칭·현행 판 그대로", three(before), three(after))
        if name not in ("R3", "R4"):
            see("관문 통과", "통과", v["status"])
        return out

    actions = [a["action_kind"] for a in v["actions"]]
    notes = [n["kind"] for n in v["notes"]]
    if name in FAULTS:
        see("판 상태", "rolled_back", v["status"])
        see("이미지·별칭·현행 판이 앞 값", three(before), three(after))
        see("자동 되돌리기 기록", True, "auto_rollback" in actions)
        see("사람이 누른 되돌리기 없음", False, "manual_rollback" in actions)
        # release 작업의 finish 까지 갔는가: 갔으면 배포를 마친 뒤 worker 가 되돌린 것이다
        see("배포를 마친 뒤 되돌림" if name == "R5b" else "배포 작업 안에서 되돌림", name == "R5b", bool(r["deployed"]))
        see("감시 알림(rollback_needed)", name == "R5b", "rollback_needed" in notes)
        see("되돌림 알림(rolled_back)", True, "rolled_back" in notes)
        if name == "R5b":
            c = v["calls"]
            see("시도 실패가 쌓임", "0 보다 큼", c["attempt_failures"], c["attempt_failures"] > 0)
            see("다시 불러도 실패한 요청", 0, c["request_failures"])
    else:
        see("판 상태", "promoted", v["status"])
        see("배포함", True, bool(r["deployed"]))
        see("현행 판이 새 판", v["engine_version_id"], three(after)["champion"])
        # approval_ref 는 사람이 [승격 진행]을 누른 때만 찬다. 저절로 승격된 판(결정 068)에서는 비어 있는 것이 정상
        empty = [k for k, x in r.items() if x is None and k != "approval_ref"]
        see("릴리스 기록의 빈 칸", [], empty)
    see("이미지·별칭·현행 판이 서로 같은 판", True, agree(after))
    see("배포 잠금 풀림", "free", after["lock"]["state"])

    see("화면·API 요청 실패", 0, web["failed"] if web else "재지 않음", bool(web and web["ok"]))
    for what, p in (("판정 확인 주소(HTTP)", http), ("판정 요청(worker 안, 보조)", probe)):
        if name == "R1":  # 첫 판이 뜨기 전의 503 은 정상이다
            see(f"{what}: 첫 응답 뒤 실패", 0, p["failed_after_first_ok"] if p else "재지 않음", bool(p and p["first_ok_at"] and p["failed_after_first_ok"] == 0))
        else:
            see(f"{what} 실패", 0, p["failed"] if p else "재지 않음", bool(p and p["total"] and p["failed"] == 0))
    if http:
        see("판정 확인 주소를 끝까지 잼", True, http.get("completed", False))
    if http and name not in FAULTS:
        want, last = (r["image_tag"].rpartition(":")[2], r["model_version"], r["data_hash"]), http["versions"][-1][1:] if http["versions"] else [None] * 3
        for what, w, got in zip(("판", "모델", "자료"), want, last, strict=True):
            see(f"판정 확인 주소가 마지막에 답한 {what}", w, got)
    return out


NUMBERS = ((f"놓침@{K}", lambda g: f"{g['miss10']} ({g['miss10_lo']}~{g['miss10_hi']})"), ("응답 p95(ms)", lambda g: g["p95_ms"]),
           ("메모리(MB)", lambda g: g["memory_mb"]), ("이미지(MB)", lambda g: g["image_mb"]))


def cell(x):
    return ("예" if x else "아니오") if isinstance(x, bool) else "없음" if x is None else \
        (json.dumps(x, ensure_ascii=False) if isinstance(x, (dict, list)) else str(x)).replace("|", "/")


def part_lines(parts):
    """부분마다의 recall 과 현행 판과의 차이. 이 값을 재기 전의 판이면 없음"""
    if not parts:
        return []
    def pct(x, sign=""):
        return "없음" if x is None else f"{100 * x:{sign}.1f}"
    names = {"pass": "통과", "warn": "경고", "fail": "탈락", "not_measured": "못 잼", "not_applicable": "해당 없음"}
    out = ["", f"후보 200개를 한 번에 물은 응답 p95(ms): {cell(parts['rank200_p95_ms'])}", "",
           f"| 부분 | 문제 | recall@{K} | 앞 판 | 차이({pct(parts['interval'])}% 구간) | 결과 |", "|---|---|---|---|---|---|"]
    for r in parts["rows"]:
        d = r["diff"]
        diff = f"{pct(d['mean'], '+')} ({pct(d['lo'], '+')}~{pct(d['hi'], '+')})" if d else "없음"
        out.append(f"| {r['name']} | {cell(r['questions'])} | {pct(r['recall'])} ({pct(r['lo'])}~{pct(r['hi'])}) | {pct(r['champion_recall'])} | {diff} | {names[r['state']]} |")
    if u := parts.get("unseen"):
        out += ["", "| 처음 보는 분야(통째로 빼고 배움) | 문제 | recall@3 | 앞 판 | 차이(95% 구간) |", "|---|---|---|---|---|"]
        for label, x in (("모두(합격을 정함)", u), *u["domains"].items(), *u["kinds"].items()):
            d = x["diff"]
            out.append(f"| {label} | {x['questions']} | {pct(x['recall'])} | {pct(x['champion_recall'])} | {pct(d['mean'], '+')} ({pct(d['lo'], '+')}~{pct(d['hi'], '+')}) |")
    return out


def markdown(name, before, after, probe, web, found, http=None):
    v, base = after["latest"] or {}, before["champion"]
    gate, old = v.get("gate") or {}, (base or {}).get("gate") or {}
    bad = sum(not ok for *_, ok in found)
    lines = [f"# 판정 모델 {name} 증거", "", f"{v.get('version_label', '판 없음')} · 상태 {v.get('status', '없음')} · "
             + ("모두 맞음" if not bad else f"다른 것 {bad}개"), "", f"{before['at']} ~ {after['at']}", "",
             "| 볼 것 | 기대 | 본 것 | 맞음 |", "|---|---|---|---|"]
    lines += [f"| {what} | {cell(want)} | {cell(got)} | {'예' if ok else '**아니오**'} |" for what, want, got, ok in found]
    lines += ["", "| 잰 값 | 앞 판 | 이번 판 |", "|---|---|---|"]
    lines += [f"| {what} | {cell(pick(old)) if old else '없음'} | {cell(pick(gate)) if gate else '없음'} |" for what, pick in NUMBERS]
    lines += part_lines(gate.get("parts"))
    if gate.get("reasons"):
        lines += ["", "관문의 까닭", *(f"- {x}" for x in gate["reasons"])]
    if web or probe or http:
        lines += ["", "| 요청 | 전체 | 실패 |", "|---|---|---|"]
        lines += [f"| {p['method']} {p['path']} | {p['total']} | {p['unexpected'] + p['connect_fail']} |" for p in (web or {}).get("paths", [])]
        if http:
            lines += [f"| GET {http['path']} (토큰) | {http['total']} | {http['failed']} |"]
        if probe:
            lines += [f"| 판정(worker 안에서 judge_client) | {probe['total']} | {probe['failed']} |", "",
                      "판정이 답한 판: " + " → ".join(f"{ver}({at})" for at, ver in probe["versions"])]
    events = sorted([(x["acted_at"], x["action_kind"] + ("(사람)" if x["by_person"] else "(자동)")) for x in v.get("actions", [])]
                    + [(x["created_at"], f"알림 {x['kind']}: {x['message']}") for x in v.get("notes", [])])
    lines += ["", "일어난 순서(UTC)", *(f"- {at} {what}" for at, what in events)]
    return "\n".join(lines) + "\n"


def judge(name, folder):
    def load(n):
        path = folder / n
        return json.loads(path.read_text(encoding="utf-8")) if path.exists() else None
    before, after, probe, web, http = (load(n) for n in ("before.json", "after.json", "probe.json", "web_probe.json", "http_probe.json"))
    found = rows(name, before, after, probe, web, http)
    text = markdown(name, before, after, probe, web, found, http)
    (folder / "evidence.md").write_text(text, encoding="utf-8")
    print(text)
    return 0 if all(ok for *_, ok in found) else 1


# ---------- 명령 ----------

def save(folder, name, obj):
    (folder / name).write_text(json.dumps(obj, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")


def start(name, folder, *_):
    folder.mkdir(parents=True, exist_ok=True)
    if (folder / "before.json").exists():
        raise Stop(f"{folder}/before.json 이 이미 있음. 릴리스마다 새 폴더를 씀")
    s = snapshot()
    if name == "R1" and s["champion"]:
        raise Stop("현행 판이 이미 있어 첫 판이 아님")
    if name != "R1" and not s["champion"]:
        raise Stop("현행 판이 없음. R1 부터")
    if s["lock"]["state"] != "free" or not agree(s):
        raise Stop(f"시작할 상태가 아님: 잠금 {s['lock']['state']}, {three(s)}")
    save(folder, "before.json", s)
    print(f"적음: 현행 판 {(s['champion'] or {}).get('version_label', '없음')}, 학습 기록 {len(s['mlflow'].get('runs', []))}개")
    return 0


def access(*_):
    got = json.loads(run(in_worker("access")))
    for what, allowed in got.items():
        print(f"{what}: {'됨' if allowed is True else '안 됨' if allowed is False else allowed}")
    return 0 if got and all(v is True for v in got.values()) else 1


def finished(name, begun, now):
    """이번 배포가 끝났는가. R5b 는 배포가 끝난 뒤 worker 가 되돌릴 때까지다"""
    if now["lock"]["state"] != "free" or now["lock"]["last_finished_at"] == begun["lock"]["last_finished_at"]:
        return False
    return name != "R5b" or now["latest"]["status"] == "rolled_back"


def watch(name, folder, minutes, token=True):
    if not (folder / "before.json").exists():
        raise Stop("before.json 이 없음. start 를 먼저")
    http = None
    try:
        if token:
            http = HttpProbe(Api({**os.environ, "FOGMAP_BASE_URL": BASE}))
    except ApiError:
        raise Stop("환경 변수 FOGMAP_CI_TOKEN 이 없어 진짜 판정 확인 주소를 부를 수 없음. 넣는 법은 deploy/judge_releases.md. "
                   "토큰 없이 나머지만 재려면 --no-token") from None
    begun = snapshot()
    web_out = folder / "web_probe.json"
    # 새 세션으로 띄워 Ctrl-C 가 재는 것까지 죽이지 않게 한다. 멈출 때 결과를 적는다
    web = subprocess.Popen(["bash", str(HERE / "roll_probe.sh"), BASE, str(web_out)], stdout=subprocess.DEVNULL, start_new_session=True)
    pod = subprocess.Popen(in_worker("probe"), stdin=subprocess.PIPE, stdout=subprocess.PIPE, start_new_session=True)
    if http:
        http.start()
    end, why = time.monotonic() + minutes * 60, None
    print("재는 중. 이제 judge-release 를 누름", flush=True)
    try:
        while not finished(name, begun, snapshot_or(begun)):
            if web.poll() is not None or pod.poll() is not None or (http and not http.is_alive()):
                why = "재는 도구가 멈춤"
                break
            if time.monotonic() > end:
                why = f"{minutes}분 안에 끝나지 않음"
                break
            time.sleep(POLL)
        else:
            time.sleep(SETTLE)
    except KeyboardInterrupt:
        why = "사람이 멈춤"
    finally:
        if http:
            save(folder, "http_probe.json", http.finish())
        web.send_signal(signal.SIGTERM)
        try:
            text = pod.communicate(timeout=60)[0]  # 표준 입력을 닫으면 파드 안에서도 멈춘다
        except subprocess.TimeoutExpired:
            pod.kill()
            text = b""
        web.wait()
    if text.strip():
        save(folder, "probe.json", json.loads(text))
    save(folder, "after.json", snapshot())
    code = judge(name, folder)
    if why:
        raise Stop(f"{why}. 여기까지 잰 것은 {folder} 에 남김")
    return code


def snapshot_or(last):
    """한 번 못 읽은 것으로 재기를 멈추지 않는다"""
    try:
        return snapshot()
    except (Stop, ValueError) as e:
        print(f"이번에는 읽지 못함: {e}", file=sys.stderr)
        return last


def check(name, folder, *_):
    if not (folder / "before.json").exists():
        raise Stop("before.json 이 없음. start 를 먼저")
    save(folder, "after.json", snapshot())
    return judge(name, folder)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("step", choices=("access", "start", "watch", "check"))
    ap.add_argument("name", nargs="?", choices=KINDS)
    ap.add_argument("folder", nargs="?", type=Path)
    ap.add_argument("--minutes", type=float, default=25, help="watch 가 기다리는 시간")
    ap.add_argument("--no-token", action="store_true", help="watch: 토큰이 있어야 하는 판정 확인 주소는 재지 않음")
    a = ap.parse_args(argv)
    if a.step != "access" and a.folder is None:
        ap.error("릴리스 이름과 증거 폴더를 줌. 예: start R2 evidence/R2")
    try:
        return {"access": access, "start": start, "watch": watch, "check": check}[a.step](a.name, a.folder, a.minutes, not a.no_token)
    except (Stop, ValueError, OSError) as e:
        print(f"멈춤: {e}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    for stream in (sys.stdout, sys.stderr):
        stream.reconfigure(encoding="utf-8", errors="backslashreplace")
    sys.exit(main())
