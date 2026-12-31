"""조사 엔진 새 판의 채점 (결정 067, FR-091~093). 쓰는 법과 세는 법은 eval/README.md.

    uv run python scripts/engine_eval.py plan|run|score|report

- plan    견줄 두 판을 고르고 파일을 꺼낸다(git 필요). 새 판이 없으면 여기서 끝
- run     새 판·지금 쓰는 판·일반 AI 로 과제를 돌린다. 언어 모델 값이 들고 인터넷에 나간다. 정답은 열지 않는다
- score   정답과 견주어 센다. 숫자만 남긴다
- report  웹의 관문에 보고하고 받은 판정(통과·탈락·보류)을 찍는다
단계 사이에는 ENGINE_OUT(기본 engine-out) 폴더의 파일로 넘긴다. 비밀값은 환경 변수로만 받고 파일과 기록에 적지 않는다.
"""
import io
import json
import os
import re
import subprocess
import sys
import tarfile
import tempfile
from collections import Counter
from pathlib import Path

SERVICE = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(SERVICE / "scripts"), str(SERVICE / "db")]

from pipeline_api import Api, ApiError  # noqa: E402

COMMIT = re.compile(r"[0-9a-f]{40}")
GENERAL_ROUNDS = 5
GENERAL = """inputs 에 적힌 것을 만들 때 쓸 것(방법·자료·라이브러리·모델·도구·평가 지표·비슷한 서비스)을 고른다.
실제로 있다고 확신하는 것만 적는다. url 은 저장소나 공식 주소를 알 때만 적고 모르면 빈 글로 둔다. already 에 있는 것은 다시 적지 않는다.
더 없으면 빈 목록으로 답한다."""
STEP_TRIES = 5  # 자료원이나 언어 모델이 잠깐 답하지 않을 때 다시 해 보는 수


class Stop(Exception):
    """화면에 보여도 되는 까닭"""


def say(text):
    print(text, flush=True)


def out_dir() -> Path:
    path = Path(os.environ.get("ENGINE_OUT", "engine-out"))
    path.mkdir(parents=True, exist_ok=True)
    return path


def save(name: str, data) -> None:
    (out_dir() / name).write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")


def load(name: str):
    path = out_dir() / name
    if not path.is_file():
        raise Stop(f"{name} 이 없음. 앞 단계가 끝나지 않음")
    return json.loads(path.read_text(encoding="utf-8"))


# ---------- plan ----------

def candidate(listed: list[str], versions: list[dict], current: str) -> str | None:
    """engines.txt 에서 아직 재지 않았거나 보류한 판 가운데 맨 아래 것."""
    status = {v["version_label"]: v["status"] for v in versions}
    waiting = [c for c in listed if f"sd@{c}" != current and status.get(f"sd@{c}") in (None, "held")]
    return waiting[-1] if waiting else None


def unpack(commit: str, home: Path) -> None:
    if not COMMIT.fullmatch(commit):
        raise Stop("engines.txt 의 줄은 40자 커밋이어야 함")
    done = subprocess.run(["git", "archive", commit, "fogmap"], cwd=SERVICE.parent, capture_output=True)
    if done.returncode:
        raise Stop(f"커밋 {commit[:8]} 의 fogmap 을 꺼내지 못함")
    with tarfile.open(fileobj=io.BytesIO(done.stdout)) as tar:
        tar.extractall(home / commit, filter="data")


def plan():
    now = Api().call("GET", "/ops/pipeline/engine-current", retries=2)
    if not now.get("version_id"):
        raise Stop("지금 쓰는 조사 엔진 판이 없음")
    lines = (line.split("#")[0].strip() for line in (SERVICE / "deploy/web/engines.txt").read_text(encoding="utf-8").splitlines())
    new = candidate([line for line in lines if line], now["versions"], now["version_label"])
    save("plan.json", {"new": new, "base": now["version_label"].removeprefix("sd@"), "base_version_id": now["version_id"]})
    if new is None:
        say("잴 새 판이 없음: engines.txt 의 판은 모두 이미 채점함")
        return
    for commit in (new, load("plan.json")["base"]):
        unpack(commit, out_dir() / "engines")
    say(f"견줄 판: 새 판 {new[:8]}, 지금 쓰는 판 {load('plan.json')['base'][:8]}")


