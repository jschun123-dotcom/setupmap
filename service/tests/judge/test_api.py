"""서빙 계약(contracts/judge-api.md, FR-111·116)"""
import os
import time

import httpx
import judgekit as kit
import numpy as np
import pytest
from app import main as serving
from app import model, reason
from app.examples import CANDIDATES, PURPOSE
from fastapi.testclient import TestClient

AUTH = {"Authorization": f"Bearer {kit.TOKEN}"}
ONE = {"purpose": "구름 관찰", "candidate": {"name": "구름 도구", "kind": "package"}}


def names(*xs):
    return [{"name": x, "kind": "package"} for x in xs]


@pytest.fixture
def url(loader, monkeypatch):
    with kit.serve(loader, monkeypatch) as u:
        yield u


def client_with(monkeypatch, loader, fault=""):
    monkeypatch.setenv("FOGMAP_JUDGE_TOKEN", kit.TOKEN)
    monkeypatch.setenv("JUDGE_FAULT", fault)
    return TestClient(serving.create_app(loader), raise_server_exceptions=False)


def settle(client, want):
    for _ in range(300):
        r = client.get("/health")
        if r.json()["status"] == want:
            return r
        time.sleep(0.02)
    raise AssertionError(r.json())


def test_health_and_answers(url, trained):
    h = httpx.get(url + "/health").json()
    assert h == {"status": "ok", "version": "0.0.1", "model_loaded": True, "model_version": h["model_version"],
                 "data_hash": h["data_hash"]}
    assert h["data_hash"][:8] == trained.pack.name
    one = httpx.post(url + "/predict", json=ONE, headers=AUTH).json()
    assert set(one) == {"confidence", "model_version"} and 0 <= one["confidence"] <= 1
    assert one["model_version"] == h["model_version"]
    body = {"purpose": "구름 관찰", "candidates": names("세포 도구", "구름 도구", "세포 도구")}
    got = httpx.post(url + "/rank", json=body, headers=AUTH).json()
    assert [o["index"] for o in got["order"]] == [1, 0, 2]  # 점수가 같으면 넣은 순서
    assert got["order"][0]["confidence"] == pytest.approx(one["confidence"], abs=1e-9)
    assert got == httpx.post(url + "/rank", json=body, headers=AUTH).json()


def test_every_ranked_candidate_says_why(url, loader):
    body = {"purpose": "구름 관찰", "candidates": names("세포 도구", "구름 도구")}
    got = httpx.post(url + "/rank", json=body, headers=AUTH).json()["order"]
    assert [set(o) for o in got] == [{"index", "confidence", "reason"}] * 2
    p, _ = loader()
    assert [(o["index"], o["confidence"]) for o in got] == p.rank("구름 관찰", ["세포 도구", "구름 도구"], ["package"] * 2)  # 순서와 확신도는 그대로
    assert "이름 유사도 +" in got[0]["reason"] and "이름 유사도 -" in got[1]["reason"]


def small(features, w):
    """계수를 아는 로지스틱 회귀. 칸은 이미 평균 0"""
    n = len(model.owners(features))
    p = model.Predictor.__new__(model.Predictor)
    p.features, p.learner, p.params = features, "logreg", {"w": np.array(w, dtype=float), "b": np.array(0.3)}
    assert len(w) == n
    return p


def test_reason_is_the_coefficient_times_the_value():
    p = small(["name", "near20r"], [2.0, -1.0, 0.5])   # 이름 유사도, 사용률의 '없음' 칸, 사용률
    x = np.array([[0.5, -1.0, 2.0], [-1.0, 1.0, 0.0], [0.0, 0.0, 0.001]])
    # 사용률은 '없음' 칸과 값 칸을 더해 하나로: -1 × -1 + 0.5 × 2 = 2
    assert reason.reasons(p, x) == ["유사 연구 사용률 +2.00, 이름 유사도 +1.00", "이름 유사도 -2.00, 유사 연구 사용률 -1.00", "평균과 비슷함"]


def test_features_that_share_a_column_are_told_as_one():
    p = small(["near20r", "popular", "desc"], [0, 1.0, 1.0, 0, 5.0])
    assert reason.reasons(p, np.array([[0, 1.0, 1.0, 0, 1.0]])) == ["설명 유사도 +5.00, 비슷한 연구의 사용 기록 +2.00"]


def test_score_does_not_depend_on_place_or_neighbours(loader):
    """같은 후보는 어디에 몇 번 넣어도, 혼자 물어도 끝자리까지 같은 점수"""
    p, _ = loader()
    for n in range(1, 40):
        got = p.confidence("구름 관찰", ["세포 도구"] * n + ["구름 도구"])
        assert set(got[:n]) == set(p.confidence("구름 관찰", ["세포 도구"]))


@pytest.mark.parametrize("path", ["/predict", "/rank", "/docs", "/openapi.json"])
@pytest.mark.parametrize("headers", [{}, {"Authorization": "Bearer wrong"}, {"Authorization": kit.TOKEN}])
def test_no_token_is_401_before_reading_input(url, path, headers):
    assert httpx.post(url + path, content=b"not json", headers=headers).status_code == 401


