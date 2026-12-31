"""쓰던 AI 안의 도구가 서버에 묻는 자리 (결정 069, #295): 읽을 순서와 지도 링크."""
import io
import json
import subprocess
import tarfile
from datetime import timedelta
from pathlib import Path

import pytest
from research_kit import one, rows

from fogmap_web.auth.policy import Principal
from fogmap_web.integrations import engine_home, engine_runner, judge_client
from fogmap_web.modules.m03_scope import field_places
from fogmap_web.modules.m13_overlay import shared_map
from fogmap_web.modules.m15_release import engine
from fogmap_web.worker import retention

REPO = Path(__file__).resolve().parents[4]
RECORD = [json.loads(x) for x in (REPO / "examples/record.jsonl").read_text(encoding="utf-8").splitlines()]


@pytest.fixture
def agent(call, people):
    return call(Principal("agent", 1, token_id=1))


@pytest.fixture
def packed(tmp_path, monkeypatch):
    """engines.txt 의 판들만 든 이미지."""
    listed = engine.packed_lines("engines.txt")
    for commit in listed:
        done = subprocess.run(["git", "archive", commit, "fogmap"], cwd=REPO, capture_output=True, check=True)
        with tarfile.open(fileobj=io.BytesIO(done.stdout)) as tar:
            tar.extractall(tmp_path / commit, filter="data")
    monkeypatch.setattr(engine_home, "HOME", tmp_path)
    monkeypatch.setattr(engine_home, "LISTED", REPO / "service/deploy/web/engines.txt")
    return listed


def share(agent, events=RECORD):
    return agent.post("/agent/maps", {"events": events})


def test_rank_gives_the_judge_order_and_keeps_nothing(agent, db, monkeypatch):
    asked = []
    monkeypatch.setattr(judge_client, "rank", lambda purpose, cands, kind="rank": asked.append((purpose, cands)) or [
        {"index": 1, "confidence": 0.9}, {"index": 0, "confidence": 0.2}])
    before = one(db, "SELECT COUNT(*) FROM research_case")
    r = agent.post("/agent/rank", {"purpose": "비밀스러운 목적", "candidates": [{"name": "a"}, {"name": "b"}]})
    assert r.status_code == 200 and [o["index"] for o in r.json()["order"]] == [1, 0]
    assert asked[0][0] == "비밀스러운 목적" and asked[0][1] == [{"name": "a"}, {"name": "b"}]  # 모르는 종류를 지어 보내지 않는다
    assert one(db, "SELECT COUNT(*) FROM research_case") == before


def test_rank_passes_the_kinds_it_was_told(agent, monkeypatch):
    asked = []
    monkeypatch.setattr(judge_client, "rank", lambda purpose, cands, kind="rank": asked.append(cands) or [
        {"index": i, "confidence": 0.5} for i in range(len(cands))])
    sent = [{"name": k, "kind": k} for k in ("dataset", "package", "model", "method")] + [{"name": "모름"}]
    assert agent.post("/agent/rank", {"purpose": "p", "candidates": sent}).status_code == 200 and asked == [sent]


def test_rank_without_a_model_says_so(agent):
    assert agent.post("/agent/rank", {"purpose": "p", "candidates": [{"name": "a"}]}).status_code == 503


@pytest.mark.parametrize("body", [{"purpose": " ", "candidates": [{"name": "a"}]}, {"purpose": "p", "candidates": []},
                                  {"purpose": "p", "candidates": [{"name": "a"}] * 201}, {"purpose": "p", "candidates": [{"name": "a", "url": "x"}]},
                                  {"purpose": "p", "candidates": [{"name": "a", "kind": "tool"}]}])
def test_rank_refuses_odd_bodies(agent, body):
    assert agent.post("/agent/rank", body).status_code == 422


