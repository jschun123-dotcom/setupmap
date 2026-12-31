"""DB 넣기·꺼내기 계약(fogmap.db): DDL 그대로 만들기, 검사 먼저, DB 규칙에 막히면 알리고 아무것도 넣지 않음,
같은 기록 두 번 거부, DB에서 센 숫자 = 파일에서 센 숫자(왕복).

기대값은 conftest의 지어낸 기록과 DDL 규칙에서 온다(scope는 human:tester가 적음 → 확정)."""

import sqlite3

import pytest

from fogmap import db
from fogmap.count import count_file
from fogmap.record import dump
from conftest import renumber

EXAMPLE = db.DDL.parent.parent.parent / "examples" / "record.jsonl"


@pytest.fixture
def con(tmp_path):
    path = tmp_path / "안개.db"
    db.init(path)
    c = db.connect(path)
    db.new_project(c, "시험 프로젝트", "2026-12-16")
    yield c
    c.close()


def write(tmp_path, events, name="r.jsonl"):
    p = tmp_path / name
    dump(events, p)
    return p


def n_rows(con, table):
    return con.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]


def test_init_runs_ddl_and_cells(tmp_path):
    path = tmp_path / "a.db"
    db.init(path)
    db.init(path)                         # 다시 해도 됨
    c = db.connect(path)
    names = {r[0] for r in c.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}
    assert {"project", "scope_plan", "research_run", "run_event", "run_event_value", "bundle"} <= names
    assert [r[0] for r in c.execute("SELECT cell_code FROM common_cell ORDER BY rowid")] == [f"C{n}" for n in range(1, 11)]
    c.close()


def test_put_example_roundtrip(con):
    r = db.put(con, EXAMPLE, 1, "C1")
    assert r["run"] == "example" and r["events"] == 35
    assert r["lost"] == {}                # 이슈 #63: 범위안 목적·고른 자리도 DB에 자리가 생김
    assert db.count_run(con, "example") == count_file(EXAMPLE)          # 고른 자리별 수까지 전부 같음
    assert [x["run"] for x in db.runs(con)] == ["example"]
    assert n_rows(con, "run_event") == 35


def test_put_twice_refused(con):
    db.put(con, EXAMPLE, 1, "C1")
    with pytest.raises(db.DbError, match="이미 들어 있음"):
        db.put(con, EXAMPLE, 1, "C2")
    assert n_rows(con, "research_run") == 1 and n_rows(con, "run_event") == 35


def test_same_content_other_name_refused(con, tmp_path, events):
    # 검토 1/2 지적 1: 조사 이름(run)만 바꾼 같은 기록을 다른 칸에 넣으면 거부(본 수가 두 번 세어지지 않게)
    db.put(con, write(tmp_path, events), 1, "C1")
    for ev in events:
        ev["run"] = "t2"
    with pytest.raises(db.DbError, match="'t'와 이름만 다르고 DB에 담기는 사건 내용이 같음"):
        db.put(con, write(tmp_path, events, "r2.jsonl"), 1, "C2")
    assert [x["run"] for x in db.runs(con)] == ["t"] and n_rows(con, "run_event") == len(events)
    events[-1]["reason"] = "다른 까닭으로 멈춤"          # 내용이 하나라도 다르면 다른 조사로 들어감
    db.put(con, write(tmp_path, events, "r3.jsonl"), 1, "C2")
    assert [x["run"] for x in db.runs(con)] == ["t", "t2"]


def _judge(events):
    return next(ev for ev in events if ev["step"] == "judge")


