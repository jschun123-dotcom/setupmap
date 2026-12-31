"""#216 견주기 계약: 네 라벨 규칙, 다듬기 묶음(누수 없음·평가 과제 빼기), 놓침 비율, LLM 순서 읽기, 둘 함께, 표"""
import json

import pytest

from fogmap import judge_compare as jc
from fogmap import public_pairs as pp


def row(repo, cand, label, kind="package", sure=1, domain="space", purpose=None):
    return {"repo": repo, "group": repo, "domain": domain, "purpose": purpose or f"목적 {repo}",
            "candidate": cand, "kind": kind, "src": "dep-file", "sure": sure, "label": label}


KW = {"s/a": "galax", "s/b": "galax", "s/c": "galax", "s/d": "planet", "b/x": "gene", "b/y": "gene"}


def base_rows():
    return [
        row("s/a", "astropy https://pypi.org/project/astropy", 1),
        row("s/a", "Some Paper https://doi.org/10.1/x", 1, kind="paper", sure=0),
        row("s/b", "photutils https://pypi.org/project/photutils", 1),
        row("s/c", "photutils https://pypi.org/project/photutils", 1),
        row("s/d", "numpy https://pypi.org/project/numpy", 1),
        row("s/a", "numpy https://pypi.org/project/numpy", 1),
        row("s/b", "numpy https://pypi.org/project/numpy", 1),
        row("b/x", "scanpy https://pypi.org/project/scanpy", 1, domain="bio"),
        row("b/y", "scanpy https://pypi.org/project/scanpy", 1, domain="bio"),
    ]


# ---------- 네 라벨 ----------

def test_label_used_and_inferred_unknown():
    idx = jc.LabelIndex(base_rows(), KW)
    assert idx.label("s/a", "astropy https://pypi.org/project/astropy", 1, 1) == "used"
    assert idx.label("s/a", "Some Paper https://doi.org/10.1/x", 1, 0) == "unknown"


def test_label_unfit_when_only_other_domain_used_it():
    idx = jc.LabelIndex(base_rows(), KW)
    assert idx.label("s/a", "scanpy https://pypi.org/project/scanpy", 0, 1) == "unfit"


def test_label_fit_alt_needs_same_keyword_two_repos_and_not_frequent():
    idx = jc.LabelIndex(base_rows(), KW, frequent_frac=0.5)
    # photutils: 같은 낱말(galax) 다른 저장소 s/b·s/c 둘이 씀 → 대안
    assert idx.label("s/a", "photutils https://pypi.org/project/photutils", 0, 1) == "fit_alt"
    # s/d 는 낱말이 planet → 같은 낱말 쓴 곳 없음 → 모름
    assert idx.label("s/d", "photutils https://pypi.org/project/photutils", 0, 1) == "unknown"
    # numpy 는 6곳 중 3곳(0.5 이상) → 흔한 이름이라 대안으로 치지 않음
    assert idx.label("s/c", "numpy https://pypi.org/project/numpy", 0, 1) == "unknown"


def test_label_negative_nobody_used_is_unknown():
    idx = jc.LabelIndex(base_rows(), KW)
    assert idx.label("s/a", "never https://pypi.org/project/never", 0, 1) == "unknown"


def test_label_counts_cover_all_four():
    rows = jc.add_labels4(base_rows(), jc.LabelIndex(base_rows(), KW))
    c = jc.label_counts(rows)
    assert set(c) == set(jc.LABELS4) and sum(c.values()) == len(rows)


# ---------- 다듬기 묶음 ----------

def dev_rows():
    rows = []
    for i in range(8):
        dom = "space" if i < 6 else "bio"
        repo = f"r/{i}"
        for j in range(3):
            rows.append(row(repo, f"pkg{i}_{j} https://pypi.org/project/pkg{i}-{j}", 1, domain=dom))
            rows.append(row(repo, f"neg{i}_{j} https://pypi.org/project/neg{i}-{j}", 0, domain=dom))
    rows.append(row("r/copy", "pkgc https://pypi.org/project/pkgc", 1, purpose="목적 r/0"))
    return rows


def test_devset_dev_repos_and_same_purpose_not_in_train():
    dev, train, info = jc.make_devset(dev_rows(), {}, {"space": 2, "bio": 1}, pool=10, seed=1)
    names = {e["repo"] for e in dev}
    purposes = {e["purpose"] for e in dev}
    assert len(dev) == 3 and info["dev_repos"] == 3
    assert not names & {r["repo"] for r in train}
    assert not purposes & {r["purpose"] for r in train}
    assert all("label4" in r for r in train)


