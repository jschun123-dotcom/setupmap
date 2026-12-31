"""판정 모델 기준선 계약(이슈 #141): 우리 라벨 합치기(손 라벨은 unknown만 덮음), 점수 계산, 과제째 나눔(새지 않음),
작은 자료에서 배우는지. 라벨은 모두 가짜. 실제 eval/labels/ 는 읽지 않음."""

import json

import pytest

from fogmap import judge_baseline as jb


def lab(task, item, label, run_dir="r1", name="Cand", source="https://example.org/c", purpose="목적"):
    return {"task": task, "run_dir": run_dir, "item": item, "label": label, "name": name, "source": source, "purpose": purpose}


def hand(task, item, label, run_dir="r1"):
    return {"task": task, "run_dir": run_dir, "item": item, "hand_label": label}


def test_load_ours_merges_hand_labels_on_unknown_only():
    rows = [lab("t1", 1, "used"), lab("t1", 2, "unknown"), lab("t1", 3, "unknown"), lab("t2", 1, "unrelated"),
            lab("t2", 2, "unknown")]
    out, st = jb.load_ours(rows, [hand("t1", 2, "used"), hand("t1", 3, "unrelated"), hand("t2", 2, "unknown")])
    assert [(e["group"], e["label"]) for e in out] == [("t1", 1), ("t1", 1), ("t1", 0), ("t2", 0)]
    assert st == {"rows": 5, "hand": 3, "unknown_dropped": 1, "kept": 4}
    assert out[0]["candidate"] == "Cand https://example.org/c" and out[0]["purpose"] == "목적"


@pytest.mark.parametrize("rows,hands,msg", [
    ([lab("t1", 1, "used")], [hand("t1", 1, "unrelated")], "unknown 아닌"),
    ([lab("t1", 1, "unknown")], [hand("t1", 9, "used")], "없음"),
    ([lab("t1", 1, "unknown")], [hand("t1", 1, "used"), hand("t1", 1, "used")], "두 번"),
    ([lab("t1", 1, "used"), lab("t1", 1, "used")], [], "두 번"),
    ([lab("t1", 1, "unknown")], [hand("t1", 1, "maybe")], "모르는"),
    ([lab("t1", 1, "weird")], [], "모르는"),
])
def test_load_ours_rejects_bad_input(rows, hands, msg):
    with pytest.raises(jb.BaselineError, match=msg):
        jb.load_ours(rows, hands)


def test_load_public_checks_shape():
    ok = jb.load_public([{"repo": "a/b", "group": "a/b", "purpose": "p", "candidate": "astropy", "label": 1}])
    assert ok == [{"group": "public:a/b", "purpose": "p", "candidate": "astropy", "label": 1, "kind": "package", "domain": None}]
    for bad in ({"purpose": "p", "candidate": "c", "label": 2}, {"purpose": "", "candidate": "c", "label": 0},
                {"purpose": "p", "label": 1}, {"purpose": "p", "candidate": "c", "label": 1, "sure": 2}):
        with pytest.raises(jb.BaselineError):
            jb.load_public([bad])


def pub(group, cand, label):
    return {"group": group, "purpose": "p", "candidate": cand, "label": label}


def test_frequent_names_and_balance():
    public = [pub("r1", "numpy", 1), pub("r2", "numpy", 1), pub("r3", "numpy", 0), pub("r3", "obspy", 1),
              pub("r1", "astropy", 1), pub("r1", "astropy", 1), pub("r4", "flask", 0)]
    assert jb.frequent_names(public, 0.5) == {"numpy"}                     # 4개 저장소 중 2 → 0.5
    assert jb.frequent_names(public, 0.51) == set()
    assert jb.frequent_names(public, 0.25) == {"numpy", "obspy", "astropy"}  # 같은 저장소 겹침은 한 번
    assert jb.frequent_names([], 0.5) == set()
    for bad in (0, -0.1, 1.5):
        with pytest.raises(jb.BaselineError):
            jb.frequent_names(public, bad)
    assert jb.name_balance(public) == [("numpy", 2, 1), ("astropy", 2, 0), ("flask", 0, 1), ("obspy", 1, 0)]
    assert jb.name_balance(public, top=1) == [("numpy", 2, 1)]