@pytest.mark.parametrize("change, unseen", [
    (lambda evs: _judge(evs).update(scale="A~F 쓸모 있음"), "scale"),                     # DB에 자리 없는 칸만 다름
    (lambda evs: evs[0]["plan"].update(excluded_on_purpose=[]), "plan.excluded_on_purpose(빈 목록)"),  # 빈 목록 대 칸 없음
])
def test_same_by_db_values_boundary(con, tmp_path, events, change, unseen):
    # 검토 2/2 새 지적: 같은 기록인지는 DB에 담기는 값으로 봄(계약). DB에 담기지 않는 차이만 있으면 같은 것으로
    # 거부되고, 안내에 견주지 못한 칸이 나옴
    assert "excluded_on_purpose" not in events[0]["plan"]
    db.put(con, write(tmp_path, events), 1, "C1")
    for ev in events:
        ev["run"] = "t2"
    change(events)
    with pytest.raises(db.DbError) as e:
        db.put(con, write(tmp_path, events, "r2.jsonl"), 1, "C2")
    msg = str(e.value)
    assert "'t'와 이름만 다르고 DB에 담기는 사건 내용이 같음" in msg
    assert "DB에 담기지 않아 견주지 못한 칸: " in msg and unseen in msg.split("견주지 못한 칸: ")[1]
    assert [x["run"] for x in db.runs(con)] == ["t"]


def test_file_read_once(con, tmp_path, events, monkeypatch):
    # 검토 1/2 지적 2: 검사 뒤 파일이 바뀌어도 검사받은 내용만 들어감(파일을 다시 열면 바뀐 내용이 보이게 해 둠)
    import builtins
    p = write(tmp_path, events)
    swapped = [dict(ev) for ev in events]
    swapped[-1] = {**swapped[-1], "reason": "바뀐 기록", "by": "없는 모양"}       # 검사에 걸릴 내용
    real_open, opened = builtins.open, []

    def open_and_swap(file, *a, **kw):
        if str(file) == str(p):
            opened.append(1)
            if len(opened) == 2:
                dump(swapped, p)
        return real_open(file, *a, **kw)

    monkeypatch.setattr(builtins, "open", open_and_swap)
    db.put(con, p, 1, "C1")
    monkeypatch.undo()
    assert len(opened) == 1
    assert db.events_of(con, "t")[-1]["reason"] == "새 것이 안 나옴"
    assert n_rows(con, "run_event") == len(events)


def test_bad_record_not_put(con, tmp_path, events):
    del events[5]["by"]
    with pytest.raises(db.DbError, match="기록 검사 문제"):
        db.put(con, write(tmp_path, events), 1, "C1")
    assert n_rows(con, "research_run") == 0 and n_rows(con, "scope_plan") == 0


def test_db_rule_block_reported_and_nothing_put(con, tmp_path, events):
    events[0]["by"] = "ai:model-x(1)"     # AI가 적고 확인·건너뜀이 없는 범위안 → 초안 → 모으기가 G4에 막힘
    with pytest.raises(db.DbError, match=r"사건 2\(collect candidate\).*G4"):
        db.put(con, write(tmp_path, events), 1, "C1")
    for t in ("research_run", "run_event", "scope_plan", "scope_plan_list", "run_event_value"):
        assert n_rows(con, t) == 0


def test_put_leaves_callers_transaction(con, tmp_path, events):
    # 검토 1/2 지적 3: 이미 묶음이 열린 연결이면 넣지 않고, 그 묶음(호출한 쪽의 일)을 되돌리지 않음
    con.execute("BEGIN")
    con.execute("INSERT INTO project (purpose, created_at) VALUES ('호출한 쪽 일', '2026-12-16')")
    with pytest.raises(db.DbError, match="이미 열린 묶음"):
        db.put(con, write(tmp_path, events), 1, "C1")
    assert con.in_transaction
    con.execute("COMMIT")
    assert n_rows(con, "project") == 2 and n_rows(con, "research_run") == 0