# ---------- run ----------

def tasks_dir() -> Path:
    return Path(os.environ.get("FOGMAP_EVAL_TASKS") or SERVICE / "eval" / "practice")


def read_tasks() -> list[dict]:
    found = [json.loads(p.read_text(encoding="utf-8-sig")) for p in sorted((tasks_dir() / "tasks").glob("*.json"))]
    if not found:
        raise Stop("과제가 없음: FOGMAP_EVAL_TASKS 를 볼 것")
    return found


def practice() -> bool:
    return os.environ.get("FOGMAP_EVAL_PRACTICE") == "1"


def run():
    todo = load("plan.json")
    if todo["new"] is None:
        return
    from fogmap_web.integrations import engine_home, llm

    if llm.provider().practice and not practice():
        raise Stop("언어 모델이 연습용 응답임. FOGMAP_LLM_PROVIDER 를 넣어야 함")
    home = (out_dir() / "engines").resolve()
    # 폴더가 없으면 engine_home 이 저장소의 fogmap 을 대신 써서, 같은 판 둘을 견주고도 모른다
    if not all((home / todo[who] / "fogmap" / "__init__.py").is_file() for who in ("new", "base")):
        raise Stop("꺼낸 엔진 파일이 없음. plan 부터 다시 돌려야 함")
    engine_home.HOME = home
    repeat = max(1, int(os.environ.get("FOGMAP_EVAL_REPEAT") or 1))
    runs = []
    for task in read_tasks():
        for n in range(repeat):
            for who in ("new", "base"):
                runs.append({"who": who, "task_id": task["task_id"], "domain": task["domain"], **research(f"sd@{todo[who]}", task)})
                show(runs[-1])
            spent = runs[-2]["tokens"]  # 새 판이 쓴 만큼까지 일반 AI 에게 묻는다
            runs.append({"who": "baseline", "task_id": task["task_id"], "domain": task["domain"], **general_ai(task, spent)})
            show(runs[-1])
    save("runs.json", {"practice_llm": llm.provider().practice, "repeat": repeat, "runs": runs})


def show(r: dict) -> None:
    say(f"{r['task_id']} {r['who']}: " + (f"고른 것 {len(r['picked'])}, 물은 횟수 {r['asks']}, 토큰 {r['tokens']:,}"
                                           if r["ok"] else f"끝내지 못함({r['why']})"))


def fresh_db(folder: str, label: str) -> None:
    """그 판을 현행으로 둔 빈 DB. 서비스의 DB 는 건드리지 않는다."""
    import sqlite3

    import apply

    from fogmap_web.db import connection, now, tx

    path = str(Path(folder) / "eval.sqlite")
    conn = sqlite3.connect(path)
    conn.execute("PRAGMA foreign_keys = ON")
    apply.apply(conn, "sqlite", demo=False)
    conn.close()
    connection.use(connection.sqlite(path))
    settings = {"crawl.min_interval_ms": "1000", "llm.case_token_max": os.environ.get("FOGMAP_EVAL_TOKEN_MAX") or "300000"}
    with tx() as db:
        db.insert("app_user", user_id=1, display_name="채점", user_role="user", created_at=now())
        db.run("UPDATE engine_version SET version_label = %s WHERE engine_version_id = (SELECT engine_version_id FROM champion "
               "WHERE kind = 'engine')", label)
        for key, value in settings.items():
            db.run("UPDATE service_setting SET setting_value = %s WHERE setting_key = %s", value, key)


