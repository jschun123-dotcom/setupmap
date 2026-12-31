"""고른 근거의 수와 놓친 정도 (이슈 #446). 기대값은 docs/research/고른근거_세는법_2026-12-24.md 의 규칙을 손으로 센 것."""
import json

import pytest

from fogmap_web.auth.policy import Principal
from fogmap_web.modules.m08_shelf import used_by

N = 900000000
CASE = N + 4
URL = "https://github.com/demo/"


@pytest.fixture
def me(demo, call):
    return call(Principal("session", N + 1))


@pytest.fixture
def projects(demo):
    """조사 4 에 비슷한 프로젝트를 넣는다. made: 이름 → (한 줄, 꺼낸 것 또는 None, 찾은 곳). 후보 42 는 PyPI 의 color-map.
    again: 그 뒤의 검색에서 다시 모인 것들 (찾은 곳, 이름)."""
    def put(made, label=used_by.LABEL, again=()):
        with demo.tx() as t:
            t.run("UPDATE research_event SET page_url = %s WHERE candidate_id = %s AND event_kind = 'open'", "https://pypi.org/project/Color_Map/", N + 42)

            def event(kind, **more):
                t.insert("research_event", event_id=t.next_id("research_event"), case_id=CASE, scope_id=CASE, event_kind=kind, occurred_at=demo.now(), **more)

            for site in dict.fromkeys(site for _, _, site in made.values()):
                event("search", field_label=label, query_text="solar flare", site=site)
                for name, (said, tools, _) in ((k, v) for k, v in made.items() if v[2] == site):
                    n = t.next_id("candidate")
                    t.insert("candidate", candidate_id=n, case_id=CASE, slot_id=10, first_scope_id=CASE, cand_name=name, origin="search",
                             generality="domain", item_key=name, created_at=demo.now())
                    event("collect", candidate_id=n, page_url=URL + name, title_line=said, site="github.com")
                    t.insert("project_tools", candidate_id=n, tools=None if tools is None else json.dumps(tools), read_at=demo.now())
            for site, name in again:
                event("search", field_label=label, query_text="solar flare", site=site)
                event("collect", candidate_id=t.scalar("SELECT candidate_id FROM candidate WHERE case_id = %s AND item_key = %s", CASE, name),
                      page_url=URL + name, title_line="solar flare", site="github.com")
    return put


def item(me, n):
    return next(i for i in me.get(f"/cases/{CASE}/shelf").json()["items"] if i["candidate_id"] == N + n)


HIT, MISS = {"inside:1": "", "pypi:color-map": "requirements.txt"}, {"inside:1": "", "pypi:numpy": "requirements.txt"}
GIT, PAPER = "github.com", "huggingface.co"


def test_only_read_projects_are_the_denominator(me, projects):
    projects({"far": ("other", HIT, GIT), "near": ("solar flare", HIT, GIT), "mid": ("solar", HIT, GIT), "no": ("solar flare", MISS, GIT),
              "blocked": ("solar flare", None, GIT), "empty": ("solar flare", {"inside:1": ""}, GIT), "lab": ("x", MISS, PAPER)})
    got = item(me, 42)["used_by"]
    assert got == {"seen": 5, "used": 3, "unread": 2, "papers": 1, "few": False,
                   "nearest": [{"name": "near", "url": URL + "near"}, {"name": "mid", "url": URL + "mid"}],
                   "line": "비슷한 프로젝트 5곳 가운데 3곳이 씀 (논문에 이어진 저장소 1곳 포함, 읽지 못한 2곳은 뺌)"}
    assert item(me, 41)["used_by"] is None  # 꾸러미가 아니고 이름도 나오지 않음. 0곳이라고 하지 않는다


def test_small_numbers_are_shown_and_said_to_be_small(me, projects):
    projects({"a": ("x", HIT, GIT)})
    assert item(me, 42)["used_by"]["line"] == "비슷한 프로젝트 1곳 가운데 1곳이 씀 (본 곳이 적어 참고만)"


def test_a_package_nobody_lists_is_zero(me, projects):
    projects({"a": ("x", MISS, GIT), "b": ("x", MISS, GIT)})
    got = item(me, 42)["used_by"]
    assert (got["seen"], got["used"], got["nearest"]) == (2, 0, []) and "2곳 가운데 쓴 곳 없음" in got["line"]


