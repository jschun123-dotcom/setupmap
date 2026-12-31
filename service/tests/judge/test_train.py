"""학습(FR-110·111·117): 끝 코드, 카드, 다시 학습해도 같은 모델"""
import json
import os
import subprocess
import sys
from argparse import Namespace
from pathlib import Path

import judgekit as kit
import numpy as np
import pytest
import train
from app import model


def again(trained, tmp_path, **change):
    a = Namespace(**{**vars(trained.args), "out": str(tmp_path / "out"), **change})
    return train.run(a, kit.FakeEncoder()), json.loads((tmp_path / "out" / "stage.json").read_text(encoding="utf-8"))


def test_card_records_everything(trained):
    assert trained.code == 0
    card = json.loads((trained.out / "card.json").read_text(encoding="utf-8"))
    stage = json.loads((trained.out / "stage.json").read_text(encoding="utf-8"))
    assert (stage["stage_reached"], stage["exit_code"], stage["cells"]) == ("train", 0, {"leak": "pass"})
    assert card["data_hash"][:8] == trained.pack.name and card["leak_overlap"] == 0 and card["git_sha"] == "abc"
    assert card["model_sha256"].startswith(card["model_version"])
    assert len(card["source_commit"]) == 40 and card["lib_versions"]["numpy"] == np.__version__
    assert card["params"]["features"] == kit.NINE and card["params"]["learner"] == "logreg" and card["seed"] == 0 and card["train_seconds"] >= 0
    # fit_alt 는 빠지고 used 48, 음성 48
    assert (card["metrics"]["positives"], card["metrics"]["negatives"]) == (48, 48)
    p, _ = model.load(trained.out, kit.FakeEncoder())
    assert len(card["examples"]) == 5
    for e in card["examples"]:
        assert p.confidence(e["purpose"], [e["candidate"]["name"]], [e["candidate"]["kind"]])[0] == pytest.approx(e["confidence"], abs=1e-9)


def test_same_data_same_model(trained, tmp_path):
    assert again(trained, tmp_path)[0] == 0
    assert (tmp_path / "out" / "model.json").read_bytes() == (trained.out / "model.json").read_bytes()


def test_leak_stops_before_training(trained, tmp_path):
    rows = kit.train_rows()
    rows[0]["repo"] = "fake-eval/a"
    pack, _ = kit.write_pack(tmp_path / "data", rows=rows)
    code, stage = again(trained, tmp_path, data=str(pack))
    assert (code, stage["exit_code"], stage["leak_overlap"], stage["cells"]["leak"]) == (1, 1, 1, "fail")
    assert not (tmp_path / "out" / "model.json").exists()


def test_not_ready_or_broken_is_held_not_failed(trained, tmp_path):
    pack, _ = kit.write_pack(tmp_path / "data", src=kit.sources(final_test=kit.source()))
    code, stage = again(trained, tmp_path, data=str(pack))
    assert (code, stage["cells"]["leak"]) == (2, "not_measured")
    bad = tmp_path / "bad.yaml"
    kit.write_config(bad, learner="other")
    code, stage = again(trained, tmp_path, config=str(bad))
    assert code == 2 and stage["reasons"] and not (tmp_path / "out" / "model.json").exists()
    assert again(trained, tmp_path, gate=str(tmp_path / "none"))[0] == 2


def test_failure_removes_old_model(trained, tmp_path):
    assert again(trained, tmp_path)[0] == 0
    assert again(trained, tmp_path, data=str(tmp_path / "none"))[0] == 2
    assert not (tmp_path / "out" / "model.json").exists()


def test_command_without_data_exits_2(trained, tmp_path):
    p = subprocess.run([sys.executable, str(kit.JUDGE / "train.py"), "--data", str(tmp_path / "none"), "--gate", str(trained.gate),
                        "--out", str(tmp_path / "out")], capture_output=True)
    assert p.returncode == 2 and (tmp_path / "out" / "stage.json").exists()


MLP = {"nets": 3, "hidden": 16, "epochs": 30, "batch": 64, "learning_rate": 0.005, "l2": 0.001}


def test_network_learns_what_a_straight_line_cannot():
    """두 값의 부호가 같으면 1: 로지스틱 회귀로는 못 가름(반반). 씨앗이 같으면 숫자까지 같음"""
    rng = np.random.default_rng(0)
    x = rng.standard_normal((2000, 2))
    y = (x[:, 0] * x[:, 1] > 0).astype(int)
    cfg = {**MLP, "seed": 0}
    p, mu, sd, info = train.fit(x[:1500], y[:1500], cfg)
    z = model.forward((x[1500:] - mu) / sd, p)[1]
    assert ((z > 0) == y[1500:]).mean() > 0.9 and info["loss_last"] < info["loss_first"]
    again, other = train.fit(x[:1500], y[:1500], cfg)[0], train.fit(x[:1500], y[:1500], {**cfg, "seed": 1})[0]
    assert all((again[k] == p[k]).all() for k in p) and (other["w1"] != p["w1"]).any()


