"""학습 데이터의 표(judge/table.py, #636). 가짜 자료와 가짜 임베딩만 씀"""
import json
import math

import judgekit as kit
import numpy as np
import pytest
import table
import train
from test_unseen import pairs

FEATURES = train.read_config(kit.JUDGE / "model_config.yaml")["features"]


def test_values_are_the_ones_the_model_is_taught(tmp_path, monkeypatch):
    """줄의 차례와 값이 가르칠 때와 같음. 시험 묶음은 읽지 않음"""
    rows = pairs()[:240]
    for r in rows[234:]:
        r["augment"] = "augment-drop1"
    rows[3]["only_record"], rows[4]["label4"], rows[4]["label"] = True, "fit_alt", 0
    (tmp_path / "pairs.jsonl").write_text("\n".join(json.dumps(r) for r in rows), encoding="utf-8")
    (tmp_path / "devset.jsonl").write_text("읽으면 안 되는 시험 묶음", encoding="utf-8")
    table.main(["--data", str(tmp_path), "--out", str(tmp_path)], encoder=kit.FakeEncoder())
    studies, got = ([json.loads(x) for x in (tmp_path / f"{n}.jsonl").read_text(encoding="utf-8").splitlines()] for n in ("studies", "rows"))
    assert json.loads((tmp_path / "meta.json").read_text()) == {"features": FEATURES, "studies": len(studies), "rows": 240}
    record, folds = train.make_record(rows, kit.FakeEncoder(), FEATURES)
    taught = [r for r, _ in train.learned(rows)]
    want = {id(r): v for r, v in zip(taught, train.taught_values(taught, record, folds, kit.FakeEncoder(), FEATURES), strict=True)}
    by = {s["no"]: s for s in studies}
    for n, (r, g) in enumerate(zip(rows, got, strict=True), 1):
        assert (g["no"], g["item"], g["kind"], g["label"]) == (n, r["candidate"], r["kind"], r["label"]) and by[g["study"]]["purpose"] == r["purpose"] and by[g["study"]]["repo"] == r["repo"] + ("#augment-drop1" if n > 234 else "")
        assert g["role"] == {3: "record", 4: "left"}.get(n - 1, "taught")
        if id(r) in want:
            for a, b in zip(g["values"], want[id(r)], strict=True):
                assert a is None if math.isnan(b) else a == pytest.approx(b, abs=5e-5)
    assert sum(g["role"] == "taught" for g in got) == len(taught) and any(None in g["values"] for g in got)


def test_the_score_is_of_a_model_that_did_not_see_the_row(monkeypatch):
    """묶음마다 그 묶음의 줄을 빼고 가르침. 가르치지 않는 줄도 점수는 받음"""
    from test_unseen import config
    rows, seen, real = pairs()[:240], [], train.fit_table
    rows[3]["only_record"] = True

    def fit(v, y, cfg, asks=None):
        seen.append({paper for paper, _ in asks})
        return real(v, y, cfg, asks)
    monkeypatch.setattr(train, "fit_table", fit)
    _, got = table.table(rows, kit.FakeEncoder(), config())
    folds = sorted({r["fold"] for r in rows})
    assert len(seen) == len(folds) and all(papers == {r["paper"] for r in rows if r["fold"] != f} for f, papers in zip(folds, seen, strict=True))
    assert all(0 <= g["score"] <= 1 for g in got) and len({g["score"] for g in got}) > 10


def test_the_answers_of_the_scored_fold_do_not_reach_the_taught_features(monkeypatch):
    """점수를 매길 묶음의 라벨을 뒤집어도, 그 묶음을 빼고 가르칠 때의 피처는 그대로. 다른 묶음을 뺄 때는 달라짐(피처가 기록을 정말 봄)"""
    from test_unseen import config
    real = train.fit_table

    def taught(rows):
        seen = []
        monkeypatch.setattr(train, "fit_table", lambda v, y, cfg, asks=None: (seen.append(v.copy()), real(v, y, cfg, asks))[1])
        table.table(rows, kit.FakeEncoder(), config())
        return seen
    # 널리 쓰는 이름을 여러 묶음의 연구가 함께 쓰게 함. 그대로 두면 같은 묶음에서만 다시 나와 기록에서 온 피처가 늘 비어 있음
    rows = [{**r, "candidate": f"공용{i // 6 % 4}"} if i % 6 == 5 else r for i, r in enumerate(pairs())]
    folds, was = sorted({r["fold"] for r in rows}), taught(rows)
    flip = {1: {"label": 0, "label4": "unknown"}, 0: {"label": 1, "label4": "used"}}
    for f in folds:
        now = taught([{**r, **flip[r["label"]]} if r["fold"] == f else r for r in rows])
        assert [np.array_equal(a, b, equal_nan=True) for a, b in zip(was, now, strict=True)] == [g == f for g in folds]


def test_too_few_rows_go_up_without_scores(monkeypatch):
    from test_unseen import config

    def fail(*_):
        raise train.TrainError("줄이 모자람")
    monkeypatch.setattr(train, "fit_table", fail)
    _, got = table.table(pairs()[:60], kit.FakeEncoder(), config())
    assert {g["score"] for g in got} == {None} and not any({"high0", "low1"} & set(g["doubts"]) for g in got)


def test_doubts():
    long = "가" * table.SHORT
    def r(label, purpose=long, name="x", **more):  # noqa: E306
        return {"purpose": purpose, "kind": "package", "candidate": name, "label": label, "label4": "used" if label else "unknown", **more}
    rows = [r(0, name="a"), r(0, name="b"), r(1, name="c"), r(1, name="d"), r(0, name="e", only_record=True), r(1, name="F"), r(0, name="f"), r(1, long[1:], "g")]
    given = [table.HIGH, table.HIGH - 0.01, table.LOW, table.LOW + 0.01, 0.99, 0.5, 0.5, 0.5]
    assert table.doubts_of(rows, given) == [["high0"], [], ["low1"], [], [], ["split"], ["split"], ["short"]]