def test_nothing_read_is_not_a_ratio(me, projects):
    projects({"secret-answer": ("x", None, GIT), "b": ("x", None, GIT)})
    got = item(me, 42)["used_by"]
    assert (got["seen"], got["used"], got["unread"]) == (0, 0, 2)
    assert got["line"] == "비슷한 프로젝트 2곳을 찾았으나 모두 읽지 못해 세지 못함" and "secret-answer" not in str(got)


def test_a_project_found_twice_keeps_its_first_turn_and_its_paper(me, projects):
    """두 길에서 거듭 모인 저장소: 가까운 둘은 처음 찾은 차례대로, 논문에 이어진 것은 어느 길에서든 한 번이면 이어진 것."""
    made = {"lab": ("x", HIT, PAPER), "one": ("x", HIT, GIT), "two": ("x", HIT, GIT), "three": ("x", HIT, GIT)}
    projects(made, again=[(GIT, "lab"), (PAPER, "one"), (GIT, "one")])
    got = item(me, 42)["used_by"]
    assert (got["seen"], got["used"], got["papers"]) == (4, 4, 2)
    assert [x["name"] for x in got["nearest"]] == ["lab", "one"]


@pytest.mark.parametrize("said, tools", [
    ("https://github.com/Demo/Plots", HIT),  # 꾸러미가 적은 저장소 주소(대소문자만 다름)
    ("https://github.com/demo/plots", None),  # 그 저장소를 읽지 못했으면 읽지 못한 곳의 수에서도 뺌
    (None, {**HIT, "self:pypi:color-map": "pyproject.toml"})])  # 저장소가 적은 자기 꾸러미 이름
def test_the_repository_of_the_package_itself_is_not_a_user(me, projects, demo, said, tools):
    """꾸러미 color-map 과 그 저장소 demo/plots 가 따로 후보. 저장소는 N, M, 읽지 못한 곳, 가까운 곳 어디에도 없다."""
    projects({"plots": ("solar flare", tools, PAPER), "a": ("x", HIT, GIT), "b": ("x", MISS, GIT)})
    with demo.tx() as t:
        t.insert("research_event", event_id=t.next_id("research_event"), case_id=CASE, scope_id=CASE, event_kind="select", candidate_id=N + 42,
                 reason="x", page_url=said, occurred_at=demo.now())
    got = item(me, 42)["used_by"]
    assert (got["seen"], got["used"], got["unread"], got["papers"], [x["name"] for x in got["nearest"]]) == (2, 1, 0, 0, ["a"])


def test_the_repository_of_an_npm_package_itself_is_not_a_user(me, projects, demo):
    uses = {"inside:1": "", "npm:@demo/chart-kit": "package.json"}
    projects({"charts": ("solar flare", {**uses, "self:npm:@demo/chart-kit": "package.json"}, GIT), "a": ("x", uses, GIT), "b": ("x", MISS, GIT)})
    with demo.tx() as t:
        t.run("UPDATE candidate SET item_key = 'demo chart kit' WHERE candidate_id = %s", N + 41)
        t.run("UPDATE research_event SET page_url = %s WHERE candidate_id = %s AND event_kind = 'collect'", URL + "a/blob/HEAD/package.json", N + 41)
    got = item(me, 41)["used_by"]
    assert (got["seen"], got["used"], [x["name"] for x in got["nearest"]]) == (2, 1, ["a"])


def test_only_its_own_repository_is_not_a_ratio(me, projects):
    projects({"plots": ("x", {**HIT, "self:pypi:color-map": "pyproject.toml"}, GIT)})
    assert item(me, 42)["used_by"] is None


def test_a_blocked_project_is_in_no_number_name_or_address(me, projects, demo):
    """이 조사에서 읽지 못한 곳은 검색어와 가장 잘 맞아도 N, M, 가까운 곳, 문서, 에이전트의 답에 없다."""
    from fogmap_web.modules.m02_cases import agent
    from fogmap_web.modules.m10_setups import handoff
    projects({"secret-answer": ("solar flare solar flare", None, GIT), "a": ("solar", HIT, GIT), "b": ("x", MISS, GIT)})
    got = item(me, 42)["used_by"]
    assert (got["seen"], got["used"], got["unread"]) == (2, 1, 1) and [x["name"] for x in got["nearest"]] == ["a"]
    with demo.tx() as t:
        files = handoff.files(t, t.one("SELECT * FROM research_case WHERE case_id = %s", CASE))
        said = agent.result(t, N + 1, CASE, "api", None)
    used = [i["used_by"] for i in me.get(f"/cases/{CASE}/shelf").json()["items"]] + [i["used_by"] for i in said["items"]]
    lines = [x for text in files.values() for x in text.splitlines() if "쓴 곳" in x]
    assert lines and "secret-answer" not in str(used) + str(lines)