@pytest.mark.parametrize("path,body,status", [
    ("/predict", {**ONE, "purpose": ""}, 422),
    ("/predict", {**ONE, "purpose": " \n"}, 422),
    ("/predict", {**ONE, "candidate": {"name": "", "kind": "package"}}, 422),
    ("/predict", {"purpose": "구름"}, 422),
    ("/predict", {**ONE, "purpose": "가" * 4000}, 200),
    ("/predict", {**ONE, "purpose": "가" * 4001}, 400),
    ("/predict", {**ONE, "candidate": {"name": "가" * 4001}}, 400),
    ("/rank", {"purpose": "", "candidates": names("a")}, 422),
    ("/rank", {"purpose": "구름", "candidates": []}, 422),
    ("/rank", {"purpose": "구름", "candidates": names("a", "")}, 422),
    ("/rank", {"purpose": "구름", "candidates": names(*"a" * 200)}, 200),
    ("/rank", {"purpose": "구름", "candidates": names(*"a" * 201)}, 400),
    ("/rank", {"purpose": "구름", "candidates": names("a", "나" * 4001)}, 400),
])
def test_bad_input(url, path, body, status):
    assert httpx.post(url + path, json=body, headers=AUTH).status_code == status


def test_broken_letter_is_422(url):
    r = httpx.post(url + "/predict", content=b'{"purpose":"\\ud800","candidate":{"name":"a"}}',
                   headers={**AUTH, "Content-Type": "application/json"})
    assert r.status_code == 422


def test_503_until_examples_succeed(monkeypatch, loader):
    gate = {"open": False}

    def slow():
        while not gate["open"]:
            time.sleep(0.01)
        return loader()
    with client_with(monkeypatch, slow) as c:
        r = c.get("/health")
        assert (r.status_code, r.json()["status"], r.json()["model_loaded"]) == (503, "starting", False)
        assert c.post("/predict", json=ONE, headers=AUTH).status_code == 503
        gate["open"] = True
        assert settle(c, "ok").status_code == 200


@pytest.mark.parametrize("broken", ["confidence", "rank"])
def test_model_that_loads_but_cannot_answer_is_never_ready(monkeypatch, loader, broken):
    def bad():
        p, card = loader()
        monkeypatch.setattr(p, broken, lambda *a: 1 / 0)
        return p, card
    with client_with(monkeypatch, bad) as c:
        r = settle(c, "failed")
        assert (r.status_code, r.json()["model_loaded"]) == (503, True)


def test_ready_fail(monkeypatch, loader):
    with client_with(monkeypatch, loader, "ready_fail") as c:
        for _ in range(300):
            r = c.get("/health")
            assert r.status_code == 503
            if r.json()["model_loaded"]:
                break
            time.sleep(0.02)
        assert c.post("/predict", json=ONE, headers=AUTH).status_code == 200


def test_first_try_500_then_ok(monkeypatch, loader):
    with client_with(monkeypatch, loader, "first_try_500") as c:
        settle(c, "ok")  # 뜰 때의 고정 예제는 지나감
        rank = {"purpose": PURPOSE, "candidates": CANDIDATES}
        for path, body in (("/predict", ONE), ("/rank", rank)):
            assert [c.post(path, json=body, headers=AUTH).status_code for _ in range(2)] == [500, 200]


def test_predict_500_never_becomes_ready(monkeypatch, loader):
    """뜰 때의 고정 예제가 걸려 준비되지 않는다. 그래서 앞 판이 계속 받는다."""
    with client_with(monkeypatch, loader, "predict_500") as c:
        assert settle(c, "failed").status_code == 503
        rank = {"purpose": PURPOSE, "candidates": CANDIDATES}
        for path, body in (("/predict", ONE), ("/rank", rank)):
            assert [c.post(path, json=body, headers=AUTH).status_code for _ in range(2)] == [500, 500]


def test_first_try_fault_never_fails_a_retry_of_mixed_callers():
    now = [0.0]
    f = serving.FirstTryFault(lambda: now[0])
    # 두 사람이 같은 요청: 가 실패 → 나 → 가의 다시 부르기. 나가 끼어들어도 가는 성공해야 함
    assert [f.should_fail("x") for _ in range(3)] == [True, False, False]
    assert f.should_fail("y")
    now[0] = serving.RETRY_WINDOW_S
    assert f.should_fail("x")


def test_refuses_to_start_without_token_or_with_unknown_fault(monkeypatch, loader):
    monkeypatch.setenv("FOGMAP_JUDGE_TOKEN", "")
    with pytest.raises(RuntimeError):
        serving.create_app(loader)
    with pytest.raises(RuntimeError):
        client_with(monkeypatch, loader, "ready-fail")


def test_model_and_card_must_match(trained, tmp_path):
    for n in ("model.json", "card.json"):
        (tmp_path / n).write_bytes((trained.out / n).read_bytes())
    model.load(tmp_path, kit.FakeEncoder())
    other = kit.FakeEncoder()
    other.ident = "other"
    with pytest.raises(model.ModelError):
        model.load(tmp_path, other)
    (tmp_path / "model.json").write_bytes((tmp_path / "model.json").read_bytes() + b" ")
    with pytest.raises(model.ModelError):
        model.load(tmp_path, kit.FakeEncoder())


@pytest.mark.skipif(not os.environ.get("JUDGE_ENCODER_DIR"), reason="임베딩 모델 파일이 있을 때만(JUDGE_ENCODER_DIR)")
def test_real_encoder_does_not_depend_on_neighbours():
    from app.encoder import E5Small
    e = E5Small(os.environ["JUDGE_ENCODER_DIR"], workers=4)
    texts = [c["name"] for c in CANDIDATES] + ["긴 글 " * 300]
    assert (e.encode(texts)[:1] == e.encode(texts[:1])).all()
