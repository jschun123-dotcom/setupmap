"""조사 기록을 DB에 담는 첫 판(SQLite, 표준 라이브러리). DB 정의는 docs/design/fogmap_ddl.sql을 고치지 않고 그대로 쓴다.

    python -m fogmap.db init 안개.db                                     DB 만들기(DDL 실행, 공통 칸 10개 넣기)
    python -m fogmap.db project 안개.db --purpose "목적 한 줄"            프로젝트 하나 만들고 번호 출력
    python -m fogmap.db put 안개.db --project 1 --cell C1 기록.jsonl      기록 파일(조사 한 번)을 프로젝트·칸에 묶어 넣기
    python -m fogmap.db list 안개.db                                     넣은 조사 목록
    python -m fogmap.db count 안개.db 조사이름 [--json]                   DB에서 꺼낸 기록으로 세기(fogmap.count와 같은 셈)
    python -m fogmap.db map 안개.db --project 1 화면.html                 프로젝트 전체 화면을 DB에서 그리기(fogmap.project)
    python -m fogmap.db flow 안개.db --project 1 화면.html [--json 순서도.json] [--tree 나무.html]  조사 순서도 화면(+ JSON)을 DB에서 그리기(fogmap.flow)
    python -m fogmap.db tree 안개.db --project 1 화면.html [--json 나무.json]  출처 나무 화면(+ JSON)을 DB에서 그리기(fogmap.tree)

넣기 순서
1. 기록 검사(fogmap.check)를 먼저 통과해야 함. 문제가 하나라도 있으면 넣지 않음. 파일은 한 번만 읽고, 그 내용으로
   검사·넣기·왕복 확인을 모두 함(읽는 사이에 파일이 바뀌어도 검사받지 않은 사건이 들어가지 않음)
2. 한 묶음(트랜잭션)으로 조사·범위안·사건을 넣음. DB 규칙(CHECK·트리거)에 막히면 몇 번 사건에서 무엇에 막혔는지
   그대로 알리고 아무것도 넣지 않음
3. 같은 묶음 안에서, 이미 든 조사 중 조사 이름(run)만 다르고 사건 내용이 같은 것이 있으면 넣지 않음
   (같은 조사가 두 칸에 들어가 본 수가 두 번 세어지는 것을 막음)
   같은 기록인지는 DB에 담기는 값으로 본다(계약): 양쪽 모두 DB에서 꺼낸 사건(events_of)끼리 견준다. 그래서 DB에 자리가
   없는 칸(공상과학 변환 기록의 scale·editions)만 다르거나, 빈 목록과 칸 없음만 다른(plan.excluded_on_purpose) 두 기록은
   같은 것으로 거부된다. 거부 안내에는 넣으려던 기록에서 DB에 담기지 않아 견주지 못한 칸(lost_fields)을 함께 보인다
4. 같은 묶음 안에서 DB에서 꺼낸 기록으로 센 숫자가 파일로 센 숫자와 같은지 봄(왕복 확인). 다르면 넣지 않음
   (DB는 한 번 적으면 바꾸지 않으므로, 옮기며 잃는 값이 셈을 바꾸면 처음부터 넣지 않음)

기록 칸과 DB 칸의 대응은 EVENT_COLUMNS, 범위안은 PLAN_COLUMNS·PLAN_LISTS(이슈 #63 DB 정의). 대응이 없는 칸(DB에 자리가
없음: 공상과학 변환 기록의 scale·editions)은 넣을 때 "DB에 자리 없어 빠진 칸"으로 알린다(셈에 쓰이지 않음).
- 기록의 order는 단계에 따라 assign이면 assign_order(맡긴 순서), read면 read_order(읽은 순서)
- 고른 자리(pick의 slot)는 run_event.slot. DB에서 세어도 자리별로 나옴
- 범위안 목적·다시 세지 못한 숫자는 scope_plan.purpose·not_reproduced, 같은 원천 표시는 목록 칸 same_origin
- 후보가 나온 검색어(collect의 query), 사람의 추가 지시 값(directive의 value), 설치 대상 이름(target 단계의 target)은
  run_event의 같은 이름 칸. 범위안이 받은 검색어·다시 보기(plan.queries·plan.recheck)는 목록 칸 query·recheck(이슈 #89)
- 이 칸들이 생기기 전 DDL로 만든 DB(IF NOT EXISTS라 다시 init해도 칸이 생기지 않음)에서도 꺼낼 수 있게, 없는 칸은
  빈 칸으로 읽음. 새 칸이 든 기록을 그런 DB에 넣으면 DB가 막음(아무것도 넣지 않음)

빈 목록 칸(목록 값은 한 줄씩 넣으므로 빈 목록은 DB에 아무 줄도 남지 않음)
- 칸 없음과 뜻이 같아 그대로 옮김: plan.seed_sources, subsets(셈이 `or []`로 둘을 같게 봄),
  plan.queries·plan.recheck(지시를 받았나 보는 record.directive_taken이 둘을 같게 봄),
  plan.verify_lists, plan.unexplored(꼭 있는 칸이라 꺼낼 때 빈 목록으로 되돌림). plan.sources, from은 빈 목록이 검사에 걸림
- 뜻이 달라 잃는 칸으로 알림: plan.excluded_on_purpose(빈 목록은 "일부러 뺀 것 없음"을 적은 것, 칸 없음은 적지 않은 것.
  꺼내면 칸 없음이 됨. 셈에는 쓰이지 않음) → "plan.excluded_on_purpose(빈 목록)"

범위안(이슈 #63 DB 정의: 판 줄기는 조사 단위, 판은 draft로 넣고 근거가 생기면 상태를 바꿈, 사람 확인 전)
- 범위안 판은 그 조사(run)에 판 1부터 쌓음. 같은 조사에 범위안이 또 오면 판 번호를 하나 올리고(change_reason은 그 사건의
  reason) 앞 판은 replaced. 같은 칸의 다른 조사는 따로 판 1부터
- 범위안 바로 다음 사건을 먼저 봄. 확인 건너뜀(human scope-unconfirmed)이면 건너뜀(skipped), 그 이유를 status_reason에
  (범위안을 사람이 적었어도 건너뜀이 앞섬)
- 그 밖에 범위안을 사람이 적었으면(by가 human:) 확정(confirmed)
- 범위안 바로 다음 사건이 사람(by가 human:)의 human 사건이면 확정(기록 검사 E_SCOPE_CHANGE_UNCONFIRMED와 같은 "바로 다음")
- 그 밖은 초안(draft) 그대로. 그러면 모으기가 DB의 G4 규칙에 막힘
- 조사를 맡긴 이(research_run.run_by)는 조사를 시작한 범위안(판 1)을 적은 이
"""