def test_scores_known_values():
    s = jb.scores([1, 1, 0, 0, 0], [1, 0, 1, 0, 0])
    assert (s["tp"], s["fp"], s["fn"], s["tn"]) == (1, 1, 1, 2)
    assert s["accuracy"] == pytest.approx(3 / 5) and s["precision"] == pytest.approx(1 / 2) and s["recall"] == pytest.approx(1 / 2)
    none = jb.scores([1, 0], [0, 0])
    assert none["precision"] is None and none["recall"] == 0
    assert jb.scores([0, 0], [0, 1])["recall"] is None
    with pytest.raises(jb.BaselineError):
        jb.scores([1], [1, 0])


def test_auc_known_values():
    assert jb.auc([1, 1, 0, 0], [0.9, 0.8, 0.2, 0.1]) == 1.0
    assert jb.auc([1, 1, 0, 0], [0.1, 0.2, 0.8, 0.9]) == 0.0
    assert jb.auc([1, 0], [0.5, 0.5]) == 0.5
    assert jb.auc([1, 0, 0], [0.5, 0.9, 0.1]) == 0.5
    assert jb.auc([0, 0], [0.1, 0.2]) is None


def test_tokens():
    assert jb.tokens("Galaxy Zoo 2 은하사진 a") == ["galaxy", "zoo", "은하사진", "은하", "하사", "사진"]
    assert jb.tokens("달") == ["달"] and jb.tokens(None) == []


def toy(group, n=6):
    out = []
    for i in range(n):
        out.append({"group": group, "purpose": f"은하 사진 분류 {group}{i}", "candidate": "astropy", "label": 1})
        out.append({"group": group, "purpose": f"은하 사진 분류 {group}{i}", "candidate": "flask", "label": 0})
    return out


def test_train_learns_separable_toy():
    model = jb.train(toy("a") + toy("b"), seed=0)
    new = {"purpose": "은하 사진 분류 새것", "candidate": ""}
    assert jb.predict_proba(model, {**new, "candidate": "astropy"}) > 0.5 > jb.predict_proba(model, {**new, "candidate": "flask"})
    assert jb.train(toy("a"), seed=3)["w"] == jb.train(toy("a"), seed=3)["w"]


def test_train_needs_both_classes():
    with pytest.raises(jb.BaselineError):
        jb.train([e for e in toy("a") if e["label"] == 1])
    with pytest.raises(jb.BaselineError):
        jb.train([])


def test_evaluate_never_trains_on_held_out_task(monkeypatch):
    seen = []
    real = jb.train

    def spy(examples, seed=0, **kw):
        seen.append({e["group"] for e in examples})
        return real(examples, seed=seed, **kw)
    monkeypatch.setattr(jb, "train", spy)
    ours = toy("t1", 3) + toy("t2", 3) + toy("t3", 3)
    public = [{**e, "group": "public:x"} for e in toy("p", 3)]
    res = jb.evaluate(ours, public)
    assert len(seen) == 7                                       # ② 공개 짝만 1번 + 과제 3 × (① ·③)
    assert seen[0] == {"public:x"}
    order = ["t1", "t2", "t3"]
    for i, g in enumerate(order):
        ours_set, both_set = seen[1 + 2 * i:3 + 2 * i]
        assert ours_set == set(order) - {g}
        assert both_set == (set(order) - {g}) | {"public:x"}
    for m, _ in jb.MODES:
        assert res[m]["all"]["n"] == len(ours) and set(res[m]) == {"t1", "t2", "t3", "all", "kind:other"}
        assert res[m]["all"]["recall"] == 1.0 and res[m]["all"]["auc"] == 1.0
    assert res["none"]["all"]["accuracy"] == 0.5


@pytest.mark.parametrize("src,kind", [("https://pypi.org/project/x", "package"), ("https://github.com/a/b", "package"),
                                      ("https://www.npmjs.com/package/x", "package"), ("https://arxiv.org/abs/1", "paper"),
                                      ("https://export.arxiv.org/abs/1", "paper"), ("https://doi.org/10.1/x", "paper"),
                                      ("https://celestrak.org/x", "other"), ("", "other"), (None, "other")])