def test_mlflow_run_opened_even_when_training_fails(trained, tmp_path, monkeypatch):
    monkeypatch.setenv("MLFLOW_ALLOW_FILE_STORE", "true")
    uri = (tmp_path / "mlruns").as_uri()
    monkeypatch.setenv("FOGMAP_MLFLOW_URI", uri)
    from mlflow import MlflowClient
    code, stage = again(trained, tmp_path)
    run = MlflowClient(uri).get_run(stage["mlflow_run_id"])
    assert code == 0 and run.info.status == "FINISHED" and run.data.params["features"] == ",".join(kit.NINE) and run.data.params["l2"] == "1.0"
    assert {f.path for f in MlflowClient(uri).list_artifacts(run.info.run_id)} == {"model.json", "card.json"}
    code, stage = again(trained, tmp_path, data=str(tmp_path / "none"))
    assert code == 2 and MlflowClient(uri).get_run(stage["mlflow_run_id"]).info.status == "FAILED"


def test_unreachable_mlflow_is_held(trained, tmp_path, monkeypatch):
    monkeypatch.setenv("FOGMAP_MLFLOW_URI", "http://127.0.0.1:9")
    monkeypatch.setenv("MLFLOW_HTTP_REQUEST_MAX_RETRIES", "0")
    code, stage = again(trained, tmp_path)
    assert code == 2 and not (tmp_path / "out" / "model.json").exists() and "127.0.0.1" not in str(stage)


def test_training_and_serving_see_the_same_candidate_text(trained, tmp_path):
    """학습 자료의 후보에는 주소가 붙어 있고 서비스는 이름만 보냄. 임베딩에 들어가는 글이 같아야 함(#279)"""
    from app import model
    seen = []

    class Recorder(kit.FakeEncoder):
        def encode(self, texts):
            seen.append(set(texts))
            return super().encode(texts)
    rows = [dict(r, candidate=f"{r['candidate']}  https://pypi.example/project/x{i}") for i, r in enumerate(kit.train_rows())]
    pack, dev_sha = kit.write_pack(tmp_path / "data", rows=rows)
    gate = kit.write_gate(tmp_path / "gate.yaml", dev_sha)
    a = train.parse(["--data", str(pack), "--out", str(tmp_path / "out"), "--gate", str(gate), "--config", str(kit.write_config(tmp_path / "c.yaml"))])
    assert train.run(a, Recorder()) == 0
    names = {r["candidate"] for r in kit.train_rows() if r["label4"] != "fit_alt"}
    every = set().union(*seen)
    assert names <= every and not any("http" in t for t in every)
    p, _ = model.load(tmp_path / "out", Recorder())
    seen.clear()
    r = kit.train_rows()[0]
    p.confidence(r["purpose"], [r["candidate"]])
    assert seen == [{r["purpose"], r["candidate"]}] and seen[0] <= every


def test_address_does_not_change_the_score(loader):
    p, _ = loader()
    a, b = p.confidence("구름의 연구", ["Attrs 도구", "Attrs https://pypi.example/project/attrs 도구"])
    assert a == b


# ---------- 설정 하나로 고르기 ----------

ELEVEN = [*kit.NINE, "users_mean", "users_max"]
TREES = {"trees": 30, "learning_rate": 0.1, "leaves": 4, "least": 5, "l2": 1.0, "share": 0.8}
THREE = "하늘 {}을 보는 사람임\n사진에서 별을 가려내 분류하고 싶음\n종류별 목록을 받고 싶음"


def rich_rows():
    """세 줄 목적과 공개 설명이 든 학습 줄. 아홉 피처가 모두 값을 가짐"""
    rows = kit.train_rows()
    for i, r in enumerate(rows):
        r.update(purpose=THREE.format(r["purpose"]), about="image classification catalog" if r["label"] else "audio player" if i % 2 else "")
        if r["label"]:
            r["candidate"] = f"구름 재료{i // 3 % 4 % 3}"  # 여러 달의 연구가 같은 것을 씀
    return rows


def taught(features, learner="logreg", params=None, rows=None):
    data, info = train.teach(rows or rich_rows(), kit.FakeEncoder(), {"learner": learner, "features": features, "seed": 0, "blank": 0.2, "params": params or {"l2": 1.0}})
    return model.Predictor(data, kit.FakeEncoder()), info


@pytest.mark.parametrize("features", [["name"], ["name", "near20r"], kit.NINE])
def test_the_list_in_the_settings_decides_what_the_model_sees(features):
    p, info = taught(features)
    assert p.features == features and {k for k in info if k.startswith("missing_")} == {f"missing_{f}" for f in features}
    # 이름 유사도 하나면 한 칸. 기록에서 오는 셋은 표시 칸 하나를 나눠 쓰고, 나머지는 피처마다 표시 칸 하나
    assert len(p.mu) == {1: 1, 2: 3, 9: 1 + (3 + 1) + 5 * 2}[len(features)]
    assert p.confidence(THREE.format("구름의"), ["구름 재료0", "바다 재료1"], ["package"] * 2) != [0.5, 0.5]
    assert (len(p.record.tags) > 0, len(p.record.about) > 0) == (len(features) == 9,) * 2  # 쓰지 않는 것은 모델 파일에 싣지 않음