class _RollbackFails:
    """ROLLBACK을 하고 나서 실패를 알리는 연결(되돌리기 실패가 원래 오류를 가리는지 보려고)."""

    def __init__(self, c):
        object.__setattr__(self, "_c", c)

    def __getattr__(self, name):
        return getattr(self._c, name)

    def __setattr__(self, name, value):
        setattr(self._c, name, value)

    def execute(self, sql, *a):
        if sql == "ROLLBACK":
            self._c.execute(sql)
            raise sqlite3.OperationalError("되돌리기 실패(시험)")
        return self._c.execute(sql, *a)


def test_rollback_failure_keeps_original_error(con, tmp_path, events):
    events[0]["by"] = "ai:model-x(1)"     # 범위안 초안 → 모으기가 G4에 막힘(원래 오류)
    with pytest.raises(db.DbError, match=r"사건 2\(collect candidate\).*G4"):
        db.put(_RollbackFails(con), write(tmp_path, events), 1, "C1")
    assert not con.in_transaction and n_rows(con, "research_run") == 0


def test_scope_unconfirmed_makes_skipped(con, tmp_path, events):
    events[0]["by"] = "ai:model-x(1)"
    events.insert(1, {"seq": 0, "run": "t", "step": "human", "result": "scope-unconfirmed", "by": "ai:model-x(1)",
                      "source": "지시문", "at": "2026-12-15", "reason": "사람이 자리에 없음"})
    p = write(tmp_path, renumber(events))
    db.put(con, p, 1, "C1")
    assert con.execute("SELECT status, status_reason FROM scope_plan").fetchall() == [("skipped", "사람이 자리에 없음")]
    assert db.count_run(con, "t") == count_file(p)


@pytest.mark.parametrize("second", [False, True])
def test_human_written_scope_then_unconfirmed_is_skipped(con, tmp_path, events, second):
    # 검토 반영 2/2(중간): 사람이 적은 판이라도 바로 다음 사건이 확인 건너뜀이면 건너뜀과 그 이유가 남음(SD_03 5-3,
    # 바로 다음 사건을 먼저 봄). 처음 판(판 1)과 사람이 바꿔 적은 판(판 2) 모두
    if second:
        _second_scope(events, "human:other")
    events.insert(2 if second else 1, {"seq": 0, "run": "t", "step": "human", "result": "scope-unconfirmed",
                                       "by": "ai:model-x(1)", "source": "지시문", "at": AT_, "reason": "사람이 자리에 없음"})
    p = write(tmp_path, renumber(events))
    db.put(con, p, 1, "C1")
    rows = con.execute("SELECT version_no, status, status_reason FROM scope_plan ORDER BY version_no").fetchall()
    assert rows[-1] == (2 if second else 1, "skipped", "사람이 자리에 없음")
    assert rows[:-1] == ([(1, "replaced", None)] if second else [])
    assert db.count_run(con, "t") == count_file(p)


def test_human_scope_confirmed_and_second_version(con, tmp_path, events):
    events.insert(1, {"seq": 0, "run": "t", "step": "scope", "result": "written", "by": "human:tester",
                      "source": "s", "at": "2026-12-15", "reason": "볼 곳 더함",
                      "plan": {**events[0]["plan"], "sources": ["분류 A", "분류 B", "분류 C"]}})
    p = write(tmp_path, renumber(events))
    db.put(con, p, 1, "C1")
    rows = con.execute("SELECT version_no, status, change_reason FROM scope_plan ORDER BY version_no").fetchall()
    assert rows == [(1, "replaced", None), (2, "confirmed", "볼 곳 더함")]
    assert con.execute("SELECT COUNT(*) FROM scope_plan_list WHERE scope_plan_id = 2 AND kind = 'source'").fetchone() == (3,)
    assert db.count_run(con, "t") == count_file(p)


