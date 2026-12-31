"""처음 보는 분야 검사(judge/unseen.py, 결정 154). 가짜 자료와 가짜 임베딩만 씀"""
import json
import shutil
import sys

import evaluate as ev
import judgekit as kit
import pytest
import train
import unseen

DOMAINS = ("space", "bio", "traffic")


def pairs():
    """도메인 셋, 저마다 연구 서른. 도메인마다 이름을 따로 쓰고, 널리 쓰는 이름 몇은 함께 씀"""
    out = []
    for d, name in enumerate(DOMAINS):
        for n in range(30):
            month = f"20{10 + n // 12}-{n % 12 + 1:02d}"
            for k in range(6):
                shared = k == 5
                used = {"label": 1, "label4": "used"} if k < 3 or shared else {"label": 0, "label4": "unknown"}
                what = f"공용{n % 12}" if shared else f"{name} {kit.TOPICS[(n + (0 if k < 3 else k + 3)) % 12]} 도구{(n * 3 + k) % 25}"
                out.append({"repo": f"fake/{name}{n}", "paper": f"{name}{n}", "group": f"g-{name}{n}", "purpose": f"{name} {kit.TOPICS[n % 12]}의 연구 {n}", "candidate": what,
                            "kind": "package", "fold": n % 3, "month": month, "about": "", "domain": name, "sure": 1, **used})
    return out


def config():
    return {"learner": "logreg", "features": ["name", "near20r"], "seed": 0, "blank": 0.2, "params": {"l2": 1.0}}


def row(paper, repo, group, domain="bio"):
    return {**pairs()[0], "paper": paper, "repo": repo, "group": group, "domain": domain}


def test_nothing_of_the_held_out_domain_is_left():
    """도메인뿐 아니라 그룹, 논문, 저장소로 이어진 논문도 빠짐. 글자의 크기가 달라도"""
    rows = pairs() + [row("same-group", "fake/x", "g-space0"), row("same-repo", "FAKE/space0", "new"), row("SPACE0", "fake/y", "other"), row("ok", "fake/ok", "ok")]
    left = unseen.left_after(rows, rows, "space")
    assert {r["domain"] for r in left} == {"bio", "traffic"} and {r["paper"] for r in left if r["domain"] == "bio"} == {*(f"bio{n}" for n in range(30)), "ok"}


def test_every_row_of_a_linked_paper_is_left_out():
    """한 논문에 저장소가 여럿이면, 겹친 저장소의 줄뿐 아니라 그 논문의 줄이 모두 빠짐. 다른 저장소로 이어진 논문도"""
    rows = [row("s", "r/one", "g1", "space"),
            row("b", "r/one", "g2"), row("b", "r/two", "g2"),      # b 는 r/one 으로 뺀 도메인과 이어짐. r/two 의 줄도 빠져야 함
            row("c", "r/two", "g3"), row("c", "r/three", "g3"),    # c 는 b 의 r/two 로 이어짐
            row("d", "r/four", "g3", "traffic"),                   # d 는 c 와 그룹이 같음
            row("free", "r/five", "g5"), row("free", "r/six", "g5")]
    assert [(r["paper"], r["repo"]) for r in unseen.left_after(rows, rows, "space")] == [("free", "r/five"), ("free", "r/six")]


def test_links_seen_only_in_the_other_pack_count_too():
    """앞 판이 배운 자료에는 이음이 적혀 있지 않아도, 문제를 낸 자료에서 이어진 논문이면 빠짐"""
    whole = [row("s", "r/one", "g1", "space"), row("b", "r/one", "g1"), row("b", "r/two", "g1")]
    old = [row("b", "r/two", "old7"), row("free", "r/five", "old8")]
    assert [r["paper"] for r in unseen.left_after(old, whole, "space")] == ["free"]


def test_a_group_number_means_nothing_in_another_pack():
    """그룹 번호는 자료 판마다 새로 붙음. 번호가 우연히 같은 상관없는 논문은 남고, 논문이나 저장소로 이어진 것과 한 판 안에서 그룹이 같은 것은 빠짐"""
    whole = [row("s", "r/one", "g1", "space"), row("t", "r/ten", "g1"), row("far", "r/far", "g2")]
    old = [row("far", "r/far", "g1"), row("other", "r/other", "g1"),   # 앞 판의 g1 은 문제를 낸 자료의 g1 과 다른 묶음
           row("t", "r/t2", "g7"), row("u", "r/u", "g7"),             # t 는 문제를 낸 자료에서 s 와 같은 그룹, u 는 앞 판에서 t 와 같은 그룹
           row("v", "r/one", "g8")]                                   # v 는 저장소로
    assert [r["paper"] for r in unseen.left_after(old, whole, "space")] == ["far", "other"]


