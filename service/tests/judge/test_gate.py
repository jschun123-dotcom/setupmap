"""관문 ①~⑦과 끝 코드(FR-098·099·111·113, data-model.md 4-1). 기대값은 규칙에서 셈"""
import json
import subprocess
import sys

import evaluate as ev
import judgekit as kit
import numpy as np
import prepare_exclude as pe
import pytest
import train
import yaml

REAL = yaml.safe_load(kit.GATE.read_text(encoding="utf-8"))
FLOOR = 0.4
GATE = {**REAL, "rules": {**REAL["rules"], "domains": ["space"], "kinds": ["package"], "min_recall_at_k": FLOOR}}  # 규칙을 볼 때는 도메인 하나, R1~R3 의 최소 점수로


def ci(miss, half=0.03):
    return {"miss10": miss, "lo": miss - half, "hi": miss + half}


def part(mean, lo, hi):
    return {"diff": {"mean": mean, "lo": lo, "hi": hi}}


SAME = part(0.0, -0.02, 0.02)


def unseen(lo, domains=("space",), kinds=("package", "tools_and_methods")):
    return {"diff": {"mean": 0.0, "lo": lo, "hi": 0.05}, "domains": dict.fromkeys(domains), "kinds": dict.fromkeys(kinds)}


BATCH = ev.BATCH  # 바꾸기 전의 진짜 값


@pytest.fixture(autouse=True)
def small_batch(monkeypatch):
    """가짜 자료에는 이름이 200개가 없음. 진짜 값으로 나간 요청은 test_the_200_time_really_asks_200_names_of_one_kind 가 봄"""
    monkeypatch.setattr(ev, "BATCH", 20)


def measured(**change):
    good = {"mine": ci(0.05), "simple_diff": {"mean": -0.2, "lo": -0.3, "hi": -0.1}, "champion": ci(0.05), "domain": {"space": ci(0.05)},
            "champion_domain": {"space": ci(0.05)}, "slices": {"domain": {"space": SAME}, "kind": {"package": SAME}},
            "p95_ms": 20, "rank200_p95_ms": 500, "memory_mb": 500, "image_mb": 500,
            "train_seconds": 60, "leak_overlap": 0, "unseen": unseen(-0.01)}
    return {**good, **change}


def code(kind="model", **change):
    return ev.verdict(ev.judge(GATE, kind, measured(**change)))[1]


def test_gate_file_is_what_was_decided():
    """Q64 의 안 다(결정 082)에, R6 부터 부분별 하락과 후보 200개의 응답 시간(결정 098, 101)"""
    assert REAL == {
        "devset_sha256": "80dda6fdc432a5f747d0d49f4958f75649ec0e402ae761c9a112544305a8df19", "metric": "recall_at_k", "k": 3,
        "report_only": ["hit", "precision", "f1", "accuracy", "roc_auc"],
        "bootstrap": {"unit": "group", "n": 1000, "seed": 0, "interval": 0.95},
        "rules": {"simple_rule": "used_by_similar_10", "simple": "paired_diff_ci_below_zero", "champion": "not_higher_or_ci_overlap",
                  "domain_champion": "not_higher_or_ci_overlap", "domains": ["space", "bio", "traffic", "language", "medical"], "min_recall_at_k": {"R1": 0.4, "R4": 0.5},
                  "slice_champion": "paired_diff_ci_not_below_zero", "slice_interval": 0.994, "slice_warn_drop": 0.03,
                  "unseen_domain": "paired_diff_ci_above_margin", "unseen_margin": 0.03, "kinds": ["task", "package", "method"]},
        "limits": {"p95_ms": 150, "rank200_p95_ms": 2000, "memory_gb": 1, "image_gb": 1, "train_seconds": 120}}


@pytest.mark.parametrize("release,least", [("R1", 0.4), ("R2", 0.4), ("R3", 0.4), ("R4", 0.5), ("R5a", 0.5), ("R10", 0.5)])
def test_least_score_of_each_release(release, least):
    """결정 082 '더함': R1~R3 은 0.40, R4 부터 0.50. R10 이 R4 보다 앞이라고 읽지 않음"""
    assert ev.read_gate(kit.GATE, release)[0]["rules"]["min_recall_at_k"] == least


@pytest.mark.parametrize("release", ["", "R0", "r4", "0.1.5", "R2a", "R5", "R1b"])
def test_unknown_release_is_not_measured(release):
    with pytest.raises(ev.MeasureError):
        ev.read_gate(kit.GATE, release)