def test_lossy_field_that_changes_count_refused(con, tmp_path, events, monkeypatch):
    # 옮기며 잃는 값이 셈을 바꾸면 넣지 않음. 이슈 #63으로 그런 칸이 없어져, 같은 원천 표시의 자리를 일부러 빼서 봄
    monkeypatch.setattr(db, "PLAN_LISTS", {k: v for k, v in db.PLAN_LISTS.items() if k != "same_origin_lists"})
    events[0]["plan"]["same_origin_lists"] = ["W"]
    with pytest.raises(db.DbError, match="왕복 확인 다름.*overlap/W/same_origin"):
        db.put(con, write(tmp_path, events), 1, "C1")
    assert n_rows(con, "research_run") == 0


def test_plan_fields_round_trip(con, tmp_path, events):
    # 이슈 #63(안 맞는 곳 4·5번): 범위안 목적·같은 원천 표시·다시 세지 못한 숫자가 DB에 들고 꺼내도 셈이 같음
    events[0]["plan"].update(same_origin_lists=["W"], not_reproduced="읽기 2개는 어느 항목인지 모름")
    p = write(tmp_path, events)
    r = db.put(con, p, 1, "C1")
    assert r["lost"] == {}
    plan = db.events_of(con, "t")[0]["plan"]
    assert (plan["purpose"], plan["same_origin_lists"], plan["not_reproduced"]) == \
        ("시험 목적", ["W"], "읽기 2개는 어느 항목인지 모름")
    c = db.count_run(con, "t")
    assert c == count_file(p) and c["three"]["overlap"]["W"]["same_origin"] is True


def test_slot_counted_by_slot_from_db(con):
    # 이슈 #63 덧붙임: 고른 자리(slot)가 DB에 들어 꺼내 세어도 자리별로 나옴(예시 기록: 1 data, 5 method, 3은 뺌)
    r = db.put(con, EXAMPLE, 1, "C1")
    assert "slot" not in r["lost"]
    ps, want = db.count_run(con, "example")["pick_slots"], count_file(EXAMPLE)["pick_slots"]
    assert ps == want
    assert (ps["by_slot"]["data"], ps["by_slot"]["method"], ps["no_slot"], ps["unpicked"]) == (1, 1, 0, 1)
    assert con.execute("SELECT COUNT(*) FROM run_event WHERE slot IS NOT NULL").fetchone()[0] == 3


def test_order_goes_to_two_columns(con, tmp_path, events):
    # 이슈 #63(안 맞는 곳 7번): 맡긴 순서는 assign_order, 읽은 순서는 read_order. 꺼내면 둘 다 order로 돌아옴
    for n, ev in enumerate(ev for ev in events if ev["step"] in ("assign", "read")):
        ev["order"] = n
    p = write(tmp_path, events)
    db.put(con, p, 1, "C1")
    rows = con.execute("SELECT step, assign_order, read_order FROM run_event WHERE step IN ('assign', 'read') "
                       "ORDER BY seq").fetchall()
    assert rows == [("assign", 0, None), ("assign", 1, None), ("assign", 2, None),
                    ("read", None, 3), ("read", None, 4), ("read", None, 5)]
    back = {ev["seq"]: ev for ev in db.events_of(con, "t")}
    assert all(back[ev["seq"]]["order"] == ev["order"] for ev in events if "order" in ev)


def _second_scope(events, by, reason="볼 곳 더함"):
    """처음 범위안 뒤(모으기 앞)에 바꾼 범위안 하나를 끼움."""
    events.insert(1, {"seq": 0, "run": "t", "step": "scope", "result": "written", "by": by, "source": "s",
                      "at": AT_, "reason": reason,
                      "plan": {**events[0]["plan"], "sources": ["분류 A", "분류 B", "분류 C"]}})
    return events


AT_ = "2026-12-15"


def test_run_by_is_first_scope_writer(con, tmp_path, events):
    # 이슈 #63(안 맞는 곳 8번): 조사를 맡긴 이 = 조사를 시작한 범위안(판 1)을 적은 이(뒤 판을 적은 이가 아님)
    _second_scope(events, "human:other")
    db.put(con, write(tmp_path, renumber(events)), 1, "C1")
    assert db.runs(con)[0]["by"] == "human:tester"


