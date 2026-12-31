"""UC_05 의 나머지: 환경 카드, 두 점수, 체험 중 고치기, 갱신 제안, 조각 (FR-005·060·065·067·068·069)."""
import hashlib
import io
import zipfile
from datetime import timedelta

import pytest

import fogmap_web.modules.m10_setups.scans as scans
from contract.test_setups import N, Outside, make, rows, scan_all  # noqa: F401
from contract.test_setups import me as me  # noqa: F401  시연 조사 건 4 의 두 후보에 주소를 단 손님
from contract.test_setups import outside as outside  # noqa: F401
from integration.test_trials import LIMITS, Room
from fogmap_web.auth.policy import Principal
from fogmap_web.integrations import k8s
from fogmap_web.modules.m10_setups import env_card, scoring
from fogmap_web.worker import trial_runner

CASE = N + 4
PYTHON, WEB = {"language": "Python 3.12", "framework": None, "dependencies": None}, {
    "language": "TypeScript", "framework": "React", "dependencies": "vite"}


def add_candidate(demo, number, name, url, slot=5, case=CASE, key=None, label="use", confidence=0.8):
    with demo.tx() as t:
        t.insert("candidate", candidate_id=N + number, case_id=case, slot_id=slot, first_scope_id=case, cand_name=name,
                 origin="search", generality="general", item_key=key or f"demo-{number}", created_at=demo.now())
        t.insert("research_event", event_id=N + 10_000 + number, case_id=case, scope_id=case, candidate_id=N + number,
                 event_kind="open", page_url=url, site="site", occurred_at=demo.now())
        t.insert("source_path", candidate_id=N + number, open_event_id=N + 10_000 + number)
        t.insert("judgement", judgement_id=t.next_id("judgement"), candidate_id=N + number, judge_kind="human", label=label,
                 confidence=confidence, judged_at=demo.now())


def fixed(me):
    """검사를 마치고 내려받아 고정한 셋업."""
    n = make(me)
    scan_all()
    assert me.post(f"/setups/{n}/download").status_code == 200
    return n


def parts(me, n):
    return {p["candidate_id"] - N: p for p in me.get(f"/setups/{n}").json()["parts"]}


# --- 환경 카드 ---------------------------------------------------------

def test_card_is_my_own(me, call):
    other = call(Principal("session", N + 2))
    assert other.get("/env-card").status_code == 404
    assert me.put("/env-card", {"language": "  ", "framework": None}).status_code == 422
    assert me.put("/env-card", WEB).json() == WEB == me.get("/env-card").json()
    assert other.get("/env-card").status_code == 404
    assert other.put("/env-card", PYTHON).status_code == 200 and me.get("/env-card").json() == WEB


def test_changing_the_language_changes_the_setup(me):
    me.put("/env-card", PYTHON)
    first = make(me)
    assert parts(me, first)[42]["included"]  # PyPI 꾸러미
    me.put("/env-card", WEB)
    second = make(me)
    got = parts(me, second)
    assert second != first and not got[42]["included"] and "TypeScript" in got[42]["conflict_warning"]
    assert got[41]["included"]  # 꾸러미가 아니라 언어를 가리지 않음
    assert parts(me, first)[42]["included"]  # 앞 셋업은 그대로


@pytest.mark.parametrize("language, registry, fits", [
    ("Python 3.12", "pypi", True), ("Python 3.12", "npm", False), ("JavaScript", "npm", True), ("JavaScript", "pypi", False),
    ("Java 21", "npm", False), ("Python, TypeScript", "npm", True), ("node.js 22", "npm", True), ("파이썬", "npm", False),
    ("C++", "pypi", False), ("정하지 않음", "npm", True), ("우리말 언어", "pypi", True), ("Go", None, True)])
def test_language_and_package_registry(language, registry, fits):
    assert (env_card.misfit(language, registry) is None) == fits


# --- 두 점수 -----------------------------------------------------------

@pytest.mark.parametrize("grade, confidence, health, want", [
    ("required", 0.5, 6, (0.7, 0.75)), ("required", 0.5, None, (None, 0.75)), ("optional", None, None, (None, 0.3333)),
    ("required", 1.0, 0, (0.6667, 1.0))])
def test_two_scores(grade, confidence, health, want):
    assert scoring.pair(grade, confidence, health) == want