@pytest.mark.parametrize("change,want", [
    ({}, 0),
    ({"simple_diff": {"mean": -0.1, "lo": -0.2, "hi": 0.01}}, 1),   # ① 낮지만 차이 구간이 0을 품음
    ({"simple_diff": {"mean": -0.1, "lo": -0.2, "hi": 0.0}}, 1),    # ① 0에 닿음
    ({"simple_diff": {"mean": -0.1, "lo": -0.2, "hi": -0.01}}, 0),
    ({"champion": ci(0.0, 0.01)}, 1),                               # ② 더 높고 안 겹침(0.02 > 0.01)
    ({"champion": ci(0.0, 0.02)}, 0),                               # ② 끝이 닿으면 겹침
    ({"champion": ci(0.15, 0.01)}, 0),                              # ② 더 낮음
    ({"domain": {"space": ci(0.3)}}, 1),                            # ③ 분야의 값만 나빠짐
    ({"p95_ms": 150}, 0), ({"p95_ms": 150.1}, 1),                   # ④
    ({"rank200_p95_ms": 2000}, 0), ({"rank200_p95_ms": 2000.1}, 1), ({"rank200_p95_ms": None}, 2),
    ({"slices": {"domain": {"space": part(-0.05, -0.09, -0.01)}, "kind": {"package": SAME}}}, 1),  # ⑥ 도메인 하나가 분명히 내려감
    ({"slices": {"domain": {"space": SAME}, "kind": {"package": part(-0.05, -0.09, -0.01)}}}, 1),  # ⑥ 종류 하나가
    ({"slices": {"domain": {"space": part(-0.05, -0.1, 0.0)}, "kind": {"package": SAME}}}, 0),     # ⑥ 0에 닿으면 통째로 아래가 아님
    ({"slices": {"domain": {"space": SAME}}}, 2), ({"slices": None}, 2),                           # ⑥ 한 부분이라도 못 잼
    ({"slices": {"domain": {"space": part(-0.05, -0.09, -0.01)}}}, 1),                             # ⑥ 못 잰 부분이 있어도 어긴 것이 먼저
    ({"memory_mb": 1000}, 0), ({"memory_mb": 1000.1}, 1),
    ({"image_mb": 1001}, 1), ({"train_seconds": 121}, 1),
    ({"leak_overlap": 1}, 1),
    ({"unseen": unseen(-0.03)}, 0), ({"unseen": unseen(-0.0301)}, 1),   # ⑦ 구간의 아래 끝이 여유에 닿으면 통과
    ({"unseen": None}, 2), ({"unseen": unseen(-0.01, ())}, 2), ({"unseen": unseen(-0.01, kinds=("package",))}, 2), ({"unseen": unseen(-0.01, kinds=())}, 2), ({"unseen": unseen(None)}, 2),
    ({"mine": ci(1 - FLOOR), "champion": ci(1 - FLOOR)}, 0),        # ⑤ recall 딱 최소 점수
    ({"mine": ci(1.01 - FLOOR), "champion": ci(1.01 - FLOOR), "domain": {}, "champion_domain": {}}, 1),
    ({"mine": None}, 2), ({"simple_diff": None}, 2), ({"champion": None}, 2), ({"champion_domain": {}}, 2),
    ({"domain": {"bio": ci(0.05)}}, 2), ({"p95_ms": None}, 2), ({"p95_ms": float("nan")}, 2), ({"memory_mb": None}, 2),
    ({"image_mb": None}, 2), ({"train_seconds": None}, 2), ({"leak_overlap": None}, 2),
    ({"memory_mb": 0}, 2), ({"memory_mb": -1}, 2), ({"image_mb": 0}, 2), ({"image_mb": -1}, 2),  # 있을 수 없는 크기
    ({"p95_ms": None, "image_mb": 2000}, 1),                        # 어긴 칸이 있으면 못 잰 칸이 있어도 탈락
])
def test_rules(change, want):
    assert code(**change) == want


def test_low_recall_alone_fails():
    """⑤만 어기고 나머지는 다 지킴"""
    cells = ev.judge(GATE, "model", measured(mine=ci(1.01 - FLOOR), champion=ci(1.01 - FLOOR)))
    assert [k for k, v in cells.items() if v != "pass"] == ["recall"] and ev.verdict(cells)[1] == 1


@pytest.mark.parametrize("kind,none,na", [
    ("baseline", {"champion": None, "champion_domain": None, "slices": None}, {"champion", "domain_champion", "slices", "unseen"}),
    ("redeploy", {"train_seconds": None}, {"train_seconds", "unseen"}),
    ("code", {"train_seconds": None}, {"train_seconds", "unseen"}),
    ("incident", {"train_seconds": None}, {"train_seconds", "unseen"}),
    ("data", {}, set()), ("mixed", {}, set()),
])
def test_not_applicable_cells(kind, none, na):
    cells = ev.judge(GATE, kind, measured(**none))
    assert {k for k, v in cells.items() if v == "not_applicable"} == na and ev.verdict(cells)[1] == 0


def test_warning_only_when_the_drop_is_large_but_not_clear():
    """3%포인트를 넘게 내려가고 구간이 0을 품으면 경고. 딱 3%포인트는 아님. 분명히 내려간 것은 경고가 아니라 탈락 쪽"""
    def notes(p):
        return [len(x) for x in ev.slice_notes(GATE["rules"], {"domain": {"space": p}, "kind": {"package": SAME}})]
    assert notes(part(-0.031, -0.08, 0.02)) == [0, 1] and notes(part(-0.03, -0.08, 0.02)) == [0, 0]
    assert notes(part(-0.031, -0.05, -0.01)) == [1, 0] and notes(part(-0.01, -0.02, -0.001)) == [1, 0] and notes(part(0.05, 0.01, 0.09)) == [0, 0]


def test_paired_slices_by_hand():
    """그룹마다 뺀 차이. 새 판은 도구에서 두 문제를 모두 놓치고 과제에서 모두 맞힘. 앞 판은 거꾸로"""
    def ask(n, kind, domain):
        return {"group": f"g{n}", "domain": domain, "candidates": [{"text": "a", "kind": kind, "label4": "used"}, {"text": "b", "kind": kind, "label4": "unknown"}]}
    dev = [ask(0, "package", "space"), ask(1, "package", "bio"), ask(2, "task", "space"), ask(3, "task", "bio")]
    rules, boot = {"domains": ["space", "bio"], "kinds": ["package", "task"], "slice_interval": 0.95}, {"n": 1000, "seed": 0, "interval": 0.95}
    new, old = (ev.misses(dev, o, 1) for o in ([[1, 0], [1, 0], [0, 1], [0, 1]], [[0, 1], [0, 1], [1, 0], [1, 0]]))
    got = ev.slices(dev, new, old, rules, boot)
    assert got["kind"]["package"] == {"questions": 2, "groups": 2, "recall": 0, "lo": 0, "hi": 0, "champion_recall": 1, "diff": {"mean": -1, "lo": -1, "hi": -1}}
    assert got["kind"]["task"]["diff"] == {"mean": 1, "lo": 1, "hi": 1} and got["domain"]["space"]["diff"]["mean"] == 0
    assert "diff" not in ev.slices(dev, new, None, rules, boot)["kind"]["task"]
    dev[0]["candidates"][1]["kind"] = "task"
    with pytest.raises(ev.MeasureError):
        ev.slices(dev, new, old, rules, boot)