def test_source_kind(src, kind):
    assert jb.source_kind(src) == kind


def test_load_public_skips_inferred_unless_asked():
    rows = [{"group": "g", "purpose": "p", "candidate": "a", "label": 1, "kind": "task", "sure": 1, "domain": "bio"},
            {"group": "g", "purpose": "p", "candidate": "b", "label": 1, "kind": "paper", "sure": 0}]
    assert [e["candidate"] for e in jb.load_public(rows)] == ["a"]
    out = jb.load_public(rows, with_inferred=True)
    assert [(e["candidate"], e["kind"]) for e in out] == [("a", "task"), ("b", "paper")] and out[0]["domain"] == "bio"


def test_evaluate_scores_by_kind():
    ours = [{**e, "kind": "package" if e["candidate"] == "astropy" or i % 4 == 1 else "paper"}
            for i, e in enumerate(toy("t1", 4) + toy("t2", 4))]
    res = jb.evaluate(ours, [{**e, "group": "public:x"} for e in toy("p", 3)])
    for m, _ in jb.MODES:
        assert res[m]["kind:package"]["n"] == sum(1 for e in ours if e["kind"] == "package")
        assert res[m]["kind:paper"]["auc"] is None                  # 논문 쪽엔 양성이 없음
        assert "kind:other" not in res[m]


class FakeEncoder:
    """글 → 고정 벡터. 'astropy'·'은하' 가 든 글은 같은 방향(목적·후보가 맞으면 코사인이 큼)"""

    def __init__(self):
        import numpy as np
        self.np, self.calls = np, 0

    def encode(self, texts):
        np = self.np
        self.calls += 1
        out = []
        for t in texts:
            v = np.array([1.0 if ("astropy" in t or "은하" in t) else 0.0, 1.0 if "flask" in t else 0.0, 0.3])
            out.append(v / np.linalg.norm(v))
        return np.array(out)


def test_embed_and_cos_learners_rank_toy():
    pytest.importorskip("numpy")
    ours = toy("t1", 3) + toy("t2", 3)
    public = [{**e, "group": "public:x"} for e in toy("p", 3)]
    enc = FakeEncoder()
    for make in (lambda: jb.EmbedLearner(enc, steps=50), lambda: jb.CosLearner(enc)):
        res = jb.evaluate(ours, public, learner=make)
        assert res["public"]["all"]["auc"] == 1.0 and res["both"]["all"]["auc"] == 1.0
    with pytest.raises(jb.BaselineError):
        jb.EmbedLearner(enc).fit([e for e in toy("a") if e["label"] == 1])


class NoisyEncoder:
    """글마다 정해진 무작위 벡터(글이 같으면 같은 벡터). 특징끼리 겹쳐 학습률이 크면 진동하는 자료"""

    def encode(self, texts):
        import hashlib
        import numpy as np
        out = []
        for t in texts:
            g = np.random.default_rng(int(hashlib.sha256(t.encode()).hexdigest()[:8], 16))
            v = np.abs(g.normal(size=12)) + 1.0
            out.append(v / np.linalg.norm(v))
        return np.array(out)


def noisy(n=80):
    return [{"group": "g", "purpose": f"목적 {i % 9}", "candidate": f"후보 {i}", "label": int(i % 3 == 0), "kind": "package"}
            for i in range(n)]


def test_embed_training_loss_never_rises_even_with_huge_lr():
    """#245: 학습률이 커도 손실이 오르지 않고, 한 걸음 더 가도 판정이 뒤집히지 않음"""
    pytest.importorskip("numpy")
    ex = noisy()
    a = jb.EmbedLearner(NoisyEncoder(), steps=200, lr=50).fit(ex)
    b = jb.EmbedLearner(NoisyEncoder(), steps=201, lr=50).fit(ex)
    assert a.halved > 0 and len(a.losses) == 201
    assert all(y <= x for x, y in zip(a.losses, a.losses[1:])) and a.losses[-1] < a.losses[0]
    assert max(abs(p - q) for p, q in zip(a.proba(ex), b.proba(ex))) < 0.01


