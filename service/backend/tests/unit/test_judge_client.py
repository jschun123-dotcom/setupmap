"""판정 모델 연결부와 상태 확인 (contracts/judge-api.md, FR-096·105·112)."""
from datetime import timedelta

import httpx
import pytest

from fogmap_web.auth.policy import Principal
from fogmap_web.integrations import judge_client
from fogmap_web.modules.m05_judging import call_stat
from fogmap_web.modules.m15_release import service

ORDER = [2, 0, 1, 4, 3]


@pytest.fixture
def judge(db, monkeypatch):
    """현행 판 하나와 가짜 판정 모델. judge.fail 만큼 앞의 POST 가 실패한다."""
    class Fake:
        fail, up, status, seen = 0, True, 500, []

        def answer(self, request):
            if request.url.path == "/health":
                return httpx.Response(200, json={"status": "ok", "version": "1", "model_version": "m1", "data_hash": "d1"}) \
                    if self.up else httpx.Response(503)
            self.seen.append(request)
            if self.fail:
                self.fail -= 1
                return httpx.Response(self.status)
            return httpx.Response(200, json={"order": [{"index": i, "confidence": 0.5} for i in ORDER], "model_version": "m1"})

    fake = Fake()
    fake.seen = []
    monkeypatch.setattr(judge_client, "_client", lambda timeout: httpx.Client(
        base_url="http://judge", transport=httpx.MockTransport(fake.answer)))
    monkeypatch.setenv("FOGMAP_DB_SQLITE", "configured")
    with db.tx() as t:
        t.insert("engine_version", engine_version_id=5, kind="judge_model", version_label="judge@1", status="promoted",
                 irreversible=False, created_at=db.now())
        service.set_champion(t, "judge_model", 5)
    return fake


def stats(db):
    with db.read() as t:
        return [tuple(r.values()) for r in t.all("SELECT kind, engine_version_id, attempts, attempt_failures, request_failures "
                                                "FROM judge_call_stat ORDER BY window_start, kind")]


@pytest.mark.parametrize("fail, status, counted", [(0, 200, (1, 0, 0)), (1, 200, (2, 1, 0)), (2, 503, (2, 2, 1))])
def test_one_more_try_and_two_counts(db, judge, call, fail, status, counted):
    judge.fail = fail
    r = call(Principal("ci", 9, "operator")).get("/judge/check")
    assert r.status_code == status and stats(db) == [("check", 5, *counted)]
    if status == 200:
        assert r.json() == {"order": ORDER, "version": "1", "model_version": "m1", "data_hash": "d1"}


def test_counts_pile_up_in_one_window(db, judge):
    for _ in range(3):
        judge.fail = 1
        judge_client.rank("p", judge_client.CHECK_CANDIDATES)
    with db.read() as t:
        assert t.scalar("SELECT SUM(attempts) FROM judge_call_stat") == 6
        assert t.scalar("SELECT SUM(attempt_failures) FROM judge_call_stat") == 3


def test_our_mistake_is_not_the_models_failure(db, judge):
    judge.fail, judge.status = 9, 422
    with pytest.raises(RuntimeError):
        judge_client.rank("p", judge_client.CHECK_CANDIDATES)
    assert len(judge.seen) == 1 and stats(db) == []


def test_half_an_answer_is_a_failure(db, judge):
    with pytest.raises(judge_client.JudgeDown):
        judge_client.rank("p", judge_client.CHECK_CANDIDATES[:2])  # 답에는 다섯이 들어 있다
    assert stats(db) == [("rank", 5, 2, 2, 1)]


def test_window_starts_over_after_a_release(db, people):
    with db.tx() as t:
        finished = db.now() - timedelta(seconds=700)
        t.run("DELETE FROM ops_lock")
        t.insert("ops_lock", lock_name="judge-deploy", stop_requested=False, last_finished_at=finished)
        assert call_stat.window_start(t) == finished + timedelta(seconds=600)
        t.run("UPDATE ops_lock SET last_finished_at = %s", db.now())
        assert call_stat.window_start(t) == db.now()


def test_no_champion_means_503_and_no_count(db, call):
    r = call(Principal("ci", 9, "operator")).get("/judge/check")
    assert r.status_code == 503 and stats(db) == []


# ── 상태 확인

def test_health_ok_and_down(db, judge, call, monkeypatch, tmp_path):
    beat = tmp_path / "beat"
    beat.write_text("2026-12-22T01:00:00+00:00")
    monkeypatch.setenv("FOGMAP_WORKER_BEAT_PATH", str(beat))
    c = call(None)
    body = c.get("/health").json()
    assert body["db"] == "ok" and body["judge"] == {"status": "ok", "model_version": "m1", "data_hash": "d1"}
    assert body["engine"]["version_label"].startswith("sd@") and body["worker"]["last_beat"] == "2026-12-22T01:00:00+00:00"
    judge.up = False
    r = c.get("/health")
    assert r.status_code == 503 and r.json()["judge"]["status"] == "down"


@pytest.mark.parametrize("prev, up, status, code", [(None, False, "starting", 200), (None, True, "starting", 200), (4, False, "down", 503)])
def test_health_while_deploying(db, judge, call, prev, up, status, code):
    judge.up = up
    with db.tx() as t:
        t.insert("engine_version", engine_version_id=4, kind="judge_model", version_label="judge@0", status="promoted",
                 irreversible=False, created_at=db.now())
        t.run("DELETE FROM ops_lock")
        t.insert("ops_lock", lock_name="judge-deploy", holder="x", version_id=5, prev_version_id=prev, stop_requested=False,
                 acquired_at=db.now(), expires_at=db.now() + timedelta(minutes=5))
    r = call(None).get("/health")
    assert (r.status_code, r.json()["judge"]["status"]) == (code, status)


def test_health_without_a_judge_version(db, call, monkeypatch):
    monkeypatch.setenv("FOGMAP_DB_SQLITE", "configured")
    r = call(None).get("/health")
    assert (r.status_code, r.json()["judge"]["status"]) == (200, "none")


def test_health_when_the_db_is_gone(db, call, monkeypatch):
    monkeypatch.setenv("FOGMAP_DB_SQLITE", "configured")
    db.use(db.Database("mariadb", lambda: 1 / 0))
    r = call(None).get("/health")
    assert r.status_code == 503 and r.json()["db"] == "down"