def research(label: str, task: dict) -> dict:
    """서비스와 같은 길로 조사 한 건을 끝까지. 사람 대신 추천 답을 받아들이고 범위를 그대로 확인하며, 그 횟수를 센다."""
    from fogmap_web.db import connection, read
    from fogmap_web.modules.m02_cases import service
    from fogmap_web.modules.m05_judging import questions
    from fogmap_web.worker import claim, research_loop

    before = connection._current
    connection._current = None  # use() 가 부른 쪽의 DB 를 닫지 않게
    asks, used = 0, None
    with tempfile.TemporaryDirectory(prefix="engine-eval-", ignore_cleanup_errors=True) as folder:
        try:
            fresh_db(folder, label)
            case_id = service.create(1, task["idea"], research_mode=task.get("research_mode", "all"))
            with read() as db:
                waiting = service.clarify.left(db, case_id)
            for q in waiting:
                service.answer(case_id, 1, q["question_id"], None)
            asks = len(waiting)
            with read() as db:
                status = service.mine(db, case_id, 1)["status"]
            skipped = status != "scope_pending"
            if not skipped:
                service.approve_scope(case_id, 1)
                asks += 1
            for _ in range(STEP_TRIES):
                while research_loop.run_once():
                    pass
                with read() as db:
                    status = service.mine(db, case_id, 1)["status"]
                if status != "researching":
                    break
                claim._later.clear()
            with read() as db:
                used = service.usage.of_case(db, case_id)
                if status != "shelf":
                    return failed("조사가 끝나지 않음", asks, used)
                asks += len(questions.waiting(db, case_id))
                return {"ok": True, "why": None, "asks": asks, "skipped_scope": skipped, **spent(used), **facts(db, case_id)}
        except Exception as e:  # 한 판이 실패해도 나머지를 잰다. 실패한 판의 칸은 못 잼이 된다
            return failed(type(e).__name__, asks, used)
        finally:
            claim._later.clear()
            connection.use(None)
            connection._current = before


def spent(used: dict | None) -> dict:
    return {"tokens": used["tokens"] if used else 0, "cost_usd": used["cost_usd"] if used else None}


def failed(why: str, asks: int, used: dict | None) -> dict:
    return {"ok": False, "why": why, "asks": asks, "skipped_scope": False, **spent(used), "picked": [], "slots": [], "process": {},
            "picked_slots": None}


def facts(db, case_id: int) -> dict:
    kinds = Counter(r["event_kind"] for r in db.all("SELECT event_kind FROM research_event WHERE case_id = %s", case_id))
    picked = db.all("SELECT c.item_key, c.slot_id FROM candidate c JOIN v_candidate_state v ON v.candidate_id = c.candidate_id "
                    "WHERE c.case_id = %s AND v.decision = 'select' ORDER BY c.candidate_id", case_id)
    slots = db.all("SELECT s.slot_id FROM scope_slot s JOIN scope_plan p ON p.scope_id = s.scope_id "
                   "WHERE p.case_id = %s AND s.included = TRUE ORDER BY s.slot_id", case_id)
    return {"picked": [p["item_key"] for p in picked], "picked_slots": sorted({p["slot_id"] for p in picked}), "slots": [s["slot_id"] for s in slots],
            "process": {"검색어": kinds["search"], "후보": kinds["collect"], "버린 이유": kinds["discard"], "연 곳": kinds["open"],
                        "고른 이유": kinds["select"], "고르지 않은 이유": kinds["not_select"]}}


def general_ai(task: dict, budget: int) -> dict:
    """같은 모델에게 찾기 없이 묻는다. 새 판이 쓴 토큰만큼 쓰거나 새 이름이 나오지 않을 때까지."""
    from pydantic import BaseModel

    from fogmap_web.integrations import llm
    from fogmap_web.modules.m04_collect.record import item_key

    class Named(BaseModel):
        name: str
        url: str

    class Reply(BaseModel):
        names: list[Named]

    names: dict[str, str] = {}
    with llm.meter() as used:
        try:
            for _ in range(GENERAL_ROUNDS):
                got = llm.provider().ask("general_ai", GENERAL, {"inputs": task["idea"], "already": list(names.values())}, Reply)
                more = {item_key(n.name, n.url): n.name for n in got.data.names if n.name.strip()}
                fresh = set(more) - set(names)
                names |= more
                if not fresh or sum(u.tokens for u in used) >= budget:
                    break
        except llm.LlmError as e:
            return {**failed(type(e).__name__, 0, None), "tokens": sum(u.tokens for u in used)}
    costs = [u.cost for u in used]
    return {"ok": True, "why": None, "asks": 0, "skipped_scope": False, "tokens": sum(u.tokens for u in used),
            "cost_usd": None if None in costs else sum(costs), "picked": list(names), "slots": [], "process": {}, "picked_slots": None}