def test_embed_training_reaches_same_model_from_any_lr():
    """되돌리기가 답을 바꾸지 않음: 충분히 걸으면 처음 학습률과 상관없이 같은 확률"""
    pytest.importorskip("numpy")
    ex = noisy()
    p, q = (jb.EmbedLearner(NoisyEncoder(), steps=6000, lr=lr, l2=0.05).fit(ex).proba(ex) for lr in (50, 0.1))
    assert max(abs(x - y) for x, y in zip(p, q)) < 0.01


def test_embed_reported_loss_is_loss_of_returned_model():
    """losses 의 마지막 값 = 돌려준 모델의 확률로 규칙에서 다시 셈한 계급 가중 로그 손실 + 벌점"""
    np = pytest.importorskip("numpy")
    ex = noisy()
    m = jb.EmbedLearner(NoisyEncoder(), steps=30, lr=50).fit(ex)
    y = np.array([e["label"] for e in ex])
    p = np.array(m.proba(ex))
    cw = np.where(y == 1, len(y) / (2 * y.sum()), len(y) / (2 * (len(y) - y.sum())))
    want = (-(y * np.log(p) + (1 - y) * np.log(1 - p)) * cw).mean() + m.l2 / 2 * (m.w ** 2).sum()
    assert m.losses[-1] == pytest.approx(want, rel=1e-6)


def test_embed_zero_steps_predicts_half():
    """걸음 0: 학습 전 모델(영벡터) 그대로라 모든 확률이 0.5"""
    pytest.importorskip("numpy")
    ex = noisy(9)
    m = jb.EmbedLearner(NoisyEncoder(), steps=0).fit(ex)
    assert m.proba(ex) == [0.5] * 9 and len(m.losses) == 1


def test_learning_curve_uses_nested_subsets():
    ours = toy("t1", 3) + toy("t2", 3)
    public = [{**e, "group": f"public:{i // 2}"} for i, e in enumerate(toy("p", 4))]   # 묶음 4개
    seen = []
    real = jb.evaluate

    def spy(o, pub, **kw):
        seen.append({e["group"] for e in pub})
        return real(o, pub, **kw)
    jb_eval = jb.evaluate
    try:
        jb.evaluate = spy
        cur = jb.learning_curve(ours, public, [1, 0.5, 0.25], seed=3)
    finally:
        jb.evaluate = jb_eval
    assert [c["groups"] for c in cur] == [1, 2, 4] and [c["frac"] for c in cur] == [0.25, 0.5, 1]
    assert seen[0] <= seen[1] <= seen[2] and len(seen[2]) == 4
    assert all(c["public_auc"] == 1.0 for c in cur)
    with pytest.raises(jb.BaselineError):
        jb.learning_curve(ours, public, [0])


def test_evaluate_needs_two_tasks():
    with pytest.raises(jb.BaselineError):
        jb.evaluate(toy("t1"), toy("p"))


