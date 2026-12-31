"""보관 기간과 익명화 (quickstart Q11, data-model §5, FR-006·009·028·073)."""
import re
from datetime import timedelta
from urllib.parse import quote

import dbkit
import pytest

from fogmap_web.auth.policy import Principal
from fogmap_web.redact import MARK, Originals, decoded
from fogmap_web.worker import retention

N = 900000000
CASE = N + 3
SAID = "달빛고래 은하수박"  # 구별되는 표시 문구. 두 낱말 가운데 하나도 남으면 안 된다
OWNER, OPERATOR = Principal("session", N + 1), Principal("session", N + 2, "operator")


def everything(db):
    """모든 표의 모든 줄. 표 이름은 DDL 에서 뽑아, 표나 열을 새로 더해도 따라온다."""
    ddl = [dbkit.DDL_PATH, *(dbkit.ROOT / "db/migrations").glob("*.sql")]
    names = sorted({t for f in ddl for t in re.findall(r"^CREATE TABLE IF NOT EXISTS (\w+)", f.read_text(encoding="utf-8"), re.M)})
    with db.read() as t:
        return {name: t.all(f"SELECT * FROM {name}") for name in names}


def leaks(db):
    return [(table, column) for table, rows in everything(db).items() for row in rows for column, value in row.items()
            if isinstance(value, str) and any(w in decoded(value) for w in SAID.split())]


@pytest.fixture
def spread(demo):
    """원문이 섞일 수 있는 모든 칸에 표시 문구를 넣는다."""
    dash, once, twice = SAID.replace(" ", "-"), quote(SAID), quote(quote(SAID))
    with demo.tx() as t:
        run = t.run
        run("UPDATE research_case SET idea_text = %s, created_at = %s WHERE case_id = %s", SAID, demo.now() - timedelta(days=30), CASE)
        run("UPDATE case_input SET value = %s WHERE case_id = %s", f"{SAID}을 찾기", CASE)
        t.insert("clarify_question", question_id=1, case_id=CASE, round_no=1, seq=1, question=f"{SAID}은?", suggested_answer=SAID,
                 user_answer=SAID, is_fact_like=False, asked_at=demo.now())
        run("UPDATE scope_plan SET stop_criterion = %s, purpose_aliases = %s, skip_reason = %s WHERE case_id = %s", SAID, SAID, SAID, CASE)
        run("UPDATE scope_slot SET reason = %s WHERE scope_id = %s", SAID, CASE)
        run("UPDATE scope_item SET look_for = %s, reason = %s, plain_note = %s WHERE scope_id = %s", SAID, SAID, SAID, CASE)
        run("UPDATE scope_item SET site_name = %s, link_url = %s WHERE scope_id = %s AND item_no = 1", f"{SAID} 모음", f"https://a.example.org/{dash}", CASE)
        run("UPDATE scope_item SET link_url = %s WHERE scope_id = %s AND item_no = 2", f"https://b.example.org/ok/page?q={once}#{once}", CASE)
        run("UPDATE research_event SET reason = %s WHERE case_id = %s AND reason IS NOT NULL", SAID, CASE)
        run("UPDATE research_event SET query_text = %s, field_label = %s, page_url = %s WHERE event_id = %s", SAID, SAID,
            f"https://search.example.net/find?q={once}", N + 3)
        for event, path in ((312, f"/x/{SAID}"), (322, f"/x/{once}"), (332, f"/x/{twice}"), (342, f"/x/{dash}.html"), (352, f"/keep/here?q={twice}")):
            run("UPDATE research_event SET page_url = %s WHERE event_id = %s", f"https://p.example.org{path}", N + event)
        run("UPDATE research_event SET title_line = %s, site = %s WHERE event_id = %s", f"{SAID} 소개", f"{SAID} 사이트", N + 312)
        t.insert("known_item", case_id=CASE, known_no=1, scope_id=CASE, scope_item_no=1, slot_id=1, name=f"{SAID} 방법", note=SAID)
        t.insert("method_found_fit", candidate_id=N + 33, condition_name="people", condition_value="solo", fits=True, reason=SAID)
        t.insert("case_example", case_id=CASE, example_no=1, url=f"https://a.example.org/{dash}", opened=True, note=SAID, does=SAID, uses=f'[{{"name": "{SAID}", "slot_id": 5}}]', opened_at=demo.now())
        t.insert("item_need", candidate_id=N + 33, seq=1, needs_candidate_id=None, what=f"{SAID} 계정", reason=SAID)
        t.insert("chosen_reason", candidate_id=N + 31, user_id=N + 1, reason=SAID, edited_at=demo.now())
        run("UPDATE human_intervention SET reason = %s WHERE case_id = %s", SAID, CASE)
        run("UPDATE candidate SET cand_name = %s, item_key = %s WHERE candidate_id IN (%s, %s)", f"{SAID} 도구", dash, N + 31, N + 32)
        run("UPDATE other_tool_result SET item_key = %s WHERE otr_id IN (%s, %s)", dash, N + 1, N + 4)
        run("UPDATE concept_card SET title = %s WHERE concept_id = %s", SAID, N + 1)
        run("UPDATE method_template_cell SET instruction = %s, record_field = %s, check_rule = %s, measure = %s", SAID, SAID, SAID, SAID)
        t.insert("setup_version", setup_id=1, case_id=CASE, selection_id=N + 3, env_card_id=N + 1, version_no=1, status="draft")
        t.insert("update_proposal", proposal_id=1, setup_id=1, reason=SAID, status="open")
        run("UPDATE setup_fragment SET candidate_id = %s, reason = %s", N + 33, SAID)
        t.insert("gate_event", gate_event_id=1, gate_id="G2", case_id=CASE, target_table="selection_item", target_id=N + 37,
                 status="blocked", reason=SAID, occurred_at=demo.now())
        run("UPDATE retention_service SET retention_days = 7 WHERE data_kind = 'idea_text'")
        run("UPDATE research_case SET created_at = %s WHERE case_id <> %s", demo.now(), CASE)  # 나머지는 오늘 조사
    assert len(set(leaks(demo))) > 25
    return demo