def test_anyone_with_the_link_sees_the_map_and_nothing_of_our_site(agent, call, db):
    made = share(agent)
    assert made.status_code == 201
    seen = call(None).get(made.json()["path"].removeprefix("/api/v1"))
    assert seen.status_code == 200 and seen.text.startswith("<!DOCTYPE html>") and "안개지도" in seen.text
    policy = seen.headers["content-security-policy"]
    assert "sandbox allow-scripts" in policy and "allow-same-origin" not in policy and "default-src 'none'" in policy
    key = made.json()["path"].rsplit("/", 1)[1]
    assert len(key) >= 43 and key not in str(rows(db, "SELECT * FROM shared_map"))  # 표를 봐도 링크를 만들 수 없다


def test_wrong_and_old_links_look_the_same(agent, call, db):
    path = share(agent).json()["path"].removeprefix("/api/v1")
    nobody = call(None)
    wrong = nobody.get("/maps/없는열쇠")
    with db.tx() as t:
        t.run("UPDATE shared_map SET expires_at = %s", db.now() - timedelta(seconds=1))
    old = nobody.get(path)
    assert wrong.status_code == old.status_code == 404 and wrong.text == old.text
    retention.run_once()
    assert one(db, "SELECT COUNT(*) FROM shared_map") == 0


def test_only_the_owner_can_take_it_down(agent, call):
    made = share(agent).json()
    path = made["path"].removeprefix("/api/v1")
    assert call(Principal("agent", 2, token_id=2)).delete(f"/agent/maps/{made['map_id']}").status_code == 404
    assert call(None).get(path).status_code == 200
    assert agent.delete(f"/agent/maps/{made['map_id']}").status_code == 204
    assert call(None).get(path).status_code == 404


@pytest.mark.parametrize("events", [RECORD[1:], [{"step": "scope"}], [{**RECORD[0], "plan": "글"}], [{}]])
def test_a_record_that_fails_the_check_is_not_drawn(agent, db, events):
    assert share(agent, events).status_code == 422 and one(db, "SELECT COUNT(*) FROM shared_map") == 0


def test_text_in_the_record_cannot_become_a_script(agent, call):
    evil = "<script>alert(1)</script>"
    events = [{**e, "name": evil} if e.get("name") else e for e in RECORD]
    page = call(None).get(share(agent, events).json()["path"].removeprefix("/api/v1")).text
    assert evil not in page


def test_links_are_limited(agent, db, monkeypatch):
    monkeypatch.setattr(shared_map, "MAX_MAPS", 1)
    assert [share(agent).status_code for _ in range(2)] == [201, 409]


def test_a_record_of_the_new_tool_is_drawn_by_the_engine_that_ships_with_it(agent, call, packed):
    """웹의 조사에 쓰는 판은 옛것이어도, 설치 파일의 도구가 적은 새 칸과 새 자리가 든 기록이 링크가 된다. 옛 도구의 기록도 그대로 된다."""
    new = [dict(e) for e in RECORD]
    next(e for e in new if e["step"] == "collect")["from_memory"] = True
    next(e for e in new if e["result"] == "picked")["slot"] = "process"
    next(e for e in new if e["step"] == "stop")["closed"] = {"model": "필요 없음: 학습할 것이 없음"}
    assert engine_runner.check(f"sd@{packed[0]}", new)  # 처음 판은 모르는 칸이라 거절한다
    for events, said in ((new, "필요 없음: 학습할 것이 없음"), (RECORD, "안개지도")):
        made = share(agent, events)
        assert made.status_code == 201 and said in call(None).get(made.json()["path"].removeprefix("/api/v1")).text


def test_an_old_record_keeps_its_four_places_in_the_newest_engine(packed):
    """자리가 넷이던 때의 기록은 열둘로 넓어진 판에서도 그때의 이름으로 보인다. 빈 자리 여덟이 새로 생겨 보이지 않는다."""
    page = engine_runner.draw(f"sd@{packed[-1]}", RECORD)
    assert "방법·모델" in page and "진행 방법론" not in page and "고른 것이 없는 자리" not in page


