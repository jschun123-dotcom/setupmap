"""UC_07 조직 서가 겹쳐 보기 (quickstart Q16, FR-004·007·070~072·074·076·077·120). 기대값은 0006_demo_rest.sql 을 손으로 센 것."""
import pytest

from fogmap_web.auth.policy import Principal
from fogmap_web.modules.m02_cases import service as cases

N = 900000000
ORG = N + 1
GAON, DAON, RAON = Principal("session", N + 1), Principal("session", N + 11), Principal("session", N + 12)


def drawn(r):
    """자리 → {주인: 상태}, 빈 곳은 뺀다."""
    return {s["slot_id"]: got for s in r.json()["slots"]
            if (got := {c["owner_id"] - N: c["state"] for c in s["cells"] if c["state"] != "empty"})}


def count(db, sql, *args):
    with db.read() as t:
        return t.scalar(sql, *args)


def overlay(call, who=GAON):
    r = call(who).get(f"/orgs/{ORG}/overlay")
    assert r.status_code == 200
    return r


def test_map_names_and_view_log(demo, call):
    r = overlay(call)
    assert drawn(r) == {1: {11: "chosen"}, 2: {1: "chosen"}, 4: {1: "chosen"}, 5: {1: "chosen"}, 8: {1: "chosen", 12: "hidden"},
                        9: {11: "chosen"}, 11: {12: "hidden"}}
    assert [m["name"] for m in r.json()["members"]] == ["가**", "다**", "라**"]
    assert not any(name in r.text for name in ("가온", "다온", "라온", "누리"))
    assert all(len(s["cells"]) == 3 for s in r.json()["slots"]) and len(r.json()["slots"]) == 19  # 지금의 열여덟과, 옛 조사가 채운 옛 1번
    parts = {s["slot_id"]: [p["name"] for p in s["parts"]] for s in r.json()["slots"]}
    assert parts[1] == ["여섯 칸 진행표"] and parts[11] == [] and "소리 창고" not in r.text  # 가려진 서가의 부품은 이름도 안 나간다
    with demo.read() as t:  # 보인 다온만 한 줄. 가려진 라온과 자기 것은 없음
        assert [v["owner_id"] - N for v in t.all("SELECT owner_id FROM shelf_view_log WHERE view_id >= %s", N + 10_000_000)] == [11]


def picked(r):
    """자리 → {주인: 고른 수}, 수가 없는 칸은 뺀다."""
    return {s["slot_id"]: got for s in r.json()["slots"]
            if (got := {c["owner_id"] - N: c["chosen_count"] for c in s["cells"] if c["chosen_count"] is not None})}


def owners(r):
    return {s["slot_id"]: got for s in r.json()["slots"] if (got := {p["name"]: p["owner_id"] - N for p in s["parts"]})}


def test_counts_and_owners_of_visible_shelves_only(demo, call):
    """가온에게는 자기 것과 허용된 다온의 것만. 가려진 라온의 수(8번과 11번 자리에 하나씩)와 부품은 나가지 않는다(#409)."""
    r = overlay(call)
    assert picked(r) == {1: {11: 1}, 2: {1: 1}, 4: {1: 1}, 5: {1: 4}, 8: {1: 1}, 9: {11: 1}}
    assert owners(r) == {1: {"여섯 칸 진행표": 11}, 2: {"Telemanom": 1}, 4: {"ESA Anomaly Dataset": 1},
                         5: {"Orion": 1, "Skyfield": 1, "satellite.js": 1, "Apprise": 1}, 8: {"SQLite": 1}, 9: {"돌아보기 물음 열 개": 11}}
    assert "소리 창고" not in r.text and "옮겨 쓰기 약속 글" not in r.text
    assert picked(overlay(call, RAON)) == {8: {12: 1}, 11: {12: 1}}  # 아무 허용도 없는 라온은 자기 것만