AUDIT = {"research_event": ("event_id", "event_kind", "occurred_at", "tokens_used", "scope_id", "candidate_id"),
         "human_intervention": ("hi_id", "kind", "answer", "occurred_at"), "gate_event": ("gate_event_id", "status", "occurred_at"),
         "scope_plan": ("scope_id", "version_no", "status", "fixed_at"), "research_bundle": ("bundle_id", "seen_count", "engine_version_id")}


def audit_view(rows):
    return {table: [tuple(r[c] for c in columns) for r in rows[table]] for table, columns in AUDIT.items()}


def test_nothing_of_the_idea_is_left(spread, call):
    before = everything(spread)
    assert retention.run_once() is True and retention.run_once() is False
    after = everything(spread)
    assert leaks(spread) == []
    assert audit_view(before) == audit_view(after)  # 감사 칸은 그대로
    done = after["case_anonymized"]
    assert [(d["case_id"], d["rule_days"]) for d in done] == [(CASE, 7)]
    assert [(a["action_kind"], a["actor_user_id"], a["target_id"]) for a in after["admin_audit"]] == [("anonymize", None, str(CASE))]

    url = {e["event_id"] - N: e["page_url"] for e in after["research_event"]}
    assert {url[n] for n in (312, 322, 332, 342)} == {"https://p.example.org/"} and url[3] == "https://search.example.net/"
    assert url[352] == "https://p.example.org/keep/here"  # 경로에 원문이 없으면 ? 뒤만 지운다
    links = {i["item_no"]: (i["site_name"], i["link_url"]) for i in after["scope_item"] if i["scope_id"] == CASE}
    assert links[1] == (MARK, "https://a.example.org/") and links[2][1] == "https://b.example.org/ok/page"
    names = {c["candidate_id"] - N: (c["cand_name"], c["item_key"]) for c in after["candidate"]}
    assert names[31] == (MARK, f"{MARK}{N + 31}") and names[33] == ("Orion", "orion")  # 원문이 없는 이름은 그대로
    # 다른 조사 건은 한 글자도 바뀌지 않는다
    for table in ("research_event", "candidate", "case_input", "research_case"):
        assert [r for r in before[table] if r["case_id"] != CASE] == [r for r in after[table] if r["case_id"] != CASE]


