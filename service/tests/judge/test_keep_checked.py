"""점검을 통과한 증거가 하나라도 빠지면 모델을 남기지 않는가"""
import hashlib
import json

import judgekit as kit
import keep_checked as kc
import pytest

GOOD = {"stage.json": {"exit_code": 0, "reasons": [], "mlflow_run_id": "r"}, "model.json": "model", "card.json": {"model_sha256": hashlib.sha256(b"model").hexdigest()},
        "checked.txt": "ok", "reports/checks.json": {"result": "pass", "exit_code": 0, "checks": [{"name": "x"}]}}


def after(tmp_path, code=0, **change):
    (tmp_path / "reports").mkdir()
    for name, x in {**GOOD, **{k.replace("__", "/").replace("_json", ".json").replace("_txt", ".txt"): v for k, v in change.items()}}.items():
        if x is not None:
            (tmp_path / name).write_text(x if isinstance(x, str) else json.dumps(x), encoding="utf-8")
    assert kc.main(tmp_path, str(code)) == 0
    return json.loads((tmp_path / "stage.json").read_text(encoding="utf-8")), [n for n in ("model.json", "card.json", "checked.txt") if (tmp_path / n).exists()]


def test_all_evidence_keeps_the_model(tmp_path):
    assert after(tmp_path) == (GOOD["stage.json"], ["model.json", "card.json", "checked.txt"])


@pytest.mark.parametrize("change", [
    {"code": 2}, {"code": 137}, {"checked_txt": None}, {"reports__checks_json": None}, {"reports__checks_json": '{"result": "pa'}, {"reports__checks_json": "[]"},
    {"reports__checks_json": {"result": "fail", "exit_code": 1, "checks": [{}]}}, {"reports__checks_json": {"result": "pass", "exit_code": 0, "checks": []}},
    {"stage_json": None}, {"stage_json": {"reasons": []}}, {"model_json": None}, {"model_json": "다른 모델"}, {"card_json": None}])
def test_anything_missing_removes_the_model(tmp_path, change):
    stage, left = after(tmp_path, **change)
    assert left == [] and stage["exit_code"] == 2 and len(stage["reasons"]) == 1


def test_first_reason_and_code_stay(tmp_path):
    stage, left = after(tmp_path, code=2, stage_json={"exit_code": 1, "reasons": ["겹침"], "mlflow_run_id": "r"})
    assert left == [] and stage == {"exit_code": 1, "reasons": ["겹침"], "mlflow_run_id": "r", "stage_reached": "train", "leak_overlap": None}


def test_the_image_needs_what_this_removes():
    text = (kit.JUDGE / "Dockerfile").read_text(encoding="utf-8")
    assert "COPY --from=model model.json card.json /srv/model/" in text and "|| echo" not in text
