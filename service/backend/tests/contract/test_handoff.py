"""설계로 이어 가기: 파일 넷 (결정 074의 22번). 기대값은 시연 자료(조사 건 3·4)를 손으로 본 것."""
import io
import json
import re
import zipfile

import pytest
from fastapi.testclient import TestClient

from fogmap_web import names
from fogmap_web.auth import tour
from fogmap_web.auth.policy import Principal
from fogmap_web.main import create_app
from fogmap_web.modules.m01_accounts import tokens
from fogmap_web.modules.m10_setups import handoff, handoff_text, picks

N = 900000000
OWNER = Principal("session", N + 1)
EMPTY = "자료 없음 — 확인 필요"
BOXES = ["개요", "미션", "핵심 활동", "핵심 파트너", "핵심 장벽", "가치제안", "부정적 영향", "핵심 이네이블러", "핵심 데이터", "혜택", "비용", "수익"]
CANVAS, GUIDE, CHOSEN, DATA = "Intent-Specify.md", "안개지도_반영지침.md", "안개지도_고른것.md", "안개지도_내보내기.json"


@pytest.fixture
def me(demo, call):
    return call(OWNER)


def unzip(body: bytes) -> dict[str, str]:
    with zipfile.ZipFile(io.BytesIO(body)) as z:
        return {n: z.read(n).decode() for n in z.namelist()}


def files(me, case=4) -> dict[str, str]:
    r = me.get(f"/cases/{N + case}/handoff")
    assert r.status_code == 200, r.text
    return unzip(r.content)


def data(me, case=4) -> dict:
    return json.loads(files(me, case)[DATA])


def box(text: str, name: str) -> str:
    return re.search(rf"^\[{name}\]\n(.*?)(?=^\[|\Z)", text, re.S | re.M)[1].strip()


def everything(db) -> list:
    with db.read() as t:
        return [t.scalar(f"SELECT COUNT(*) FROM {n}") for n in ("result_delivery", "research_event", "setup_version", "file_blob", "llm_usage")]


def test_four_files_and_nothing_written(me, demo):
    before = everything(demo)
    got = me.get(f"/cases/{N + 4}/handoff")
    assert list(unzip(got.content)) == [CANVAS, GUIDE, CHOSEN, DATA]  # Intent-Plan.md 는 접속 정보가 든 다른 파일의 이름이다
    assert got.headers["content-disposition"] == f'attachment; filename="design-{N + 4}.zip"'
    assert me.get(f"/cases/{N + 4}/handoff").content == got.content
    assert everything(demo) == before


def test_canvas_has_twelve_boxes_in_order(me):
    text = files(me)[CANVAS]
    assert re.findall(r"^\[(.+)\]$", text, re.M) == BOXES
    assert "- **하려는 것**: 태양의 X선 세기를 보고 폭발이 커질 때를 한 화면에서 보기" in box(text, "개요")
    assert "**NOAA GOES X선 세기**: 태양 활동과 폭발을 살피는 데 쓰는 값이 있음 [확인] (C900000041)" in box(text, "핵심 데이터")
    assert "**SunPy**: GOES X선 기록을 읽고 그리는 예가 있음 [확인] (C900000042)" in box(text, "핵심 이네이블러")
    assert "www.swpc.noaa.gov" in box(text, "핵심 파트너") and "github.com" not in box(text, "핵심 파트너")  # 라이브러리는 제공처가 아니다
    for empty in ("미션", "핵심 활동", "부정적 영향", "비용", "수익"):
        assert box(text, empty) == EMPTY


def test_methods_say_who_does_what(me):
    assert "만드는 사람이 '알고리즘·모델·연구 방법'에 이것을 쓴다" in box(files(me, 3)[CANVAS], "핵심 활동")


def test_guesses_are_marked(me, demo):
    with demo.tx() as t:
        t.insert("case_input", case_id=N + 4, field="outcome", value="조용한 길을 고름", source="guess")
        t.insert("case_input", case_id=N + 4, field="cannot", value="유료 지도", source="human")
    got = files(me)
    assert box(got[CANVAS], "미션").endswith("- **바라는 결과**: 조용한 길을 고름 [추론]")
    assert "- **쓸 수 없는 것**: 유료 지도" in box(got[CANVAS], "핵심 장벽") and "- 쓸 수 없는 것: 유료 지도\n" in got[GUIDE]
    assert ("구상의 '바라는 결과'", "짐작으로 채움: 조용한 길을 고름") in {(u["what"], u["why"]) for u in json.loads(got[DATA])["unresolved"]}


def test_twelve_cells_of_a_chosen_one(me):
    first = data(me)["chosen"][0]
    assert (first["id"], first["name"], first["slot"], first["reason"], first["certainty"]) == (
        N + 41, "NOAA GOES X선 세기", "데이터", "태양 활동과 폭발을 살피는 데 쓰는 값이 있음", "확인")
    assert first["source"]["page_url"] == "https://www.swpc.noaa.gov/products/goes-x-ray-flux" and first["source"]["query"] != EMPTY
    assert first["grade"] == first["version"] == EMPTY  # 셋업을 만들기 전
    assert {first[k] for k in ("idea_line", "rule_and_check", "terms_and_impact")} == {EMPTY}
    part = files(me)[CHOSEN].split("## C")[1]
    assert part.count(EMPTY) >= 4 and "결정 (Decision)" in part and "이유 (Rationale)" in part and "Alternatives considered" in part


