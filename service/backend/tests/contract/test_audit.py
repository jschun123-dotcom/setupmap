"""관리자 기록과 사람 개입 기록은 더하기만 한다 (FR-006·022)."""
import inspect

import pytest

from fogmap_web.modules.m01_accounts import audit
from fogmap_web.modules.m06_ledger import interventions


def public(module):
    return {n for n, f in inspect.getmembers(module, inspect.isfunction)
            if f.__module__ == module.__name__ and not n.startswith("_")}


def test_only_a_way_to_add():
    assert public(audit) == {"record"}
    assert public(interventions) == {"record"}


def test_record_keeps_who_when_what(db, people):
    with db.tx() as t:
        audit.record(t, 9, "setting_set", "service_setting", "trial.cpu", before=None, after="1")
    with db.read() as t:
        row = t.one("SELECT * FROM admin_audit")
    assert (row["actor_user_id"], row["action_kind"], row["target_kind"], row["target_id"]) == \
        (9, "setting_set", "service_setting", "trial.cpu")
    assert row["before_value"] is None and row["after_value"] == "1" and row["acted_at"]


def test_nameless_actor_is_only_for_the_system(db, people):
    with db.tx() as t:
        audit.record(t, None, "anonymize", "research_case", 1)
    with pytest.raises(Exception), db.tx() as t:
        audit.record(t, None, "setting_set", "service_setting", "trial.cpu")


def test_intervention_rules(demo):
    with pytest.raises(ValueError), demo.tx() as t:
        interventions.record(t, 900000001, "scope_skip", reason="  ")
    with pytest.raises(ValueError), demo.tx() as t:
        interventions.record(t, 900000003, "sample_check", answer="correct")
    with demo.tx() as t:
        hi_id = interventions.record(t, 900000003, "sample_check", candidate_id=900000031, answer="correct")
    with demo.read() as t:
        assert t.one("SELECT kind, answer FROM human_intervention WHERE hi_id = %s", hi_id) == \
            {"kind": "sample_check", "answer": "correct"}