def test_the_model_never_sees_the_held_out_domain(monkeypatch):
    """가르치는 줄에도 쓴 기록에도 없음. 문제는 뺀 도메인의 것이고 다른 도메인의 먼저 나온 연구만 봄"""
    rows, seen = pairs(), []
    asked, make, fit, values = unseen.ask(rows, DOMAINS), train.make_record, train.fit_table, train.taught_values
    monkeypatch.setattr(train, "make_record", lambda p, *a: seen.append(("기록", {r["domain"] for r in p})) or make(p, *a))
    monkeypatch.setattr(train, "taught_values", lambda r, *a: seen.append(("값", {x["domain"] for x in r}, {x["fold"] for x in r})) or values(r, *a))
    monkeypatch.setattr(train, "fit_table", lambda v, y, cfg, asks: seen.append(("배움", {p.rstrip("0123456789") for p, _ in asks})) or fit(v, y, cfg, asks))
    got = unseen.solve(rows, rows, asked, train.Once(kit.FakeEncoder()), config())
    assert set(got) == set(asked) == set(DOMAINS) and all(len(got[d]) == len(asked[d]) > 5 for d in DOMAINS)
    for i, d in enumerate(sorted(DOMAINS)):
        rest = set(DOMAINS) - {d}
        assert seen[4 * i:4 * i + 4] == [("기록", rest), ("값", rest, {0, 1, 2}), ("배움", rest), ("값", {d}, {-1})]
        assert all(len(q) == 20 and {r["domain"] for r in q} == {d} and 2 <= sum(t) <= 10 for q, t in asked[d])
    assert all(0 <= x <= 1 for v in got.values() for x in v)


def test_only_the_gate_domains_are_asked():
    """웹에서 더한 줄(other)은 문제를 내지 않음(#631). 정한 도메인의 문제가 하나도 없으면 멈춤"""
    rows = pairs() + [{**r, "domain": "other", **{k: "web-" + r[k] for k in ("repo", "paper", "group")}} for r in pairs() if r["domain"] == "bio"]
    assert unseen.ask(rows, ["other"])["other"] and set(unseen.ask(rows, DOMAINS)) == set(DOMAINS)
    with pytest.raises(SystemExit):
        unseen.ask(rows, [*DOMAINS, "medical"])


def folder(path, domains=DOMAINS):
    """진짜 코드로 된 judge 폴더. 임베딩만 가짜로"""
    path.mkdir()
    for name in ("train.py", "check.py", "unseen.py", "evaluate.py", "change_kind.py", "prepare_exclude.py"):
        shutil.copy(kit.JUDGE / name, path / name)
    shutil.copytree(kit.JUDGE / "app", path / "app", ignore=shutil.ignore_patterns("__pycache__"))
    kit.write_config(path / "model_config.yaml", config()["features"])
    kit.write_gate(path / "gate.yaml", "0" * 64, domains=list(domains))
    (path / "app" / "encoder.py").write_text(f"import sys\nsys.path.append({str(kit.JUDGE.parent / 'tests' / 'judge')!r})\nDIM = 384\n\n\nclass E5Small:\n    ident = {path.name!r}\n\n"
                                             "    def __init__(self, folder, workers=1): ...\n\n    def encode(self, texts):\n        import judgekit\n        return judgekit.FakeEncoder().encode(texts)\n", encoding="utf-8")
    return path


def test_both_versions_answer_the_same_questions_with_their_own_code(tmp_path):
    """현행 판은 자기 폴더의 코드와 자기가 배운 자료로 풂. 나온 파일에 글과 이름이 없음. 그 파일로 게이트의 값이 나옴"""
    import subprocess
    now, old, data, other = folder(tmp_path / "now"), folder(tmp_path / "old"), tmp_path / "data", tmp_path / "other"
    text = (old / "app" / "model.py").read_text(encoding="utf-8")
    (old / "app" / "model.py").write_text(text + "\n\nSCORES['logreg'] = lambda x, p: -score_linear(x, p)  # 거꾸로 세우는 판\n", encoding="utf-8")
    for d in (data, other):
        d.mkdir()
        (d / "pairs.jsonl").write_text("\n".join(json.dumps(r) for r in pairs()), encoding="utf-8")
    (data / "devset.jsonl").write_text("읽으면 안 되는 시험 묶음", encoding="utf-8")

    def go(*more):
        subprocess.run([sys.executable, str(now / "unseen.py"), "--data", str(data), "--encoder", "x", "--out", str(tmp_path / "u.json"), *more], check=True, timeout=120)
        raw = (tmp_path / "u.json").read_text(encoding="utf-8")
        return raw, json.loads(raw)
    raw, got = go("--champion", str(old), "--champion-encoder", "y", "--champion-data", str(other))
    assert (got["candidate"]["encoder"], got["champion"]["encoder"]) == ("now", "old")
    assert len(got["domain"]) == len(got["group"]) == len(got["kind"]) == len(got["candidate"]["recall"]) == len(got["champion"]["recall"])
    assert "도구" not in json.loads(json.dumps(raw)) and "fake/" not in raw and "공용" not in json.dumps(got, ensure_ascii=False)
    s = ev.unseen_domains(got, {"n": 200, "seed": 0, "interval": 0.95})
    assert set(s["domains"]) == set(DOMAINS) and s["questions"] == len(got["domain"]) and s["recall"] > s["champion_recall"] and s["diff"]["mean"] > 0
    (other / "pairs.jsonl").write_text("\n".join(json.dumps({**r, "label": 1 - r["label"], "label4": "unknown" if r["label"] else "used"}) for r in pairs()), encoding="utf-8")
    again = go("--champion", str(now), "--champion-encoder", "y", "--champion-data", str(other))[1]
    assert again["candidate"]["recall"] == got["candidate"]["recall"] != again["champion"]["recall"]  # 코드가 같아도 배운 자료가 다르면 다름
    assert "champion" not in go()[1]  # 첫 판