def test_the_same_name_in_another_registry_does_not_count(me, projects):
    projects({"a": ("x", {"npm:color-map": "package.json"}, GIT)})
    assert item(me, 42)["used_by"]["used"] == 0


def test_names_found_inside_count_only_when_seen(me, projects, demo):
    projects({"a": ("x", {"inside:1": "", "name:2:LSTM": "README.md"}, GIT), "b": ("x", {"inside:1": ""}, GIT), "c": ("x", {"pypi:numpy": "requirements.txt"}, GIT)})
    with demo.tx() as t:
        t.run("UPDATE candidate SET item_key = 'lstm' WHERE candidate_id = %s", N + 41)
    got = item(me, 41)["used_by"]
    assert (got["seen"], got["used"], got["unread"]) == (2, 1, 1)  # c 는 속까지 보지 못한 곳


def test_repositories_from_other_searches_are_not_similar_projects(me, projects):
    projects({"a": ("x", HIT, GIT)}, label="라이브러리")
    assert item(me, 42)["used_by"] is None


def test_documents_and_the_agent_say_the_same_line(me, projects, demo):
    from fogmap_web.modules.m02_cases import agent
    from fogmap_web.modules.m10_setups import handoff
    projects({"a": ("x", HIT, GIT), "b": ("x", MISS, GIT)})
    line = item(me, 42)["used_by"]["line"]
    with demo.tx() as t:
        files = handoff.files(t, t.one("SELECT * FROM research_case WHERE case_id = %s", CASE))
        said = agent.result(t, N + 1, CASE, "api", None)
    text = next(v for k, v in files.items() if k.endswith("고른것.md"))
    assert text.count("**쓴 곳**: 비슷한 프로젝트 2곳 가운데 1곳이 씀") == 1 and f"<{URL}a>" in text
    assert "**쓴 곳**: 비슷한 프로젝트에서 세지 못함" in text
    assert [i["used_by"]["line"] for i in said["items"] if i["used_by"]] == [line]
    assert said["missed"]["line"] == "견줄 목록 없음"
    assert "조사가 놓쳤을 정도: 견줄 목록 없음. 확신은" in next(v for k, v in files.items() if k.endswith("반영지침.md"))


# ── 놓친 정도

def test_missed_is_what_the_other_list_had_and_we_did_not(me):
    """조사 3: 목록 5개, 함께 찾은 것 3개(0004_demo.sql 의 손셈)."""
    got = me.get(f"/cases/{N + 3}/proof").json()["missed"]
    assert (got["status"], got["listed"], got["found"], got["not_found"], got["percent"]) == ("compared", 5, 3, 2, 60)
    assert "확신" in got["note"]
    assert got["slots"] is None and got["slot_unknown"] is None  # 자리를 적기 전에 끝난 조사는 다시 세지 않는다


def test_no_list_is_not_zero(me):
    got = me.get(f"/cases/{CASE}/proof").json()["missed"]
    assert got["status"] == "no_list" and got["line"] == "견줄 목록 없음"
    assert {got[k] for k in ("listed", "found", "not_found", "percent", "slots", "slot_unknown")} == {None}


def test_the_number_of_a_finished_research_does_not_move(me, demo):
    """끝난 뒤 견준 목록이 바뀌어도 묶음에 고정한 수 그대로다."""
    before = me.get(f"/cases/{N + 3}/proof").json()["missed"]
    with demo.tx() as t:
        t.run("DELETE FROM other_tool_result WHERE case_id = %s", N + 3)
    assert me.get(f"/cases/{N + 3}/proof").json()["missed"] == before


