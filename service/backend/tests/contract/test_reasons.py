"""고른 이유 고치기와 셋업의 고른 이유 문서 (결정 087). 기대값은 시연 자료(조사 건 3·4)를 손으로 본 것."""
import io
import json
import re
import zipfile

import pytest
from test_setups import make, outside, scan_all  # noqa: F401  outside 는 픽스처다

from fogmap_web.auth.policy import Principal
from fogmap_web.db import now
from fogmap_web.modules.m10_setups import blobs, bundle, picks
from fogmap_web.redact import MARK
from fogmap_web.worker import retention

N = 900000000
OWNER = Principal("session", N + 1)
AI = "태양 활동과 폭발을 살피는 데 쓰는 값이 있음"  # 41
AI2 = "GOES X선 기록을 읽고 그리는 예가 있음"  # 42
MINE = "우리 관측소의 센서와 같은 파장이라 바로 견줌"
DOC = "고른_이유.md"


@pytest.fixture
def me(demo, call, outside):  # noqa: F811
    """깔 꾸러미가 있어야 셋업이 고정된다. 후보 42 에 PyPI 주소를 달아 둔다."""
    with demo.tx() as t:
        t.run("UPDATE research_event SET page_url = %s WHERE candidate_id = %s AND event_kind = 'open'", "https://pypi.org/project/Color_Map/", N + 42)
    return call(OWNER)


def put(me, n, reason):
    return me.put(f"/candidates/{N + n}/my-reason", {"reason": reason})


def item(me, n, case=4):
    return next(i for i in me.get(f"/cases/{N + case}/shelf").json()["items"] if i["candidate_id"] == N + n)


def unzip(r) -> dict[str, str]:
    assert r.status_code == 200, r.text
    with zipfile.ZipFile(io.BytesIO(r.content)) as z:
        return {n: z.read(n).decode() for n in z.namelist()}


def part(text: str, n: int) -> str:
    return re.search(rf"^### C{N + n} .*?(?=^##|\Z)", text, re.S | re.M)[0]


def test_edit_keeps_the_ai_draft_and_revert_brings_it_back(me):
    assert (item(me, 41)["my_reason"], item(me, 41)["reason"]) == (None, AI)
    assert put(me, 41, MINE).status_code == 204 and put(me, 41, f"  {MINE}\n 둘째 줄 ").status_code == 204
    assert (item(me, 41)["my_reason"], item(me, 41)["reason"]) == (f"{MINE} 둘째 줄", AI)
    assert item(me, 42)["my_reason"] is None
    assert put(me, 41, None).status_code == 204 and put(me, 41, None).status_code == 204
    assert (item(me, 41)["my_reason"], item(me, 41)["reason"]) == (None, AI)


@pytest.mark.parametrize("reason, status", [("가" * 500, 204), ("가" * 501, 422), ("", 422), ("  \n ", 422), (3, 422)])
def test_length(me, reason, status):
    assert put(me, 41, reason).status_code == status
    assert (item(me, 41)["my_reason"] is not None) == (status == 204)


def test_only_the_owner(demo, call, me):
    assert put(call(Principal("session", N + 2)), 41, MINE).status_code == 404
    assert put(call(Principal("session", N + 1, guest=True)), 41, MINE).status_code == 403
    assert put(call(Principal("tour", N + 1, "operator")), 41, MINE).status_code == 403
    assert put(me, 999, MINE).status_code == 404
    assert item(me, 41)["my_reason"] is None


def test_design_files_say_whose_words_they_are(me):
    put(me, 41, MINE)
    got = unzip(me.get(f"/cases/{N + 4}/handoff"))
    text = next(t for n, t in got.items() if n.endswith("고른것.md"))
    assert f"- **이유 (Rationale)**: {MINE} [확인]" in part(text, 41) and AI not in text
    assert f"- **이유 (Rationale)**: {AI2} (AI 초안) [확인]" in part(text, 42)
    assert text.index("## 데이터") < text.index(f"### C{N + 41} ") < text.index("## 라이브러리") < text.index(f"### C{N + 42} ")
    empty = text.split("## 아직 고른 것 없음")[1]
    assert "평가지표·기준선, 꼭 알아야 할 개념, 진행 방법론·표준" in empty and "데이터" not in empty and "라이브러리" not in empty
    assert MINE in got["Intent-Specify.md"]