def test_web_and_engine_share_the_end_rules():
    """웹이 끝낸 기록에 까닭 없이 남은 것이 있으면 엔진이 말한다. 규칙이 없는 앞의 엔진 판이면 묻지 않는다."""
    collected = next(n for n, e in enumerate(RECORD) if e["step"] in ("assign", "read"))
    assert any("읽음도" in t for t in engine_runner.missing("sd@repo", RECORD[:collected]))


def test_engine_without_the_order_module_is_left_alone(tmp_path, monkeypatch):
    (tmp_path / "fogmap").mkdir()
    (tmp_path / "fogmap/__init__.py").write_text("")
    monkeypatch.setattr(engine_runner.engine_home, "folder", lambda label: tmp_path)
    assert engine_runner.missing("sd@옛판", RECORD[:3]) == []


def test_places_come_from_the_newest_engine_that_has_them(tmp_path, monkeypatch):
    """목록은 엔진에만 있다. 이미지에 든 판 가운데 목록이 든 가장 뒤 판의 것을 쓰고, 하나도 없으면 목록 없이 조사한다."""
    space = {"want": "인공위성 궤도 보기"}
    monkeypatch.setattr(engine_home, "HOME", tmp_path / "engines")
    monkeypatch.setattr(engine_home, "LISTED", tmp_path / "engines.txt")
    text = (REPO / "fogmap/places.py").read_text(encoding="utf-8")
    for commit, body in (("e1", text), ("d2", text.replace('"MAST"', '"MAST 새 이름"')), ("c3", None)):
        home = tmp_path / "engines" / commit / "fogmap"
        home.mkdir(parents=True)
        (home / "__init__.py").write_text("")
        (home / "record.py").write_text((REPO / "fogmap/record.py").read_text(encoding="utf-8"), encoding="utf-8")  # 자리 이름
        if body:
            (home / "places.py").write_text(body, encoding="utf-8")
    (tmp_path / "engines.txt").write_text("e1\nd2\nc3\n")
    names = {p["site_name"] for p in field_places.matching(space, {4})}
    assert "MAST 새 이름" in names and "https://archive.stsci.edu/" in field_places.pickable()
    (tmp_path / "engines.txt").write_text("c3\n")
    assert field_places.matching(space, {4}) == [] and field_places.pickable() == frozenset()


def test_the_tool_and_the_server_speak_the_same(agent, call, tmp_path, monkeypatch):
    """이 PC 의 도구가 보내는 것을 진짜 서버가 받고, 돌려준 것을 도구가 읽는다."""
    monkeypatch.setattr(judge_client, "rank", lambda purpose, cands, kind="rank": [
        {"index": i, "confidence": 0.5} for i in reversed(range(len(cands)))])

    def web(method, url, body=None, token=None):
        r = getattr(agent, method.lower())(url.split("/api/v1", 1)[1], body)
        return r.status_code, r.json() if r.status_code < 300 else None
    home = tmp_path / "fogmap-runs/r"
    home.mkdir(parents=True)
    waiting = next(n for n, e in enumerate(RECORD) if e["step"] in ("assign", "read"))
    box = engine_home.module("toolbox").Toolbox(tmp_path, {"FOGMAP_AGENT_TOKEN": "t"}, web)

    def twice(tool):
        code = tool().split("approved 에 ")[1][:8]
        return tool(approved=code, answer="네")

    def write(events):
        (home / "record.jsonl").write_text("".join(json.dumps(e, ensure_ascii=False) + "\n" for e in events), encoding="utf-8")
    write(RECORD[:waiting])
    assert "판정 모델이 정한" in twice(box.order)
    write(RECORD)
    monkeypatch.setattr(engine_home.module("steps"), "missing", lambda events: [])  # 예시 기록은 새 순서가 생기기 전의 것
    link = twice(box.share).split("\n")[0].split("/api/v1", 1)[1]
    assert call(None).get(link).status_code == 200
