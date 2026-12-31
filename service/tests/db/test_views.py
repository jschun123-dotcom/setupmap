"""T018 — 게이트 뷰 4개: 막아야 할 때 막고 풀려야 할 때 풀리는지 (data-model.md §4·§4-1, quickstart Q6)."""
import json
import re

import pytest

import dbkit

NOW = "'2026-12-22 00:00:00'"
LATER = "'2026-12-22 00:00:01'"
PREP = f"""
INSERT INTO app_user VALUES (50, '가', 'user', {NOW});
INSERT INTO research_case VALUES (50, 'web', 50, NULL, NULL, '구상', 'shelf', FALSE, 1, {NOW});
INSERT INTO research_case VALUES (60, 'web', 50, NULL, NULL, '다른 구상', 'shelf', FALSE, 1, {NOW});
INSERT INTO scope_plan VALUES (50, 50, 1, NULL, 'fixed', '멈춤', NULL, 'inferred', 'user', NULL, {NOW});
INSERT INTO scope_plan VALUES (60, 60, 1, NULL, 'fixed', '멈춤', NULL, 'inferred', 'user', NULL, {NOW});
INSERT INTO research_bundle VALUES (50, 50, 1, 50, 1, 0, 0, 0, NULL, NULL, NULL, {NOW});
INSERT INTO selection VALUES (50, 50, 50, 'draft', NULL);
INSERT INTO engine_version VALUES (50, 'judge_model', 'j50', 'promoted', FALSE, NULL, {NOW});
INSERT INTO env_card VALUES (50, 50, 'Python', NULL, NULL, {NOW});
INSERT INTO setup_version VALUES (50, 50, 50, 50, 1, NULL, 'draft', NULL, NULL, NULL);
"""


@pytest.fixture(scope="module")
def ready(db):
    db.apply_all()
    db.run(PREP)
    return db


def candidate(cid, case_id=50):
    return f"INSERT INTO candidate VALUES ({cid}, {case_id}, 1, {case_id}, '후보', 'search', 'general', 'k{cid}', {NOW});"


def event(eid, cid, case_id=50, kind="open"):
    url = "'https://x.example.org'" if kind == "open" else "NULL"
    return (f"INSERT INTO research_event VALUES ({eid}, {case_id}, {case_id}, {cid}, '{kind}', "
            f"NULL, NULL, NULL, {url}, NULL, NULL, NULL, {NOW});")


def test_both_view_files_have_the_same_body():
    """한쪽만 고치면 SQLite 시험은 통과하고 운영(MariaDB)만 달라진다."""
    def body(kind):
        text = dbkit.strip_comments((dbkit.ROOT / f"db/migrations/0002_views.{kind}.sql").read_text(encoding="utf-8"))
        text = re.sub(r"DROP VIEW IF EXISTS \w+;", "", text).replace("CREATE OR REPLACE VIEW", "CREATE VIEW")
        return text.split()
    assert body("mariadb") == body("sqlite")
    assert body("mariadb").count("VIEW") == 4


# --- G1 -----------------------------------------------------------------
def test_g1_follows_latest_plan_and_skips_cancelled(ready):
    def state():
        return [(s, bool(o)) for s, o in ready.rows("SELECT scope_id, is_open FROM v_gate_g1_live WHERE case_id = 50")]

    assert state() == [(50, True)]
    ready.run("INSERT INTO scope_plan VALUES (51, 50, 2, 50, 'draft', '멈춤', NULL, 'inferred', NULL, NULL, NULL)")
    assert state() == [(51, False)]
    ready.run(f"INSERT INTO scope_cancel VALUES (51, 50, {NOW})")
    assert state() == [(50, True)]  # 취소하면 앞 판으로 돌아간다
    ready.run(f"INSERT INTO scope_plan VALUES (52, 50, 3, 50, 'fixed', '멈춤', NULL, 'inferred', 'user', NULL, {NOW})")
    assert state() == [(52, True)]  # 취소한 v2 를 건너뛴 v3


# --- G2 -----------------------------------------------------------------
G2 = [
    ("자기 열기 사건 있음", 101, candidate(101) + event(101, 101) + "INSERT INTO source_path VALUES (101, 101);", []),
    ("경로 없음", 102, candidate(102) + event(102, 102), ["no_evidence"]),
    ("남의 열기 사건", 103, candidate(103) + candidate(113) + event(113, 113)
     + "INSERT INTO source_path VALUES (103, 113);", ["no_evidence"]),
    ("열기가 아닌 사건", 104, candidate(104) + event(104, 104, kind="collect")
     + "INSERT INTO source_path VALUES (104, 104);", ["no_evidence"]),
    ("다른 조사 건의 열기 사건", 105, candidate(105) + event(105, 105, case_id=60)
     + "INSERT INTO source_path VALUES (105, 105);", ["no_evidence"]),
    ("다른 조사 건의 후보", 106, candidate(106, case_id=60) + event(106, 106, case_id=60)
     + "INSERT INTO source_path VALUES (106, 106);", ["other_case"]),
    ("다른 조사 건의 후보, 경로도 없음", 107, candidate(107, case_id=60), ["no_evidence", "other_case"]),
]