def test_a_pick_without_opened_evidence_is_counted_but_not_offered(demo, call):
    """가온의 조사 3 에서 근거를 열지 않은 Prophet(37)도 고름. 고른 수는 다섯이 되고, 가져다 쓸 부품에는 나오지 않는다(#409)."""
    before = overlay(call)
    with demo.tx() as t:
        scope = t.scalar("SELECT first_scope_id FROM candidate WHERE candidate_id = %s", N + 37)
        t.insert("research_event", event_id=t.next_id("research_event"), case_id=N + 3, scope_id=scope, candidate_id=N + 37,
                 event_kind="select", reason="근거 없이 고름", occurred_at=demo.now())
        assert t.scalar("SELECT chip_state FROM v_candidate_state WHERE candidate_id = %s", N + 37) == "broken"
    r = overlay(call)
    assert (picked(before)[5], picked(r)[5]) == ({1: 4}, {1: 5})
    assert owners(r) == owners(before) and "Prophet" not in r.text


def test_partly_hidden_shelf_counts_only_what_is_visible(demo, call):
    """가온의 조사 둘 가운데 3만 보관 기간이 지남. 5번 자리의 넷 가운데 조사 5의 셋만 세고, 나머지가 있다는 것은 드러내지 않는다."""
    call(GAON).put(f"/orgs/{ORG}/policies/shelf", {"viewer_scope": "org", "retention_days": 1})
    with demo.tx() as t:
        t.run("UPDATE research_bundle SET created_at = %s", demo.now())
        t.run("UPDATE research_bundle SET created_at = '2020-01-01 00:00:00' WHERE case_id = %s", N + 3)
    r = overlay(call, DAON)
    assert picked(r)[5] == {1: 3} and set(owners(r)[5]) == {"Skyfield", "satellite.js", "Apprise"}
    assert drawn(r)[2] == drawn(r)[4] == {1: "hidden"} and not {2, 4} & (picked(r).keys() | owners(r).keys())
    assert not any(name in r.text for name in ("Orion", "Telemanom", "ESA Anomaly Dataset"))


def test_grant_opens_and_reject_keeps(demo, call):
    path = f"/orgs/{ORG}/access-requests"
    assert drawn(overlay(call, RAON)).get(2) == {1: "hidden"}
    call(GAON).post(f"{path}/{N + 3}", {"decision": "granted"})
    assert drawn(overlay(call, RAON))[2] == {1: "chosen"}
    call(GAON).post(f"{path}/{N + 2}", {"decision": "rejected"})
    assert drawn(overlay(call))[11] == {12: "hidden"}


def test_expired_stays_hidden_even_if_granted(demo, call):
    call(GAON).put(f"/orgs/{ORG}/policies/shelf", {"viewer_scope": "org", "retention_days": 1})
    with demo.tx() as t:
        t.run("UPDATE research_bundle SET created_at = %s WHERE bundle_id = %s", demo.now(), N + 103)
    got = drawn(overlay(call))
    assert got[1] == {11: "hidden"} and got[11] == {12: "chosen"}


@pytest.mark.parametrize("slot, why", [(11, "G7"), (1, None), (2, None)])
def test_not_an_empty_place(demo, call, slot, why):
    before = count(demo, "SELECT COUNT(*) FROM research_case")
    r = call(GAON).post(f"/orgs/{ORG}/gaps", {"slot_id": slot})
    assert r.status_code == 409 and r.json().get("gate_id") == why
    if why:
        assert "targets" not in r.json() and [a["kind"] for a in r.json()["next_actions"]] == ["request"]
        assert count(demo, "SELECT COUNT(*) FROM gate_event WHERE gate_id = 'G7' AND status = 'blocked'") == 1
    assert count(demo, "SELECT COUNT(*) FROM research_case") == before


def test_ask_for_one_empty_place(demo, call):
    c = call(GAON)
    r = c.post(f"/orgs/{ORG}/gaps", {"slot_id": 7})
    assert r.status_code == 201 and r.json()["status"] == "scope_pending" and r.json()["clarify"] == []
    case_id = r.json()["case_id"]
    with demo.read() as t:
        assert t.all("SELECT org_id, member_id, slot_id FROM org_gap_request WHERE case_id = %s", case_id) == \
            [{"org_id": ORG, "member_id": N + 1, "slot_id": 7}]
        assert t.one("SELECT channel, org_id FROM research_case WHERE case_id = %s", case_id) == {"channel": "org_gap", "org_id": ORG}
        assert {i["slot_id"] for i in t.all("SELECT i.slot_id FROM scope_item i JOIN scope_plan s ON s.scope_id = i.scope_id "
                                            "WHERE s.case_id = %s", case_id)} == {7}
    c.put(f"/cases/{case_id}/inputs/want", {"value": "회의 도구에 붙일 것"})  # 입력을 고쳐 다시 만들어도 그 자리 하나
    with demo.read() as t:
        assert {i["slot_id"] for i in t.all("SELECT i.slot_id FROM scope_item i JOIN scope_plan s ON s.scope_id = i.scope_id "
                                            "WHERE s.case_id = %s", case_id)} == {7}