# ---------- score ----------

def score():
    todo = load("plan.json")
    if todo["new"] is None:
        return
    from fogmap_web.modules.m04_collect.record import item_key

    ran = load("runs.json")
    answers = {}
    for task_id in {r["task_id"] for r in ran["runs"]}:
        given = json.loads((tasks_dir() / "answers" / f"{task_id}.json").read_text(encoding="utf-8-sig"))
        answers[task_id] = [{**a, "keys": {item_key(n) for n in a["names"]} | {item_key(a["names"][0], u) for u in a.get("urls", [])}}
                            for a in given["answers"]]
    path = os.environ.get("FOGMAP_EVAL_MEASURED")
    by_hand = json.loads(Path(path).read_text(encoding="utf-8-sig")) if path else {}
    save("report.json", make_report(todo, ran["runs"], answers, by_hand))
    r = load("report.json")
    say(f"새 판 {r['general_acc']} · {r['domain_acc']}, 지금 판 {r['base']['general_acc']} · {r['base']['domain_acc']}, "
        f"일반 AI {r['baseline']['general_acc']} · {r['baseline']['domain_acc']} (범용 · 고유 정답률)")
    say(f"다시 시킨 횟수: 새 판 {r['redirects_per_case']}, 지금 판 {r['base']['redirects_per_case']} (없으면 보류)")