def test_devset_pool_size_unique_ids_and_used_marked():
    dev, _, _ = jc.make_devset(dev_rows(), {}, {"space": 2}, pool=10, seed=1)
    for e in dev:
        ids = [c["id"] for c in e["candidates"]]
        assert len(ids) == 10 == len(set(ids))
        used = [c for c in e["candidates"] if c["label4"] == "used"]
        assert len(used) == 3 and all(c["text"].startswith(f"pkg{e['repo'][2:]}_") for c in used)


def test_devset_same_seed_same_result_other_seed_differs():
    a = jc.make_devset(dev_rows(), {}, {"space": 2}, pool=10, seed=3)[0]
    b = jc.make_devset(dev_rows(), {}, {"space": 2}, pool=10, seed=3)[0]
    c = jc.make_devset(dev_rows(), {}, {"space": 5}, pool=10, seed=4)[0]
    assert a == b and a != c


def test_devset_excludes_eval_task_repos(tmp_path):
    f = tmp_path / "eval_repos.txt"
    f.write_text("https://github.com/r/0\nhttps://github.com/r/1\n", encoding="utf-8")
    dev, train, info = jc.make_devset(dev_rows(), {}, {"space": 4}, pool=10, seed=0, block=pp.load_block(str(f)))
    seen = {e["repo"] for e in dev} | {r["repo"] for r in train}
    assert not seen & {"r/0", "r/1"}
    assert info["blocked_repos"] == 2 and info["blocked_pairs"] == 12


def test_devset_too_few_repos_errors():
    with pytest.raises(jc.CompareError):
        jc.make_devset(dev_rows(), {}, {"bio": 5}, pool=10)


# ---------- 잴 것 ----------

def test_miss_rate_values():
    order = ["a", "b", "c", "d", "e", "f"]
    assert jc.miss_rate(order, {"a", "f"}, 5) == 0.5
    assert jc.miss_rate(order, {"a", "b"}, 5) == 0
    # 좋은 후보가 k 보다 많으면 분모는 k
    assert jc.miss_rate(order, {"a", "b", "c", "d", "e", "f"}, 2) == 0
    assert jc.miss_rate(order, set(), 5) is None


def entry(n=6, used=("c1", "c2")):
    return {"repo": "r/1", "domain": "space", "purpose": "은하 측광 코드",
            "candidates": [{"id": f"c{i}", "text": f"후보{i}", "kind": "package",
                            "label4": "used" if f"c{i}" in used else ("unfit" if i == n else "unknown")}
                           for i in range(1, n + 1)]}


def test_summarize_and_table():
    e = entry()
    orders = [{"repo": "r/1", "order": ["c6", "c3", "c4", "c5", "c1", "c2"], "seconds": 2.0, "tokens_in": 10,
               "tokens_out": 3, "usd": 0.01, "filled": 1}]
    s = jc.summarize([e], orders, ks=(2, 5))
    assert s["miss"][2] == 1.0 and s["miss"][5] == 0.5
    assert s["unfit5"] == 0.2 and s["tokens_in"] == 10 and s["usd"] == 0.01 and s["filled"] == 1
    md = jc.table([("llm", s)], ks=(2, 5))
    assert "LLM 판정" in md and "놓침@2" in md and "| 1.000 | 0.500 |" in md


def test_summarize_rejects_bad_order():
    with pytest.raises(jc.CompareError):
        jc.summarize([entry()], [{"repo": "r/1", "order": ["c1", "c1", "c2", "c3", "c4", "c5"]}])


# ---------- LLM ----------

def test_parse_order_fills_missing_and_ignores_junk():
    assert jc.parse_order('답: {"order": [3, 1, 3, 9, "x"]}', 4) == ([3, 1, 2, 4], 2)
    assert jc.parse_order("모르겠다", 3) == ([1, 2, 3], 3)
    assert jc.parse_order('{"order": [2,1,3]}', 3) == ([2, 1, 3], 0)


def fake_call(answer_of):
    seen = []

    def call(prompt):
        seen.append(prompt)
        return answer_of(prompt), {"tokens_in": 100, "tokens_out": 5, "usd": 0.001, "model": "fake"}
    return call, seen


def test_llm_rank_maps_numbers_to_ids_and_hides_repo_name():
    call, seen = fake_call(lambda p: json.dumps({"order": [2, 1]}))
    out = jc.rank_llm([entry()], call)
    assert out[0]["order"][:2] == ["c2", "c1"] and out[0]["filled"] == 4
    assert "r/1" not in seen[0] and "은하 측광 코드" in seen[0] and "[6] 후보6" in seen[0]