def test_every_part_shows_both_scores(me):
    n = make(me)
    assert all(p["score_with_health"] is None and p["score_without_health"] > 0 for p in parts(me, n).values())
    scan_all()
    assert all(p["score_with_health"] > 0 for p in parts(me, n).values())


# --- 체험 중 고치기 -----------------------------------------------------

@pytest.fixture
def room(monkeypatch, call, me):  # noqa: F811
    import httpx
    fake = Room()
    monkeypatch.setattr(k8s, "transport", httpx.MockTransport(fake))
    monkeypatch.setenv("FOGMAP_K8S_NAMESPACE", "room-1")
    monkeypatch.setattr(trial_runner, "_missing", {})
    assert call(Principal("session", N + 2, "operator")).put("/admin/settings", LIMITS).status_code == 200
    return fake


def launched(room):
    return [j["spec"]["template"]["spec"]["containers"][0]["command"][-1] for j in room.made]


def test_part_added_during_a_trial_joins_only_after_its_scan(me, demo, room, outside, monkeypatch):  # noqa: F811
    add_candidate(demo, 61, "새 도구", "https://pypi.org/project/anew/")
    n = make(me)
    scan_all()
    trial = me.post(f"/setups/{n}/trials").json()["trial_id"]
    trial_runner.run_once()
    expires = me.get(f"/trials/{trial}").json()["expires_at"]
    outside.down = {"api.osv.dev"}
    me.patch(f"/setups/{n}", {"ops": [{"op": "add", "candidate_id": N + 61}]})
    assert me.post(f"/setups/{n}/download").status_code == 409
    for _ in range(3):
        trial_runner.run_once()
    assert len(room.made) == 1 and len(room.jobs) == 1  # 검사 전에는 앞의 체험이 그대로
    outside.down = set()
    scans._later.clear()
    for _ in range(4):
        trial_runner.run_once()
    assert launched(room) == ["Color_Map==1.2.3", "anew==1.2.3"] and len(room.jobs) == 1
    after = me.get(f"/trials/{trial}").json()
    assert (after["status"], after["expires_at"]) == ("pending", expires)


def test_failed_part_never_joins_the_trial(me, demo, room, outside):  # noqa: F811
    add_candidate(demo, 61, "새 도구", "https://pypi.org/project/anew/")
    outside.vulnerable = {"pkg:pypi/anew@1.2.3"}
    n = make(me)
    scan_all()
    me.post(f"/setups/{n}/trials")
    trial_runner.run_once()
    me.patch(f"/setups/{n}", {"ops": [{"op": "add", "candidate_id": N + 61}]})
    for _ in range(4):
        trial_runner.run_once()
    assert launched(room) == ["Color_Map==1.2.3"] and len(room.jobs) == 1


def test_clash_is_only_a_warning(me, demo):
    add_candidate(demo, 61, "새 도구", "https://www.npmjs.com/package/anew")
    me.put("/env-card", PYTHON)
    n = make(me)
    scan_all()
    me.patch(f"/setups/{n}", {"ops": [{"op": "add", "candidate_id": N + 61}]})
    scan_all()
    s = me.get(f"/setups/{n}").json()
    assert "맞지 않음" in next(p for p in s["parts"] if p["candidate_id"] == N + 61)["conflict_warning"]
    assert s["gate_g5"] is None


# --- 갱신 제안 ----------------------------------------------------------

def next_day(outside):  # noqa: F811
    scans._checked.clear()
    scan_all()