def test_slice_interval_comes_from_the_gate_file():
    """여덟 부분을 따로 보아 넓힌 구간(결정 101). gate.yaml 의 숫자 하나가 정함"""
    dev = [{"group": f"g{n}", "domain": "space", "candidates": [{"text": "a", "kind": "task", "label4": "used"}, {"text": "b", "kind": "task", "label4": "unknown"}]} for n in range(30)]
    new, old = ([(f"g{n}", "space", float(n % m == 0)) for n in range(30)] for m in (2, 3))

    def width(interval):
        d = ev.slices(dev, new, old, {"domains": ["space"], "kinds": ["task"], "slice_interval": interval}, {"n": 1000, "seed": 0, "interval": 0.95})["kind"]["task"]["diff"]
        return d["hi"] - d["lo"]
    assert width(0.994) > width(0.95)


def test_baseline_still_needs_domain_values():
    assert code("baseline", domain={"bio": ci(0.05)}) == 2


def test_miss_rate_by_hand():
    order = list(range(20))
    assert ev.miss_rate(order, {0, 4, 5, 19}, 5) == 0.5
    assert ev.miss_rate(order, set(range(7)), 5) == 0   # 좋은 후보가 k개보다 많으면 k개가 만점
    assert ev.miss_rate(order, set(), 5) is None
    assert ev.bootstrap_ci([0.3] * 5, 1000, 0, 0.95) == pytest.approx((0.3, 0.3))


def study(n, *names, month="2020-01", kind="package"):
    return {"paper": f"s{n}", "group": f"s{n}", "month": month, "purpose": f"목적 {n:03}", "used": {(kind, x) for x in names}}


def order_of(studies, names, close=None, kind="package", **entry):
    """close: 연구마다 물음과 닮은 정도. 없으면 앞의 것일수록 가까움"""
    close = close or [1 - i / 100 for i in range(len(studies))]
    v = np.zeros((len(studies), 2), dtype=np.float32)
    v[:, 0] = close
    e = {"paper": "물음", "month": "2024-01", "purpose": "목적", "candidates": [{"text": n, "kind": kind} for n in names], **entry}
    return ev.simple_order(e, np.array([1, 0], dtype=np.float32), studies, v)


def test_simple_rule_counts_the_ten_most_similar_studies():
    # 가까운 열 곳: a 5곳, b 6곳. 열한 번째부터는 세지 않아 멀리서 많이 쓴 c 는 0/10, 쓴 적 없는 새것은 맨 뒤
    used = [("a", "b") if i < 5 else ("b",) if i == 5 else ("늘",) for i in range(10)] + [("c",)] * 20
    studies = [study(i, *u) for i, u in enumerate(used)]
    assert order_of(studies, ["새것", "c", "a", "B https://pypi.example/b", "늘"]) == [3, 2, 4, 1, 0]
    assert order_of(studies[::-1], ["새것", "c", "a", "b", "늘"], close=[1 - (29 - i) / 100 for i in range(30)]) == [3, 2, 4, 1, 0]
    assert order_of(studies, ["a", "b"], kind="method") == [0, 1]  # 종류가 다르면 쓴 적 없음: 넣은 순서


def test_simple_rule_skips_studies_that_never_used_the_kind():
    others = [study(i, "방법", kind="method") for i in range(10)]
    assert order_of([*others, study(10, "b"), study(11, "a", "b")], ["a", "b"]) == [1, 0]


@pytest.mark.parametrize("change", [{"paper": "물음"}, {"group": "물음"}, {"month": "2024-01"}, {"month": "2025-06"}])
def test_simple_rule_never_looks_at_itself_or_later_work(change):
    """문제를 낸 연구 자신, 저장소를 함께 쓰는 연구, 같은 달, 나중 연구가 정답을 썼어도 순서가 그대로"""
    before = [study(0, "b"), study(1, "b")]
    peek = {**study(2, "a"), **change}
    names = ["새것", "a", "b"]
    assert order_of([*before, peek], names, close=[0.5, 0.4, 1]) == order_of(before, names) == [2, 0, 1]
    assert order_of([*before, study(2, "a")], names, close=[0.5, 0.4, 1]) == [2, 1, 0]  # 먼저 나온 다른 연구면 보임


def test_rule_and_model_see_the_same_studies():
    """달을 모르는 연구는 둘 다 보지 않고, 너무 흔해 가르치지 않는 줄은 둘 다 셈"""
    rows = kit.train_rows()
    rows[0] = {**rows[0], "month": None}
    rows[1] = {**rows[1], "month": None}
    rows[2] = {**rows[2], "month": None}
    rows.append({**rows[3], "candidate": "흔한 도구 https://pypi.example/x", "only_record": True})
    record, _ = train.make_record(rows, kit.FakeEncoder())
    got = [frozenset(s["used"]) for s in ev.studies_of(rows)]
    assert got == record.used and len(got) == 47 and ("package", "흔한 도구") in frozenset().union(*got)


@pytest.mark.parametrize("change", [{"paper": "dev00003"}, {"group": "dev00003"}, {"month": "2024-01"}, {"month": "2025-06"}])
def test_pack_with_the_asking_study_or_later_work_is_a_leak(tmp_path, change):
    """모델은 답할 때 쓴 기록을 모두 봄. 그래서 자료 판에 그런 연구가 하나라도 있으면 학습하지 않음"""
    rows = kit.train_rows()
    rows[7] = {**rows[7], **change}
    folder, sha = kit.write_pack(tmp_path, rows=rows)
    r = pe.check(folder, sha)
    assert (r.code, r.leak_overlap) == (1, 1)


