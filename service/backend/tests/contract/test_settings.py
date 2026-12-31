"""운영자가 정하는 값 (openapi /admin/settings, FR-006·026·063)."""
import pytest

from fogmap_web.modules.m01_accounts import settings


def test_every_seeded_key_is_known(db, people, call):
    with db.read() as t:
        stored = {r["setting_key"]: r["setting_value"] for r in t.all("SELECT * FROM service_setting")}
    assert call(people.operator).get("/admin/settings").json() == stored


def test_change_is_recorded_with_before_and_after(db, people, call):
    c = call(people.operator)
    r = c.put("/admin/settings", {"trial.max_concurrent": "2", "trial.memory": "512Mi", "judge.min_calls": "20"})
    assert r.status_code == 200 and r.json()["trial.max_concurrent"] == "2"
    c.put("/admin/settings", {"trial.max_concurrent": None})
    with db.read() as t:
        rows = t.all("SELECT target_id, before_value, after_value, actor_user_id FROM admin_audit ORDER BY audit_id")
        assert settings.number(t, "judge.min_calls") == 20 and settings.number(t, "trial.max_concurrent") is None
    # 값이 그대로인 judge.min_calls 는 기록이 없다
    assert [tuple(r.values()) for r in rows] == [
        ("trial.max_concurrent", None, "2", 9), ("trial.memory", None, "512Mi", 9), ("trial.max_concurrent", "2", None, 9)]


@pytest.mark.parametrize("key, value", [
    ("trial.max_concurrent", "많이"), ("trial.max_concurrent", "0"), ("trial.max_concurrent", "-1"),
    ("trial.max_concurrent", "1.5"), ("trial.cpu", "0"), ("trial.cpu", "0.0"), ("trial.cpu", "빠르게"),
    ("trial.memory", "0"), ("scope.skip_confidence", "1.2"), ("scope.skip_confidence", "NaN"), ("없는.키", "1")])
def test_bad_value_changes_nothing(db, people, call, key, value):
    r = call(people.operator).put("/admin/settings", {"judge.min_calls": "30", key: value})
    assert r.status_code == 422 and r.json()["fields"][0]["field"] == f"body.{key}"
    with db.read() as t:
        assert settings.get(t, "judge.min_calls") == "20" and t.scalar("SELECT COUNT(*) FROM admin_audit") == 0


@pytest.mark.parametrize("key, value", [("trial.cpu", "0.5"), ("trial.cpu", "500m"), ("trial.cpu", "2"),
                                        ("trial.memory", "1Gi"), ("scope.skip_confidence", "0.85"),
                                        ("scope.skip_confidence", "1"), ("crawl.min_interval_ms", "0")])
def test_good_values(db, people, call, key, value):
    assert call(people.operator).put("/admin/settings", {key: value}).json()[key] == value


def test_plain_number_memory_is_mebibytes(db, people, call):
    assert call(people.operator).put("/admin/settings", {"trial.memory": "512"}).json()["trial.memory"] == "512Mi"


def test_blank_means_not_decided(db, people, call):
    assert call(people.operator).put("/admin/settings", {"judge.min_calls": "  "}).json()["judge.min_calls"] is None


def test_operator_only(db, people, call):
    assert call(people.user).put("/admin/settings", {"judge.min_calls": "1"}).status_code == 403
    assert call(people.user).get("/admin/settings").status_code == 403