import argparse
import json
import os
import sqlite3
import sys
from datetime import datetime
from pathlib import Path

from .check import check_events, file_written_at
from .count import RecordError, count_events
from .record import load

DDL = Path(__file__).resolve().parent.parent / "docs" / "design" / "fogmap_ddl.sql"

# 공통 칸 10개(결정 007·016, 설계 개정 초안 3절의 이름, 사람 확인 전)
CELL_NAMES = {
    "C1": "목적과 결과", "C2": "사람과 쓰임", "C3": "요구와 범위", "C4": "자료와 출처", "C5": "방법과 분야 지식",
    "C6": "만들기와 도구", "C7": "평가와 검증", "C8": "위험과 규칙", "C9": "내놓기와 그 뒤", "C10": "계획과 관리",
}

# 기록 칸 -> run_event 칸 (공통 칸 seq·step·result·source·at는 이름 그대로)
EVENT_COLUMNS = {
    "by": "by_who", "item": "item_no", "name": "item_name", "stage": "stage", "reason": "reason",
    "worker": "worker", "list": "list_name", "entry": "entry", "entry_id": "entry_id",
    "useful": "useful", "note": "note", "quote": "quote", "slot": "slot",
    "query": "query", "value": "value", "target": "target",          # 이슈 #89
}
ORDER_COLUMNS = {"assign": "assign_order", "read": "read_order"}   # 기록 order의 뜻이 단계마다 다름(이슈 #63)
VALUE_FIELDS = ("from", "subsets")               # run_event_value에 한 줄씩
PLAN_COLUMNS = {"purpose": "purpose", "stop_rule": "stop_rule", "useful_rule": "useful_rule",
                "scope_stage": "scope_stage", "not_reproduced": "not_reproduced"}