@pytest.mark.parametrize("name", ["paper", "month"])
def test_devset_without_paper_or_month_is_held(tmp_path, name):
    folder, sha = kit.write_pack(tmp_path, dev=[{**e, name: None} for e in kit.devset()])
    assert pe.check(folder, sha).code == 2


def asked(group, repo, domain="space"):
    return {"group": group, "repo": repo, "domain": domain, "candidates": [{"text": "a", "label4": "used"}, {"text": "b", "label4": "unknown"}]}


def test_linked_papers_count_as_one_sample():
    """대표 저장소가 다른 이어진 논문 둘(x, y)은 한 표본. 구간이 좁아지지 않음"""
    boot = {"n": 1000, "seed": 0, "interval": 0.95}
    dev = [asked("g1", "x"), asked("g1", "y"), asked("g2", "z")]
    rows = ev.misses(dev, [[0, 1], [1, 0], [1, 0]], 1)
    assert rows == [("g1", "space", 0.0), ("g1", "space", 1.0), ("g2", "space", 1.0)]
    assert ev.by_group(rows) == [0.5, 1.0] and ev.summary(rows, boot) == {"miss10": 0.75, "lo": 0.5, "hi": 1.0, "groups": 2}
    # 그룹마다 저장소가 다른 논문 다섯이 똑같이 맞거나 틀리면, 논문을 하나씩만 둔 것과 평균도 구간도 같음
    many = [(f"g{g}", "space", float(g % 2)) for g in range(8) for _ in range(5)]
    assert ev.summary(many, boot) == ev.summary(many[::5], boot)


def test_a_group_in_two_domains_is_one_sample_overall():
    rows = ev.misses([asked("g1", "x"), asked("g1", "x", "bio"), asked("g2", "z")], [[0, 1], [1, 0], [1, 0]], 1)
    assert ev.by_group(rows) == [0.5, 1.0] and ev.by_group([r for r in rows if r[1] == "bio"]) == [1.0]


def test_extras_by_hand():
    # 위 2개 = 3·0, 쓴 것 0·1 → 하나 맞음. 순서 3,0,1,2,4: 쓴 것이 위에 온 짝은 (0,2)(0,4)(1,2)(1,4) = 4/6
    got = ev.extras([3, 0, 1, 2, 4], {0, 1}, 2)
    assert got == pytest.approx({"hit": 1, "precision": 0.5, "f1": 0.5, "accuracy": 1 - 2 / 5, "roc_auc": 4 / 6})
    assert ev.extras([3, 4, 2, 0, 1], {0, 1}, 3)["hit"] == 0 and ev.extras([3, 4, 0, 2, 1], {0, 1}, 3)["hit"] == 1


def scored(*rows):
    """(종류, 쓴 것인가, 점수) → 문제 하나와 그 점수"""
    return [{"candidates": [{"text": f"c{i}", "kind": k, "label4": "used" if u else "unknown"} for i, (k, u, _) in enumerate(rows)]}], [[p for *_, p in rows]]


def test_calibration_by_hand():
    # 칸 [0.8, 0.9): 0.8 과 0.88, 하나 쓰임 → |0.84 - 0.5|. 칸 [0.1, 0.2): 0.1, 안 쓰임 → 0.1. 1.0 은 마지막 칸, 쓰임 → 0
    got = ev.calibration(*scored(("package", 1, 0.8), ("package", 0, 0.88), ("task", 0, 0.1), ("task", 1, 1.0)))
    assert got["ece"] == pytest.approx((2 * 0.34 + 0.1 + 0) / 4) and got["brier"] == pytest.approx((0.04 + 0.7744 + 0.01 + 0) / 4)
    assert [b["n"] for b in got["bins"]] == [0, 1, 0, 0, 0, 0, 0, 0, 2, 1] and got["bins"][0]["real"] is None
    assert (got["n"], got["used"], got["bins"][8]["used"], got["bins"][8]["real"]) == (4, 2, 1, 0.5)
    assert got["kinds"]["package"]["ece"] == pytest.approx(0.34) and got["kinds"]["task"]["ece"] == pytest.approx(0.05)


def test_scores_go_back_to_their_own_candidates():
    """/rank 는 점수가 높은 차례로 답함. 후보의 자리로 되돌려 담아야 답과 짝이 맞음"""
    class Client:
        def call(self, path, body):
            return {"order": [{"index": 2, "confidence": 0.9}, {"index": 0, "confidence": 0.5}, {"index": 1, "confidence": 1.5}]}
    said, dev = [], [{"purpose": "p", "candidates": [{"text": t} for t in "abc"]}]
    assert ev.rank_devset(Client(), dev, said) == ev.rank_devset(Client(), dev) == [[2, 0, 1]] and said == [[0.5, None, 0.9]]


def test_calibration_without_a_score_is_empty():
    assert ev.calibration(*scored(("package", 1, 0.8), ("package", 0, None))) is None


def test_answers_are_counted_at_the_service_boundary():
    assert ev.answers([[0.2, 0.4, 0.6, 0.8], [0.5, 0.21, 0.0, 1.0]]) == {
        "use": 2, "unclear": 4, "irrelevant": 2, "unsure": 1, "bins": [1, 0, 0, 0, 2, 0, 0, 0, 1, 0, 1, 0, 1, 0, 0, 0, 1, 0, 0, 1]}
    assert ev.answers([[0.5, None]]) is None and ev.answers([]) is None


def test_unseen_domain_is_only_for_versions_that_learned_and_have_a_champion():
    cell = {k: ev.judge(GATE, k, measured(unseen=None))["unseen"] for k in ("baseline", "data", "model", "mixed", "code", "redeploy", "incident")}
    assert {k for k, v in cell.items() if v == "not_measured"} == {"data", "model", "mixed"} and set(cell.values()) == {"not_measured", "not_applicable"}