def test_human_event_right_after_scope_confirms(con, tmp_path, events):
    # PR #66과 같은 규칙: AI가 바꾼 범위안 바로 다음 사건이 사람(human:)의 human 사건이면 확정
    _second_scope(events, "ai:model-x(1)")
    events.insert(2, {"seq": 0, "run": "t", "step": "human", "result": "scope-ok", "by": "human:tester",
                      "source": "대화", "at": AT_, "quote": "네"})
    p = write(tmp_path, renumber(events))
    db.put(con, p, 1, "C1")
    assert con.execute("SELECT version_no, status FROM scope_plan ORDER BY version_no").fetchall() == \
        [(1, "replaced"), (2, "confirmed")]
    assert db.count_run(con, "t") == count_file(p)


@pytest.mark.parametrize("skip_check", [False, True])
@pytest.mark.parametrize("late, by", [(False, "ai:총괄(지시문)"), (True, "human:tester")])
def test_no_confirmation_blocks_collect(con, tmp_path, events, late, by, skip_check, monkeypatch):
    # 사람이 아닌 지시문, 또는 바로 다음이 아닌 늦은 사람 확인은 확정이 아님 → 아무것도 넣지 않음.
    # 기록 검사(E_SCOPE_CHANGE_UNCONFIRMED, PR #66)가 먼저 막고, 검사를 비켜도 DB 규칙(G4)이 같은 기록을 막음(같은 "바로 다음")
    if skip_check:
        monkeypatch.setattr(db, "check_events", lambda rows, written: [])
    _second_scope(events, "ai:model-x(1)")
    human = {"seq": 0, "run": "t", "step": "human", "result": "scope-ok", "by": by, "source": "대화", "at": AT_,
             "quote": "그대로"}
    if late:
        events.insert(2, {"seq": 0, "run": "t", "step": "human", "result": "asked", "by": "ai:model-x(1)",
                          "source": "대화", "at": AT_, "quote": "이대로 할까요"})
        events.insert(3, human)
    else:
        events.insert(2, human)
    want = r"collect candidate\).*G4" if skip_check else r"기록 검사 문제.*E_SCOPE_CHANGE_UNCONFIRMED"
    with pytest.raises(db.DbError, match=want):
        db.put(con, write(tmp_path, renumber(events)), 1, "C1")
    assert n_rows(con, "research_run") == 0 and n_rows(con, "scope_plan") == 0


def test_same_cell_two_runs_each_start_at_version_one(con, tmp_path, events):
    # 이슈 #63(안 맞는 곳 2번): 같은 칸을 두 사람이 조사해도 범위안은 조사마다 판 1부터(이유 없이 들어감)
    db.put(con, write(tmp_path, events), 1, "C1")
    for ev in events:
        ev["run"] = "t2"
    events[-1]["reason"] = "다른 사람의 조사"
    db.put(con, write(tmp_path, events, "r2.jsonl"), 1, "C1")
    assert con.execute("SELECT run_id, version_no, status FROM scope_plan ORDER BY run_id").fetchall() == \
        [("t", 1, "confirmed"), ("t2", 1, "confirmed")]


def test_values_and_flags_come_back(con, tmp_path, events):
    p = write(tmp_path, events)
    db.put(con, p, 1, "C1")
    back = {ev["seq"]: ev for ev in db.events_of(con, "t")}
    for ev in events:
        want = {k: v for k, v in ev.items() if k != "plan"}
        assert {k: v for k, v in back[ev["seq"]].items() if k != "plan"} == want
    assert back[1]["plan"]["seed_sources"] == ["A"] and back[1]["plan"]["unexplored"] == ["웹툰", "팟캐스트"]