def test_combo_sends_only_top_and_keeps_rest(tmp_path):
    call, seen = fake_call(lambda p: '{"order": [3, 2, 1]}')
    first = [{"repo": "r/1", "order": ["c4", "c5", "c6", "c1", "c2", "c3"], "seconds": 0.5}]
    out = jc.rank_llm([entry()], call, out_path=tmp_path / "o.jsonl", first=first, top=3)
    assert out[0]["order"] == ["c6", "c5", "c4", "c1", "c2", "c3"]
    assert "후보1" not in seen[0] and out[0]["asked"] == 3 and out[0]["seconds"] >= 0.5


def test_rank_llm_resumes_without_calling_again(tmp_path):
    p = tmp_path / "o.jsonl"
    call, seen = fake_call(lambda p: '{"order": [1]}')
    jc.rank_llm([entry()], call, out_path=p)
    jc.rank_llm([entry()], call, out_path=p)
    assert len(seen) == 1 and len(p.read_text(encoding="utf-8").splitlines()) == 1


def test_orders_from_scores_desc_ties_keep_input_order():
    e = entry(4)
    out = jc.orders_from_scores([e], [{"repo": "r/1", "key": jc.entry_key(e),
                                       "scores": {"c1": 0.1, "c2": 0.9, "c3": 0.5, "c4": 0.5},
                                       "seconds": 3, "tokens_in": 40}])
    assert out[0]["order"] == ["c2", "c3", "c4", "c1"] and out[0]["usd"] == 0
    with pytest.raises(jc.CompareError):
        jc.orders_from_scores([e], [])


def test_train_examples_four_keeps_used_positives_and_drops_fit_alt_negatives():
    tr = [dict(row("s/a", "x", 0), label4="fit_alt"), dict(row("s/a", "y", 0), label4="unfit"),
          dict(row("s/a", "z", 1), label4="used"), dict(row("s/a", "p", 1, kind="paper", sure=0), label4="unknown"),
          dict(row("s/a", "w", 0), label4="unknown")]
    assert len(jc.train_examples(tr)) == 5
    four = jc.train_examples(tr, four=True)
    assert [e["candidate"] for e in four] == ["y", "z", "w"]


def test_train_examples_four_negative_row_marked_used_learns_as_positive():
    tr = [dict(row("s/a", "v", 0), label4="used"), dict(row("s/a", "y", 0), label4="unfit")]
    four = jc.train_examples(tr, four=True)
    assert [(e["candidate"], e["label"]) for e in four] == [("v", 1), ("y", 0)]
    assert [e["label"] for e in jc.train_examples(tr)] == [0, 0]


# ---------- 명령 ----------

def _files(tmp_path):
    pairs = tmp_path / "pairs.jsonl"
    pairs.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in dev_rows()), encoding="utf-8")
    repos = tmp_path / "repos.jsonl"
    repos.write_text(json.dumps({"repo": "r/0", "keyword": "galax"}) + "\n", encoding="utf-8")
    return ["run", "--pairs", str(pairs), "--repos", str(repos), "--dir", str(tmp_path / "out"),
            "--per-domain", "space=2", "--pool", "8"]


def test_main_writes_devset_table_and_record(tmp_path):
    assert jc.main(_files(tmp_path) + ["--methods", "random"]) == 0
    out = tmp_path / "out"
    rec = json.loads((out / "record.json").read_text(encoding="utf-8"))
    assert rec["issue"] == 216 and "random" in rec["results"] and rec["data"]["devset"]
    assert "무작위 순서" in (out / "score.md").read_text(encoding="utf-8")
    assert len((out / "devset.jsonl").read_text(encoding="utf-8").splitlines()) == 2


def test_main_combo_needs_its_judge_first(tmp_path):
    assert jc.main(_files(tmp_path) + ["--methods", "random,combo_judge4"]) == 2
    assert jc.main(_files(tmp_path) + ["--methods", "nope"]) == 2


# ---------- 이어 하기·입력 대조 (PR #220 검토 1 지적 1) ----------

def test_resume_recalls_when_candidates_setting_or_first_stage_change(tmp_path):
    p = tmp_path / "o.jsonl"
    call, seen = fake_call(lambda p: '{"order": [1]}')
    jc.rank_llm([entry()], call, out_path=p, setting="haiku")
    jc.rank_llm([entry()], call, out_path=p, setting="haiku")
    assert len(seen) == 1
    jc.rank_llm([entry()], call, out_path=p, setting="sonnet")
    assert len(seen) == 2
    changed = entry()
    changed["candidates"][0]["text"] = "다른 후보"
    jc.rank_llm([changed], call, out_path=p, setting="sonnet")
    assert len(seen) == 3
    assert len(p.read_text(encoding="utf-8").splitlines()) == 1