def test_a_pick_against_the_research_has_no_ai_draft(me):
    """34 에 남은 까닭은 고르지 않은 까닭이다. AI 초안으로 적으면 뜻이 뒤집힌다."""
    assert me.put(f"/cases/{N + 3}/selection", {"candidate_ids": [N + 34, N + 37]}).status_code == 200
    text = next(t for n, t in unzip(me.get(f"/cases/{N + 3}/handoff")).items() if n.endswith("고른것.md"))
    assert "사람이 직접 고름. 조사가 고른 이유 없음 [확인]" in part(text, 34) and "초안" not in part(text, 34)
    assert "ESA Anomaly Dataset: 조사는 골랐지만 사람이 고르지 않음" in part(text, 34)
    assert "Prophet (라이브러리)" in text.split("## 골랐지만 열어 본 쪽이 없는 것")[1]
    put(me, 34, MINE)
    text = next(t for n, t in unzip(me.get(f"/cases/{N + 3}/handoff")).items() if n.endswith("고른것.md"))
    assert f"{MINE} [확인]" in part(text, 34)


def test_setup_carries_the_document_and_a_fixed_one_stays(me):
    n = make(me)
    put(me, 41, MINE)
    scan_all()
    first = me.post(f"/setups/{n}/download")
    got = unzip(first)
    assert f"{MINE} [확인]" in part(got[DOC], 41) and f"{AI2} (AI 초안) [확인]" in part(got[DOC], 42) and AI not in got[DOC]
    assert "https://www.swpc.noaa.gov/products/goes-x-ray-flux" in part(got[DOC], 41)
    assert f"고른 이유: {MINE}" in got["README.md"] and AI not in got["README.md"] and f"`{DOC}`" in got["README.md"]
    assert MINE not in got["blueprint.json"]
    put(me, 41, "나중에 고침")
    assert me.post(f"/setups/{n}/download").content == first.content
    again = me.post(f"/cases/{N + 4}/setups", {}).json()["setup_id"]
    assert again != n
    scan_all()
    assert "나중에 고침 [확인]" in part(unzip(me.post(f"/setups/{again}/download"))[DOC], 41)


def test_the_setup_document_does_not_carry_the_idea(me, demo):
    """셋업은 남에게 건네기 쉬운 묶음이라 구상 원문을 넣지 않는다. 조사 제목은 구상의 첫 줄이고, 검색어에는 구상이 그대로 들어갈 수 있다."""
    idea = "남에게 보이지 않을 구상 한 줄"
    with demo.tx() as t:
        t.run("UPDATE research_case SET idea_text = %s WHERE case_id = %s", idea, N + 4)
        t.run("UPDATE research_event SET query_text = %s WHERE case_id = %s AND query_text IS NOT NULL", idea, N + 4)
    n = make(me)
    scan_all()
    got = unzip(me.post(f"/setups/{n}/download"))
    assert idea not in str(got) and f"조사 {N + 4}번" in got[DOC]
    assert "https://www.swpc.noaa.gov/products/goes-x-ray-flux" in part(got[DOC], 41)


def test_the_document_says_what_the_setup_left_out(me):
    n = make(me)
    assert me.patch(f"/setups/{n}", {"ops": [{"op": "exclude", "candidate_id": N + 41}]}).status_code == 200
    scan_all()
    text = unzip(me.post(f"/setups/{n}/download"))[DOC]
    assert "셋업에서 뺌" in part(text, 41) and "셋업에서 뺌" not in part(text, 42)


def test_erasing_takes_the_words_and_the_document(me, demo):
    n = make(me)
    put(me, 41, MINE)
    scan_all()
    assert DOC in unzip(me.post(f"/setups/{n}/download"))
    with demo.tx() as t:
        retention.anonymize(t, N + 4, 7)
    with demo.read() as t:
        assert [r["reason"] for r in t.all("SELECT reason FROM chosen_reason")] == [MARK]
        assert t.scalar("SELECT COUNT(*) FROM file_blob WHERE body LIKE %s", f"%{MINE}%") == 0
    assert not {DOC, "README.md"} & set(unzip(me.post(f"/setups/{n}/download")))
    assert put(me, 42, MINE).status_code == 409 and item(me, 42)["my_reason"] is None  # 다시 지울 때가 오지 않는다


