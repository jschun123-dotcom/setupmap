"""볼 곳 제안을 재는 스크립트가 세는 법 (결정 069의 7)."""
import csv
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

SERVICE = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(SERVICE / "scripts"))

import scope_probe  # noqa: E402

from fogmap_web.modules.m03_scope.draft import Draft  # noqa: E402
from fogmap_web.modules.m03_scope.links import Checked  # noqa: E402


def item(slot, url, included=True):
    return {"slot_id": slot, "included": included, "site_name": "곳", "link_url": url}


def test_what_we_laid_out_ourselves_is_not_credited_to_the_model():
    made = Draft([], "", 0, "", [item(1, "https://known.org/"), item(2, "https://new.org/x"), item(2, None), item(3, None), item(4, "https://known.org"),
                                 item(5, None, False), item(6, None)], Checked(alive=["https://new.org/x"], gone=["https://made.up/"]), filled=[4], searched=[6])
    got = scope_probe.count(made, [{"link_url": "https://www.known.org"}])
    assert (got["slots"], got["filled"], got["skipped"], got["listed"]) == (3, 1, 1, 1)
    assert (got["alive"], got["gone"], got["name_only"], got["searched"]) == (1, 1, 1, 1)


def test_failures_count_as_empty_in_the_mean():
    good = {"model": "m", "route": "split", "failed": None, "slots": 12, "alive": 2, "gone": 1, "seconds": 10, "tokens": 100}
    bad = {"model": "m", "route": "split", "failed": "WrongShape", "seconds": 20, "tokens": 50}
    row = scope_probe.total([good, bad], 12)
    assert row[2:4] == ["평균(2번, 실패 1)", "6.0/12"] and row[6] == "2/3" and row[11] == "15.0"


def test_big_models_are_refused_before_anything_is_asked(tmp_path):
    env = {**os.environ, "FOGMAP_LLM_PROVIDER": "ollama", "FOGMAP_LLM_BASE_URL": "http://127.0.0.1:9", "PYTHONIOENCODING": "utf-8"}
    done = subprocess.run([sys.executable, str(SERVICE / "scripts" / "scope_probe.py"), "--models", "exaone3.5:7.8b,gemma3:27b",
                           "--out", str(tmp_path / "o.json")], capture_output=True, env=env, encoding="utf-8", timeout=60)
    assert done.returncode == 2 and "gemma3:27b" in done.stderr and not (tmp_path / "o.json").exists()


def test_runs_without_a_server_and_keeps_the_key_out(tmp_path):
    env = {**os.environ, "FOGMAP_LLM_PROVIDER": "fake", "FOGMAP_OLLAMA_KEY": "secret-for-test", "PYTHONIOENCODING": "utf-8"}
    done = subprocess.run([sys.executable, str(SERVICE / "scripts" / "scope_probe.py"), "--route", "both", "--out", str(tmp_path / "o.json")],
                          capture_output=True, env=env, encoding="utf-8", timeout=120)
    assert done.returncode == 0, done.stderr
    saved = (tmp_path / "o.json").read_text(encoding="utf-8")
    assert len(json.loads(saved)) == 10 and "secret-for-test" not in saved + done.stdout + done.stderr
    sheet = list(csv.DictReader((tmp_path / "o-맞음표.csv").open(encoding="utf-8-sig", newline="")))
    assert len(sheet) >= 100 and {r["판정"] for r in sheet} == {""}  # 프로그램도 모델도 매기지 않는다
    assert not any("열" in name for name in sheet[0])  # 열렸는지를 옆에 두지 않는다


def marked(tmp_path, *marks):
    path = tmp_path / "표.csv"
    with path.open("w", encoding="utf-8-sig", newline="") as f:
        csv.writer(f).writerows([scope_probe.SHEET, *([n, "m", "split", "i", "w", "자리", "곳", "https://a.org", "볼 것", "까닭", who, m, ""]
                                                      for n, (who, m) in enumerate(marks, 1))])
    return path


def test_fit_is_counted_apart_from_blanks_and_from_what_we_filled(tmp_path):
    got = scope_probe.fit(marked(tmp_path, ("모델이 고름", "맞음"), ("모델이 고름", "안 맞음"), ("모델이 고름", " 애매 "), ("모델이 고름", ""), ("우리가 메움", "맞음"),
                                 ("검색에 맡김", "")))
    assert got == [["m", "split", "모델이 고름", "1", "1", "1", "1", "1/3"], ["m", "split", "우리가 메움", "1", "0", "0", "0", "1/1"],
                   ["m", "split", "검색에 맡김", "0", "0", "0", "1", "아직 안 매김"]]


def test_unknown_marks_stop_with_the_line(tmp_path):
    with pytest.raises(ValueError, match="고칠 줄: 2"):
        scope_probe.fit(marked(tmp_path, ("모델이 고름", "맞음"), ("모델이 고름", "OK")))


def test_a_filled_sheet_is_never_overwritten(tmp_path):
    (tmp_path / "o-맞음표.csv").write_text("사람이 채움", encoding="utf-8")
    env = {**os.environ, "FOGMAP_LLM_PROVIDER": "fake", "PYTHONIOENCODING": "utf-8"}
    done = subprocess.run([sys.executable, str(SERVICE / "scripts" / "scope_probe.py"), "--out", str(tmp_path / "o.json")],
                          capture_output=True, env=env, encoding="utf-8", timeout=60)
    assert done.returncode == 2 and (tmp_path / "o-맞음표.csv").read_text(encoding="utf-8") == "사람이 채움"


def test_text_from_the_model_is_not_a_formula(tmp_path):
    bad = item(1, "https://a.org") | {"look_for": "=1+1", "reason": "까닭"}
    run = {"model": "m", "route": "split", "idea": "i", "items": [bad], "filled_slots": [], "searched_slots": []}
    scope_probe.write_sheet(tmp_path / "s.csv", [run], [{"id": "i", "inputs": {"want": "w"}}], {1: "자리"})
    assert "'=1+1" in (tmp_path / "s.csv").read_text(encoding="utf-8-sig")