def make_report(todo: dict, runs: list[dict], answers: dict[str, list[dict]], by_hand: dict) -> dict:
    """웹이 받는 모양(openapi EngineReport). 못 잰 것은 지어내지 않고 null 로 두어 관문이 보류하게 한다."""
    who = {name: [r for r in runs if r["who"] == name] for name in ("new", "base", "baseline")}
    # 값을 아는 모델만 썼을 때만 달러로 견준다. 섞이면 단위가 달라져 뜻이 없다
    dollars = all(r["cost_usd"] for r in runs if r["ok"])

    def finished(name: str) -> bool:
        return bool(who[name]) and all(r["ok"] for r in who[name])

    def acc(name: str, keep=lambda run, answer: True) -> float | None:
        """하나라도 끝내지 못한 판은 재지 못한 것이다. 끝난 과제만으로 세면 어려운 과제를 빼 준 셈이 된다."""
        pairs = [(r, a) for r in who[name] for a in answers[r["task_id"]] if keep(r, a)]
        return round(sum(bool(a["keys"] & set(r["picked"])) for r, a in pairs) / len(pairs), 4) if pairs and finished(name) else None

    def mean(name: str, value) -> float | None:
        return round(sum(value(r) for r in who[name]) / len(who[name]), 6) if finished(name) else None

    def cost(name: str) -> float | None:
        return mean(name, lambda r: r["cost_usd"] if dollars else r["tokens"])

    def unasked(r: dict) -> int:
        return sum(a["slot_id"] not in r["slots"] and not a["keys"] & set(r["picked"]) for a in answers[r["task_id"]]) if r["skipped_scope"] else 0

    def empty(r: dict) -> int:
        """정답이 있는데 빈손으로 끝난 자리의 수. 후보는 먼저 모은 자리에 남으므로, 그 자리의 정답을 다른 자리에서 골랐으면 빈손이 아니다."""
        got = set(r["picked_slots"]) | {a["slot_id"] for a in answers[r["task_id"]] if a["keys"] & set(r["picked"])}
        return len({a["slot_id"] for a in answers[r["task_id"]]} - got)

    def redirects() -> dict[str, float | None]:
        """사람이 다시 시켜야 했을 횟수. 빈손으로 끝난 자리 하나를 한 번으로 센다(eval/README.md).
        사람이 잰 값은 두 판을 모두 쟀을 때만 쓴다. 한쪽만 섞으면 세는 법이 다른 둘을 견주게 된다."""
        given = by_hand.get("redirects_per_case") or {}
        if None not in (given.get("new"), given.get("base")):
            return given
        both = [r for name in ("new", "base") for r in who[name]]
        if not all(r["ok"] and r.get("picked_slots") is not None for r in both):  # 칸이 없는 옛 기록. 0 으로 치지 않는다
            return {}
        return {name: mean(name, empty) for name in ("new", "base")}

    def understanding() -> list[dict] | None:
        """이해 재료의 비율(eval/debt_metric 의 규칙으로 따로 센 값). 돌린 과제를 빠짐없이 쟀을 때만. 일부만 보내면 불리한 과제를 뺀 셈이 된다."""
        given = by_hand.get("understanding") or {}
        if set(given) != {r["task_id"] for r in runs}:
            return None
        return [{"task": task, "new": given[task].get("new"), "base": given[task].get("base")} for task in sorted(given)]

    again = redirects()
    total = sum(len(answers[r["task_id"]]) for r in who["new"])

    def general(name: str) -> float | None:
        return acc(name, lambda r, a: a["kind"] == "general")

    def special(name: str) -> float | None:
        return acc(name, lambda r, a: a["kind"] == "domain")

    steps = Counter()
    for r in who["new"]:
        steps.update(r["process"])
    return {
        "version_label": f"sd@{todo['new']}", "code_commit": todo["new"], "base_version_id": todo["base_version_id"],
        "irreversible": False, "general_acc": general("new"), "domain_acc": special("new"),
        "process_scores": " · ".join(f"{k} {n}" for k, n in steps.items()) if finished("new") and len(steps) == 6 else None,
        "usage_cost": cost("new"), "baseline_compared": finished("baseline"),
        "baseline": {"general_acc": general("baseline"), "domain_acc": special("baseline"), "usage_cost": cost("baseline")},
        "base": {"general_acc": general("base"), "domain_acc": special("base"), "usage_cost": cost("base"),
                 "asks_per_case": mean("base", lambda r: r["asks"]), "redirects_per_case": again.get("base")},
        "domains": [{"domain": d, **{key: acc(name, lambda r, a, d=d: r["domain"] == d)
                                     for key, name in (("acc", "new"), ("baseline_acc", "baseline"), ("base_acc", "base"))}}
                    for d in sorted({r["domain"] for r in runs})],
        "asks_per_case": mean("new", lambda r: r["asks"]), "redirects_per_case": again.get("new"),
        "missed_ask_rate": round(sum(map(unasked, who["new"])) / total, 4) if total and finished("new") else None,
        "understanding": understanding(),
    }


# ---------- report ----------

def report():
    if load("plan.json")["new"] is None:
        return
    if load("runs.json")["practice_llm"] and not practice():
        raise Stop("연습용 응답으로 잰 점수는 보고하지 않음")
    got = Api().call("POST", "/ops/pipeline/engine-report", load("report.json"))
    said = {"passed": "통과. 알림이 가고, 멈추지 않으면 기다리는 시간 뒤 저절로 올라감", "failed": "탈락. 지금 쓰는 판 그대로",
            "held": "보류. 재지 못한 칸이 있음", "awaiting_approval": "운영자 승인을 기다림"}
    say(f"관문: {said.get(got['status'], got['status'])}. 칸마다의 판정은 운영 화면에 있음")


STEPS = {"plan": plan, "run": run, "score": score, "report": report}


def main(argv):
    if len(argv) != 1 or argv[0] not in STEPS:
        print("사용: python scripts/engine_eval.py " + "|".join(STEPS), file=sys.stderr)
        return 2
    try:
        STEPS[argv[0]]()
        return 0
    except (Stop, ApiError) as e:
        print(f"멈춤: {e}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    for stream in (sys.stdout, sys.stderr):
        stream.reconfigure(encoding="utf-8", errors="backslashreplace")
    sys.exit(main(sys.argv[1:]))