def turned_down(t, how: str) -> None:
    """조사가 42 를 고르지 않은 것으로 만든다. 앞서 남은 고름 사건의 글(AI2)은 그대로 있다."""
    if how == "discard":
        t.insert("research_event", event_id=N + 4291, case_id=N + 4, scope_id=N + 4, candidate_id=N + 42, event_kind="discard",
                 reason="다시 보니 쓰지 않음", occurred_at=now())
    else:
        t.insert("judgement", judgement_id=N + 4292, candidate_id=N + 42, judge_kind="human", label="irrelevant", judged_at=now())


@pytest.mark.parametrize("how", ["discard", "conflict"])
def test_readme_and_the_document_agree_on_a_pick_against_the_research(me, demo, how):
    """조사는 버렸는데 사람이 고르고 이유를 적지 않은 것. 두 문서 모두 조사의 말을 고른 이유로 적지 않는다."""
    with demo.tx() as t:
        turned_down(t, how)
    assert item(me, 42)["selected"] is False
    n = make(me)
    scan_all()
    got = unzip(me.post(f"/setups/{n}/download"))
    assert f"- **이유 (Rationale)**: {picks.BY_PERSON} [" in part(got[DOC], 42)
    assert f"- 고른 이유: {picks.BY_PERSON}\n" in got["README.md"] and AI2 not in got["README.md"]
    assert f"- 고른 이유: {AI}\n" in got["README.md"]  # 조사도 고른 41 은 그대로
    put(me, 42, MINE)
    again = me.post(f"/cases/{N + 4}/setups", {}).json()["setup_id"]
    scan_all()
    got = unzip(me.post(f"/setups/{again}/download"))
    assert f"{MINE} [" in part(got[DOC], 42) and f"- 고른 이유: {MINE}\n" in got["README.md"]


def test_the_order_of_use_crosses_the_slots(me, demo):
    """데이터(41)가 라이브러리(42)를 먼저 필요로 하면, 항목별 묶음은 데이터가 앞이어도 쓰는 차례는 42 가 먼저다."""
    with demo.tx() as t:
        t.insert("item_need", candidate_id=N + 41, seq=1, needs_candidate_id=N + 42, what="SunPy", reason="읽을 도구가 있어야 함")
    design = next(t for n, t in unzip(me.get(f"/cases/{N + 4}/handoff")).items() if n.endswith("고른것.md"))
    n = make(me)
    scan_all()
    for text in (design, unzip(me.post(f"/setups/{n}/download"))[DOC]):
        turns = text.split("## 쓰는 차례\n")[1].split("\n## ")[0]
        assert re.findall(r"^(\d+)\. C(\d+) ", turns, re.M) == [("1", str(N + 42)), ("2", str(N + 41))]
        assert "- **쓰는 차례**: 2개 가운데 1번째" in part(text, 42) and "- **쓰는 차례**: 2개 가운데 2번째" in part(text, 41)
        assert text.index("## 쓰는 차례") < text.index("## 데이터") < text.index(f"### C{N + 41} ") < text.index("## 라이브러리") < text.index(f"### C{N + 42} ")


def test_a_plan_without_a_selection_says_nothing_is_picked(me, demo):
    """셋업을 만들기 전의 설계도(고른 것도 부품도 없음). 문서는 빠지지 않고, 조사의 추천을 사람이 고른 것처럼 적지 않는다."""
    with demo.read() as r:
        blueprint = json.loads(bundle.files(r, {"setup_id": 0, "version_no": 1, "case_id": N + 4})[1])
        text, readme = blobs.get(r, blueprint["reasons_ref"]), blobs.get(r, blueprint["readme_ref"])
    assert f"`{DOC}`" in readme and "아직 확정하지 않은 선택입니다." in text
    empty = text.split("## 아직 고른 것 없음")[1]
    assert "데이터" in empty and "라이브러리" in empty and "### C" not in text and "## 쓰는 차례" not in text