# ---------- 띄운 후보로 끝까지 ----------

def run(trained, tmp_path, url, kind="baseline", **change):
    opts = {"--url": url, "--devset": trained.pack / "devset.jsonl", "--pairs": trained.pack / "pairs.jsonl", "--card": trained.out / "card.json", "--gate": trained.gate,
            "--kind": kind, "--memory-bytes": 5 * 10**8, "--image-bytes": 5 * 10**8, "--out": tmp_path / "eval_report.json"}
    opts.update({"--" + k.replace("_", "-"): v for k, v in change.items()})
    got = ev.main([str(x) for k, v in opts.items() if v is not None for x in (k, v)], encoder=kit.FakeEncoder())
    return got, json.loads((tmp_path / "eval_report.json").read_text(encoding="utf-8"))


class Asked:
    """부름을 모으는 가짜 손님. 버리는 부름은 9초, 그 뒤 n번째 재는 부름은 n 밀리초 걸림"""
    def __init__(self, clock):
        self.calls, self.clock = [], clock

    def call(self, path, body):
        self.calls.append((path, json.loads(json.dumps(body))))
        n = len(self.calls) - ev.BATCH_WARM
        self.clock[0] += 9.0 if n <= 0 else n / 1000


def test_the_200_time_really_asks_200_names_of_one_kind(monkeypatch):
    """서비스가 한 번에 보내는 가장 큰 꼴 그대로: 부를 때마다 서로 다른 이름 200개, 모두 한 종류"""
    from app import main
    monkeypatch.setattr(ev, "BATCH", BATCH)
    clock = [0.0]
    monkeypatch.setattr(ev.time, "perf_counter", lambda: clock[0])
    has = {"package": {f"p{i}" for i in range(260)}, "task": {f"t{i}" for i in range(200)} | {"p1"}, "method": {f"m{i}" for i in range(199)}}
    pairs = [{"kind": k, "candidate": n} for k, names in has.items() for n in sorted(names) for _ in range(2)]  # 같은 이름이 거듭 나옴
    dev = [{"purpose": f"목적 {i}"} for i in range(50)]
    asked = Asked(clock)
    assert ev.rank200_p95_ms(asked, dev, pairs) == pytest.approx(57)  # 재는 60번 가운데 57번째로 긴 것. 버리는 부름은 세지 않음
    assert len(asked.calls) == ev.BATCH_WARM + ev.BATCH_CALLS == 63
    used = set()
    for path, body in asked.calls:
        names, kinds = [c["name"] for c in body["candidates"]], {c["kind"] for c in body["candidates"]}
        assert path == "/rank" and len(names) == len(set(names)) == main.MAX_CANDIDATES == 200
        assert len(kinds) == 1 and set(names) <= has[min(kinds)]
        used |= kinds
    assert used == {"package", "task"}  # 이름이 200개가 안 되는 종류로는 묻지 않음
    assert len({body["purpose"] for _, body in asked.calls}) > 1 and len({tuple(c["name"] for c in body["candidates"]) for _, body in asked.calls}) == len(asked.calls)
    with pytest.raises(ev.MeasureError):
        ev.rank200_p95_ms(asked, dev, [r for r in pairs if r["kind"] == "method"])


def ranks_of(trained, tmp_path, url):
    path = tmp_path / "champion_ranks.json"
    assert ev.main(["ranks", "--url", url, "--devset", str(trained.pack / "devset.jsonl"), "--gate", str(trained.gate), "--out", str(path)]) == 0
    return path


def test_worse_part_fails_and_the_order_file_holds_no_text(trained, tmp_path, loader, monkeypatch):
    """현행 판보다 거꾸로 매기는 판: 부분마다의 차이가 통째로 0 아래. 순서 파일에는 자리 번호와 답의 수만"""
    with kit.serve(loader, monkeypatch) as url:
        _, first = run(trained, tmp_path, url)
        ranks = ranks_of(trained, tmp_path, url)
    champion = tmp_path / "champion.json"
    champion.write_text(json.dumps(first))
    kept = json.loads(ranks.read_text(encoding="utf-8"))
    assert set(kept) == {"devset_sha", "model_version", "data_hash", "orders", "answers"} and all(type(i) is int for o in kept["orders"] for i in o)
    assert kept["answers"] == first["answers"] and kept["model_version"] == first["model_version"]  # 답의 수도 숫자뿐. 게이트가 센 것과 같음
    with kit.serve(changed_rank(loader, lambda p, n, order: order[::-1]), monkeypatch) as url:
        got, r = run(trained, tmp_path, url, "code", champion=champion, champion_ranks=ranks)
        assert (got, r["cells"]["slices"]) == (1, "fail") and r["slices"]["kind"]["package"]["diff"]["hi"] < 0
        assert any("package" in x and "%포인트(99.4% 구간" in x for x in r["reasons"]) and r["slices"]["kind"]["package"]["state"] == "fail" and r["slice_interval"] == 0.994
        for change in ({"model_version": "other"}, {"devset_sha": "0" * 64}, {"orders": kept["orders"][1:]}):
            ranks.write_text(json.dumps({**kept, **change}))
            assert run(trained, tmp_path, url, "code", champion=champion, champion_ranks=ranks)[1]["cells"]["slices"] == "not_measured"