@pytest.mark.parametrize("listed", ["", URL + "secret-answer pypi.org/project/color-map", "github.com pypi.org"])
def test_a_finished_research_does_not_move_when_the_block_list_changes(me, projects, demo, monkeypatch, listed):
    """평가의 막는 목록(이슈 #467)은 뒤에 시작한 조사에만 닿는다. 끝난 조사의 수, 가까운 곳, 문서, 에이전트의 답은 그때 그대로다."""
    from fogmap_web.modules.m02_cases import agent
    from fogmap_web.modules.m10_setups import handoff
    projects({"secret-answer": ("solar flare solar flare", HIT, GIT), "a": ("solar", HIT, GIT), "b": ("x", MISS, GIT), "c": ("x", None, PAPER)})

    def answers():
        with demo.tx() as t:
            files = handoff.files(t, t.one("SELECT * FROM research_case WHERE case_id = %s", CASE))
            said = agent.result(t, N + 1, CASE, "api", None)
        return [me.get(f"/cases/{CASE}/{path}").json() for path in ("shelf", "flow", "proof", "scope")], files, said
    monkeypatch.delenv("FOGMAP_BLOCK_URLS", raising=False)
    before, used = answers(), item(me, 42)["used_by"]
    assert (used["seen"], used["used"], used["unread"]) == (3, 2, 1) and used["nearest"][0]["name"] == "secret-answer"
    monkeypatch.setenv("FOGMAP_BLOCK_URLS", listed)
    assert answers() == before


# ── 자리마다의 놓친 정도 (결정 112, 이슈 #499)

LISTED = {"a": 4, "b": 4, "c": 10, "d": 10, "ghost": None}  # 목록의 이름 → 후보의 자리(없으면 후보가 아님)
RESCUED = {"d"}  # 목록을 보고 되살린 것. 모은 사건이 없다


@pytest.fixture
def slotted(demo):
    """새 조사 하나: 목록 다섯, 우리가 모은 것 a b c 와 목록에 없는 x, 되살린 것 d, 끝내 못 찾은 것 ghost."""
    from fogmap_web.modules.m07_proof import record
    with demo.tx() as t:
        case = {**t.one("SELECT * FROM research_case WHERE case_id = %s", N + 3), "case_id": 7}
        t.insert("research_case", **case)
        scope = {**t.one("SELECT * FROM scope_plan WHERE case_id = %s ORDER BY version_no LIMIT 1", N + 3), "scope_id": 7, "case_id": 7}
        t.insert("scope_plan", **scope)
        for slot in (4, 10):
            t.insert("scope_slot", scope_id=7, slot_id=slot, included=True, reason="이유")

        def candidate(key, slot, collected):
            n = t.next_id("candidate")
            t.insert("candidate", candidate_id=n, case_id=7, slot_id=slot, first_scope_id=7, cand_name=key, origin="search" if collected else "other_tool",
                     generality="domain", item_key=key, created_at=demo.now())
            t.insert("research_event", event_id=t.next_id("research_event"), case_id=7, scope_id=7, candidate_id=n,
                     event_kind="collect" if collected else "reopen", occurred_at=demo.now())
        for key, slot in {**LISTED, "x": 4}.items():
            if slot:
                candidate(key, slot, key not in RESCUED)
        record.other_list(t, 7, "비교 목록", sorted(LISTED))
        record.other_list(t, 7, "비교 목록 2", ["a", "d"])  # 두 목록에 나온 것은 하나로 센다

    def bundle():
        with demo.tx() as t:
            record.bundle(t, 7, 7, case["engine_version_id"], record.count(t, 7, 7))
    bundle()
    return bundle


def by_slot(me):
    got = me.get("/cases/7/proof").json()["missed"]
    return got["slots"] and {s["slot"]: (s["listed"], s["found"], s["not_found"]) for s in got["slots"] if s["listed"]}, got["slot_unknown"]


def test_each_slot_says_what_was_missed_there(me, slotted):
    """자리 4: a b 를 모두 찾음. 자리 10: c 는 찾고 d 는 놓쳤다가 되살림. ghost 는 어느 자리인지 몰라 따로."""
    got = me.get("/cases/7/proof").json()["missed"]
    assert (got["listed"], got["found"], got["not_found"]) == (5, 3, 2)
    names = {s["slot"]: s for s in got["slots"]}
    assert len(names) == len(got["slots"]) >= 12  # 알 수 있는 것이 없는 자리도 빠지지 않는다
    assert sorted((s["listed"], s["found"], s["not_found"]) for s in got["slots"] if s["listed"]) == [(2, 1, 1), (2, 2, 0)]
    assert got["slot_unknown"] == 1
    assert sum(s["listed"] for s in got["slots"]) + got["slot_unknown"] == got["listed"]
    lines = [s["line"] for s in got["slots"]]
    assert "다른 목록에서 이 자리의 것으로 알 수 있는 2개 가운데 1개를 우리 검색도 찾음. 1개는 놓쳤다가 그 목록을 보고 찾음" in lines
    assert "다른 목록에서 이 자리의 것으로 알 수 있는 2개 가운데 2개를 우리 검색도 찾음. 이 가운데 놓친 것은 없음" in lines
    assert "다른 목록에서 이 자리의 것으로 알 수 있는 것이 없음" in lines


