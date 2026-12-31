"""과적합과 누수 점검(check.py). 검사마다 일부러 새게 만들어 잡는지 봄. 저장소와 글은 모두 지어낸 것"""
import json
import random

from argparse import Namespace

import check
import evaluate
import judgekit as kit
import numpy as np
import pytest
import train
import yaml
from app import model

LIMITS = yaml.safe_load((kit.JUDGE / "checks.yaml").read_text(encoding="utf-8"))
SHAPE = LIMITS["curve"]


def tools(topic):
    return [f"{topic} 도구{k}" for k in range(4)]


def rows_and_dev():
    """연구 120편이 자기 주제의 도구 넷 가운데 셋을 씀. test 도 같은 이름에서 나와 결측이 정답을 알려 주지 않음"""
    rng, rows, dev = random.Random(0), [], []
    every = [t for topic in kit.TOPICS for t in tools(topic)]
    for n in range(120):
        topic = kit.TOPICS[n % 12]
        good = rng.sample(tools(topic), 3)
        bad = rng.sample([t for t in every if t not in tools(topic)], 9)
        rows += [{"repo": f"fake-train/t{n}", "purpose": f"{topic}의 연구 {n}", "candidate": c, "label": y, "sure": 1, "kind": "package", "domain": "space",
                  "label4": "used" if y else "unknown", "paper": f"{n:08x}", "group": f"{n:08x}", "fold": n // 12 % 5, "month": f"20{10 + n // 12}-01", "about": ""} for y, cs in ((1, good), (0, bad)) for c in cs]
    for n, topic in enumerate(kit.TOPICS):
        c = [(t, "used") for t in tools(topic)[:3]] + [(t, "unknown") for t in rng.sample([t for t in every if t not in tools(topic)], 17)]
        rng.shuffle(c)
        dev.append({"repo": f"fake-dev/r{n}", "paper": f"dev{n:05d}", "group": f"dev{n:05d}", "month": "2024-01", "domain": "space", "purpose": f"{topic}의 관찰 {n}",
                    "candidates": [{"id": f"c{i}", "text": t, "kind": "package", "label4": l} for i, (t, l) in enumerate(c, 1)]})
    return rows, dev


@pytest.fixture(scope="module")
def made(tmp_path_factory):
    tmp = tmp_path_factory.mktemp("check")
    rows, dev = rows_and_dev()
    pack, sha = kit.write_pack(tmp / "data", rows=rows, dev=dev)
    gate, conf = kit.write_gate(tmp / "gate.yaml", sha), kit.write_config(tmp / "c.yaml", ["name", "near20r"])
    return Namespace(rows=rows, dev=dev, pack=pack, gate=gate, conf=conf)


def args(made, out, **change):
    a = {"data": made.pack, "gate": made.gate, "config": made.conf, "out": out, **change}
    return [x for k, v in a.items() for x in (f"--{k}", str(v))]


@pytest.fixture
def go(made, tmp_path):
    """학습하고 점검함 → (끝 코드, 검사들, 보고서). out: 폴더"""
    def run(between=lambda out: None, **change):
        out = tmp_path / "out"
        assert train.run(train.parse(args(made, out)), kit.FakeEncoder()) == 0
        between(out)
        code = check.run(check.parse(args(made, out, **change)), kit.FakeEncoder())
        report = json.loads((out / "reports" / "checks.json").read_text(encoding="utf-8"))
        return code, {c["name"]: c for c in report["checks"]}, report
    run.out = tmp_path / "out"
    return run


@pytest.fixture(scope="module")
def bench(made):
    encoder = train.Once(kit.FakeEncoder())
    return check.Bench(made.rows, encoder, train.read_config(made.conf))


def test_order_learner_is_checked_with_its_questions(made):
    """순서를 배우는 분류기도 점검이 같은 길로 가르침(줄마다의 질문을 넘김)"""
    cfg = {"learner": "lgbm", "features": ["name", "near20r", "users_mean", "users_max"], "seed": 0, "blank": 0.2,
           "params": {"trees": 40, "learning_rate": 0.1, "leaves": 4, "least": 10, "l2": 1.0, "share": 0.8}}
    b = check.Bench(made.rows, train.Once(kit.FakeEncoder()), cfg)
    got = check.overfitting(b, 0.5)
    assert got["validation_recall"] > check.chance([y for _, y in b.asked]) + 0.3


def test_fold_without_questions_is_skipped_not_fatal(made, tmp_path):
    """한 묶음의 연구가 모두 정답이 하나뿐이면 그 묶음은 문제를 내지 못함. 그 줄은 가르치는 데 그대로 쓰고, 나머지 묶음으로 끝까지 점검함"""
    seen, rows = set(), []
    for r in made.rows:
        if r["fold"] == 2 and r["label4"] == "used":
            if r["paper"] in seen:
                continue
            seen.add(r["paper"])
        rows.append(r)
    pack, sha = kit.write_pack(tmp_path / "data", rows=rows, dev=made.dev)
    a = Namespace(**{**vars(made), "pack": pack, "gate": kit.write_gate(tmp_path / "gate.yaml", sha)})
    b = check.Bench(rows, train.Once(kit.FakeEncoder()), train.read_config(made.conf))
    assert 2 in b.folds and b.tested == [f for f in b.folds if f != 2]
    v, vq = b.held_out(2)
    assert b.score(v, b.y, b.fold != 2, vq, b.asked_fold == 2, 0) == []
    out = tmp_path / "out"
    assert train.run(train.parse(args(a, out)), kit.FakeEncoder()) == 0
    assert check.run(check.parse(args(a, out)), kit.FakeEncoder()) == 0 and (out / "model.json").exists()
    # 문제를 낼 묶음이 하나뿐이면 재지 못함으로 멈춤
    with pytest.raises(check.CheckError):
        check.Bench([r for r in rows if r["fold"] in (1, 2)], b.encoder, b.cfg)


def stage(go):
    return json.loads((go.out / "stage.json").read_text(encoding="utf-8"))


# ---------- 전체 ----------

def test_clean_model_passes_and_leaves_its_reports(go):
    code, checks, report = go()
    assert (code, report["result"], report["reasons"]) == (0, "pass", []) and set(checks) == set(check.WHAT)
    assert not [n for n, c in checks.items() if c["state"] == "fail"]
    assert (go.out / "model.json").exists() and (go.out / "reports" / "learning_curve.png").read_bytes()[:4] == b"\x89PNG"
    lines = (go.out / "reports" / "learning_curve.csv").read_text().splitlines()
    assert lines[0] == "fraction,seed,papers,train_recall,validation_recall" and len(lines) == 1 + 4 * SHAPE["seeds"]
    assert report["curve"]["verdict"] in check.VERDICTS and stage(go)["curve_verdict"] == report["curve"]["verdict"] and stage(go)["exit_code"] == 0
    assert "fake-" not in json.dumps(report) and "의 연구" not in json.dumps(report, ensure_ascii=False)  # 저장소 이름과 글은 남기지 않음


def test_leak_removes_the_model_so_no_image_is_made(go, monkeypatch):
    real = evaluate.candidates_of
    monkeypatch.setattr(evaluate, "candidates_of", lambda e: [{**c, "name": c["name"] + (" 구름" if x["label4"] == "used" else "")} for c, x in zip(real(e), e["candidates"])])
    code, checks, report = go()
    assert code == 1 and checks["features_ignore_answers"]["state"] == "fail" and checks["features_ignore_answers"]["value"] > 0
    assert not (go.out / "model.json").exists() and not (go.out / "card.json").exists() and (go.out / "reports" / "learning_curve.png").exists()
    assert stage(go)["exit_code"] == 1 and "정답을 보고 만든 피처" in stage(go)["reasons"][0]


def test_overfitting_only_warns(go, monkeypatch):
    monkeypatch.setattr(check, "overfitting", lambda b, limit: {"name": "overfit", "state": "warn", "value": 0.3, "limit": limit, "train_recall": 0.9, "validation_recall": 0.6})
    monkeypatch.setattr(check, "verdict_of", lambda *a: {"verdict": "과적합", **dict.fromkeys(("gap", "rise_last_step", "from_best", "validation_over_random"), (0.3, 0.2, 0.4))})
    code, _, report = go()
    assert (code, report["warnings"], report["curve"]["verdict"]) == (0, ["overfit"], "과적합") and (go.out / "model.json").exists()


def test_failed_training_is_not_checked_and_keeps_its_reason(go):
    def broken(out):
        s = json.loads((out / "stage.json").read_text(encoding="utf-8"))
        (out / "stage.json").write_text(json.dumps({**s, "exit_code": 1, "reasons": ["겹침"]}), encoding="utf-8")
    code, checks, _ = go(broken)
    assert (code, checks) == (2, {}) and stage(go)["exit_code"] == 1 and stage(go)["reasons"] == ["겹침"]


def test_what_cannot_be_measured_is_2_and_makes_no_image(go, made, tmp_path):
    other = kit.write_config(tmp_path / "other.yaml", ["name"])
    code, _, report = go(config=other)
    assert (code, report["result"]) == (2, "held") and "지금 설정으로" in report["reasons"][0] and not (go.out / "model.json").exists()


def test_mlflow_gets_files_tags_and_failure(go, monkeypatch, tmp_path):
    monkeypatch.setenv("MLFLOW_ALLOW_FILE_STORE", "true")
    uri = (tmp_path / "mlruns").as_uri()
    monkeypatch.setenv("FOGMAP_MLFLOW_URI", uri)
    from mlflow import MlflowClient
    assert go()[0] == 0
    client, run_id = MlflowClient(uri), stage(go)["mlflow_run_id"]
    run = client.get_run(run_id)
    assert {f.path for f in client.list_artifacts(run_id, "reports")} == {f"reports/{n}" for n in ("checks.json", "learning_curve.csv", "learning_curve.png")}
    assert run.data.tags["data_hash"] == stage(go)["data_hash"] == run.data.params["data_hash"]  # 수업 템플릿 8절
    assert run.data.tags["checks"] == "pass" and run.data.tags["overfit_warning"] in ("true", "false") and run.data.tags["curve_verdict"] in check.VERDICTS
    assert run.info.status == "FINISHED" and {"cv_validation_recall_at_3", "overfit_gap", "curve_rise_last_step"} <= set(run.data.metrics)
    monkeypatch.setattr(check, "told", lambda dev: {"name": "answer_in_purpose", "state": "fail", "value": 1, "limit": 0})
    assert go()[0] == 1
    run = client.get_run(stage(go)["mlflow_run_id"])
    assert (run.info.status, run.data.tags["checks"]) == ("FAILED", "fail")


# ---------- 누수: 자료 ----------

def test_same_study_is_the_check_training_uses(made, tmp_path):
    assert check.overlapping(made.pack, made.gate)["state"] == "pass"
    rows = [dict(r) for r in made.rows]
    rows[0]["repo"] = "fake-dev/r3"
    pack, _ = kit.write_pack(tmp_path, rows=rows, dev=made.dev)
    got = check.overlapping(pack, made.gate)
    assert (got["state"], got["value"]) == ("fail", 1)


def grouped(rows, papers):
    """papers 의 논문들이 저장소 하나를 함께 씀"""
    first = min(papers)
    return [{**r, "group": first, "repo": f"fake-train/{first}"} if r["paper"] in papers else r for r in rows]


def test_group_in_two_places(made):
    assert check.split_groups(made.rows, made.dev)["state"] == "pass"
    one, two, far = (f"{n:08x}" for n in (0, 60, 12))  # 0 과 60 은 같은 묶음, 12 는 다른 묶음
    assert check.split_groups(grouped(made.rows, {one, two}), made.dev)["state"] == "pass"
    got = check.split_groups(grouped(made.rows, {one, far}), made.dev)
    assert (got["state"], got["found"]) == ("fail", [one])                                             # train 과 validation 에 갈림
    assert check.split_groups(made.rows, [{**made.dev[0], "group": one}])["found"] == [one]            # train 과 test 에 갈림
    assert check.split_groups(made.rows, [{**made.dev[0], "repo": "fake-train/T5"}])["state"] == "fail"  # 그룹 번호를 잘못 매김


def test_own_group_never_enters_the_reference(made, monkeypatch):
    one, two = (f"{n:08x}" for n in (0, 60))  # 60 이 나중에 나왔고 저장소가 같음
    rows = grouped(made.rows, {one, two})
    b = check.Bench(rows, train.Once(kit.FakeEncoder()), train.read_config(made.conf))
    record, folds = train.make_record(rows, b.encoder, b.cfg["features"])
    got = check.own_group(b, record, train.recorded(rows), made.dev)
    assert (got["state"], got["found"]) == ("pass", []) and got["asked"] > 60
    assert check.own_group(b, record, train.recorded(rows), [{**made.dev[0], "group": one}])["found"] == [one]  # test 의 그룹이 참조에 있음
    real = train.taught_values

    def own_paper_only(rows, rec, fo, enc, f, hidden=None):
        """버그: 묶음을 가리지 않음. 달이 앞선 같은 그룹의 논문이 보임"""
        return real(rows, rec, [-1] * len(fo), enc, f, hidden)
    monkeypatch.setattr(train, "taught_values", own_paper_only)
    assert check.own_group(b, record, train.recorded(rows), made.dev)["found"] == [one]


def test_wrong_answers_come_from_the_same_domain():
    """다섯 도메인을 함께 가르칠 때 다른 도메인의 것이 틀린 답으로 섞이면, 문제가 가르치는 줄이나 test 와 달리 쉬워짐(R3 의 validation 이 13%포인트 부풀었음)"""
    rows = []
    for d in ("space", "bio"):
        for n in range(40):
            rows += [{"repo": f"{d}/{n}", "paper": f"{d}{n:03d}", "group": f"{d}{n:03d}", "fold": n % 5, "month": "2020-01", "domain": d, "purpose": f"{d} {n}", "kind": "package",
                      "candidate": f"{d}-tool{(n * 7 + k) % 40}", "label": 1, "label4": "used", "about": ""} for k in range(3)]
    asked = check.questions(rows, [1] * len(rows), rows)
    assert len(asked) == 80
    assert all(r["candidate"].startswith(r["domain"] + "-") for q, _ in asked for r in q)


def old_and_new():
    """2010년부터 해마다 새 이름이 나오고 옛 이름은 계속 많이 쓰임. 연구마다 그해의 새 이름 하나와, 앞 두 해의 이름 둘을 씀"""
    rng, rows = random.Random(0), []
    for n in range(1200):
        year = 2010 + n % 12
        used = [f"새것 {year}-{rng.randrange(60)}", *(f"새것 {year - back}-{rng.randrange(60)}" for back in (1, 2)), f"늘 쓰는 것 {n % 7}"]
        rows += [{"repo": f"fake/{n}", "paper": f"p{n:04d}", "group": f"p{n:04d}", "fold": n // 12 % 5, "month": f"{year}-06", "domain": "space", "purpose": f"글 {n}", "kind": "package",
                  "candidate": c, "label": 1, "label4": "used", "about": ""} for c in used]
    return rows


def test_wrong_answers_are_as_new_and_as_unrecorded_as_right_ones():
    """R4 의 validation 이 부푼 까닭(2026-12-24): 틀린 답이 모든 때에서 나와, 기록에 없다는 것만으로 정답이 드러났음"""
    rows = old_and_new()
    asked, new = check.questions(rows, [1] * len(rows), rows), check.unrecorded(rows)
    assert len(asked) > 1000
    for q, y in asked:
        now, year = model.month_number(q[0]["month"]), int(q[0]["month"][:4])
        # 앞뒤 9개월 안의 연구가 쓴 이름만: 그해, 앞 두 해의 것과 늘 쓰는 것. 나중에 나온 이름은 없음
        assert all(r["candidate"].startswith("늘") or year - 2 <= int(r["candidate"].split()[1].split("-")[0]) <= year for r in q)
        gone = [new("package", r["candidate"], r["fold"], now) for r in q]
        right = [g for g, t in zip(gone, y) if t]
        assert sum(gone) - sum(right) == round((20 - len(right)) * sum(right) / len(right))
    got = check.told_by_record(asked, rows)
    assert got["state"] == "pass" and abs(got["value"]) < 0.02 and got["right_answers"] > 0.05


def test_what_counts_as_unrecorded_is_what_the_features_see(made):
    """'기록에 없음'의 셈이 피처를 세는 코드(taught_values)의 빈칸과 한 칸도 다르지 않음"""
    b = check.Bench(made.rows, train.Once(kit.FakeEncoder()), train.read_config(made.conf))
    _, seen = b.tables(made.rows, None)
    new = check.unrecorded(made.rows)
    mine = [new(r["kind"], model.name_key(r["candidate"]), r["fold"], model.month_number(r["month"])) for q, _ in b.asked for r in q]
    assert mine == np.isnan(seen[:, 1]).tolist() and 0 < sum(mine) < len(mine)


def test_question_that_tells_the_answer_is_only_a_warning(go, monkeypatch):
    real = check.questions

    def telling(rows, y, pairs, seed=0):  # 틀린 답을 모두 누구나 쓰던 이름으로, 정답을 아무도 안 쓴 이름으로
        return [([{**r, "candidate": r["candidate"] + " 새것"} if t else r for r, t in zip(q, a)], a) for q, a in real(rows, y, pairs, seed)]
    monkeypatch.setattr(check, "questions", telling)
    code, by, report = go()
    got = by["validation_told_by_record"]
    assert code == 0 and got["state"] == "warn" and got["value"] > 0.5 and "validation_told_by_record" in report["warnings"]


def test_study_without_a_month_asks_nothing():
    rows = [{**r, "month": None} if r["paper"] == "p0000" else r for r in old_and_new()]
    assert "p0000" not in {q[0]["paper"] for q, _ in check.questions(rows, [1] * len(rows), rows)}


def test_same_purpose_in_another_group_is_found(made):
    """참조는 자기 그룹만 가림. 그룹과 묶음이 다른 논문의 글이 같으면 그 정답이 그대로 보임"""
    assert check.same_purpose_again(made.rows)["state"] == "pass"
    one, far = made.rows[0], next(r for r in made.rows if r["fold"] != made.rows[0]["fold"])
    rows = [{**r, "purpose": f" {one['purpose']}\n"} if r["paper"] == far["paper"] else r for r in made.rows]
    got = check.same_purpose_again(rows)
    assert (got["state"], got["found"]) == ("fail", sorted([one["paper"], far["paper"]]))
    assert check.same_purpose_again(grouped(rows, {one["paper"], far["paper"]}))["state"] == "pass"  # 한 그룹이면 참조에서 가려짐


def test_pack_without_groups_cannot_be_checked(go, made, monkeypatch, tmp_path):
    dev = [{k: v for k, v in e.items() if k != "group"} for e in made.dev]
    pack, sha = kit.write_pack(tmp_path / "old", rows=made.rows, dev=dev)
    code, _, report = go(data=pack, gate=kit.write_gate(tmp_path / "old.yaml", sha))
    assert code == 2 and "그룹" in report["reasons"][0]


def test_twin_purposes_are_listed_by_number_only(made):
    enc = kit.FakeEncoder()
    assert check.twins(made.rows, made.dev, enc, 0.98)["state"] == "pass"
    dev = [{**made.dev[0], "purpose": "의 ".join(["0 연구", "구름의"])}, made.dev[1]]  # 낱말이 같고 차례만 다름: 글은 다르고 뜻은 같음
    got = check.twins(made.rows, dev, enc, 0.98)
    assert got["state"] == "fail" and got["found"][0]["train_paper"] == made.rows[0]["paper"] and got["found"][0]["test_paper"] == "dev00000"


@pytest.mark.parametrize("months,row_month,want", [(["2020-01", "2023-12"], "2023-12", "pass"), (["2020-01", "2024-01"], "2023-12", "fail"), (["2020-01"], "2024-02", "fail")])
def test_everything_learned_or_looked_up_comes_first(months, row_month, want):
    record = model.Record([{("package", "a")}] * len(months), np.eye(len(months), 4), months)
    assert check.in_order([{"month": row_month}, {"month": None}], [{"month": "2024-01"}, {"month": "2025-01"}], record)["state"] == want


@pytest.mark.parametrize("purpose,name,want", [
    ("scikit-learn으로 나누고 싶음", "Scikit Learn", True), ("PyTorch 를 써서", "pytorch https://pypi.example/pytorch", True), ("U-Net처럼 표시", "u-net", True),
    ("분류하고 싶음", "pandas", False), ("scanpyx 로", "scanpy", False), ("별을 r 로 표시", "r", False)])
def test_answer_written_in_the_purpose(purpose, name, want):
    got = check.told([{"paper": "p", "purpose": purpose, "candidates": [{"text": name, "label4": "used"}, {"text": "나누고", "label4": "unknown"}]}])
    assert (got["state"], got["found"]) == (("fail", ["p"]) if want else ("pass", []))


# ---------- 누수: 피처와 전처리 ----------

def whole(bench, made):
    record, folds = train.make_record(made.rows, bench.encoder, bench.cfg["features"])
    data, _ = train.teach(made.rows, bench.encoder, bench.cfg)
    p = model.Predictor(data, bench.encoder)
    return record, folds, train.taught_values(bench.rows, record, folds, bench.encoder, bench.cfg["features"]), p, check.tables_of(p, made.dev)


@pytest.mark.parametrize("bug", ["own", "future"])
def test_feature_that_sees_itself_or_the_future(bench, made, monkeypatch, bug):
    record, folds, *_ = whole(bench, made)
    assert check.tampered(bench, record, folds)["state"] == "pass"
    real = train.taught_values

    def leaky(rows, rec, fo, enc, f, hidden=None):
        if bug == "own":
            return real(rows, rec, [-1] * len(fo), enc, f, hidden)
        keep, rec.when = rec.when, np.zeros_like(rec.when)
        try:
            return real(rows, rec, fo, enc, f, hidden)
        finally:
            rec.when = keep
    monkeypatch.setattr(train, "taught_values", leaky)
    assert check.tampered(bench, record, folds)["state"] == "fail"


def test_missing_that_tells_the_answer_is_a_warning(bench, made):
    _, _, v, p, seen = whole(bench, made)
    assert check.missing(bench, v, p, made.dev, seen, 0.15)["state"] == "pass"
    bad = v.copy()
    bad[bench.y == 0, 1] = np.nan
    got = check.missing(bench, bad, p, made.dev, seen, 0.15)
    assert got["state"] == "warn" and got["gaps"]["near20r"]["train"] < -0.8
    # test 쪽: 오답만 아무도 쓴 적 없는 이름
    dev = [{**e, "candidates": [c if c["label4"] == "used" else {**c, "text": c["text"] + " 새것"} for c in e["candidates"]]} for e in made.dev]
    assert check.missing(bench, v, p, dev, check.tables_of(p, dev), 0.15)["gaps"]["near20r"]["test"] == -1
    # 문제마다 비율이 같으면, 정답이 많은 문제에 결측이 많아도 새는 것이 아님
    mixed = [{"candidates": [{"label4": "used" if i < n else "unknown"} for i in range(20)]} for n in (10, 2)]
    x = [np.hstack([np.zeros((20, 1)), np.array([[float(gone)]] * 20), np.zeros((20, 1))]) for gone in (1, 0)]
    even = v.copy()
    even[:, 1] = 0
    assert check.missing(bench, even, p, mixed, [(r - p.mu) / p.sd for r in x], 0.15)["value"] == 0


def test_scaling_that_saw_the_test_set(bench, made):
    _, _, v, p, seen = whole(bench, made)
    assert check.scaling(bench, v, p, seen)["state"] == "pass"
    raw = np.vstack(seen) * p.sd + p.mu
    both = np.vstack([model.columns(bench.cfg["features"], train.blanked(v, bench.cfg["features"], 0.2, 0)), raw])
    p.mu = both.mean(0)  # train 과 test 를 합쳐 셈한 평균
    assert check.scaling(bench, v, p, [(r - p.mu) / p.sd for r in [raw]])["state"] == "fail"


def test_missing_filled_with_something_else(bench, made):
    _, _, v, p, _ = whole(bench, made)
    x = np.array([[0.5, 1.0, 0.0], [0.5, 1.0, 0.3]])  # 둘째 줄: 없다고 표시해 놓고 평균을 채움
    got = check.scaling(bench, v, p, [(x - p.mu) / p.sd])
    assert (got["state"], got["wrongly_filled"]) == ("fail", 1)


def test_shuffled_labels_match_a_blind_model_unless_the_answer_leaks(bench, monkeypatch):
    clean = check.shuffled(bench, 5, 0.05)
    assert clean["state"] == "pass" and len(clean["each"]) == 5 and clean["random"] == pytest.approx(0.15) and abs(clean["mean"]) < 0.05
    real = train.taught_values

    def sees_all(rows, rec, folds, enc, f, hidden=None):  # 자신의 기록까지 봄: validation 의 정답이 피처로 들어옴
        keep, rec.when = rec.when, np.zeros_like(rec.when)
        try:
            return real(rows, rec, [-1] * len(folds), enc, f, hidden)
        finally:
            rec.when = keep
    monkeypatch.setattr(train, "taught_values", sees_all)
    got = check.shuffled(bench, 5, 0.05)
    assert got["state"] == "fail" and got["interval"][0] > 0.4  # 문턱 0.05 를 훌쩍 넘음


# ---------- 학습과 서빙의 대조(결정 123) ----------

@pytest.fixture
def trees(made, tmp_path):
    """배포하는 분류기(LightGBM)의 작은 설정. 가짜 줄이 적어 잎의 최소 줄 수만 줄임"""
    cfg = yaml.safe_load((kit.JUDGE / "model_config.yaml").read_text(encoding="utf-8"))
    cfg["params"].update(trees=40, least=10)
    path = tmp_path / "trees.yaml"
    path.write_text(yaml.safe_dump(cfg, allow_unicode=True), encoding="utf-8")
    return Namespace(**{**vars(made), "conf": path})


def ready(made):
    """(문제들, 모델 파일을 읽은 서빙, 학습 줄의 피처 값, 기록의 묶음). 모델 파일은 지금 코드로 가르쳐 적은 것"""
    b = check.Bench(made.rows, train.Once(kit.FakeEncoder()), train.read_config(made.conf))
    record, folds = train.make_record(made.rows, b.encoder, b.cfg["features"])
    p = model.Predictor(train.teach(made.rows, b.encoder, b.cfg)[0], b.encoder)
    return b, p, train.taught_values(b.rows, record, folds, b.encoder, b.cfg["features"]), folds


def compared(made):
    """(점수의 대조, 피처 값의 대조)"""
    b, p, v, folds = ready(made)
    whole = p.record
    got = check.same_scores(b, v, p), check.same_values(b, v, p, folds)
    assert p.record is whole and got[0]["rows"] == len(b.rows) and got[1]["asked"] == check.SAMPLED and got[1]["rows"] > 500
    assert len(set(p.scores((model.columns(p.features, v) - p.mu) / p.sd).round(6))) > 20  # 다 같은 점수면 견준 것이 아님
    return got


def test_model_file_answers_as_it_was_trained(trees, made):
    for m in (trees, made):  # 나무와 로지스틱 회귀
        scores, values = compared(m)
        assert (scores["state"], values["state"]) == ("pass", "pass"), (scores, values)


def test_trees_cut_short_in_the_file_are_caught(trees, monkeypatch):
    """#404 의 버그: 나무의 경계와 평균을 float32 로 줄여 적음"""
    real = json.dumps

    def short(v):
        return [short(x) for x in v] if isinstance(v, list) else float(np.float32(v)) if isinstance(v, float) else v
    monkeypatch.setattr(model.json, "dumps", lambda d, **k: real({**d, **{n: {k: short(x) for k, x in d[n].items()} if n == "params" else short(d[n]) for n in ("mu", "sd", "params")}}
                                                                 if isinstance(d, dict) and "calc" in d else d, **k))
    assert compared(trees)[0]["state"] == "fail"


def test_missing_sent_down_the_other_branch_is_caught(trees, monkeypatch):
    real = model.score_trees
    monkeypatch.setattr(model, "score_trees", lambda x, p: real(x, {**p, "gone_left": 1 - p["gone_left"]}))
    assert compared(trees)[0]["state"] == "fail"


@pytest.mark.parametrize("bug", ["later", "no_kind"])
def test_serving_that_counts_another_way_is_caught(trees, monkeypatch, bug):
    """서빙만 '지금'을 한 달 늦게 보거나, 서빙만 후보의 종류를 넘기지 않음"""
    if bug == "later":
        real = model.Record.of
        monkeypatch.setattr(model.Record, "of", lambda s, v, n, k, visible=None, now=None: real(s, v, n, k, visible, s.now + 1 if now is None else now))
    else:
        real = model.Predictor.table
        monkeypatch.setattr(model.Predictor, "table", lambda s, purpose, names, kinds=None: real(s, purpose, names))
    scores, values = compared(trees)
    assert (scores["state"], values["state"]) == ("pass", "fail")


@pytest.mark.parametrize("times,plus", [(1.001, 0.0), (1.0, 0.001)])
@pytest.mark.parametrize("where", ["serving", "file"])
def test_wrong_scale_or_shift_is_caught(trees, monkeypatch, where, times, plus):
    """차례는 그대로이고 확신도만 틀어지는 버그: 서빙의 점수나 모델 파일의 잎 값에 틀린 배율, 틀린 절편이 들어감"""
    if where == "serving":
        real = model.Predictor.scores
        monkeypatch.setattr(model.Predictor, "scores", lambda s, x: real(s, x) * times + plus)
    else:
        real = model.model_bytes
        monkeypatch.setattr(model, "model_bytes", lambda learner, features, p, *a: real(learner, features, {**p, "value": p["value"] * times + plus / len(p["root"])}, *a))
    scores, values = compared(trees)
    assert (scores["state"], values["state"]) == ("fail", "pass") and scores["value"] > 1e-4


@pytest.mark.parametrize("bad", [np.nan, np.inf, -np.inf])
def test_serving_value_that_is_not_a_number_is_caught(made, monkeypatch, bad):
    """서빙이 센 칸 하나, 점수 하나만 NaN 이나 무한대"""
    table, score, calls = model.Predictor.table, model.Predictor.scores, []

    def one_bad(s, *a):
        out = table(s, *a)
        calls.append(1)
        if len(calls) == 5:
            out[-1, -1] = bad
        return out
    monkeypatch.setattr(model.Predictor, "table", one_bad)
    monkeypatch.setattr(model.Predictor, "scores", lambda s, x: np.append(score(s, x)[:-1], bad))
    for got in compared(made):
        assert got["state"] == "fail" and got["value"] == check.NOT_FINITE
        json.dumps(got, allow_nan=False)  # 보고서(checks.json)가 읽히지 않는 글이 되지 않게


def test_nan_on_both_sides_is_not_the_same(made, monkeypatch):
    b, p, v, folds = ready(made)
    real = model.columns

    def one_bad(features, values):
        out = real(features, values)
        out[0, -1] = np.nan
        return out
    monkeypatch.setattr(model, "columns", one_bad)
    got = check.same_values(b, v, p, folds)
    assert (got["state"], got["value"]) == ("fail", check.NOT_FINITE)


OTHERS = {"logreg": {"l2": 1.0}, "lda": {"shrink": 0.1}, "mlp": {"nets": 2, "hidden": 4, "epochs": 5, "batch": 64, "learning_rate": 0.01, "l2": 0.001}}


@pytest.mark.parametrize("learner", sorted(set(train.LEARNERS) - {"lgbm"}))
def test_broken_score_function_of_any_learner_is_caught(made, monkeypatch, tmp_path, learner):
    """나무가 아닌 분류기도 학습기 자신의 점수와 견줌. 서빙의 점수 함수만 망가뜨리면 떨어짐"""
    path = tmp_path / "other.yaml"
    path.write_text(yaml.safe_dump({**train.read_config(made.conf), "learner": learner, "params": OTHERS[learner]}, allow_unicode=True), encoding="utf-8")
    b, p, v, _ = ready(Namespace(**{**vars(made), "conf": path}))
    assert check.same_scores(b, v, p)["state"] == "pass"
    real = model.SCORES[learner]
    monkeypatch.setitem(model.SCORES, learner, lambda x, params: real(x, params) + 0.01)
    assert check.same_scores(b, v, p)["state"] == "fail"


@pytest.mark.parametrize("name", ["same_scores", "same_values"])
def test_serving_that_differs_makes_no_image(go, monkeypatch, name):
    real = getattr(check, name)
    monkeypatch.setattr(check, name, lambda *a: {**real(*a), "state": "fail"})
    code, checks, report = go()
    failed = [n for n, c in checks.items() if c["state"] == "fail"]
    assert code == 1 and failed == [{"same_scores": "serving_scores_as_trained", "same_values": "serving_features_as_trained"}[name]]
    assert failed[0] in report["reasons"][0] and not (go.out / "model.json").exists() and not (go.out / "card.json").exists()


# ---------- 문제 만들기와 과적합 ----------

def test_questions_come_from_train_and_never_mark_an_own_tool_wrong(bench, made):
    own = {}
    for r in made.rows:
        if r["label4"] == "used":
            own.setdefault(r["paper"], set()).add(r["candidate"])
    asks = [q[0]["paper"] for q, _ in bench.asked]
    assert len(set(asks)) == len(asks) >= 110 and set(asks) <= set(own)  # 120편. '기록에 없음'의 비율을 맞출 틀린 답이 모자라면 문제를 내지 않음
    for q, y in bench.asked:
        assert len({r["candidate"] for r in q}) == 20 and [r["candidate"] in own[r["paper"]] for r in q] == [t == 1 for t in y]
    assert check.chance([[1] * 5 + [0] * 15, [1] + [0] * 19]) == pytest.approx((0.25 + 0.15) / 2)
    assert check.recall([[3, 2, 1, 0], [0, 1, 2, 3]], [[1, 0, 0, 1], [1, 0, 0, 0]]) == [0.5, 0]


def test_validation_papers_teach_nothing(bench, monkeypatch):
    seen, real = [], train.fit_table
    monkeypatch.setattr(train, "fit_table", lambda v, y, cfg, asks: seen.append(len(y)) or real(v, y, cfg, asks))
    got = check.overfitting(bench, 0.1)
    assert seen == [96 * 12] * 10 and got["value"] == pytest.approx(got["train_recall"] - got["validation_recall"])  # 120편 가운데 24편을 뺌
    assert check.overfitting(bench, -1)["state"] == "warn"


# ---------- 학습 곡선의 판정 ----------

def curve(train_line, held_line, noise=0.002):
    """모양이 정해진 가짜 곡선. 자리마다 (train, validation). 씨앗마다 조금씩 흔들림"""
    rng = random.Random(0)
    return [{"fraction": f, "seed": s, "papers": 100 * f, "train_recall": t + rng.uniform(-noise, noise), "validation_recall": v + rng.uniform(-noise, noise)}
            for f, t, v in zip(SHAPE["fractions"], train_line, held_line, strict=True) for s in range(SHAPE["seeds"])]


@pytest.mark.parametrize("name,train_line,held_line,want", [
    ("둘 다 높고 붙어서 평평", (0.52, 0.50, 0.49, 0.49), (0.42, 0.45, 0.46, 0.46), "정상"),
    ("벌어진 채 평평", (0.95, 0.93, 0.92, 0.92), (0.38, 0.41, 0.42, 0.42), "과적합"),
    ("벌어진 채 꺾여 내려감", (0.80, 0.85, 0.90, 0.95), (0.40, 0.46, 0.45, 0.41), "과적합"),
    ("둘 다 낮고 붙음", (0.22, 0.21, 0.21, 0.21), (0.19, 0.20, 0.20, 0.20), "과소적합"),
    ("아직 오름", (0.80, 0.75, 0.70, 0.66), (0.25, 0.32, 0.38, 0.43), "데이터 부족"),
    ("붙어 있는데 validation 이 내려감", (0.45, 0.46, 0.46, 0.46), (0.40, 0.46, 0.46, 0.42), "판정 못 함"),
    ("차이가 문턱에 걸침", (0.56, 0.56, 0.56, 0.56), (0.46, 0.46, 0.46, 0.46), "판정 못 함"),
    ("높이가 문턱에 걸침", (0.32, 0.32, 0.32, 0.32), (0.315, 0.315, 0.315, 0.315), "판정 못 함"),
])
def test_shape_decides_the_verdict(name, train_line, held_line, want):
    got = check.verdict_of(curve(train_line, held_line), 0.167, SHAPE)
    assert got["verdict"] == want, (name, got)


def test_shaky_curve_is_not_judged():
    got = check.verdict_of(curve((0.5, 0.5, 0.5, 0.5), (0.45, 0.45, 0.45, 0.45), noise=0.06), 0.167, SHAPE)
    assert got["verdict"] == "판정 못 함" and got["rise_last_step"][1] < 0 < got["rise_last_step"][2]


def test_interval_by_hand():
    # 평균 3, 표준편차 √2.5, 다섯 개: 2.776 × √(2.5/5)
    assert check.interval([1, 2, 3, 4, 5]) == pytest.approx((3, 3 - 1.96293, 3 + 1.96293), abs=1e-4)


@pytest.mark.parametrize("change", [{"shuffles": 1}, {"missing_gap": 0}, {"모름": 1}, {"curve": {**SHAPE, "fractions": [0.5, 0.25, 1.0]}}, {"curve": {**SHAPE, "seeds": 2}}])
def test_wrong_limits_stop(tmp_path, change):
    path = tmp_path / "checks.yaml"
    path.write_text(yaml.safe_dump({**LIMITS, **change}, allow_unicode=True), encoding="utf-8")
    with pytest.raises(check.CheckError):
        check.read_limits(path)


def test_serving_does_not_need_the_check():
    assert "check" not in (kit.JUDGE / "Dockerfile").read_text(encoding="utf-8").split("AS final")[1]