# 넣는 차례: 같은 원천 표시(same_origin)는 같은 판의 검증 목록(verify) 뒤에(DB 트리거가 그 이름이 있는지 봄)
PLAN_LISTS = {"sources": "source", "verify_lists": "verify", "unexplored": "unexplored",
              "seed_sources": "seed", "excluded_on_purpose": "excluded", "queries": "query", "recheck": "recheck",
              "same_origin_lists": "same_origin"}
HANDLED = {"seq", "run", "step", "result", "source", "at", "plan", "order"} | set(EVENT_COLUMNS) | set(VALUE_FIELDS)
PLAN_HANDLED = set(PLAN_COLUMNS) | set(PLAN_LISTS)
EMPTY_LOST = {"excluded_on_purpose"}            # 빈 목록이 칸 없음과 뜻이 달라, 빈 목록이면 잃는 칸으로 알리는 범위안 칸


class DbError(Exception):
    """넣기·꺼내기를 멈춘 이유(사람이 읽는 한 줄)."""


def connect(path):
    con = sqlite3.connect(path, isolation_level=None)   # 묶음(BEGIN·COMMIT)은 직접 정함
    con.execute("PRAGMA foreign_keys = ON")
    return con


def init(path):
    """DDL을 그대로 실행하고 공통 칸 10개를 넣는다. 이미 있는 DB에 다시 해도 됨(DDL이 IF NOT EXISTS)."""
    con = connect(path)
    try:
        con.executescript(DDL.read_text(encoding="utf-8"))
        with con:
            con.executemany("INSERT OR IGNORE INTO common_cell (cell_code, name) VALUES (?, ?)", CELL_NAMES.items())
    finally:
        con.close()


def new_project(con, purpose, created_at=None):
    created_at = created_at or datetime.now().isoformat(timespec="seconds")
    try:
        with con:
            cur = con.execute("INSERT INTO project (purpose, created_at) VALUES (?, ?)", (purpose, created_at))
    except sqlite3.DatabaseError as e:
        raise DbError(f"프로젝트를 만들지 못함: {e}") from e
    return cur.lastrowid


def lost_fields(events):
    """DB에 자리가 없어 빠지는 칸 {칸 이름: 사건 수}. 범위안 칸은 'plan.이름'."""
    out = {}
    for ev in events:
        for k in ev:
            if k not in HANDLED:
                out[k] = out.get(k, 0) + 1
        for k, v in (ev.get("plan") or {}).items():
            if k not in PLAN_HANDLED:
                out["plan." + k] = out.get("plan." + k, 0) + 1
            elif k in EMPTY_LOST and v == []:
                name = f"plan.{k}(빈 목록)"
                out[name] = out.get(name, 0) + 1
    return dict(sorted(out.items()))