@pytest.mark.parametrize("name,cid,prep,want", G2, ids=[c[0] for c in G2])
def test_g2_reasons(ready, name, cid, prep, want):
    ready.run(prep + f"INSERT INTO selection_item VALUES (50, {cid});")
    got = ready.rows(f"SELECT block_reason FROM v_gate_g2_live WHERE selection_id = 50 AND candidate_id = {cid}")
    assert sorted(r for (r,) in got) == want


# --- G5 -----------------------------------------------------------------
def scan(sid, cid, ok, at=NOW):
    return (f"INSERT INTO scan_result VALUES ({sid}, 50, {cid}, 'sbom', NULL, FALSE, "
            + ("TRUE, NULL" if ok else "FALSE, '실패'") + f", {at});")


G5 = [
    ("검사 전", 201, "", ["not_scanned"]),
    ("통과", 202, scan(202, 202, True), []),
    ("불통과", 203, scan(203, 203, False), ["failed"]),
    ("Q6 같은 시각, 뒤 번호가 불통과", 204, scan(204, 204, True) + scan(214, 204, False), ["failed"]),
    ("Q6 같은 시각, 뒤 번호가 통과", 205, scan(205, 205, False) + scan(215, 205, True), []),
    ("번호는 작지만 나중 시각이 불통과", 206, scan(226, 206, True) + scan(216, 206, False, LATER), ["failed"]),
    ("번호는 작지만 나중 시각이 통과", 207, scan(227, 207, False) + scan(217, 207, True, LATER), []),
]


@pytest.mark.parametrize("name,cid,prep,want", G5, ids=[c[0] for c in G5])
def test_g5_uses_latest_scan(ready, name, cid, prep, want):
    ready.run(candidate(cid) + f"INSERT INTO setup_part VALUES (50, {cid}, 'required', TRUE, NULL);" + prep)
    got = ready.rows(f"SELECT scan_state FROM v_gate_g5_live WHERE setup_id = 50 AND candidate_id = {cid}")
    assert [s for (s,) in got] == want


def test_g5_ignores_excluded_part(ready):
    ready.run(candidate(208) + "INSERT INTO setup_part VALUES (50, 208, 'optional', FALSE, NULL);")
    assert ready.rows("SELECT * FROM v_gate_g5_live WHERE candidate_id = 208") == []


# --- G8 -----------------------------------------------------------------
FULL = {"stage_reached": "'done'", "verdict": "'passed'", "miss10": "0.1", "miss10_lo": "0.05", "miss10_hi": "0.15",
        "random_miss10": "0.5", "random_lo": "0.4", "random_hi": "0.6", "champion_miss10": "0.1", "champion_lo": "0.05",
        "champion_hi": "0.15", "domain_json": "'{}'", "p95_ms": "30", "memory_mb": "300", "image_mb": "400",
        "leak_overlap": "0"}
# 칸 이름은 judge/evaluate.py(I-19)가 eval_report.json 에 적는 것과 같다
CELLS = dict.fromkeys(["random", "recall", "champion", "domain_values", "domain_champion", "p95", "memory", "image",
                       "train_seconds", "leak"], "pass")
NA = "not_applicable"
FIRST = {"champion": NA, "domain_champion": NA}
NO_CHAMPION = {"champion_miss10": "NULL", "champion_lo": "NULL", "champion_hi": "NULL"}


def cells_json(states=None, without=()):
    """칸마다의 상태. 적지 않으면 모두 pass, without 은 아예 빠진 칸."""
    return "'" + json.dumps({k: v for k, v in {**CELLS, **(states or {})}.items() if k not in without}) + "'"


def judge(vid, cells, base="NULL"):
    c = {"engine_version_id": str(vid), "gate_spec_sha": "'g'", "devset_sha": "'d'", **FULL,
         "cells_json": cells_json(), **cells}
    return (f"INSERT INTO engine_version VALUES ({vid}, 'judge_model', 'j{vid}', 'scored', FALSE, {base}, {NOW});"
            f"INSERT INTO judge_gate_result ({', '.join(c)}) VALUES ({', '.join(c.values())});")