def test_the_current_version_is_scored_again_when_its_report_is_gone(trained, tmp_path, loader, monkeypatch):
    """평가 기록이 지워진 러너(#626): 순서에서 다시 낸 값이 보고서로 견준 것과 한 글자도 다르지 않고, 나빠진 판은 똑같이 떨어짐"""
    timed = {"p95_ms", "rank200_p95_ms"}  # 잴 때마다 다른 칸
    with kit.serve(loader, monkeypatch) as url:
        _, first = run(trained, tmp_path, url)
        ranks = ranks_of(trained, tmp_path, url)
        champion = tmp_path / "champion.json"
        champion.write_text(json.dumps(first))
        want, again = (run(trained, tmp_path, url, "code", champion_ranks=ranks, **how) for how in ({"champion": champion}, {"champion_model": first["model_version"]}))
        assert again[0] == want[0] == 0 and {k: v for k, v in again[1].items() if k not in timed} == {k: v for k, v in want[1].items() if k not in timed}
        assert run(trained, tmp_path, url, champion_model=first["model_version"])[0] == 2  # 첫 판이라며 현행 판을 줌
        kept = json.loads(ranks.read_text(encoding="utf-8"))
        for change in ({"model_version": "other"}, {"devset_sha": "0" * 64}, {"orders": kept["orders"][1:]}):  # 다른 모델이나 다른 문제로 잰 순서는 받지 않음
            ranks.write_text(json.dumps({**kept, **change}))
            got, r = run(trained, tmp_path, url, "code", champion_model=first["model_version"], champion_ranks=ranks)
            assert got == 2 and {r["cells"][c] for c in ("champion", "domain_champion", "slices")} == {"not_measured"}
        ranks.write_text(json.dumps(kept))
    with kit.serve(changed_rank(loader, lambda p, n, order: order[::-1]), monkeypatch) as url:
        assert run(trained, tmp_path, url, "code", champion_model=first["model_version"], champion_ranks=ranks)[1]["cells"]["slices"] == "fail"


def test_the_scores_made_again_by_hand():
    """문제 넷 가운데 하나만 놓침(위 셋 밖): 놓침 0.25, 구간은 0 부터 1 쪽으로 넓음. 도메인마다도"""
    dev = [{"group": g, "domain": d, "candidates": [{"text": str(i), "kind": "package", "label4": "used" if i == 0 else "no"} for i in range(5)]}
           for g, d in (("a", "space"), ("b", "space"), ("c", "bio"), ("e", "bio"))]
    gate = {"devset_sha256": "s", "k": 3, "bootstrap": {"n": 1000, "seed": 0, "interval": 0.95}, "rules": {"domains": ["space", "bio", "medical"]}}
    hit, miss = [0, 1, 2, 3, 4], [1, 2, 3, 4, 0]
    got = ev.champion_again({"devset_sha": "s", "model_version": "m", "orders": [hit, hit, hit, miss]}, "m", dev, gate)
    assert (got["miss10"], got["miss10_lo"], got["devset_sha"], got["model_version"]) == (0.25, 0, "s", "m") and 0.5 <= got["miss10_hi"] <= 1
    assert {d: (v["miss10"], v["lo"], v["hi"]) for d, v in got["domain_json"].items()} == {"space": (0, 0, 0), "bio": (0.5, 0, 1)}  # 문제가 없는 도메인은 뺌


def test_reasons_on_the_screen_are_words(trained, tmp_path, loader, monkeypatch):
    """운영 화면에 보이는 까닭: 왜 못 쟀고 무엇을 할지 한 번, 그리고 못 잰 것의 이름. 안쪽 이름은 없음"""
    with kit.serve(loader, monkeypatch) as url:
        got, r = run(trained, tmp_path, url, "data", champion_model="m", champion_trouble="이미지가 없음. 되살릴 것")
    assert got == 2 and r["reasons"] == ["이미지가 없음. 되살릴 것", "처음 보는 분야를 푼 기록이 없음", "현행 판과의 비교: 재지 못함", "도메인마다 현행 판과의 비교: 재지 못함",
                                         "부분마다 현행 판과의 비교: 재지 못함", "처음 보는 분야에서 현행 판과의 비교: 재지 못함"]
    assert set(ev.CELL_NAMES) == set(r["cells"])


def changed_rank(loader, change):
    def load():
        p, card = loader()
        old = p.rank
        p.rank = lambda purpose, names, kinds=None, x=None: change(purpose, names, old(purpose, names, kinds, x))
        return p, card
    return load


def test_scores_are_reported_but_never_judged(trained, tmp_path, loader, monkeypatch):
    """점수가 실제 비율과 크게 어긋나거나 아예 없어도, 순서가 같으면 판정과 까닭은 그대로"""
    seen = []
    for change in (None, lambda p, n, order: [(i, 0.99) for i, _ in order], lambda p, n, order: [(i, None) for i, _ in order]):
        with kit.serve(changed_rank(loader, change) if change else loader, monkeypatch) as url:
            seen.append(run(trained, tmp_path, url))
    dev = ev.read_devset(trained.pack / "devset.jsonl", ev.read_gate(trained.gate)[0]["devset_sha256"])
    rows = [c["label4"] == "used" for e in dev for c in e["candidates"]]
    first, high, none = (r for _, r in seen)
    assert first["calibration"]["n"] == len(rows) and first["calibration"]["used"] == sum(rows)
    assert sum(first["answers"][k] for k in ("use", "unclear", "irrelevant")) == len(rows) and none["answers"] is None
    assert high["answers"] == {"use": len(rows), "unclear": 0, "irrelevant": 0, "unsure": 0, "bins": [0] * 19 + [len(rows)]}
    assert high["calibration"]["ece"] == pytest.approx(0.99 - sum(rows) / len(rows)) and none["calibration"] is None
    for got, r in seen:
        assert got == 0 and (r["verdict"], r["reasons"], r["cells"], r["miss10"]) == ("passed", [], first["cells"], first["miss10"])