def put(con, path, project_id, cell_code):
    """기록 파일 하나를 넣는다. 돌려주는 것: {"run", "events", "lost"}. 막히면 DbError(아무것도 넣지 않음)."""
    rows = load(path)                     # 한 번만 읽음: 아래 검사·넣기·왕복 확인은 모두 이 내용으로
    written = file_written_at(path)
    problems = check_events(rows, written)
    if problems:
        raise DbError(f"기록 검사 문제 {len(problems)}개라 넣지 않음. 먼저 고칠 것: {problems[0]}")
    events = [ev for _, ev, _ in rows if ev is not None]
    if not events:
        raise DbError("사건이 하나도 없는 기록이라 넣지 않음")
    unknown = [ev["seq"] for ev in events if ev["step"] == "read" and ev["result"] == "open-unknown"]
    if unknown:
        raise DbError(f"다른 도구에서 옮긴 기록의 '성공 여부 기록 없음'(read open-unknown) {len(unknown)}개는 DB에 자리가 없어 넣지 않음"
                      f"(처음 것 seq {unknown[0]})")
    run = events[0]["run"]
    if con.execute("SELECT 1 FROM research_run WHERE run_id = ?", (run,)).fetchone():
        raise DbError(f"조사 {run!r}는 이미 들어 있음(한 번 적으면 바꾸지 않음). 넣지 않음")
    stops = [ev["at"] for ev in events if ev["step"] == "stop"]
    scopes = [ev for ev in events if ev["step"] == "scope"]
    run_by = (scopes[0] if scopes else events[0])["by"]       # 조사를 시작한 범위안(판 1)을 적은 이(이슈 #63)
    where = "조사"
    if con.in_transaction:
        # 남이 연 묶음 안에서 넣으면 막혔을 때 그 묶음까지 되돌리게 되므로 넣지 않음
        raise DbError("연결에 이미 열린 묶음(트랜잭션)이 있어 넣지 않음. 그 묶음을 끝낸 뒤 넣을 것")
    con.execute("BEGIN")                  # 이 묶음은 put이 연 것: 아래에서 되돌리는 것은 이것뿐
    try:
        con.execute("INSERT INTO research_run (run_id, project_id, cell_code, run_by, started_at, ended_at) "
                    "VALUES (?, ?, ?, ?, ?, ?)",
                    (run, project_id, cell_code, run_by, events[0]["at"], stops[-1] if stops else None))
        plan_id, just_scoped = None, None
        for i, ev in enumerate(events):
            where = f"사건 {ev['seq']}({ev['step']} {ev['result']})"
            if ev["step"] == "scope":
                plan_id = _put_plan(con, ev, run)
            _put_event(con, run, ev, plan_id if ev["step"] == "scope" else None)
            nxt = events[i + 1] if i + 1 < len(events) else None
            if ev["step"] == "scope" and ev["by"].startswith("human:") and not _is_unconfirmed(nxt):
                # 사람이 적은 판. 바로 다음 사건을 먼저 봄: 확인 건너뜀이면 확정하지 않고 그 사건에서 건너뜀으로(SD_03 5-3)
                _set_status(con, plan_id, "confirmed")
            elif ev["step"] == "human" and just_scoped is not None:
                # 범위안 바로 다음 사건만 그 범위안의 확인·건너뜀으로 봄(늦은 확인은 인정 안 함, DB 트리거와 같음)
                if _is_unconfirmed(ev):
                    _set_status(con, just_scoped, "skipped", ev["reason"])
                elif ev["by"].startswith("human:"):
                    _set_status(con, just_scoped, "confirmed")
            just_scoped = plan_id if ev["step"] == "scope" else None
        where = "같은 기록 확인"
        same = _same_content(con, run, len(events), events[0]["at"])
        if same:
            unseen = ", ".join(lost_fields(events)) or "없음"
            raise DbError(f"조사 {same!r}와 이름만 다르고 DB에 담기는 사건 내용이 같음(같은 기록). 넣지 않음. "
                          f"DB에 담기지 않아 견주지 못한 칸: {unseen}")
        where = "왕복 확인"
        want, got = count_events(rows, True, written), count_run(con, run)
        if want != got:
            raise DbError(f"왕복 확인 다름(DB에서 센 숫자가 파일과 다름): {', '.join(diff_paths(want, got)[:10])}. 넣지 않음")
        con.execute("COMMIT")
    except sqlite3.DatabaseError as e:
        _rollback(con, e)
        raise DbError(f"DB 규칙에 막힘({where}): {e}. 넣지 않음") from e
    except BaseException as e:
        _rollback(con, e)
        raise
    return {"run": run, "events": len(events), "lost": lost_fields(events)}


def _rollback(con, cause):
    """put이 연 묶음을 되돌림. SQLite가 이미 되돌렸으면(묶음이 닫힘) 하지 않고, 되돌리기가 실패해도 원래 오류(cause)를
    가리지 않음(되돌리기 실패는 원래 오류에 덧붙임)."""
    if not con.in_transaction:
        return
    try:
        con.execute("ROLLBACK")
    except sqlite3.Error as e:
        cause.add_note(f"되돌리기도 실패: {e}")


def _without_run(events):
    return [{k: v for k, v in ev.items() if k != "run"} for ev in events]