def test_new_vulnerability_becomes_a_proposal_and_a_new_version(me, demo, outside):  # noqa: F811
    add_candidate(demo, 61, "확신 낮은 것", "https://pypi.org/project/low/", confidence=0.3)
    add_candidate(demo, 62, "다른 후보", "https://pypi.org/project/other/", confidence=0.9)
    add_candidate(demo, 63, "쓸모 없는 것", "https://pypi.org/project/none/", label="irrelevant", confidence=1)
    old = fixed(me)
    kept = me.get(f"/setups/{old}").json()
    next_day(outside)
    assert me.get(f"/setups/{old}").json()["proposals"] == []
    outside.vulnerable = {"pkg:pypi/color-map@1.2.3"}
    next_day(outside)
    next_day(outside)
    s = me.get(f"/setups/{old}").json()
    [offer] = s["proposals"]
    assert (offer["status"], offer["changes"]) == ("open", [{"slot": "라이브러리", "old_name": "SunPy", "new_name": "다른 후보"}])
    assert me.post(f"/setups/{old}/download").status_code == 409

    r = me.post(f"/setups/{old}/proposals/{offer['proposal_id']}/accept")
    assert r.status_code == 200, r.text
    new = r.json()
    assert (new["version_no"], new["status"], new["base_setup_id"]) == (kept["version_no"] + 1, "fixed", old)
    assert {p["candidate_id"] - N for p in new["parts"]} == {41, 62} and new["gate_g5"] is None
    with zipfile.ZipFile(io.BytesIO(me.post(f"/setups/{new['setup_id']}/download").content)) as z:
        assert '"other"' in z.read("project.json").decode() and "Color_Map" not in z.read("project.json").decode()
    before = me.get(f"/setups/{old}").json()
    assert before["status"] == "superseded"
    names = [(p["name"], p["grade"], p["included"]) for p in kept["parts"]]
    assert [(p["name"], p["grade"], p["included"]) for p in before["parts"]] == names
    assert me.post(f"/setups/{old}/proposals/{offer['proposal_id']}/accept").status_code == 409


@pytest.mark.parametrize("trouble", ["vulnerable", "down"])
def test_accepting_a_part_that_does_not_pass_leaves_nothing(me, demo, outside, trouble):  # noqa: F811
    add_candidate(demo, 62, "다른 후보", "https://pypi.org/project/other/")
    old = fixed(me)
    outside.vulnerable = {"pkg:pypi/color-map@1.2.3"}
    next_day(outside)
    [offer] = me.get(f"/setups/{old}").json()["proposals"]
    if trouble == "vulnerable":
        outside.vulnerable.add("pkg:pypi/other@1.2.3")
    else:
        outside.down = {"api.osv.dev"}
    r = me.post(f"/setups/{old}/proposals/{offer['proposal_id']}/accept")
    assert (r.status_code, r.json()["gate_id"], r.json()["targets"]) == (409, "G5", [N + 62])
    assert rows(demo, "SELECT setup_id FROM setup_version WHERE case_id = %s", CASE) == [{"setup_id": old}]
    assert me.get(f"/setups/{old}").json()["proposals"][0]["status"] == "open"


def test_new_choice_offers_only_the_changed_places(me, demo, outside):  # noqa: F811
    add_candidate(demo, 62, "다른 후보", "https://pypi.org/project/other/")
    old = fixed(me)
    with demo.tx() as t:
        bundle = t.scalar("SELECT MAX(bundle_id) FROM research_bundle WHERE case_id = %s", CASE)
        t.insert("selection", selection_id=1, case_id=CASE, bundle_id=bundle, status="confirmed",
                 confirmed_at=demo.now() + timedelta(seconds=1))
        for c in (41, 62):
            t.insert("selection_item", selection_id=1, candidate_id=N + c)
    scan_all()
    scan_all()
    [offer] = me.get(f"/setups/{old}").json()["proposals"]
    assert offer["changes"] == [{"slot": "라이브러리", "old_name": "SunPy", "new_name": "다른 후보"}]


def test_proposal_of_another_setup_is_404(me, demo):
    old = fixed(me)
    assert me.post(f"/setups/{old}/proposals/{N + 1}/accept").status_code == 404


# --- 조각 --------------------------------------------------------------

def test_fixed_parts_become_fragments_and_are_used_again(me, demo):
    old = fixed(me)
    made = rows(demo, "SELECT f.* FROM setup_fragment f WHERE f.candidate_id IN (%s, %s) ORDER BY candidate_id", N + 41, N + 42)
    assert [f["candidate_id"] - N for f in made] == [41, 42]
    assert all(f["reason"] and f["source_event_id"] and f["scan_id"] for f in made)
    again = me.post(f"/cases/{CASE}/setups", {"base_setup_id": old}).json()["setup_id"]
    scan_all()
    me.post(f"/setups/{again}/download")
    uses = rows(demo, "SELECT fragment_id, setup_id FROM fragment_use WHERE setup_id IN (%s, %s) ORDER BY setup_id, fragment_id",
                old, again)
    assert uses == [{"fragment_id": f["fragment_id"], "setup_id": s} for s in sorted((old, again)) for f in made]