def test_the_slot_numbers_of_a_finished_research_do_not_move(me, demo, slotted):
    """끝난 뒤 후보의 자리가 옮겨지거나 놓친 것과 이름이 같은 후보가 생겨도 묶음 때의 수 그대로다."""
    before = by_slot(me)
    with demo.tx() as t:
        t.run("UPDATE candidate SET slot_id = 5 WHERE case_id = 7 AND item_key = 'a'")
        t.insert("candidate", candidate_id=t.next_id("candidate"), case_id=7, slot_id=4, first_scope_id=7, cand_name="ghost", origin="search",
                 generality="domain", item_key="ghost", created_at=demo.now())
    assert by_slot(me) == before and before[1] == 1


def test_no_value_when_the_records_no_longer_match_the_bundle(me, demo, slotted):
    """보관 기한이 지나 이름이 지워지면 합이 고정한 수와 어긋난다. 틀린 수 대신 값 없음."""
    with demo.tx() as t:
        t.run("UPDATE other_tool_result SET item_key = '[익명화됨] 1' WHERE case_id = 7 AND tool_alias = '비교 목록' AND item_key = 'b'")
    assert by_slot(me) == (None, None)
    assert me.get("/cases/7/proof").json()["missed"]["found"] == 3  # 조사 전체의 수는 그대로


def test_a_bundle_made_by_the_old_version(me, demo, slotted, monkeypatch):
    """배포하는 동안 자리를 적지 않는 옛 판이 추가 조사의 묶음을 만들면 값 없음. 그다음 지금 판이 만든 묶음부터 다시 나온다."""
    from fogmap_web.modules.m07_proof import record

    def found_later(key):
        with demo.tx() as t:
            n = t.next_id("candidate")
            t.insert("candidate", candidate_id=n, case_id=7, slot_id=4, first_scope_id=7, cand_name=key, origin="search", generality="domain",
                     item_key=key, created_at=demo.now())
            t.insert("research_event", event_id=t.next_id("research_event"), case_id=7, scope_id=7, candidate_id=n, event_kind="collect", occurred_at=demo.now())
    found_later("ghost")
    with monkeypatch.context() as m:
        m.setattr(record, "_keep_slots", lambda db, case_id: None)
        slotted()
    assert by_slot(me) == (None, None)
    slotted()
    slots, unknown = by_slot(me)
    assert sorted(slots.values()) == [(2, 1, 1), (3, 3, 0)] and unknown == 0


def test_a_slot_written_by_another_bundle_at_the_same_time_stays(demo, slotted):
    """두 곳에서 함께 묶음을 만들 때: 빈 줄을 읽은 뒤 적기 전에 다른 쪽이 먼저 적은 자리(5)를 내 자리(4)로 덮지 않는다. 남은 빈 줄은 적는다."""
    from fogmap_web.modules.m07_proof import record
    with demo.tx() as t:
        t.run("UPDATE other_tool_result SET slot_id = NULL WHERE case_id = 7")
    write = "UPDATE other_tool_result SET slot_id = 5 WHERE case_id = 7 AND item_key = 'a'"
    seen = []
    with demo.tx() as mine:
        read = mine.all

        def all_then_other(sql, *args, **more):
            rows = read(sql, *args, **more)
            if "FROM other_tool_result" in sql:
                seen.extend(r["item_key"] for r in rows)
                if mine.kind == "mariadb":  # 다른 접속이 먼저 적고 확정한다
                    with demo.tx() as other:
                        other.run(write)
                else:  # SQLite 는 쓰기가 한 번에 하나라 같은 접속으로 그 사이의 쓰기를 흉내 낸다
                    mine.run(write)
            return rows
        mine.all = all_then_other
        record._keep_slots(mine, 7)
    assert "a" in seen  # 읽을 때는 비어 있었다
    with demo.read() as r:
        kept = {(row["item_key"], row["slot_id"]) for row in r.all("SELECT item_key, slot_id FROM other_tool_result WHERE case_id = 7")}
    assert kept == {("a", 5), ("b", 4), ("c", 10), ("d", 10), ("ghost", None)}