G8 = [
    ("모두 잰 판", 301, judge(301, {}, base="1"), []),
    ("첫 판은 현행 판 대비가 비어도 됨", 302, judge(302, {**NO_CHAMPION, "cells_json": cells_json(FIRST)}), []),
    ("견줄 판이 있는데 현행 판 대비가 빔", 303, judge(303, NO_CHAMPION, base="1"), ["not_measured"]),
    ("보류로 적힌 판", 304, judge(304, {"verdict": "'held'", "p95_ms": "NULL"}), ["not_measured"]),
    ("칸별 기록에 못 잰 칸", 305, judge(305, {"cells_json": cells_json({"train_seconds": "not_measured"})}), ["not_measured"]),
    ("칸별 기록이 빔", 306, judge(306, {"cells_json": "NULL"}), ["not_measured"]),
    ("칸별 기록이 빈 객체", 310, judge(310, {"cells_json": "'{}'"}), ["not_measured"]),
    ("칸별 기록이 JSON 이 아님", 311, judge(311, {"cells_json": "'pass'"}), ["not_measured"]),
    ("모르는 상태 글자", 312, judge(312, {"cells_json": cells_json({"leak": "skipped"})}), ["not_measured"]),
    ("첫 판이 아닌데 현행 판 대비를 해당 없음으로 적음", 313, judge(313, {"cells_json": cells_json(FIRST)}, base="1"),
     ["not_measured"]),
    ("모델을 받아 온 판은 학습 시간이 해당 없음", 314,
     judge(314, {"model_from_version_id": "50", "cells_json": cells_json({"train_seconds": NA})}), []),
    ("학습한 판은 학습 시간이 해당 없음일 수 없음", 315, judge(315, {"cells_json": cells_json({"train_seconds": NA})}),
     ["not_measured"]),
    ("탈락은 못 잰 칸이 있어도 보류가 아님", 307, judge(307, {"verdict": "'failed'", "p95_ms": "NULL"}), []),
    ("관문 결과가 없음", 308, f"INSERT INTO engine_version VALUES (308, 'judge_model', 'j308', 'scored', FALSE, NULL, {NOW});",
     ["no_result"]),
    ("조사 엔진은 추가 채점 칸이 없으면 보류", 309,
     f"INSERT INTO engine_version VALUES (309, 'engine', 'e309', 'scored', FALSE, 1, {NOW});"
     f"INSERT INTO scorecard VALUES (309, 0.9, 0.9, 's', 1, 3, 3, TRUE, {NOW});", ["not_measured"]),
]


@pytest.mark.parametrize("name,vid,prep,want", G8, ids=[c[0] for c in G8])
def test_g8_holds(ready, name, vid, prep, want):
    ready.run(prep)
    got = ready.rows(f"SELECT hold_reason FROM v_gate_g8_live WHERE engine_version_id = {vid}")
    assert [r for (r,) in got] == want


@pytest.mark.parametrize("cell", sorted(CELLS))
def test_g8_holds_when_one_cell_is_missing(ready, cell):
    """칸 하나가 빠져도 보류. 첫 판이고 모델을 받아 온 판이어도(해당 없음이 되는 칸도) 빠진 것은 안 된다."""
    vid = 320 + sorted(CELLS).index(cell)
    ready.run(judge(vid, {**NO_CHAMPION, "model_from_version_id": "50", "cells_json": cells_json(FIRST, without=[cell])}))
    assert ready.rows(f"SELECT hold_reason FROM v_gate_g8_live WHERE engine_version_id = {vid}") == [("not_measured",)]


def test_g8_reads_current_champion_table(ready):
    """base_version_id 가 비어 있어도 현행 판이 있으면 견준 값이 있어야 한다. 이미 승격했던 판은 다시 보류하지 않는다."""
    def held():
        return {v for (v,) in ready.rows("SELECT engine_version_id FROM v_gate_g8_live WHERE engine_version_id BETWEEN 340 AND 349")}

    first = {**NO_CHAMPION, "cells_json": cells_json(FIRST)}
    ready.run(judge(340, first) + judge(341, first) + judge(342, {}) + judge(343, first)
              + judge(344, {"cells_json": cells_json(FIRST)}) + judge(345, NO_CHAMPION)
              + "UPDATE engine_version SET status = 'promoted' WHERE engine_version_id = 343;")
    assert held() == set()  # 현행 판이 없을 때
    ready.run(f"INSERT INTO champion VALUES ('judge_model', 340, {NOW});")
    try:
        # 340 현행 판 자신 · 342 견준 값 있음 · 343 이미 승격했던 판 · 341 값과 칸 없음 · 344 칸만 해당 없음 · 345 값만 없음
        assert held() == {341, 344, 345}
    finally:
        ready.run("DELETE FROM champion WHERE kind = 'judge_model'")