def test_cli_end_to_end(tmp_path, capsys):
    rows = [lab(t, i, "used" if i % 2 else "unrelated", name="astropy" if i % 2 else "flask", purpose="은하 사진")
            for t in ("t1", "t2") for i in range(6)]
    for p, data in (("l.jsonl", rows), ("h.jsonl", []),
                    ("p.jsonl", [{"repo": "a/b", "group": "a/b", "purpose": "은하", "candidate": c, "label": y}
                                 for c, y in (("astropy", 1), ("flask", 0))])):
        (tmp_path / p).write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in data), encoding="utf-8")
    out = tmp_path / "o.md"
    assert jb.main(["--labels", str(tmp_path / "l.jsonl"), "--hand", str(tmp_path / "h.jsonl"),
                    "--public", str(tmp_path / "p.jsonl"), "--out", str(out)]) == 0
    text = out.read_text(encoding="utf-8")
    assert text == capsys.readouterr().out
    for name in ("① 우리 라벨만", "② 공개 짝만", "③ 둘 다", "모두 무관"):
        assert name in text
    assert "우리 라벨 12쌍" in text and "공개 짝 2(양성 1)" in text
    assert "| astropy | 1 | 0 |" in text and "| flask | 0 | 1 |" in text
    args = ["--labels", str(tmp_path / "l.jsonl"), "--hand", str(tmp_path / "h.jsonl"), "--public", str(tmp_path / "p.jsonl")]
    (tmp_path / "p.jsonl").write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in
                                              [{"group": g, "purpose": "은하", "candidate": c, "label": y}
                                               for g, c, y in (("a", "astropy", 1), ("a", "flask", 0), ("b", "numpy", 1),
                                                               ("b", "react", 0), ("c", "numpy", 1), ("c", "vue", 0),
                                                               ("d", "obspy", 1), ("d", "numpy", 0))]),
                                      encoding="utf-8")
    capsys.readouterr()
    assert jb.main(args + ["--drop-frequent", "0.5"]) == 0
    text = capsys.readouterr().out
    assert "흔한 이름 뺌(양성 저장소 비율 ≥ 0.5): numpy → 공개 짝 8 → 5" in text and "| numpy |" not in text
    rec = tmp_path / "rec" / "v9.json"
    capsys.readouterr()
    assert jb.main(args + ["--version", "v9", "--record", str(rec), "--curve", "0.5,1"]) == 0
    text = capsys.readouterr().out
    assert text.startswith("판 v9, 모델 tfidf.") and "학습 곡선" in text and "후보 종류별 순위 AUC" in text
    r = json.loads(rec.read_text(encoding="utf-8"))
    assert r["version"] == "v9" and r["public"]["repos"] == 4 and r["public"]["pairs"] == 8
    assert r["public"]["by_kind"] == {"package": [4, 4]} and [c["frac"] for c in r["curve"]] == [0.5, 1.0]
    assert set(r["scores"]) == {"ours", "public", "both", "none"} and "all" in r["scores"]["both"]
    import hashlib
    for k, f in (("labels", "l.jsonl"), ("hand", "h.jsonl"), ("public", "p.jsonl")):
        assert r["data"][k] == hashlib.sha256((tmp_path / f).read_bytes()).hexdigest()          # 자료 판
    assert set(r["data"]) == {"labels", "hand", "public"} and r["encoder"] is None
    assert r["code"]["commit"] == "unknown" or len(r["code"]["commit"]) == 40                 # 코드 판
    assert jb.main(args + ["--model", "nope"]) == 1
    (tmp_path / "ev.txt").write_text("https://github.com/b/x\nhttps://github.com/c/x\n", encoding="utf-8")
    pub = [json.loads(x) for x in (tmp_path / "p.jsonl").read_text(encoding="utf-8").splitlines()]
    (tmp_path / "p2.jsonl").write_text("".join(json.dumps({**r, "group": r["group"] + "/x"}, ensure_ascii=False) + "\n"
                                               for r in pub), encoding="utf-8")
    rec2 = tmp_path / "rec" / "ex.json"
    capsys.readouterr()
    assert jb.main(args[:-1] + [str(tmp_path / "p2.jsonl"), "--exclude-repos", str(tmp_path / "ev.txt"),
                                "--record", str(rec2)]) == 0
    text = capsys.readouterr().out
    assert "평가 과제 목록으로 뺀 공개 짝 4(저장소 2)" in text and "github.com" not in text
    r2 = json.loads(rec2.read_text(encoding="utf-8"))
    assert r2["public"]["repos"] == 2 and r2["data"]["exclude_repos"] == hashlib.sha256((tmp_path / "ev.txt").read_bytes()).hexdigest()
    (tmp_path / "p.jsonl").write_text(json.dumps({"purpose": "x", "candidate": "y", "label": 5}) + "\n", encoding="utf-8")
    assert jb.main(["--labels", str(tmp_path / "l.jsonl"), "--hand", str(tmp_path / "h.jsonl"),
                    "--public", str(tmp_path / "p.jsonl")]) == 1