def test_screens_show_nothing_and_numbers_stay(spread, call):
    c = call(OWNER)
    paths = [f"/cases/{CASE}", f"/cases/{CASE}/scope", f"/cases/{CASE}/shelf", f"/cases/{CASE}/proof", "/cases",
             *(f"/candidates/{N + n}/trace" for n in range(31, 38))]
    proof = c.get(paths[3]).json()
    retention.run_once()
    for path in paths:
        text = decoded(c.get(path).text)
        assert not any(w in text for w in SAID.split()), path
    after = c.get(paths[3]).json()
    assert {k: v for k, v in after.items() if k not in ("unseen", "name_only")} == {k: v for k, v in proof.items() if k not in ("unseen", "name_only")}


def test_blank_period_never_expires(spread):
    with spread.tx() as t:
        t.run("UPDATE retention_service SET retention_days = NULL")
    assert retention.run_once() is False and leaks(spread)


def test_running_research_waits(spread):
    with spread.tx() as t:
        t.run("UPDATE research_case SET status = 'researching' WHERE case_id = %s", CASE)
    assert retention.run_once() is False
    with spread.tx() as t:
        t.run("UPDATE research_case SET status = 'shelf' WHERE case_id = %s", CASE)
    assert retention.run_once() is True


def test_all_or_nothing(spread, monkeypatch):
    def broken(*_):
        raise RuntimeError

    monkeypatch.setattr(retention.gates, "anonymize", broken)
    before = everything(spread)
    with pytest.raises(RuntimeError):
        retention.run_once()
    assert everything(spread) == before


# ── 값을 넣는 길

def test_operator_sets_periods(demo, call):
    c = call(OPERATOR)
    assert c.get("/admin/retention").json() == {"idea_text": None, "env_card": None, "shelf": None}
    assert c.put("/admin/retention", {"idea_text": 30, "shelf": 90}).json() == {"idea_text": 30, "env_card": None, "shelf": 90}
    assert c.put("/admin/retention", {"idea_text": None}).json() == {"idea_text": None, "env_card": None, "shelf": 90}
    with demo.read() as t:
        rows = t.all("SELECT target_id, before_value, after_value FROM admin_audit ORDER BY audit_id")
    assert [tuple(r.values()) for r in rows] == [("idea_text", None, "30"), ("shelf", None, "90"), ("idea_text", "30", None)]


@pytest.mark.parametrize("body", [{"idea_text": 0}, {"idea_text": -3}, {"idea_text": "30"}, {"idea_text": 1.5}, {"etc": 3}])
def test_bad_period(demo, call, body):
    assert call(OPERATOR).put("/admin/retention", {"shelf": 5, **body}).status_code == 422
    assert call(OPERATOR).get("/admin/retention").json()["shelf"] is None


# ── 글 규칙

@pytest.mark.parametrize("text, want", [
    ("https://user:pw@h.example.org:8443/a/b?x=1#y", "https://h.example.org:8443/a/b"),
    ("https://h.example.org/%EB%8B%AC%EB%B9%9B%EA%B3%A0%EB%9E%98", "https://h.example.org/"),
    ("https://h.example.org/달빛고래를-보다", "https://h.example.org/"),
    ("달빛고래", MARK), ("https://[bad", MARK), (None, None), ("", "")])
def test_url_rule(text, want):
    assert Originals([SAID]).url(text) == want


def test_name_rule():
    said = Originals(["텃밭을 돌보기", "garden.example.org"])
    assert said.name("텃밭 달력") == MARK and said.name("텃밭 달력", 7) == f"{MARK}7"
    assert said.name("날씨 기록") == "날씨 기록" and said.name("garden.example.org") == "garden.example.org"