def test_empty_lists(con, tmp_path, events):
    # 검토 1/2 지적 4: 빈 목록 칸. 뜻이 칸 없음과 같은 것은 그대로, 다른 것(excluded_on_purpose)은 잃는 칸으로 알림
    events[0]["plan"].update(seed_sources=[], excluded_on_purpose=[], unexplored=[])
    events[12]["subsets"] = []            # crosscheck x(책) → 조건 없음
    p = write(tmp_path, events)
    r = db.put(con, p, 1, "C1")
    assert r["lost"] == {"plan.excluded_on_purpose(빈 목록)": 1}
    plan = db.events_of(con, "t")[0]["plan"]
    assert "seed_sources" not in plan and "excluded_on_purpose" not in plan and plan["unexplored"] == []
    assert "subsets" not in db.events_of(con, "t")[12]
    assert db.count_run(con, "t") == count_file(p)


def test_db_count_matches_hand_counted(con, tmp_path, events):
    # 검토 1/2 지적 5: 파일과 DB 양쪽에 같은 셈 오류가 있어도 왕복 비교는 통과하므로, conftest의 지어낸 기록에서
    # 규칙으로 손으로 센 값을 DB에서 센 값과 견줌(규칙은 conftest 머리말과 tests/test_count.py의 주석)
    db.put(con, write(tmp_path, events), 1, "C1")
    c = db.count_run(con, "t")
    f, t = c["flow"], c["three"]
    assert f["candidates"] == 4                                          # 모은 항목 1~4
    assert (f["stages"][1]["pass"], f["stages"][1]["drop"]) == (2, 2)    # 1단계: 1, 2 통과 / 3, 4 주제 밖
    assert (f["rescued"], f["rescued_from_drop"], f["rescued_new"]) == (2, 1, 1)   # 3(버린 것), 5(W에만)
    assert f["useful"] == 2                                              # 1(A), 5(마지막 판정 B)
    assert (t["seen"]["in_scope"], t["seen"]["read"], t["seen"]["rate"]) == (4, 3, 0.75)   # 1·2 통과 + 3·5 되살림, 읽음 1·3·5
    assert t["seen"]["with_known_unseen"] == {"read": 3, "known_unseen": 1, "denom": 5, "rate": 0.6}   # x 하나를 더한 3/5
    assert (t["overlap"]["W"]["entries"], t["overlap"]["W"]["found"]) == (3, 1)    # W 세 줄 중 a만
    assert t["overlap"]["W"]["subsets"]["책"] == {"entries": 1, "found": 0, "rate": 0.0}
    assert t["unexplored"] == {"count": 2, "names": ["웹툰", "팟캐스트"]}
    assert c["pass_rate_by_source"]["A"] == {"items": 2, "pass": 2, "rate": 1.0, "seed": True}   # 씨앗 A(범위안 목록에서 꺼냄)
    assert (c["samples"]["checked"], c["human"], c["stops"]) == (1, {"also-this": 1}, ["새 것이 안 나옴"])


def test_ddl_rejects_event_update(con):
    db.put(con, EXAMPLE, 1, "C1")
    with pytest.raises(sqlite3.DatabaseError, match="고치지 않음"):
        con.execute("UPDATE run_event SET reason = 'x' WHERE run_id = 'example' AND seq = 1")


def test_cli(tmp_path, capsys):
    path = str(tmp_path / "c.db")
    assert db.main(["list", path]) == 2
    assert db.main(["init", path]) == 0
    assert db.main(["project", path, "--purpose", "p"]) == 0
    assert db.main(["put", path, "--project", "1", "--cell", "C1", str(EXAMPLE)]) == 0
    assert db.main(["put", path, "--project", "1", "--cell", "C1", str(EXAMPLE)]) == 1
    assert db.main(["put", path, "--project", "1", "--cell", "C1", str(tmp_path / "없음.jsonl")]) == 2
    assert db.main(["count", path, "example", "--json"]) == 0
    assert db.main(["count", path, "없는조사"]) == 1
    assert db.main(["list", path]) == 0
    assert "조사 1개" in capsys.readouterr().out