def _same_content(con, run, n_events, started_at):
    """이미 든 조사 중 조사 이름만 빼면 사건 내용이 run과 같은 것의 이름(없으면 None).
    사건 수·시작 시각이 같은 조사만 꺼내 견준다."""
    others = [r[0] for r in con.execute(
        "SELECT r.run_id FROM research_run r WHERE r.run_id <> ? AND r.started_at = ? "
        "AND (SELECT COUNT(*) FROM run_event e WHERE e.run_id = r.run_id) = ?", (run, started_at, n_events))]
    if not others:
        return None
    mine = _without_run(events_of(con, run))
    return next((o for o in others if _without_run(events_of(con, o)) == mine), None)


def _put_plan(con, ev, run):
    """범위안 판을 그 조사에 draft로 넣는다(상태는 근거가 생긴 뒤 _set_status로). 앞 판은 replaced."""
    plan = ev["plan"]
    prev = con.execute("SELECT scope_plan_id, version_no FROM scope_plan WHERE run_id = ? "
                       "ORDER BY version_no DESC LIMIT 1", (run,)).fetchone()
    version = prev[1] + 1 if prev else 1
    cur = con.execute(
        "INSERT INTO scope_plan (run_id, version_no, purpose, stop_rule, useful_rule, scope_stage, "
        "written_at, written_by, change_reason, not_reproduced) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (run, version, plan["purpose"], plan["stop_rule"], plan.get("useful_rule"), plan.get("scope_stage", 1),
         ev["at"], ev["by"], ev.get("reason") if version > 1 else None, plan.get("not_reproduced")))
    plan_id = cur.lastrowid
    for key, kind in PLAN_LISTS.items():
        for pos, value in enumerate(plan.get(key) or [], 1):
            con.execute("INSERT INTO scope_plan_list (scope_plan_id, kind, position, value) VALUES (?, ?, ?, ?)",
                        (plan_id, kind, pos, value))
    if prev:
        con.execute("UPDATE scope_plan SET status = 'replaced' WHERE scope_plan_id = ?", (prev[0],))
    return plan_id


def _is_unconfirmed(ev):
    """확인 건너뜀 사건(human scope-unconfirmed)인가. 사건이 없으면(None) 아님."""
    return ev is not None and ev["step"] == "human" and ev["result"] == "scope-unconfirmed"


def _set_status(con, plan_id, status, reason=None):
    """초안 판의 상태를 확정·건너뜀으로. 근거는 DB 트리거(trg_scope_confirm_evidence·trg_scope_skip_evidence)가 다시 봄."""
    con.execute("UPDATE scope_plan SET status = ?, status_reason = ? WHERE scope_plan_id = ? AND status = 'draft'",
                (status, reason, plan_id))


def _put_event(con, run, ev, plan_id):
    cols = {"run_id": run, "seq": ev["seq"], "step": ev["step"], "result": ev["result"], "source": ev["source"],
            "at": ev["at"], "scope_plan_id": plan_id}
    for k, col in EVENT_COLUMNS.items():
        if k in ev:
            cols[col] = int(ev[k]) if k == "useful" else ev[k]
    if "order" in ev:          # assign·read 밖의 order는 자리가 없어 DB 규칙(chk_ev_*_order)에 막히게 read_order로
        cols[ORDER_COLUMNS.get(ev["step"], "read_order")] = ev["order"]
    con.execute(f"INSERT INTO run_event ({', '.join(cols)}) VALUES ({', '.join('?' * len(cols))})", list(cols.values()))
    for field in VALUE_FIELDS:
        for pos, value in enumerate(ev.get(field) or [], 1):
            con.execute("INSERT INTO run_event_value (run_id, seq, field, position, value) VALUES (?, ?, ?, ?, ?)",
                        (run, ev["seq"], field, pos, value))