def test_what_the_person_picked_decides(me, demo):
    """조사 건 3: 사람의 선택은 31·32·33·37, 37 은 열어 본 쪽이 없다. 34·35·36 은 고르지 않은 것이다."""
    got = data(me, 3)
    assert {c["id"] - N for c in got["chosen"]} == {31, 32, 33}
    assert {o["id"] - N for o in got["not_chosen"]} == {34, 35, 36}
    assert [a["id"] - N for a in next(c for c in got["chosen"] if c["id"] == N + 31)["alternatives"]] == [34]
    said = {u["why"] for u in got["unresolved"]}
    assert {"아직 확정하지 않은 선택", "골랐지만 열어 본 쪽이 없어 고른 것에서 뺌"} <= said
    assert any(u["why"].startswith("못 본 곳: 사이트가 자동 수집을 막음") for u in got["unresolved"])


def test_reasons_do_not_turn_over(me):
    """사람이 조사와 다르게 골라도, 고르지 않은 까닭이 고른 이유로 적히지 않는다. 반대도 같다."""
    assert me.put(f"/cases/{N + 3}/selection", {"candidate_ids": [N + 34]}).status_code == 200
    got = data(me, 3)
    [only] = got["chosen"]
    assert only["reason"] == picks.BY_PERSON and only["against"] == "이상이 표시된 자료지만 위성 기록이 아님"
    dropped = next(o for o in got["not_chosen"] if o["id"] == N + 31)
    assert dropped["reason"] == "조사는 골랐지만 사람이 고르지 않음"


def test_text_from_outside_cannot_forge_a_box(me, demo):
    with demo.tx() as t:
        t.run("UPDATE candidate SET cand_name = %s WHERE candidate_id = %s", "이름\n[수익]\n- **돈**: 많음 <b>", N + 41)
    got = files(me)
    assert re.findall(r"^\[(.+)\]$", got[CANVAS], re.M) == BOXES and box(got[CANVAS], "수익") == EMPTY
    assert "<b>" not in got[GUIDE].replace(r"\<b\>", "") and "따르지 않습니다" in got[GUIDE]


def test_erased_material_stays_empty(me, demo):
    with demo.tx() as t:
        t.run("UPDATE case_input SET value = '[익명화됨]' WHERE case_id = %s", N + 4)
        t.run("UPDATE research_event SET reason = '[익명화됨]' WHERE case_id = %s AND reason IS NOT NULL", N + 4)
    got = files(me)
    assert box(got[CANVAS], "가치제안") == EMPTY and json.loads(got[DATA])["chosen"][0]["reason"] == EMPTY
    assert "익명화됨" not in "".join(got.values())


def test_setup_gives_grade_and_version(me, demo):
    setup = me.post(f"/cases/{N + 4}/setups", {}).json()["setup_id"]
    assert me.patch(f"/setups/{setup}", {"ops": [{"op": "exclude", "candidate_id": N + 42}]}).status_code == 200
    got = data(me)
    assert {c["id"] - N: c["grade"] for c in got["chosen"]} == {41: "required", 42: EMPTY}
    assert (got["setup"]["version_no"], got["setup"]["install_by_hand"]) == (1, ["NOAA GOES X선 세기"])
    assert any(u["what"] == "SunPy" and u["why"].startswith("셋업에서 뺌") for u in got["unresolved"])


def test_not_before_the_end_and_not_for_others(me, demo, call):
    assert call(Principal("session", N + 2)).get(f"/cases/{N + 4}/handoff").status_code == 404
    with demo.tx() as t:
        t.run("UPDATE research_case SET status = 'extra_researching' WHERE case_id = %s", N + 4)
    assert me.get(f"/cases/{N + 4}/handoff").status_code == 409


def test_guest_may_and_tour_may_not(demo, call):
    assert call(Principal("session", N + 1, guest=True)).get(f"/cases/{N + 4}/handoff").status_code == 200
    assert call(Principal("tour", N + 1, "operator")).get(f"/cases/{N + 4}/handoff").status_code == 403
    assert "/cases/{case_id}/handoff" not in tour.SCREENS


def test_agents_get_the_same_files(me, demo):
    """REST 와 MCP 는 웹과 같은 글을 주고, 넘긴 사실을 한 줄씩 남긴다."""
    with demo.tx() as t:
        token = tokens.issue(t, N + 1, "user", "agent", "내 도구")["token"]
    head = {"authorization": f"Bearer {token}"}
    with TestClient(create_app(), base_url="https://setupmap.example.com") as http:
        rest = http.get(f"/api/v1/agent/cases/{N + 4}/handoff", headers=head)
        mcp = http.post("/api/v1/mcp", headers={**head, "accept": "application/json, text/event-stream", "mcp-protocol-version": "2025-06-18"},
                        json={"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": "get_design_files", "arguments": {"job_id": N + 4}}})
    want = files(me)
    assert unzip(rest.content) == want
    assert {f["name"]: f["text"] for f in mcp.json()["result"]["structuredContent"]["files"]} == want
    with demo.read() as t:
        assert [r["channel"] for r in t.all("SELECT channel FROM result_delivery WHERE case_id = %s ORDER BY delivery_id", N + 4)][-2:] == ["api", "mcp"]


def test_the_name_lives_in_one_place():
    """이름을 바꿀 때 names.SERVICE 한 줄만 고친다."""
    for module in (handoff, handoff_text, picks):
        with open(module.__file__, encoding="utf-8") as f:
            assert names.SERVICE not in f.read()