def test_the_same_version_against_itself_is_zero_and_passes(tmp_path):
    """R4 대 R4 처럼 코드와 자료와 임베딩이 같으면 문제마다 똑같이 풀어 차이가 0 이고 게이트를 지남"""
    import subprocess

    import yaml
    now, old, data = folder(tmp_path / "now"), folder(tmp_path / "old"), tmp_path / "data"
    data.mkdir()
    (data / "pairs.jsonl").write_text("\n".join(json.dumps(r) for r in pairs()), encoding="utf-8")
    subprocess.run([sys.executable, str(now / "unseen.py"), "--data", str(data), "--encoder", "x", "--champion", str(old), "--champion-encoder", "y", "--out", str(tmp_path / "u.json")], check=True, timeout=120)
    got = json.loads((tmp_path / "u.json").read_text(encoding="utf-8"))
    gate = yaml.safe_load(kit.GATE.read_text(encoding="utf-8"))
    s = ev.unseen_domains(got, gate["bootstrap"])
    zero = {"mean": 0, "lo": 0, "hi": 0}
    assert got["candidate"]["recall"] == got["champion"]["recall"] and 0 < s["recall"] == s["champion_recall"]
    assert s["diff"] == zero and all(x["diff"] == zero for part in ("domains", "kinds") for x in s[part].values())
    assert ev.unseen_state({**gate["rules"], "domains": list(DOMAINS), "kinds": ["package"]}, s) == "pass"


BOOT = {"n": 200, "seed": 0, "interval": 0.95}


def result(new, old, **change):
    n = len(new)
    return {"domain": ["space"] * n, "kind": ["package"] * n, "group": [f"g{i}" for i in range(n)], "candidate": {"recall": new}, "champion": {"recall": old}, **change}


def test_each_kind_is_reported_and_tools_with_methods_together():
    got = ev.unseen_domains(result([1.0, 0.0, 1.0, 1.0], [1.0, 1.0, 0.0, 1.0], kind=["task", "package", "method", "package"]), BOOT)["kinds"]
    assert {k: (v["questions"], v["diff"]["mean"]) for k, v in got.items()} == {"task": (1, 0), "package": (2, -0.5), "method": (1, 1), "tools_and_methods": (3, 0)}
    assert set(ev.unseen_domains(result([1.0], [1.0], kind=["task"]), BOOT)["kinds"]) == {"task"}


def test_difference_is_paired_and_counted_by_group():
    got = ev.unseen_domains(result([1.0, 0.0, 1.0], [0.0, 0.0, 1.0], group=["a", "a", "b"]), BOOT)
    assert (got["questions"], got["groups"]) == (3, 2) and got["recall"] == pytest.approx(0.75) and got["champion_recall"] == pytest.approx(0.5)
    assert got["diff"]["mean"] == pytest.approx(0.25) and (got["diff"]["lo"], got["diff"]["hi"]) == (0.0, 0.5)


@pytest.mark.parametrize("change", [{"group": ["a"]}, {"domain": []}, {"champion": {"recall": [0.5]}}, {"champion": {"recall": [0.5, None]}}, {"champion": {"recall": [0.5, 2]}}])
def test_a_broken_file_is_not_measured(change):
    with pytest.raises(ev.MeasureError):
        ev.unseen_domains(result([0.5, 0.5], [0.5, 0.5], **change), BOOT)


def test_workers_follow_the_cores_it_may_use(monkeypatch):
    """코어를 묶으면 임베딩의 일꾼도 그만큼만(#676). 묶을 수 없는 곳에서는 기계의 코어 수"""
    from app import encoder
    seen = []
    monkeypatch.setattr(encoder, "E5Small", lambda folder, workers: seen.append(workers))
    monkeypatch.setattr(unseen.os, "cpu_count", lambda: 30)
    monkeypatch.setattr(unseen.os, "sched_getaffinity", lambda _: {0, 1, 2, 3}, raising=False)
    unseen.encoder_of("x")
    monkeypatch.delattr(unseen.os, "sched_getaffinity")
    unseen.encoder_of("x")
    assert seen == [4, 30]
    for name in ("check.py", "table.py", "unseen.py"):
        assert "workers=os.cpu_count()" not in (unseen.HERE / name).read_text(encoding="utf-8"), name