def events_of(con, run):
    """DB에 든 조사 하나를 기록 사건 목록(seq 순)으로 다시 만든다. DB에 자리가 없는 칸은 돌아오지 않는다."""
    con.row_factory = sqlite3.Row
    try:
        rows = con.execute("SELECT * FROM run_event WHERE run_id = ? ORDER BY seq", (run,)).fetchall()
        values = {}
        for r in con.execute("SELECT seq, field, value FROM run_event_value WHERE run_id = ? "
                             "ORDER BY seq, field, position", (run,)):
            values.setdefault((r["seq"], r["field"]), []).append(r["value"])
        out = []
        have = set(rows[0].keys()) if rows else set()       # 새 칸이 생기기 전 DB에는 그 칸이 없음(빈 칸으로 읽음)
        for r in rows:
            ev = {"seq": r["seq"], "run": run, "step": r["step"], "result": r["result"], "by": r["by_who"],
                  "source": r["source"], "at": r["at"]}
            for k, col in EVENT_COLUMNS.items():
                if k != "by" and col in have and r[col] is not None:
                    ev[k] = bool(r[col]) if k == "useful" else r[col]
            for col in ORDER_COLUMNS.values():
                if r[col] is not None:
                    ev["order"] = r[col]
            for field in VALUE_FIELDS:
                if (r["seq"], field) in values:
                    ev[field] = values[(r["seq"], field)]
            if r["scope_plan_id"] is not None:
                ev["plan"] = _plan_of(con, r["scope_plan_id"])
            out.append(ev)
        return out
    finally:
        con.row_factory = None


def _plan_of(con, plan_id):
    p = con.execute("SELECT * FROM scope_plan WHERE scope_plan_id = ?", (plan_id,)).fetchone()
    plan = {k: p[col] for k, col in PLAN_COLUMNS.items() if p[col] is not None}
    lists = {}
    for r in con.execute("SELECT kind, value FROM scope_plan_list WHERE scope_plan_id = ? ORDER BY kind, position",
                         (plan_id,)):
        lists.setdefault(r["kind"], []).append(r["value"])
    for key, kind in PLAN_LISTS.items():
        if kind in lists:
            plan[key] = lists[kind]
        elif key in ("sources", "verify_lists", "unexplored"):
            plan[key] = []
    return plan


def count_run(con, run):
    """DB에서 꺼낸 기록으로 센다(fogmap.count.count_events). 기록 검사는 넣을 때 이미 통과해 다시 하지 않는다."""
    events = events_of(con, run)
    if not events:
        raise DbError(f"DB에 조사 {run!r}가 없음")
    return count_events([(ev["seq"], ev, None) for ev in events], require_clean=False)


def runs(con):
    return [{"run": r[0], "project": r[1], "cell": r[2], "by": r[3], "started_at": r[4], "ended_at": r[5],
             "events": r[6]}
            for r in con.execute(
                "SELECT r.run_id, r.project_id, r.cell_code, r.run_by, r.started_at, r.ended_at, "
                "(SELECT COUNT(*) FROM run_event e WHERE e.run_id = r.run_id) "
                "FROM research_run r ORDER BY r.project_id, r.cell_code, r.started_at, r.run_id")]


def diff_paths(a, b, path=""):
    """두 셈 결과가 다른 곳의 경로 목록."""
    if isinstance(a, dict) and isinstance(b, dict):
        out = []
        for k in sorted(set(a) | set(b), key=str):
            out += diff_paths(a.get(k), b.get(k), f"{path}/{k}")
        return out
    return [] if a == b else [path or "/"]