def test_combo_resume_recalls_when_first_order_or_top_changes(tmp_path):
    p = tmp_path / "c.jsonl"
    call, seen = fake_call(lambda p: '{"order": [1, 2]}')
    f1 = [{"repo": "r/1", "order": ["c1", "c2", "c3", "c4", "c5", "c6"]}]
    f2 = [{"repo": "r/1", "order": ["c2", "c1", "c3", "c4", "c5", "c6"]}]
    jc.rank_llm([entry()], call, out_path=p, first=f1, top=2)
    jc.rank_llm([entry()], call, out_path=p, first=f1, top=2)
    jc.rank_llm([entry()], call, out_path=p, first=f2, top=2)
    jc.rank_llm([entry()], call, out_path=p, first=f2, top=3)
    assert len(seen) == 3


def test_orders_from_scores_rejects_other_devset():
    e = entry(3)
    sc = {"c1": 1, "c2": 2, "c3": 3}
    with pytest.raises(jc.CompareError):
        jc.orders_from_scores([e], [{"repo": "r/1", "key": "옛열쇠", "scores": sc}])
    with pytest.raises(jc.CompareError):
        jc.orders_from_scores([e], [{"repo": "r/1", "scores": sc}])
    with pytest.raises(jc.CompareError):
        jc.orders_from_scores([e], [{"repo": "r/1", "key": jc.entry_key(e), "scores": {"c1": 1, "c2": 2}}])


def test_entry_key_same_in_kor_script():
    from fogmap import kor_judge as kj
    e = entry()
    assert kj.entry_key(e) == jc.entry_key(e)
    other = entry()
    other["candidates"].reverse()
    assert jc.entry_key(other) != jc.entry_key(e)


# ---------- 붓스트랩 (PR #220 검토 1 지적 3) ----------

def test_bootstrap_ci_rule_and_reproducible():
    assert jc.bootstrap_ci([]) is None
    assert jc.bootstrap_ci([0.3, 0.3, 0.3]) == [0.3, 0.3]
    v = [0.0, 1.0] * 10
    a, b = jc.bootstrap_ci(v, n=200, seed=5), jc.bootstrap_ci(v, n=200, seed=5)
    assert a == b and 0 <= a[0] < 0.5 < a[1] <= 1
    # 규칙에서 직접 계산한 값과 같음
    import random
    rng = random.Random(5)
    means = sorted(sum(rng.choice(v) for _ in v) / len(v) for _ in range(200))
    assert a == [means[5], means[194]]


def test_summarize_keeps_per_repo_and_paired_diff():
    e = entry()
    good = [{"repo": "r/1", "order": ["c1", "c2", "c3", "c4", "c5", "c6"]}]
    bad = [{"repo": "r/1", "order": ["c6", "c5", "c4", "c3", "c1", "c2"]}]
    sg, sb = jc.summarize([e], good, ks=(2, 5)), jc.summarize([e], bad, ks=(2, 5))
    assert sg["per_repo"] == {"r/1": 0.0} and sb["per_repo"] == {"r/1": 0.5}
    assert sg["ci"] == [0.0, 0.0]
    d = jc.paired_diff(sb, sg)
    assert d["repos"] == 1 and d["mean"] == 0.5 and d["ci"] == [0.5, 0.5]
    md = jc.table([("llm", sg), ("judge", sb)], ks=(2, 5))
    assert "LLM 판정과의 차이" in md and "판정 모델 2판: 0.500 (0.500~0.500)" in md


def test_resume_recalls_when_prompt_text_changes(tmp_path):
    p = tmp_path / "o.jsonl"
    call, seen = fake_call(lambda p: '{"order": [1]}')
    jc.rank_llm([entry()], call, out_path=p)
    jc.rank_llm([entry()], call, out_path=p)
    assert len(seen) == 1
    other = lambda purpose, texts: "바뀐 요청문\n" + jc.llm_prompt(purpose, texts)  # noqa: E731
    jc.rank_llm([entry()], call, out_path=p, prompt_fn=other)
    assert len(seen) == 2 and seen[1].startswith("바뀐 요청문")
    first = [{"repo": "r/1", "order": ["c1", "c2", "c3", "c4", "c5", "c6"]}]
    jc.rank_llm([entry()], call, out_path=tmp_path / "c.jsonl", first=first, top=2)
    jc.rank_llm([entry()], call, out_path=tmp_path / "c.jsonl", first=first, top=2, prompt_fn=other)
    assert len(seen) == 4


