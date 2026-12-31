"""scripts/training_answers.py: 제외 목록을 보내고 받은 답을 학습 짝에 더한다. 웹은 가짜."""
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "scripts"), str(ROOT.parent)]
import training_answers as ta  # noqa: E402

OLD = {"repo": "a/b", "group": "a/b", "purpose": "p", "candidate": "c", "label": 1}
STALE = {**OLD, "repo": "fogmap-case/1", "src": "human_answer"}
ANSWER = {"case_id": 7, "purpose": "화분에 물 줄 날 알리기", "candidate": "plant-calendar", "label": 0}


class Web:
    def __init__(self, answers):
        self.answers, self.sent = answers, []

    def call(self, method, path, body, retries=0):
        self.sent.append((method, path, body))
        return {"answers": self.answers, "excluded": 2, "without_consent": 1}


@pytest.fixture
def files(tmp_path):
    pack = tmp_path / "pack"
    pack.mkdir()
    ids = {"final_test": ("ready", ["x/y"]), "devset": ("ready", ["https://e.org/a"]), "human_eval": ("confirmed_empty", [])}
    (pack / "exclude_ids.json").write_text(json.dumps({"sources": {k: {"status": s, "ids": i} for k, (s, i) in ids.items()}}), encoding="utf-8")
    pairs = tmp_path / "pairs.jsonl"
    pairs.write_text("".join(json.dumps(r) + "\n" for r in (OLD, STALE)), encoding="utf-8")
    return pack, pairs, tmp_path / "incoming" / "merged.jsonl"


def go(files, web):
    return ta.run([x for name, f in zip(("--pack", "--pairs", "--out"), files) for x in (name, str(f))], web)


def test_answers_join_the_pairs(files, capsys):
    web = Web([ANSWER])
    assert go(files, web) == ta.ADDED
    assert web.sent == [("POST", "/ops/pipeline/training-answers", {"excluded": ["https://e.org/a", "x/y"]})]
    old, new = map(json.loads, files[2].read_text(encoding="utf-8").splitlines())
    assert old == OLD  # 앞서 더한 우리 답은 새로 받은 것으로 바뀐다
    assert (new["repo"], new["purpose"], new["candidate"], new["label"]) == ("fogmap-case/7", ANSWER["purpose"], "plant-calendar", 0)
    assert ANSWER["purpose"] not in capsys.readouterr().out
    assert go(files, web) == ta.FAILED  # 있는 파일은 덮어쓰지 않는다


def test_the_pack_builder_reads_them_as_training_rows(files):
    from fogmap import judge_compare as jc
    rows = [OLD, ta.pair(ANSWER), ta.pair({**ANSWER, "label": 1, "candidate": "other"})]
    labels = [r["label4"] for r in jc.add_labels4(rows, jc.LabelIndex(rows, {}))]
    assert labels[1:] == ["unknown", "used"]  # judge/train.py: 모름이면서 0 은 음성, used 는 양성


def test_nothing_to_add_makes_no_file(files):
    assert go(files, Web([])) == ta.NOTHING and not files[2].exists()


def test_it_refuses(files, tmp_path):
    pack, pairs, out = files
    assert go((pack, pairs, tmp_path / "merged.jsonl"), Web([ANSWER])) == ta.FAILED
    listed = json.loads((pack / "exclude_ids.json").read_text(encoding="utf-8"))
    listed["sources"]["final_test"]["status"] = "missing"
    (pack / "exclude_ids.json").write_text(json.dumps(listed), encoding="utf-8")
    web = Web([ANSWER])
    assert go(files, web) == ta.FAILED and web.sent == [] and not out.exists()