def main(argv=None):
    ap = argparse.ArgumentParser(prog="python -m fogmap.db", description="조사 기록을 DB(SQLite)에 넣고 꺼내 보기")
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("init", help="DB 만들기")
    p.add_argument("db")
    p = sub.add_parser("project", help="프로젝트 만들기")
    p.add_argument("db")
    p.add_argument("--purpose", required=True)
    p = sub.add_parser("put", help="기록 넣기")
    p.add_argument("db")
    p.add_argument("--project", type=int, required=True)
    p.add_argument("--cell", required=True)
    p.add_argument("path")
    p = sub.add_parser("list", help="넣은 조사 목록")
    p.add_argument("db")
    p = sub.add_parser("count", help="DB에서 세기")
    p.add_argument("db")
    p.add_argument("run")
    p.add_argument("--json", action="store_true")
    p = sub.add_parser("map", help="프로젝트 전체 화면 그리기")
    p.add_argument("db")
    p.add_argument("--project", type=int, required=True)
    p.add_argument("out", help="만들 HTML(커밋하지 않는 곳, 예 incoming/ 아래)")
    p = sub.add_parser("flow", help="조사 순서도 화면 그리기")
    p.add_argument("db")
    p.add_argument("--project", type=int, required=True)
    p.add_argument("out", help="만들 HTML(커밋하지 않는 곳, 예 incoming/ 아래)")
    p.add_argument("--json", dest="json_out", help="같은 내용을 JSON 하나로도 내보냄")
    p.add_argument("--tree", help="출처 나무 화면의 이 화면에서 본 상대 주소(주면 항목에서 나무의 그 항목과 계보로 감)")
    p = sub.add_parser("tree", help="출처 나무 화면 그리기")
    p.add_argument("db")
    p.add_argument("--project", type=int, required=True)
    p.add_argument("out", help="만들 HTML(커밋하지 않는 곳, 예 incoming/ 아래)")
    p.add_argument("--json", dest="json_out", help="같은 나무를 JSON 하나로도 내보냄(AI용)")
    a = ap.parse_args(argv)
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8")
    if a.cmd == "init":
        init(a.db)
        print(f"DB 만듦: {a.db}")
        return 0
    if not os.path.isfile(a.db):
        print(f"DB 파일이 없음: {a.db}. 먼저 init", file=sys.stderr)
        return 2
    if a.cmd == "map":
        from .project import MapError, _cell_order, build_db
        from .view import SameFileError
        try:
            _, records = build_db(a.db, a.project, a.out)
        except (MapError, DbError, RecordError, SameFileError) as e:
            print(e, file=sys.stderr)
            return 1
        cells = sorted({r["cell"] for r in records}, key=_cell_order)
        print(f"프로젝트 {a.project}: 조사 {len(records)}개, 조사가 든 칸 {len(cells)}개({', '.join(cells) or '없음'})")
        print(f"화면 → {a.out}")
        return 0
    if a.cmd == "tree":
        from .project import MapError
        from .tree import build_db as tree_db
        from .view import SameFileError
        try:
            tree_db(a.db, a.project, a.out, a.json_out)
        except (MapError, DbError, RecordError, SameFileError) as e:
            print(e, file=sys.stderr)
            return 1
        print(f"화면 → {a.out}" + (f" / JSON → {a.json_out}" if a.json_out else ""))
        return 0
    if a.cmd == "flow":
        from .flow import build_db as flow_db
        from .project import MapError
        from .view import SameFileError
        try:
            flow_db(a.db, a.project, a.out, a.json_out, a.tree)
        except (MapError, DbError, RecordError, SameFileError) as e:
            print(e, file=sys.stderr)
            return 1
        print(f"화면 → {a.out}" + (f" / JSON → {a.json_out}" if a.json_out else ""))
        return 0
    con = connect(a.db)
    try:
        if a.cmd == "project":
            print(new_project(con, a.purpose))
        elif a.cmd == "put":
            if not os.path.isfile(a.path):
                print(f"기록 파일을 열 수 없음: {a.path}", file=sys.stderr)
                return 2
            r = put(con, a.path, a.project, a.cell)
            print(f"넣음: 조사 {r['run']}, 사건 {r['events']:,}개, 왕복 확인 같음")
            if r["lost"]:
                print("DB에 자리 없어 빠진 칸(셈에 영향 없음): "
                      + ", ".join(f"{k} {v:,}" for k, v in r["lost"].items()))
        elif a.cmd == "list":
            rows = runs(con)
            for r in rows:
                print(f"{r['project']} {r['cell']} {r['run']} 사건 {r['events']:,} {r['started_at']}~{r['ended_at'] or ''}"
                      f" {r['by'] or ''}".rstrip())
            print(f"조사 {len(rows)}개")
        else:
            from .count import report
            c = count_run(con, a.run)
            print(json.dumps(c, ensure_ascii=False, indent=1) if a.json else report(c))
    except (DbError, RecordError) as e:
        print(e, file=sys.stderr)
        return 1
    finally:
        con.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