@pytest.mark.parametrize("learner,params", [("logreg", {"l2": 1.0}), ("lgbm", TREES)])
def test_training_and_serving_count_the_same_values(monkeypatch, learner, params):
    """가르칠 때 센 표와, 같은 연구들만 보이게 하고 서빙이 센 표가 같음"""
    rows = [r for r, _ in train.learned(rich_rows())]
    enc = kit.FakeEncoder()
    record, folds = train.make_record(rich_rows(), enc, ELEVEN)
    want = train.taught_values(rows, record, folds, enc, ELEVEN)
    p, _ = taught(ELEVEN, learner, params)
    assert all(np.isfinite(want[:, j]).any() for j in range(11))
    ours = model.Record.profile
    for i in (0, 20, 70, 95):
        r, kept = rows[i], model.Record.of
        now = model.month_number(r["month"])
        seen = [j for j, f in enumerate(folds) if f != r["fold"] and record.when[j] < now]
        with monkeypatch.context() as m:
            m.setattr(model.Record, "of", lambda s, v, n, k, visible=None, at=None: kept(s, v, n, k, seen, now))
            m.setattr(model.Record, "profile", lambda s, v, k, visible=None: ours(s, v, k, seen))
            got = p.table(r["purpose"], [r["candidate"]], [r["kind"]])[0]
        assert got == pytest.approx((model.columns(ELEVEN, want[[i]])[0] - p.mu) / p.sd, abs=1e-4)


@pytest.mark.parametrize("shrink", [0.0, 0.3])
def test_lda_points_along_the_difference_of_the_two_sides(shrink):
    """계수 = 섞은 흩어짐의 역행렬 × 평균의 차이. 두 평균의 가운데가 확신 0.5"""
    rng = np.random.default_rng(0)
    y = (np.arange(500) % 5 == 0).astype(float)
    x = np.hstack([rng.standard_normal((500, 2)) @ [[1, 0.5], [0, 1]] + y[:, None] * [1.0, -0.5], np.zeros((500, 1))])  # 셋째 칸은 늘 같음
    p, info = train.fit_lda(x, y, {"shrink": shrink})
    one, two = x[y == 1], x[y == 0]
    s = sum(len(v) / 500 * ((1 - shrink) * np.cov(v.T, bias=True) + shrink * np.trace(np.cov(v.T, bias=True)) / 3 * np.eye(3)) for v in (one, two))
    assert s @ p["w"] == pytest.approx(one.mean(0) - two.mean(0), abs=1e-9) and abs(p["w"][2]) < 1e-9
    assert (one.mean(0) + two.mean(0)) / 2 @ p["w"] + p["b"] == pytest.approx(0) and info["loss_last"] < info["loss_first"]


def test_a_description_missing_in_some_rows_is_still_used():
    rows = rich_rows()
    for r in rows[::2]:
        r["about"] = ""
    keys = {("package", model.name_key(r["candidate"])) for r in rows if r["about"]}
    assert keys and set(train.make_record(rows, kit.FakeEncoder(), ["desc"])[0].about) == keys


def test_classifier_is_swapped_by_the_settings_only():
    p, info = taught(["name", "near20r"], "mlp", MLP)
    q, _ = taught(["name", "near20r"])
    assert (p.learner, q.learner, len(p.params["nets"])) == ("mlp", "logreg", 3) and info["loss_last"] < info["loss_first"]
    ask = "구름의 연구", ["구름 재료0", "바다 재료1"], ["package"] * 2
    assert p.confidence(*ask)[0] > p.confidence(*ask)[1] and p.confidence(*ask) != q.confidence(*ask)
    r, _ = taught(["name", "near20r"], "lda", {"shrink": 0.0})
    assert r.learner == "lda" and r.confidence(*ask)[0] > r.confidence(*ask)[1]
    assert set(train.LEARNERS) == set(model.SCORES)  # 배우는 셈과 점수 내는 셈은 늘 짝


def test_logistic_regression_finds_the_lowest_point():
    """기울기가 0. 무게 준 손실의 합 + l2/2 × 계수 제곱합"""
    rng = np.random.default_rng(0)
    x = rng.standard_normal((400, 3))
    y = (x @ [2, -1, 0] + rng.standard_normal(400) > 1).astype(float)
    p, info = train.fit_logreg(x, y, {"l2": 3.0})
    w = np.where(y == 1, 200 / y.sum(), 200 / (400 - y.sum()))
    left = w * (1 / (1 + np.exp(-(x @ p["w"] + p["b"]))) - y)
    assert np.abs(x.T @ left + 3.0 * p["w"]).max() < 1e-5 and abs(left.sum()) < 1e-5
    assert p["w"][0] > 1 > 0 > p["w"][1] and info["loss_last"] < info["loss_first"] == pytest.approx(np.log(2))
    # 완전히 갈라지는 자료에서도 멈춤
    assert np.isfinite(train.fit_logreg(x[:, :1], (x[:, 0] > 0).astype(float), {"l2": 1.0})[0]["w"]).all()