@pytest.mark.parametrize("body", [{"slot_id": [7, 6]}, {"slot_id": 7, "slot_ids": [6]}, {"slot_id": "7"}, {}])
def test_one_place_at_a_time(demo, call, body):
    assert call(GAON).post(f"/orgs/{ORG}/gaps", body).status_code == 422


def test_filled_while_drafting(demo, call, monkeypatch):
    """범위안을 만드는 사이 다른 구성원이 그 자리를 채우면 조사 건이 생기지 않는다."""
    real = cases._draft

    def slow(*args):
        made = real(*args)
        with demo.tx() as t:
            t.run("UPDATE candidate SET slot_id = 7 WHERE candidate_id = %s", N + 101)
        return made

    monkeypatch.setattr(cases, "_draft", slow)
    before = count(demo, "SELECT COUNT(*) FROM research_case")
    assert call(GAON).post(f"/orgs/{ORG}/gaps", {"slot_id": 7}).status_code == 409
    assert count(demo, "SELECT COUNT(*) FROM research_case") == before


def test_reuse_puts_the_part_on_my_shelf(demo, call):
    """다온의 '여섯 칸 진행표'(101)를 가온의 고르는 중인 조사 3 에."""
    c, path = call(GAON), f"/orgs/{ORG}/reuse"
    assert {t["case_id"] - N: t["into"] for t in overlay(call).json()["targets"]}[3] == "shelf"
    r = c.post(path, {"slot_id": 1, "candidate_id": N + 101, "case_id": N + 3})
    assert r.status_code == 201 and (r.json()["case_id"], r.json()["into"]) == (N + 3, "shelf")
    assert count(demo, "SELECT COUNT(*) FROM part_reuse_log WHERE reuse_id >= %s", N + 10_000_000) == 1
    body = c.get(f"/cases/{N + 3}/shelf").json()
    [part] = [i for i in body["items"] if i["name"] == "여섯 칸 진행표"]
    assert part["selected"] and part["has_evidence"] and part["badge"] == "verified" and part["reason"] == "조직 서가의 부품을 가져옴"
    assert body["selection"]["candidate_ids"] == sorted([part["candidate_id"], N + 31, N + 32, N + 33, N + 37])  # 앞서 고른 것은 그대로
    flow = c.get(f"/cases/{N + 3}/flow").json()
    [line] = [i for i in flow["items"] if i["candidate_id"] == part["candidate_id"]]
    assert line["outcome"] == "selected" and flow["sources"][line["source_no"] - 1]["kind"] == "reopen" and flow["collected"] == 6
    c.post(path, {"slot_id": 1, "candidate_id": N + 101, "case_id": N + 3})  # 두 번 눌러도 하나
    assert len(c.get(f"/cases/{N + 3}/shelf").json()["items"]) == len(body["items"])


def test_a_part_shut_after_it_was_opened_is_not_reused(demo, call, monkeypatch):
    """평가의 막는 목록(이슈 #467): 앞 조사가 열어 둔 근거가 있어도 뒤에 막으면 다른 조사로 가져오지 못한다. 앞 조사의 화면은 그대로다."""
    with demo.read() as t:
        url = t.scalar("SELECT page_url FROM research_event WHERE candidate_id = %s AND event_kind = 'open' ORDER BY event_id DESC LIMIT 1", N + 101)
    before, asked = overlay(call).json(), {"slot_id": 1, "candidate_id": N + 101, "case_id": N + 3}
    monkeypatch.setenv("FOGMAP_BLOCK_URLS", url)
    assert overlay(call).json() == before
    assert call(GAON).post(f"/orgs/{ORG}/reuse", asked).status_code == 409
    assert "여섯 칸 진행표" not in call(GAON).get(f"/cases/{N + 3}/shelf").text
    monkeypatch.setenv("FOGMAP_BLOCK_URLS", "")
    assert call(GAON).post(f"/orgs/{ORG}/reuse", asked).status_code == 201