# ---------- PR #220 검토 3 ----------

def big_own_rows():
    """다듬기 저장소 r/0(space)은 자기 후보 14개(쓴 것 4). 채울 후보는 bio 저장소 8곳이 쓴 것 3개씩, 모두 24개"""
    rows = [row("r/0", f"own{j} https://pypi.org/project/own{j}", 1 if j < 4 else 0) for j in range(14)]
    for i in range(1, 9):
        rows += [row(f"b/{i}", f"pkg{i}_{j} https://pypi.org/project/pkg{i}-{j}", 1, domain="bio") for j in range(3)]
    return rows


@pytest.mark.parametrize("pool", [4, 8, 12, 20, 36])
def test_devset_pool_is_total_limit_even_when_own_exceeds_it(pool):
    # 규칙: 후보 수 = pool. 자기 후보는 min(own_max 12, pool)까지, 나머지는 남이 쓴 후보
    dev, _, _ = jc.make_devset(big_own_rows(), {}, {"space": 1}, pool=pool, seed=0)
    cands = dev[0]["candidates"]
    assert len(cands) == pool == len({c["id"] for c in cands})
    assert sum(1 for c in cands if c["text"].startswith("own")) == min(12, pool)


def test_devset_errors_when_cannot_fill_pool():
    # 자기 후보 12 + 남의 후보 24 = 36 이 최대 → 37 은 오류(모자란 채로 돌려주지 않음)
    with pytest.raises(jc.CompareError, match="채우지 못함"):
        jc.make_devset(big_own_rows(), {}, {"space": 1}, pool=37, seed=0)


def test_combo_resume_uses_current_first_stage_seconds(tmp_path):
    p = tmp_path / "c.jsonl"
    call, seen = fake_call(lambda p: '{"order": [1, 2]}')
    f = lambda sec: [{"repo": "r/1", "order": ["c1", "c2", "c3", "c4", "c5", "c6"], "seconds": sec}]  # noqa: E731
    a = jc.rank_llm([entry()], call, out_path=p, first=f(0.5), top=2)[0]
    b = jc.rank_llm([entry()], call, out_path=p, first=f(2.0), top=2)[0]
    assert len(seen) == 1
    assert a["first_seconds"] == 0.5 and b["first_seconds"] == 2.0 and b["llm_seconds"] == a["llm_seconds"]
    assert b["seconds"] == round(a["llm_seconds"] + 2.0, 3)


def test_combo_resume_recalls_old_row_without_llm_seconds(tmp_path):
    p = tmp_path / "c.jsonl"
    call, seen = fake_call(lambda p: '{"order": [1, 2]}')
    first = [{"repo": "r/1", "order": ["c1", "c2", "c3", "c4", "c5", "c6"], "seconds": 0.5}]
    row1 = jc.rank_llm([entry()], call, out_path=p, first=first, top=2)[0]
    old = {k: v for k, v in row1.items() if k not in ("llm_seconds", "first_seconds")}
    p.write_text(json.dumps(old, ensure_ascii=False) + "\n", encoding="utf-8")
    jc.rank_llm([entry()], call, out_path=p, first=first, top=2)
    assert len(seen) == 2


def test_record_has_path_and_hash_of_every_repos_file(tmp_path):
    args = _files(tmp_path)
    second = tmp_path / "repos2.jsonl"
    second.write_text(json.dumps({"repo": "r/1", "keyword": "galax"}) + "\n", encoding="utf-8")
    i = args.index("--repos") + 2
    args = args[:i] + [str(second)] + args[i:]
    assert jc.main(args + ["--methods", "random"]) == 0
    rec_path = tmp_path / "out" / "record.json"
    got = json.loads(rec_path.read_text(encoding="utf-8"))["data"]["repos"]
    assert [g["path"] for g in got] == [args[args.index("--repos") + 1], str(second)]
    before = got[1]["sha256"]
    second.write_text(json.dumps({"repo": "r/1", "keyword": "planet"}) + "\n", encoding="utf-8")
    assert jc.main(args + ["--methods", "random"]) == 0
    after = json.loads(rec_path.read_text(encoding="utf-8"))["data"]["repos"]
    assert after[1]["sha256"] != before and after[0]["sha256"] == got[0]["sha256"]