def test_good_model_passes_then_redeploy_compares(trained, tmp_path, loader, monkeypatch):
    with kit.serve(loader, monkeypatch) as url:
        got, first = run(trained, tmp_path, url)
        assert (got, first["verdict"], first["reasons"]) == (0, "passed", [])
        assert set(first["domain_json"]) == {"space"} and first["cells"]["champion"] == "not_applicable"
        assert set(first["slices"]) == {"domain", "kind"} and "diff" not in first["slices"]["kind"]["package"] and first["warnings"] == []
        # 합친 값은 그대로: 부분마다의 값은 같은 셈을 나눠 본 것
        assert first["slices"]["domain"]["space"]["recall"] == pytest.approx(1 - first["domain_json"]["space"]["miss10"])
        assert first["rank200_p95_ms"] > 0 and first["cells"]["rank200"] == "pass" and first["cells"]["slices"] == "not_applicable"
        assert first["recall"] == pytest.approx(1 - first["miss10"]) and first["k"] == 3 and first["version"] == "0.0.1"
        assert "fake-" not in json.dumps(first)
        assert set(first["extras"]) == {"hit", "precision", "f1", "accuracy", "roc_auc"} and first["simple_diff"]["hi"] < 0
        champion = tmp_path / "champion.json"
        champion.write_text(json.dumps(first))
        ranks = ranks_of(trained, tmp_path, url)
        got, second = run(trained, tmp_path, url, "redeploy", champion=champion, champion_ranks=ranks)
        assert second["slices"]["kind"]["package"]["diff"] == {"mean": 0, "lo": 0, "hi": 0}
        assert run(trained, tmp_path, url, "redeploy", champion=champion)[1]["cells"]["slices"] == "not_measured"  # 현행 판의 순서를 안 줌
        assert got == 0 and second["champion_miss10"] == first["miss10"] and second["cells"]["domain_champion"] == "pass"
        assert run(trained, tmp_path, url, "redeploy")[0] == 2           # 현행 판의 값을 안 줌
        assert run(trained, tmp_path, url, champion=champion)[0] == 2    # 첫 판이라며 현행 판의 값을 줌
        same = {"domain": ["space"] * 4, "group": list("abcd"), "kind": ["package"] * 4, "champion": {"recall": [0.5] * 4}}
        for new, want, state in ((0.5, 0, "pass"), (0.4, 1, "fail"), (None, 2, "not_measured")):  # 다시 학습한 판은 처음 보는 분야도 봄
            (tmp_path / "u.json").write_text(json.dumps({**same, "candidate": {"recall": [new] * 4}}))
            got, r = run(trained, tmp_path, url, "model", champion=champion, champion_ranks=ranks, unseen=tmp_path / "u.json")
            assert (got, r["cells"]["unseen"]) == (want, state) and any("처음 보는 분야" in x for x in r["reasons"]) == (want > 0)
        assert run(trained, tmp_path, url, "model", champion=champion, champion_ranks=ranks)[1]["cells"]["unseen"] == "not_measured"  # 파일을 안 줌
        champion.write_text(json.dumps({**first, "devset_sha": "0" * 64}))
        assert run(trained, tmp_path, url, "code", champion=champion)[0] == 2
        assert run(trained, tmp_path, url, memory_bytes=None)[0] == 2
        assert run(trained, tmp_path, url, memory_bytes=0)[0] == 2
        assert run(trained, tmp_path, url, image_bytes=-1)[0] == 2
        assert run(trained, tmp_path, url, image_bytes=10**9 + 1)[0] == 1


@pytest.mark.parametrize("answer", kit.Q64)
def test_each_answer_needs_only_new_values(tmp_path, monkeypatch, answer):
    """세 안 모두 두 설정 파일의 값만 채우면 학습부터 게이트까지 돎. 고르지 않은 기준도 보고서에 남음"""
    rule, least, features = kit.Q64[answer]
    pack, dev_sha = kit.write_pack(tmp_path / "data")
    gate = kit.write_gate(tmp_path / "gate.yaml", dev_sha, simple_rule=rule, min_recall_at_k=least)
    out, conf = tmp_path / "out", kit.write_config(tmp_path / "c.yaml", features)
    assert train.run(train.parse(["--data", str(pack), "--out", str(out), "--gate", str(gate), "--config", str(conf)]), kit.FakeEncoder()) == 0
    from argparse import Namespace

    from app import model
    with kit.serve(lambda: model.load(out, kit.FakeEncoder()), monkeypatch) as url:
        got, r = run(Namespace(pack=pack, out=out, gate=gate), tmp_path, url)
    assert (got, r["simple_rule"], set(r["baselines"])) == (0, rule, {"random", "used_by_similar_10"})
    assert r["simple_diff"] == r["baselines"][rule]["diff"] and r["random_miss10"] == r["baselines"][rule]["miss10"]
    assert r["baselines"]["random"]["miss10"] == pytest.approx(0.85)  # 20개 가운데 셋을 씀, 위 셋: 3 × 3/20 / 3


def test_blank_gate_measures_nothing(trained, tmp_path, loader, monkeypatch):
    with kit.serve(loader, monkeypatch) as url:
        got, r = run(trained, tmp_path, url, gate=kit.write_gate(tmp_path / "g.yaml", "0" * 64, simple_rule=None))
        assert got == 2 and "Q64" in r["reasons"][0]
        for change in ({"simple_rule": "근거 없음"}, {"min_recall_at_k": 0}, {"min_recall_at_k": 1.1}):
            assert run(trained, tmp_path, url, gate=kit.write_gate(tmp_path / "g.yaml", "0" * 64, **change))[0] == 2


def test_random_baseline_is_the_expected_value():
    """20개 가운데 다섯을 쓴 문제: 위 셋에 드는 평균은 3 × 5/20 = 0.75, 만점 3 → recall 0.25. 같은 그룹의 문제는 먼저 평균"""
    def ask(repo, used):
        return {"group": repo, "repo": f"{repo}{used}", "domain": "space", "candidates": [{"label4": "used" if i < used else "unknown"} for i in range(20)]}
    assert ev.by_group(ev.random_misses([ask("x", 5), ask("x", 1), ask("y", 5)], 3)) == pytest.approx([0.8, 0.75])


