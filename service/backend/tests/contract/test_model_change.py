"""모델 변화 화면(이슈 #637)의 [배포]: 로그인한 운영자만, 한 번에 하나. 기대값은 수업의 안전 규칙(두 번 누름 막기, 서버도 거절)에서."""
import pytest
from fogmap_web.auth.policy import Principal
from fogmap_web.modules.m15_release import service
from test_pipeline import Pipeline, p  # noqa: F401  (p 는 fixture)

OTHER = "다른 판의 배포가 진행 중입니다. 끝나거나 멈춘 뒤에 누를 수 있습니다."
BUSY = "배포나 되돌리기가 진행 중입니다. 끝난 뒤에 누를 수 있습니다."


@pytest.fixture
def two(p):  # noqa: F811
    """서비스 중인 판 하나와, 그 판과 견줘 게이트를 지난 판 둘"""
    now = p.deploy("judge@0.1.10")
    p.tick()
    return now, p.report("judge@0.1.11", now), p.report("judge@0.1.12", now)


def press(p, version):  # noqa: F811
    return p.ops.post(f"/ops/versions/{version}/promote", {})


def asked(p, version):  # noqa: F811
    return p.kinds("ops_action", "action_kind", version)


@pytest.mark.parametrize(("who", "status"), [(None, 401), (Principal("session", 1), 403), (Principal("tour", 900000001, "operator"), 403), (Principal("ci", 9, "operator", 1), 403)])
def test_logged_out_or_not_an_operator_cannot_deploy(p, two, call, who, status):  # noqa: F811
    assert call(who).post(f"/ops/versions/{two[1]}/promote", {}).status_code == status
    assert asked(p, two[1]) == []


def test_while_another_deploy_runs_the_server_refuses(p, two):  # noqa: F811
    _, first, second = two
    assert press(p, first).status_code == 200
    assert press(p, first).status_code == 409  # 두 번 누름
    lock = p.begin(first)
    got = press(p, second)
    assert (got.status_code, got.json()["message"]) == (409, BUSY) and asked(p, second) == []
    p.rolled_back(first, lock, "deploy")  # 현행 판이 되기 전에 끝남
    assert press(p, second).status_code == 200


def test_the_second_version_pressed_before_the_job_starts_is_refused(p, two):  # noqa: F811
    _, first, second = two
    assert press(p, first).status_code == 200
    got = press(p, second)  # 배포 작업이 아직 잠금을 잡지 않았다
    assert (got.status_code, got.json()["message"]) == (409, OTHER) and asked(p, second) == []
    assert p.act(first, "stop").status_code == 200
    assert press(p, second).status_code == 200


def test_a_deploy_that_failed_in_the_very_second_it_was_pressed_is_over(p, two, monkeypatch):  # noqa: F811
    _, first, second = two
    second_of = p.db.now()
    monkeypatch.setattr(service, "now", lambda: second_of)  # 누름과 시작과 실패가 모두 같은 초
    waiting = lambda: p.ops.get("/ops/versions").json()["waiting"]  # noqa: E731
    assert press(p, first).status_code == 200 and waiting() == [first]
    p.rolled_back(first, p.begin(first), "deploy")
    assert waiting() == []
    assert press(p, second).status_code == 200 and waiting() == [second]


def test_while_a_rollback_is_asked_or_runs_the_server_refuses(p, two):  # noqa: F811
    now, _, second = two
    assert p.act(now, "rollback").status_code in (202, 409)
    # 돌아갈 앞 판이 없으면 요청부터 거절된다. 앞 판이 있게 한 번 더 올린 뒤에 본다
    third = p.deploy("judge@0.1.13", now, alias="2")
    p.tick()
    fourth = p.report("judge@0.1.14", third)
    assert p.act(third, "rollback").status_code == 202
    assert press(p, fourth).json()["message"] == BUSY
    lock = p.begin(third, "rollback")
    assert press(p, fourth).json()["message"] == BUSY and asked(p, fourth) == []
    p.rolled_back(third, lock)
    assert press(p, second).status_code == 200  # 견준 판으로 돌아왔다


def test_the_screen_gets_the_model_it_was_compared_with_and_its_data(p, two):  # noqa: F811
    now, first, _ = two
    rows = {v["engine_version_id"]: v for v in p.ops.get("/ops/versions").json()["versions"]}
    assert (rows[first]["base_version_id"], rows[now]["base_version_id"]) == (now, None)
    assert rows[first]["gate"]["verdict"] == "passed"
    assert (rows[first]["release"]["change_kind"], rows[first]["release"]["data_hash"]) == ("data", "data1")