def test_reuse_puts_the_part_in_my_draft_setup(demo, call):
    c = call(GAON)
    with demo.tx() as t:  # 조사 5 의 마지막 셋업 2 는 고치는 중인 초안
        assert t.scalar("SELECT status FROM setup_version WHERE setup_id = %s", N + 2) == "draft"
    r = c.post(f"/orgs/{ORG}/reuse", {"slot_id": 1, "candidate_id": N + 101, "case_id": N + 5})
    assert (r.status_code, r.json()["into"], r.json()["setup_id"]) == (201, "setup", N + 2)
    [part] = [p for p in c.get(f"/setups/{N + 2}").json()["parts"] if p["name"] == "여섯 칸 진행표"]
    assert part["included"] and part["scan"]["state"] == "pending"


def test_reuse_is_refused(demo, call):
    c, path = call(GAON), f"/orgs/{ORG}/reuse"
    mine = {"case_id": N + 3}
    assert c.post(path, {"slot_id": 2, "candidate_id": N + 101, **mine}).status_code == 404  # 자리와 부품이 어긋남
    assert c.post(path, {"slot_id": 4, "candidate_id": N + 41, **mine}).status_code == 404  # 이 조직의 조사가 아님
    r = c.post(path, {"slot_id": 8, "candidate_id": N + 103, **mine})
    assert r.status_code == 409 and r.json()["gate_id"] == "G7"
    owner = count(demo, "SELECT case_id FROM candidate WHERE candidate_id = %s", N + 101)
    assert c.post(path, {"slot_id": 1, "candidate_id": N + 101, "case_id": owner}).status_code == 404  # 남의 조사에 넣기
    for closed in (N + 4, N + 1, N + 2):  # 선택 확정, 범위안 확인 전, 조사 중
        assert c.post(path, {"slot_id": 1, "candidate_id": N + 101, "case_id": closed}).status_code == 409
    assert count(demo, "SELECT COUNT(*) FROM part_reuse_log WHERE reuse_id >= %s", N + 10_000_000) == 0


def test_the_engine_accepts_a_brought_part(me, people, call, web, db):
    """진짜 조사 흐름으로 만든 두 사람의 서가. 가져온 부품이 들어도 다음 조사 마무리 때의 엔진 기록 검사를 통과한다."""
    from research_kit import rows, run, start

    from fogmap_web.integrations import engine_runner
    from fogmap_web.modules.m06_ledger import ingest
    from fogmap_web.worker import research_loop

    mine, theirs = start(me, 9), start(call(people.other), 3)
    run(research_loop)
    with db.tx() as t:
        t.insert("organization", org_id=5, org_name="모임")
        for user_id, role in ((1, "member"), (2, "admin")):
            t.insert("org_member", org_id=5, user_id=user_id, member_role=role)
        t.insert("org_policy", org_id=5, target_kind="shelf", viewer_scope="org", updated_by=2, updated_at=db.now())
        t.run("UPDATE research_case SET org_id = 5 WHERE case_id = %s", theirs)
    slot, part = next((s["slot_id"], p) for s in me.get("/orgs/5/overlay").json()["slots"] for p in s["parts"])
    assert me.post("/orgs/5/reuse", {"slot_id": slot, "candidate_id": part["candidate_id"], "case_id": mine}).status_code == 201
    assert len(rows(db, "SELECT 1 AS x FROM candidate WHERE case_id = %s AND cand_name = %s", mine, part["name"])) == 1
    with db.read() as t:
        assert engine_runner.check("sd@repo", ingest.export(t, mine)) == []
    assert me.post(f"/cases/{mine}/selection/confirm").status_code == 200


def test_admin_of_another_org_is_refused(demo, call):
    with demo.tx() as t:
        t.insert("organization", org_id=5, org_name="다른 모임")
        t.insert("org_member", org_id=5, user_id=N + 2, member_role="admin")
    other = call(Principal("session", N + 2, "operator"))
    assert other.get(f"/orgs/{ORG}/overlay").status_code == 403
    assert other.put(f"/orgs/{ORG}/policies/shelf", {"viewer_scope": "org"}).status_code == 403
    assert other.post(f"/orgs/5/access-requests/{N + 2}", {"decision": "granted"}).status_code == 404  # 번호 섞기