def test_downloading_twice_counts_one_use(me, demo):
    n = fixed(me)
    a, b = me.post(f"/setups/{n}/download"), me.post(f"/setups/{n}/download")
    assert hashlib.sha256(a.content).digest() == hashlib.sha256(b.content).digest()
    assert len(rows(demo, "SELECT 1 AS x FROM fragment_use WHERE setup_id = %s", n)) == 2


def test_past_fragment_is_the_starting_point_for_its_owner_only(me, demo, monkeypatch):
    from fogmap_web.integrations.llm.fake import REPLIES
    from fogmap_web.modules.m10_setups import fragments
    fixed(me)
    seen = []
    monkeypatch.setitem(REPLIES, "setup_plan", lambda data: seen.append(data) or {"parts": []})
    again = me.post(f"/cases/{CASE}/setups", {}).json()
    assert all(c["used_before"] for c in seen[0]["candidates"])
    assert {p["grade"] for p in again["parts"]} == {"required"}  # 모델이 답하지 않아도 앞 등급에서 출발
    with demo.read() as t:
        assert fragments.known(t, N + 2) == {}


# --- 세 층(결정 066) -----------------------------------------------------

def test_another_domain_end_to_end(me, demo, call, outside, tmp_path, monkeypatch):
    """가짜 분야 파일 하나만 넣으면 검사, 화면, 내려받기, 체험이 모두 그 분야 층으로 된다."""
    import json
    import shutil

    from fogmap_web import layers

    shutil.copytree(layers.HOME, tmp_path / "layers")
    (tmp_path / "layers/domains/space.json").unlink()
    fake = {"layer": "walk", "title": "산책(가짜)", "explain": "시험용 분야",
            "packages": [{"name": "color-map", "does": "색칠 지도", "why": "시험"}, {"name": "noise", "does": "소음 읽기", "why": "시험"}],
            "locked": [{"name": "color-map", "version": "1.2.3", "sha256": ["a" * 64]}, {"name": "noise", "version": "2.0", "sha256": ["b" * 64]}]}
    (tmp_path / "layers/domains/walk.json").write_text(json.dumps(fake), encoding="utf-8")
    monkeypatch.setattr(layers, "HOME", tmp_path / "layers")

    n = make(me)
    before = {p["candidate_id"] - N: p["layer"] for p in me.get(f"/setups/{n}").json()["parts"]}
    assert (before[41]["layer"], before[42]["layer"]) == ("none", "walk")  # 검사 전에도 어느 층인지 보인다
    scan_all()
    assert "pypi.org/pypi/Color_Map/1.2.3/json" in outside.asked  # 최신 판이 아니라 층에 고정된 판을 검사
    seen = me.get(f"/setups/{n}").json()
    assert [(x["layer"], [a["name"] for a in x["also"]][:1]) for x in seen["layers"]] == [("general", ["numpy"]), ("walk", ["noise"])]
    with zipfile.ZipFile(io.BytesIO(me.post(f"/setups/{n}/download").content)) as z:
        assert {"general.json", "walk.json"} <= set(z.namelist()) and not {"space.json", "project.json"} & set(z.namelist())
        assert "산책(가짜) (`walk.json`)" in z.read("README.md").decode()

    room = Room()
    monkeypatch.setattr(k8s, "transport", __import__("httpx").MockTransport(room))
    monkeypatch.setenv("FOGMAP_K8S_NAMESPACE", "room-1")
    monkeypatch.setattr(trial_runner, "_no_base", {})
    assert call(Principal("session", N + 2, "operator")).put("/admin/settings", LIMITS).status_code == 200
    assert me.post(f"/setups/{n}/trials").status_code == 202
    trial_runner.run_once()
    [job] = room.made
    box = next(c for c in job["spec"]["template"]["spec"]["initContainers"] if c["name"] == "pypi")
    env = {e["name"]: e["value"] for e in box["env"]}
    assert box["image"] == layers.image() and [x["layer"] for x in json.loads(env["FOGMAP_LAYERS"])] == ["walk"]
    assert env["FOGMAP_FROM"].endswith("더한 층: 산책(가짜)")