def test_trees_read_as_numbers_give_the_library_scores(monkeypatch):
    """서빙은 LightGBM 없이 나무를 숫자로 읽음. 결측이 든 줄까지 라이브러리와 차례가 같고, 확신도로 맞춘 것은 곱하기와 더하기뿐"""
    import lightgbm
    rng, kept = np.random.default_rng(0), {}
    v = rng.standard_normal((1200, 4))
    v[rng.random(1200) < 0.3, 1:3] = np.nan  # 기록에서 온 두 칸은 함께 없음
    v[rng.random(1200) < 0.3, 3] = np.nan
    y = (np.nan_to_num(v[:, 0]) + np.nan_to_num(v[:, 1], nan=-1) * np.nan_to_num(v[:, 3], nan=2) + rng.standard_normal(1200) > 1).astype(int)
    real = lightgbm.train
    monkeypatch.setattr(lightgbm, "train", lambda *a, **k: kept.setdefault("booster", real(*a, **k)))
    cfg = {"learner": "lgbm", "features": ["name", "near20r", "users_max", "desc"], "seed": 0, "blank": 0.0, "params": TREES}
    p, mu, sd, info = train.fit_table(v, y, cfg, [(i // 20, "task") for i in range(1200)])
    x = (model.columns(cfg["features"], v) - mu) / sd
    got, want = model.score_trees(x, p), kept["booster"].predict(v)
    slope, shift = np.polyfit(want, got, 1)
    assert slope > 0 and got == pytest.approx(slope * want + shift, abs=1e-9) and len(set(want.round(6))) > 100
    assert max(np.abs(p["cut"])) <= 1e30
    assert [model.score_trees(r, p) for r in x[:50]] == got[:50].tolist()  # 한 줄씩 세어도 함께 세어도 같음
    # 확신도: 쓴 것과 안 쓴 것의 무게를 같게 본 0~1. 다른 분류기의 확신도와 뜻이 같음
    w = np.where(y == 1, 1 / y.sum(), 1 / (1200 - y.sum()))
    assert (w * (1 / (1 + np.exp(-got)))).sum() / 2 == pytest.approx(0.5, abs=0.001) and info["loss_last"] < info["loss_first"]


@pytest.mark.parametrize("seed", range(6))
def test_serving_trees_equal_lightgbm_on_random_input(seed):
    """서빙의 셈(score_trees)과 LightGBM 의 predict 가 같은 값. 배운 적 없는 무작위 입력, 결측의 모양과 나무의 크기를 바꿔 가며"""
    import lightgbm
    rng = np.random.default_rng(seed)

    def draw(n, wide):
        v = rng.standard_normal((n, 11)) * wide
        v[:, 2:4] = rng.integers(0, 2, (n, 2))  # 일치는 0 아니면 1
        v[:, 6] = rng.integers(0, 6, n) / 5 + rng.integers(0, 2, n) * 1e-9  # 사용 빈도처럼 거의 같은 두 값이 되풀이됨
        v[:, 7] = -rng.integers(0, 4, n) / 3  # 요즘 사용처럼 0 과 음수
        v[np.ix_(rng.random(n) < 0.3, [ELEVEN.index(f) for f in model.FROM_RECORD])] = np.nan
        for j in (2, 3, 4, 5, 8):
            v[rng.random(n) < 0.3, j] = np.nan
        return v
    v = draw(1500, 1)
    if seed % 2:  # 배울 때는 결측이 없던 칸
        v[:, 4] = np.nan_to_num(v[:, 4])
    y = (v[:, 0] + np.nan_to_num(v[:, 1], nan=-1) + np.nan_to_num(v[:, 10]) * np.nan_to_num(v[:, 8], nan=1) + 2 * (v[:, 7] < 0) + 2 * (np.nan_to_num(v[:, 6]) * 5 % 1 > 1e-10) + rng.standard_normal(1500) > 1).astype(int)
    booster = lightgbm.train({**train.LIGHTGBM, "num_leaves": (4, 8, 31)[seed % 3], "min_data_in_leaf": 5, "seed": seed, "num_threads": 1},
                             lightgbm.Dataset(v, y, group=[20] * 75), num_boost_round=40)
    x = model.columns(ELEVEN, v)
    mu, sd = x.mean(0), np.where(x.std(0) < 1e-3, 1.0, x.std(0))
    p = {k: np.array(a, dtype=np.float64) for k, a in train.flat_trees(booster.dump_model()["tree_info"], ELEVEN, mu, sd).items()}
    ask = np.vstack([draw(2000, 1), draw(500, 5), np.where(np.arange(11) == 0, 0.5, np.nan)[None]])  # 끝 줄은 이름 말고 모두 모름
    want, z = booster.predict(ask), (model.columns(ELEVEN, ask) - mu) / sd
    assert len(set(want.round(9))) > 500 and model.score_trees(z, p) == pytest.approx(want, abs=1e-12)
    # 실제 서빙처럼 모델 파일에 적었다 읽은 것으로도. 값이 정확히 0 인 칸과 아주 가까운 두 값이 경계에서 뒤집히지 않아야 함
    record = model.Record([{("package", "a")}], np.eye(1, 384), ["2020-01"])
    kept = model.Predictor(model.model_bytes("lgbm", ELEVEN, p, mu, sd, "fake", record), kit.FakeEncoder())
    assert kept.scores((model.columns(ELEVEN, ask) - kept.mu) / kept.sd) == pytest.approx(want, abs=1e-12)


def test_last_digits_of_the_solver_do_not_change_the_model_file(monkeypatch):
    """로지스틱 회귀의 끝자리는 스레드 수에 따라 다름. 그래도 같은 자료면 모델 파일이 바이트까지 같아야 함"""
    cfg, real = {"learner": "lgbm", "features": ELEVEN, "seed": 0, "blank": 0.2, "params": TREES}, train.fit_logreg
    one = train.teach(rich_rows(), kit.FakeEncoder(), cfg)[0]

    def shaken(*a):
        line, info = real(*a)
        return {"w": line["w"] * (1 + 1e-13), "b": line["b"] + 1e-13}, info
    monkeypatch.setattr(train, "fit_logreg", shaken)
    assert train.teach(rich_rows(), kit.FakeEncoder(), cfg)[0] == one


def test_order_learner_needs_to_know_the_questions():
    """질문(논문과 종류)끼리 묶어 배움. 줄의 자리가 섞여 있어도 같은 묶음"""
    rng = np.random.default_rng(0)
    v, asks = rng.standard_normal((400, 1)), [(i % 20, "task") for i in range(400)]
    y, cfg = (v[:, 0] + rng.standard_normal(400) > 0.5).astype(int), {"learner": "lgbm", "features": ["name"], "seed": 0, "blank": 0.0, "params": {**TREES, "share": 1.0}}
    with pytest.raises(train.TrainError, match="질문"):
        train.fit_table(v, y, cfg)
    sorted_ = np.argsort([a for a, _ in asks], kind="stable")
    one, two = train.fit_table(v, y, cfg, asks)[0], train.fit_table(v[sorted_], y[sorted_], cfg, [asks[i] for i in sorted_])[0]
    assert one["cut"] == pytest.approx(two["cut"]) and one["value"] == pytest.approx(two["value"])
    with pytest.raises(train.TrainError, match="가르지 못함"):
        train.fit_table(v[:, :1] * 0, y, cfg, asks)


def test_missing_openmp_is_borrowed_once(monkeypatch, tmp_path):
    """학습 이미지에는 libgomp 가 없음. scikit-learn 의 것을 이어 주고 한 번만 다시 띄움"""
    import ctypes
    from types import SimpleNamespace
    ran, links = [], []

    def absent(name):
        raise OSError(name)
    file = SimpleNamespace(name="libgomp-e985bcbb.so.1.0.0", locate=lambda: tmp_path / "libgomp-e985bcbb.so.1.0.0")
    monkeypatch.setattr(train.sys, "platform", "linux")
    monkeypatch.setattr(ctypes, "CDLL", absent)
    monkeypatch.setattr(train.metadata, "distributions", lambda name: [SimpleNamespace(files=[SimpleNamespace(name="RECORD"), file])])
    monkeypatch.setattr(train.os, "symlink", lambda a, b: links.append((a, b)))
    monkeypatch.setattr(train.os, "execve", lambda *a: ran.append(a))
    monkeypatch.delenv("FOGMAP_OPENMP", raising=False)
    train.with_openmp()
    (_, argv, env), = ran
    (source, target), = links
    assert source == file.locate() and Path(target).name == "libgomp.so.1" and env["LD_LIBRARY_PATH"].split(os.pathsep)[0] == str(Path(target).parent)
    assert argv[1:] == sys.argv
    monkeypatch.setenv("FOGMAP_OPENMP", env["FOGMAP_OPENMP"])
    train.with_openmp()
    assert len(ran) == 1


@pytest.mark.skipif(sys.platform != "linux", reason="학습 이미지는 리눅스")
def test_borrowed_openmp_really_teaches(tmp_path):
    """시스템에 libgomp 가 있어도 없는 것처럼 꾸며, 학습 이미지에서와 같은 길로 다시 띄우고 LightGBM 이 이어 준 파일로 배우는지 봄.
    시험 이미지에는 libgomp1 을 깔았으므로 이 길이 깨진 것은 여기서만 드러남"""
    probe = tmp_path / "probe.py"
    probe.write_text("""
import ctypes, os, sys
real = ctypes.CDLL
def absent(name, *a, **k):
    if name == "libgomp.so.1":
        raise OSError(name)
    return real(name, *a, **k)
ctypes.CDLL = absent
import train
train.with_openmp()
ctypes.CDLL = real
import lightgbm, numpy as np
x = np.random.default_rng(0).standard_normal((200, 2))
data = lightgbm.Dataset(x, (x[:, 0] > 0).astype(int), group=[20] * 10)
print(lightgbm.train({**train.LIGHTGBM, "min_data_in_leaf": 5}, data, num_boost_round=3).num_trees())
print(os.environ["FOGMAP_OPENMP"])
print(*sorted({line.split()[-1] for line in open("/proc/self/maps") if "libgomp" in line}))
""", encoding="utf-8")
    env = {k: v for k, v in os.environ.items() if k not in ("FOGMAP_OPENMP", "LD_LIBRARY_PATH")}
    p = subprocess.run([sys.executable, str(probe)], capture_output=True, text=True, env={**env, "PYTHONPATH": str(kit.JUDGE)}, timeout=120)
    assert p.returncode == 0, p.stderr[-2000:]
    trees, folder, loaded = p.stdout.splitlines()
    assert trees == "3" and Path(folder, "libgomp.so.1").is_symlink()
    assert str(Path(folder, "libgomp.so.1").resolve()) in loaded.split()


def test_committed_settings_are_this_release(tmp_path):
    """R4 재도전(판 0.1.7): 피처 아홉(결정 081)과 쓴 연구 프로필 유사도 두 칸, LightGBM. 비우면 학습하지 않음"""
    c = train.read_config(kit.JUDGE / "model_config.yaml")
    assert (c["features"], c["learner"], c["seed"], c["blank"]) == (ELEVEN, "lgbm", 0, 0.2)
    assert c["params"] == {"trees": 400, "learning_rate": 0.0317, "leaves": 4, "least": 200, "l2": 3.05, "share": 0.8}
    with pytest.raises(train.TrainError, match="Q64"):
        train.read_config(kit.write_config(tmp_path / "c.yaml", features=None))


@pytest.mark.parametrize("change", [{"features": ["name", "name"]}, {"features": ["모름"]}, {"features": "name"}, {"seed": -1}, {"blank": 1.0},
                                    {"l2": 0}, {"learner": "mlp"}, {"learner": "lda"}, {"learner": "lgbm"}])
def test_wrong_settings_stop(tmp_path, change):
    with pytest.raises(train.TrainError):
        train.read_config(kit.write_config(tmp_path / "c.yaml", **change))


@pytest.mark.parametrize("shrink,ok", [(0.0, True), (1, True), (-0.1, False), (1.1, False)])
def test_lda_settings(tmp_path, shrink, ok):
    path = tmp_path / "c.yaml"
    path.write_text(kit.write_config(path, learner="lda").read_text(encoding="utf-8").replace("l2: 1.0", f"shrink: {shrink}"), encoding="utf-8")
    if ok:
        assert train.read_config(path)["params"] == {"shrink": shrink}
    else:
        with pytest.raises(train.TrainError):
            train.read_config(path)


def test_pack_without_descriptions_teaches_two_features_but_not_nine():
    rows = [{k: v for k, v in r.items() if k != "about"} for r in kit.train_rows()]
    assert taught(["name", "near20r"], rows=rows)[0].features == ["name", "near20r"]
    with pytest.raises(train.TrainError, match="about"):
        taught(kit.NINE, rows=rows)


# ---------- 피처마다 ----------

def record(n=30, months=None):
    """가까운 차례가 정해진 기록: i 번째 연구는 물음과 (n - i)/n 만큼 닮음. 짝수 번째만 '도구 A'를 씀"""
    c = np.array([(n - i) / n for i in range(n)])
    v = np.zeros((n, 384), dtype=np.float32)
    v[:, 0], v[:, 1] = c, np.sqrt(1 - c ** 2)
    used = [{("package", "도구 a"), ("package", "늘 씀")} if i % 2 == 0 else {("package", "늘 씀")} for i in range(n)]
    return model.Record(used, v, months or [f"2020-{1 + i % 12:02}" for i in range(n)])


ASK = np.eye(1, 384, dtype=np.float32)[0]


def test_near_share_weights_the_closest_twenty():
    got = record().of(ASK, ["도구 A https://x.example/a", "늘 씀", "처음 보는 것"], ["package"] * 3)
    want = sum(1 / r for r in range(1, 21, 2)) / sum(1 / r for r in range(1, 21))
    assert got[0, 0] == pytest.approx(want) and got[1, 0] == 1 and np.isnan(got[2]).all()
    assert np.isnan(record().of(ASK, ["늘 씀"] * 2, ["method", None])).all()  # 종류가 다르거나 없으면 기록 없음


def test_count_and_recency():
    months = ["2020-01"] * 29 + ["2021-06"]
    got = record(months=months).of(ASK, ["도구 a", "늘 씀"], ["package"] * 2)
    # '지금'은 기록의 마지막 달 다음(2021-07). 도구 a 는 15곳이 썼고 마지막이 18달 앞, 늘 씀은 30곳이고 한 달 앞
    assert got[:, 1] == pytest.approx(np.log1p([15, 30])) and got[:, 2] == pytest.approx(-np.log1p([18, 1]))


def test_profile_of_the_studies_that_used_it():
    """평균과의 코사인은 (가까움의 평균) / (평균 벡터의 길이). 가장 가까운 것은 최댓값. 보이는 연구만"""
    r = record()
    got = r.profile(ASK, [("package", "도구 a"), ("method", "도구 a"), ("package", "없는 것")])
    mine = r.vectors[::2].mean(0)
    assert got[0].tolist() == pytest.approx([float(mine @ ASK / np.linalg.norm(mine)), 1.0]) and np.isnan(got[1:]).all()
    assert r.profile(ASK, [("package", "도구 a")], [3, 4, 5, 6])[0, 1] == pytest.approx(26 / 30) and np.isnan(r.profile(ASK, [("package", "도구 a")], [1, 3])).all()


def test_nine_features_equal_the_research_code():
    """조사에서 견준 코드(feat/judge-curve)가 지어낸 연구 60편에서 낸 값과 한 칸씩 견줌. 기대값은 그 코드로 만들어 둔 파일"""
    d = json.loads((kit.JUDGE.parent / "tests" / "judge" / "nine_expected.json").read_text(encoding="utf-8"))

    class Enc(kit.FakeEncoder):
        def encode(self, texts):
            out = np.stack([np.random.default_rng(sum(map(ord, t)) * 7 + len(t)).standard_normal(384) for t in texts]).astype(np.float32)
            return out / np.linalg.norm(out, axis=1, keepdims=True)
    rows = [{"repo": f"fake/{r['paper']}", "paper": r["paper"], "group": r["paper"], "purpose": s["text"], "month": s["month"], "fold": s["fold"], "domain": "space", "kind": r["kind"],
             "candidate": r["candidate"], "about": d["about"].get(f"{r['kind']}|{r['candidate'].lower()}", ""), "sure": 1,
             **({"label": 1, "label4": "used"} if r["candidate"].lower() in s["used"][r["kind"]] else {"label": 0, "label4": "unknown"})}
            for r in d["rows"] for s in [d["studies"][r["paper"]]]]
    assert d["features"] == kit.NINE
    record, folds = train.make_record(rows, Enc(), kit.NINE)
    got = train.taught_values(rows, record, folds, Enc(), kit.NINE)
    want = np.array([[np.nan if x is None else x for x in r["want"]] for r in d["rows"]])
    for j, f in enumerate(kit.NINE):
        assert (np.isnan(got[:, j]) == np.isnan(want[:, j])).all(), f
        assert np.nanmax(np.abs(got[:, j] - want[:, j])) < 1e-5 and len(set(want[~np.isnan(want[:, j]), j])) > 1, f


def test_use_in_the_field_is_guessed_from_the_nearest_twenty():
    """가까운 스무 곳: 우주 열다섯, 생명과학 다섯. 도메인마다 쓴 수를 그 비율로 더함"""
    r = record(60, ["2020-01"] * 59 + ["2021-06"])
    used = [frozenset({("package", "늘")} | ({("package", "a")} if i in (0, 1, 15, 16, 17, 59) else set()) | ({("package", "먼 것")} if i == 59 else set())) for i in range(60)]
    r = model.Record(used, r.vectors, r.months, domains=["space"] * 15 + ["bio"] * 5 + ["traffic"] * 40)
    got = r.of(ASK, ["a", "먼 것"], ["package"] * 2)
    assert got[0, 1] == pytest.approx(np.log1p(2 * 0.75 + 3 * 0.25)) and got[0, 2] == pytest.approx(-np.log1p(18))  # 교통의 최근 사용은 보지 않음
    assert got[1].tolist() == pytest.approx([0, 0, -np.log1p(1)])  # 다른 도메인에서만 씀: 이 분야에서는 0, 때는 전체에서


def test_each_name_gets_its_own_value_in_the_order_asked():
    r, names, kinds = record(), ["도구 a", "늘 씀"], ["package"] * 2
    share, count, recent = r.of(ASK, names, kinds).T
    got = model.values(["recent", "name", "popular", "near20r"], r, {"목적": ASK, "도구 a": ASK, "늘 씀": np.roll(ASK, 1)}, "목적", names, kinds)
    assert len({*share, *count, *recent}) == 6 and got.T.tolist() == [recent.tolist(), [1, 0], count.tolist(), share.tolist()]


def test_zero_and_no_record_are_different():
    r = record(60)
    far = model.Record([{("package", "먼 것")} if i == 59 else u for i, u in enumerate(r.used)], r.vectors, r.months)
    got = far.of(ASK, ["먼 것"], ["package"])
    assert got[0, 0] == 0
    assert model.columns(["near20r"], np.array([[0.0], [np.nan]])).tolist() == [[0, 0], [1, 0]]


def test_words_match_differ_or_unknown():
    three = "밤하늘을 찍는 사람임\n사진의 잡음을 지우고 싶음\n화면으로 보고 싶음"
    names = ["image denoising", "speech translation", "이름만", "interactive-plot"]
    feats = ["broad_task", "broad_data", "broad_result"]
    one = model.values(feats, record(), {three: ASK}, three, names, ["method"] * 4)
    assert one[0, 0] == 1 and one[1, 0] == 0 and np.isnan(one[2]).all() and one[3, 2] == 1
    # 세 줄이 아니면 바라는 결과를 알 수 없음
    flat = three.replace("\n", " ")
    assert np.isnan(model.values(feats, record(), {flat: ASK}, flat, names, ["method"] * 4)[:, 2]).all()


def test_third_line_and_description_are_compared_by_meaning():
    v = {"가\n나\n다": ASK, "다": np.roll(ASK, 1), "a": np.roll(ASK, 1), "b": ASK}
    r = record()
    r.about = {("package", "a"): ASK}
    got = model.values(["line3", "desc"], r, v, "가\n나\n다", ["a", "b"], ["package"] * 2)
    assert got[:, 0].tolist() == [1, 0] and got[0, 1] == 1 and np.isnan(got[1, 1])


def test_training_never_looks_at_itself_or_later_work():
    rows = [r for r in kit.train_rows() if r["label4"] == "used"]
    for r in rows:
        r["candidate"] = "모두 쓴 도구" if r["paper"] != f"{0:08x}" else "혼자 쓴 도구"
    rec, folds = train.make_record(rows, kit.FakeEncoder())
    seen = list(model.FROM_RECORD)
    got = train.taught_values(rows, rec, folds, kit.FakeEncoder(), seen)
    first = min(r["month"] for r in rows)
    for r, x in zip(rows, got):
        assert np.isnan(x).tolist() == [r["candidate"] == "혼자 쓴 도구" or r["month"] == first] * 5
    # 보면 안 되는 연구(자기 묶음, 같은 달이나 나중)가 목적까지 똑같고 그것을 썼다고 바꿔도 값이 같음
    for i in (13, 30, 47):
        r = rows[i]
        off = [j for j, f in enumerate(folds) if f == r["fold"] or rec.when[j] >= model.month_number(r["month"])]
        used, vectors = list(rec.used), rec.vectors.copy()
        for j in off:
            used[j] = frozenset({(r["kind"], model.name_key(r["candidate"]))})
        vectors[off] = kit.FakeEncoder().encode([r["purpose"]])[0]
        other = train.taught_values([r], model.Record(used, vectors, rec.months), folds, kit.FakeEncoder(), seen)
        assert np.isfinite(got[i]).all() and np.array_equal(other[0], got[i])


def test_teaching_path_hides_own_group_same_month_and_later():
    """실제 학습 길(taught_values)로. 연구마다 목적의 방향이 정해져 있고, 보면 안 되는 연구가 모두 더 가까워서 하나라도 보면 값이 달라짐.
    보이는 것은 60도와 30도뿐: 평균의 방향은 45도, 가장 가까운 것은 30도"""
    angle = {"묻는 연구": 0, "자기 묶음": 10, "같은 달": 20, "뒤의 연구": 5, "먼저 하나": 60, "먼저 둘": 30}
    when = {"묻는 연구": (0, "2020-06"), "자기 묶음": (0, "2019-01"), "같은 달": (1, "2020-06"), "뒤의 연구": (1, "2021-01"), "먼저 하나": (1, "2019-01"), "먼저 둘": (2, "2020-05")}

    class Turn:
        ident = "turn"

        def encode(self, texts):
            return np.array([[np.cos(np.radians(angle.get(t, 90))), np.sin(np.radians(angle.get(t, 90)))] for t in texts], dtype=np.float32)
    rows = [{"repo": f"fake/{n}", "paper": n, "group": n, "purpose": n, "fold": f, "month": m, "kind": "package", "candidate": "numpy", "about": "", "label": 1, "label4": "used"}
            for n, (f, m) in when.items()]
    rec, folds = train.make_record(rows, Turn())
    got = train.taught_values([r for r in rows if r["paper"] == "묻는 연구"], rec, folds, Turn(), ["users_mean", "users_max"])
    assert got[0].tolist() == pytest.approx([np.cos(np.radians(45)), np.cos(np.radians(30))], abs=1e-6)


def test_blanking_empties_what_goes_missing_together():
    v = np.ones((2000, 9))
    got = np.isnan(train.blanked(v, kit.NINE, 0.2, 0))
    at = {f: got[:, j] for j, f in enumerate(kit.NINE)}
    assert not at["name"].any() and (at["near20r"] == at["popular"]).all() and (at["near20r"] == at["recent"]).all()
    assert all(0.15 < at[f].mean() < 0.25 for f in kit.NINE[1:]) and (at["desc"] != at["line3"]).any()


def test_record_survives_the_model_file():
    p, info = taught(kit.NINE)
    again = model.Record.of_json(json.loads(json.dumps(p.record.as_json())))
    assert again.used == p.record.used and (again.vectors == p.record.vectors).all() and again.tags == p.record.tags and again.months == p.record.months
    assert again.about.keys() == p.record.about.keys() and all((again.about[k] == p.record.about[k]).all() for k in again.about)
    assert len(p.record.used) == info["record_papers"] == 48


def test_model_file_has_no_study_names(trained):
    text = (trained.out / "model.json").read_text(encoding="utf-8")
    assert "fake-train" not in text and "의 연구" not in text  # 연구의 이름과 목적 글은 싣지 않음


def test_kind_and_record_change_the_score_but_order_of_candidates_does_not():
    p, _ = taught(["name", "near20r"])
    ask, names = THREE.format("구름의"), ["구름 재료0", "구름 재료1", "처음 보는 것"]
    a, b = p.confidence(ask, names, ["package"] * 3), p.confidence(ask, names[::-1], ["package"] * 3)
    assert a == b[::-1] and p.confidence(ask, names) != a
    assert p.confidence(ask, names) == p.confidence(ask, names, ["dataset"] * 3)


@pytest.mark.parametrize("learner,params", [("logreg", {"l2": 1.0}), ("lda", {"shrink": 0.0}), ("mlp", MLP), ("lgbm", TREES)])
def test_column_that_never_varied_cannot_blow_up_the_score(learner, params):
    """학습 자료에 세 줄 목적이 하나도 없다가, 서비스에서 처음 들어옴"""
    p, _ = taught(["name", "line3"], learner, params, rows=kit.train_rows())
    x = p.table("구름의 연구", ["구름 재료0"])
    seen, unseen = p.scores(x)[0], p.scores(np.array([[x[0, 0], -1.0, 1.0]]))[0]  # 표시 칸은 늘 1이었는데 0으로, 값은 1로
    assert x[0, 1:].tolist() == [0, 0] and abs(seen - unseen) < 20


def test_old_pack_without_the_new_columns_is_held(trained, tmp_path):
    rows = [{k: v for k, v in r.items() if k != "fold"} for r in kit.train_rows()]
    pack, _ = kit.write_pack(tmp_path / "data", rows=rows)
    code, stage = again(trained, tmp_path, data=str(pack))
    assert code == 2 and "칸이 없음: fold" in stage["reasons"][0] and not (tmp_path / "out" / "model.json").exists()


@pytest.mark.parametrize("change,why", [
    ({"group": "00000000"}, "다른 묶음"),                       # 그룹은 같은데 묶음이 갈림
    ({"repo": "FAKE-train/T0"}, "다른 그룹"),                   # 저장소는 같은데 그룹이 다름
])
def test_split_groups_are_refused(trained, tmp_path, change, why):
    rows = kit.train_rows()
    for r in rows[3:6]:
        r.update(change)
    pack, _ = kit.write_pack(tmp_path / "data", rows=rows)
    code, stage = again(trained, tmp_path, data=str(pack))
    assert code == 2 and why in stage["reasons"][0]


def test_common_rows_are_counted_but_not_taught(trained, tmp_path):
    rows = kit.train_rows()
    rows += [dict(rows[0], candidate="너무 흔한 것", only_record=True)]
    assert len(train.learned(rows)) == len(train.learned(kit.train_rows()))
    assert ("package", "너무 흔한 것") in set().union(*train.make_record(rows, kit.FakeEncoder())[0].used)