def test_reversed_ranking_fails(trained, tmp_path, loader, monkeypatch):
    with kit.serve(changed_rank(loader, lambda p, n, order: order[::-1]), monkeypatch) as url:
        got, r = run(trained, tmp_path, url)
    assert (got, r["verdict"], r["cells"]["random"], r["cells"]["recall"]) == (1, "failed", "fail", "fail")


def test_recall_below_minimum_fails_even_if_all_else_passes(tmp_path, trained, loader, monkeypatch):
    """쓰인 후보 셋 가운데 하나를 늘 맨 뒤로: 놓침 1/3, recall 2/3. 나머지 칸은 모두 통과"""
    dev = kit.devset(used=3)
    pack, dev_sha = kit.write_pack(tmp_path / "data", dev=dev)
    gate = kit.write_gate(tmp_path / "gate.yaml", dev_sha, min_recall_at_k=0.8)
    good = {e["purpose"]: {c["text"] for c in e["candidates"] if c["label4"] == "used"} for e in dev}

    def two_of_three(purpose, names, order):
        if purpose not in good:
            return order
        hit = [i for i, n in enumerate(names) if n in good[purpose]]
        rest = [i for i in range(len(names)) if i not in hit]
        return [(i, 0.5) for i in hit[:2] + rest + hit[2:]]
    with kit.serve(changed_rank(loader, two_of_three), monkeypatch) as url:
        got, r = run(trained, tmp_path, url, devset=pack / "devset.jsonl", gate=gate)
    assert r["recall"] == pytest.approx(2 / 3) and got == 1
    assert [k for k, v in r["cells"].items() if v == "fail"] == ["recall"] and "not_measured" not in r["cells"].values()


def test_same_model_is_held_to_the_score_of_its_own_release(tmp_path, trained, loader, monkeypatch):
    """예외 없음(결정 082 '더함': R4 부터 0.50). recall 0.44 인 모델은 R3 에서 통과하지만, 바로 그 모델로 하는 R5a 는 떨어짐"""
    dev = kit.devset(used=3)
    pack, dev_sha = kit.write_pack(tmp_path / "data", dev=dev)
    good = {e["purpose"]: ({c["text"] for c in e["candidates"] if c["label4"] == "used"}, 2 if n % 3 == 0 else 1) for n, e in enumerate(dev)}

    def some(purpose, names, order):  # 문제 셋 가운데 하나는 둘을, 나머지는 하나를 위로
        if purpose not in good:
            return order
        used, k = good[purpose]
        hit = [i for i, n in enumerate(names) if n in used]
        return [(i, 0.5) for i in hit[:k] + [i for i in range(len(names)) if i not in hit] + hit[k:]]
    gate = kit.write_gate(tmp_path / "gate.yaml", dev_sha, min_recall_at_k={"R1": 0.4, "R4": 0.5})
    champion = tmp_path / "champion.json"
    with kit.serve(changed_rank(loader, some), monkeypatch) as url:
        monkeypatch.setattr(ev, "release_name", lambda: "R3")
        code, first = run(trained, tmp_path, url, devset=pack / "devset.jsonl", gate=gate)
        assert code == 0 and 0.4 < first["recall"] < 0.5 and first["min_recall"] == 0.4
        champion.write_text(json.dumps(first))
        ranks = tmp_path / "ranks.json"
        assert ev.main(["ranks", "--url", url, "--devset", str(pack / "devset.jsonl"), "--gate", str(gate), "--out", str(ranks)]) == 0
        monkeypatch.setattr(ev, "release_name", lambda: "R5a")
        code, drill = run(trained, tmp_path, url, "incident", champion=champion, champion_ranks=ranks, devset=pack / "devset.jsonl", gate=gate)
    assert drill["model_sha256"] == first["model_sha256"] and drill["min_recall"] == 0.5
    assert code == 1 and [k for k, v in drill["cells"].items() if v == "fail"] == ["recall"]


def test_cannot_measure_is_2(trained, tmp_path, loader, monkeypatch):
    assert run(trained, tmp_path, "http://127.0.0.1:9")[0] == 2
    with kit.serve(changed_rank(loader, lambda p, n, order: order if len(n) == 5 else order[1:]), monkeypatch) as url:
        got, r = run(trained, tmp_path, url)
        assert got == 2 and "한 번씩" in r["reasons"][0]
        monkeypatch.setenv("FOGMAP_JUDGE_TOKEN", "wrong")
        assert run(trained, tmp_path, url)[0] == 2
        other = kit.write_gate(tmp_path / "g.yaml", "0" * 64)
        assert run(trained, tmp_path, url, gate=other)[0] == 2
        pairs = tmp_path / "pairs.jsonl"
        pairs.write_bytes((trained.pack / "pairs.jsonl").read_bytes() + b"\n")
        got, r = run(trained, tmp_path, url, pairs=pairs)
        assert got == 2 and "학습 짝" in r["reasons"][0]  # 규칙과 모델이 다른 자료를 봄
        loose = kit.write_gate(tmp_path / "g2.yaml", "0" * 64, simple="lower")
        assert run(trained, tmp_path, url, gate=loose)[0] == 2


def test_command_crash_is_2_not_1(tmp_path):
    p = subprocess.run([sys.executable, str(kit.JUDGE / "evaluate.py"), "--url", "x", "--devset", "x", "--pairs", "x", "--card", "x", "--kind", "code",
                        "--gate", "none", "--out", str(tmp_path / "r.json")], capture_output=True, env={"PATH": ""})
    assert p.returncode == 2
