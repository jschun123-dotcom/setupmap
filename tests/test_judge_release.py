"""서비스 모델(service/judge)이 잰 것과 같은 피처를 세는지, 새 자료 판의 꼴. 이름은 지어낸 것"""
import pytest

np = pytest.importorskip("numpy")

from fogmap import judge_features as jf
from fogmap import judge_mix as jm
from fogmap import judge_new as jn
from fogmap import judge_release as jl

train, model = jm.service()


def world():
    texts = ["사진에서 별을 찾고 싶다", "밝기 변화를 보고 종류를 나누고 싶다", "잡음을 지우고 싶다", "화면으로 보고 싶다", "앞날을 예측하고 싶다"]
    names = ["Image Classification", "Time Series", "Denoising", "Plot Kit", "forecast-lib", "흔한 것"]
    p = {f"{i:08x}": {"text": f"{texts[i % 5]} {i}", "month": None if i == 7 else f"20{10 + i % 9}-0{1 + i % 8}", "fold": i % 5,
                      "used": {("task", "package")[i % 2]: {n.lower(): n for n in (names[i % 5], names[(i * 3 + 1) % 5], "흔한 것")}}} for i in range(40)}
    return jn.World(p, {})


class Enc:
    ident = "fake"

    def encode(self, texts):
        out = np.stack([np.random.default_rng(sum(map(ord, t)) * 7 + len(t)).standard_normal(384) for t in texts]).astype(np.float32)
        return out / np.linalg.norm(out, axis=1, keepdims=True)


@pytest.fixture
def rows(monkeypatch):
    w = world()
    monkeypatch.setattr(jf, "PUBLIC", {("package", "plot kit"): "interactive charts for images"})
    monkeypatch.setattr(jf, "VECTORS", dict(zip([x["text"] for x in w.p.values()], Enc().encode([x["text"] for x in w.p.values()]))))
    lines = [{"id": i, "kind": k, "name": n, "y": int(n in v)} for i, x in w.p.items() for k, v in x["used"].items()
             for n in ("image classification", "time series", "denoising", "plot kit") if n in w.counts(w.ids(range(5)), k)]
    return w, lines, jl.pack_rows(w, lines, w.ids(range(5)), {})


def test_service_counts_the_same_features_as_the_measured_ones(rows):
    """쓴 기록에서 오는 값. 빈칸 자리도 같아야 함"""
    w, lines, packed = rows
    record, folds = train.make_record(packed, Enc())
    kept = [r for r, _ in train.learned(packed)]
    got = train.taught_values(kept, record, folds, Enc(), ["name", "near20r"])
    want = np.array(jn.columns(w, ["near20r"], lines, set(range(5))))
    assert got.shape == (len(lines), 2) and (np.isnan(got[:, 1]) == (want[:, 1] == 1)).all()
    assert np.allclose(np.nan_to_num(got[:, 1]), want[:, 0], atol=1e-6) and 0 < want[:, 1].mean() < 1 and want[:, 0].max() > 0
    v = dict(zip([r["purpose"] for r in kept], Enc().encode([r["purpose"] for r in kept])))
    assert got[5, 0] == pytest.approx(float(v[kept[5]["purpose"]] @ Enc().encode([kept[5]["candidate"]])[0]), abs=1e-6)


def test_word_rules_are_the_measured_ones():
    """서비스의 낱말 규칙은 피처를 견준 코드(judge_broad.py)의 것과 글자까지 같음. 그 가지가 합쳐진 뒤부터 돎"""
    jb = pytest.importorskip("fogmap.judge_broad")
    assert {f: {v: tuple(x.pattern for x in t) for v, t in vs.items()} for f, vs in model.WORDS.items()} == \
        {f: {v: tuple(x.pattern for x in t) for v, t in vs.items()} for f, vs in jb.RULES.items()}


def test_pack_rows_keep_common_ones_only_as_records(rows):
    _, lines, packed = rows
    assert len([r for r in packed if not r.get("only_record")]) == len(lines)
    common = [r for r in packed if r["candidate"] == "흔한 것"]
    assert len(common) == 40 and all(r["only_record"] and r["label4"] == "used" for r in common)
    assert len(train.learned(packed)) == len(lines)
    assert next(r for r in packed if (r["kind"], r["candidate"]) == ("package", "Plot Kit"))["about"] == "interactive charts for images"


# ---------- 다른 도메인의 기록 ----------

def field(tmp_path, name, projects, told, public):
    d = tmp_path / name
    d.mkdir()
    # ready 의 used 는 문제를 만들며 이름이 줄었을 수 있어 보이는 이름은 world 에서 옴
    for f, x in {"ready.json": {"projects": projects}, "world.json": {"projects": projects}, "texts.json": told, "public.json": public}.items():
        jl.jm.write(d / f, x)
    return jl.Field(name, d)


def paper(i, month="2020-01", names=("Tool A", "Tool B")):
    return {"text": f"상황 {i}\n하고 싶은 것\n바라는 결과", "month": month, "fold": i % 5, "title": "x", "used": {"package": {n.lower(): n for n in names}}}


def many(prefix, n=30):
    return {f"{prefix}{i:07x}": paper(i, names=(f"{prefix}lib{i % 11}", f"{prefix}kit{i % 7}")) for i in range(n)}


def test_other_domains_enter_as_records_only(tmp_path, monkeypatch):
    monkeypatch.setattr(jf, "PUBLIC", {("package", "blib1"): "우주 쪽 설명"})
    p = many("b")
    f = field(tmp_path, "bio", p, {i: "" for i in list(p)[:20]}, {"package|blib1": "다른 설명", "package|blib2": "finds cells pypi", "package|blib3": ""})
    repos = {i: {f"o/{i}"} for i in p}
    rows, n = jl.other_rows([f], set(), repos, "2024-01", False, lambda i: False)
    assert n["bio"] == {"씀": 30} and len(rows) == 60 and all(r["only_record"] and r["domain"] == "bio" and r["label4"] == "used" for r in rows)
    assert train.learned(rows) == [] and len(train.make_record(rows, Enc(), ["near20r", "desc"])[0].used) == 30
    about = {r["candidate"]: r["about"] for r in rows}
    assert (about["blib1"], about["blib2"], about["blib3"]) == ("우주 쪽 설명", "finds cells", "")
    assert jf.PUBLIC == {("package", "blib1"): "우주 쪽 설명"}  # 빌려 쓴 설명은 돌려놓음
    # R3: 새로 쓴 글이 있는 연구만 가르치고, 기록은 한 줄도 달라지지 않음
    taught, _ = jl.other_rows([f], set(), repos, "2024-01", True, lambda i: False)
    lines = [r for r, _ in train.learned(taught)]
    assert lines and {r["paper"] for r in lines} <= f.told and {r["label"] for r in lines} == {0, 1}
    one, two = (train.make_record(x, Enc())[0] for x in (rows, taught))
    assert one.used == two.used and one.months == two.months and (one.vectors == two.vectors).all()
    assert jl.domains_of(rows) == {"bio": {"papers": 30, "taught": 0, "only_record": 60, "about": sum(bool(r["about"]) for r in rows)}}


def test_other_domains_leave_out_what_could_leak(tmp_path):
    p = {"a": paper(0), "b": paper(1, "2024-01"), "c": paper(2, None), "d": paper(3), "e": paper(4), "f": paper(5)}
    one, two = field(tmp_path, "bio", p, {}, {}), field(tmp_path, "traffic", {"f": paper(5), "g": paper(6)}, {}, {})
    repos = {i: {f"o/{i}"} for i in "abcdfg"}
    rows, n = jl.other_rows([one, two], {"a"}, repos, "2024-01", False, lambda i: i == "d")
    assert n["bio"] == {"이미 든 연구": 1, "나중 연구": 1, "달을 모름": 1, "제외 목록이나 시험과 이어짐": 1, "저장소를 모름": 1, "씀": 1}
    assert n["traffic"] == {"이미 든 연구": 1, "씀": 1}  # 앞 도메인에 든 연구는 두 번 넣지 않음
    assert {(r["paper"], r["domain"]) for r in rows} == {("f", "bio"), ("g", "traffic")}


def test_overlap_is_seen_through_every_repository_and_paper(tmp_path):
    (tmp_path / "used.jsonl").write_text('{"title_key": "fake study", "repos": ["Own/Main", "blocked/a"]}\n{"title_key": "no repo", "repos": []}\n', encoding="utf-8")
    known = jl.repos_known([tmp_path / "used.jsonl"], [{"purpose": "논문 「Old Study」의 결과를 다시 내고 싶다", "repo": "Old/One"}])
    ident = jl.jq.ident
    assert known == {ident("fake study"): {"own/main", "blocked/a"}, ident("old study"): {"old/one"}}
    none = {"sources": {}}
    assert jl.shared_with(known, {"sources": {"eval_repos": {"ids": ["blocked/a"]}}}, [], set())(ident("fake study"))
    assert jl.shared_with(known, none, [], {"own/main"})(ident("fake study")) and jl.shared_with(known, none, [{"paper": ident("old study"), "purpose": "x"}], set())(ident("old study"))
    assert not jl.shared_with(known, none, [], set())(ident("fake study"))


# ---------- 관문의 비교 묶음(결정 077) ----------

def two_ages():
    """앞 논문 40편과 나중 논문 30편. 나중 논문은 앞에서 쓰던 이름과 처음 나온 이름을 섞어 씀"""
    p = {}
    for i in range(70):
        late = i >= 40
        old, new = [f"old-{(i * k) % 31}x" for k in (1, 3, 7)], [f"new-{(i * k + k) % 29}y" for k in (1, 5)]
        names = old if not late else (old, new, [old[0], new[0]])[i % 3]
        p[f"{i:08x}"] = {"text": f"목적 {i}", "month": "2024-05" if late else None if i == 3 else "2020-01", "fold": i % 5, "used": {"package": {n: n for n in names}}}
    return jn.World(p, {}), [f"{i:08x}" for i in range(40, 70)], [f"{i:08x}" for i in range(40)]


def test_gate_questions_cannot_be_solved_by_having_a_record():
    w, late, rest = two_ages()
    qs, few = jl.gate_questions(w, late, rest)
    known = set(w.counts([i for i in rest if w.p[i]["month"]], "package"))
    assert few == 0 and {q["id"] for q in qs} == set(late)
    for q in qs:
        assert len(q["names"]) == len(set(q["names"])) == 20
        good, bad = ([n not in known for n, y in zip(q["names"], q["y"]) if y == v] for v in (1, 0))
        assert abs(sum(bad) - len(bad) * sum(good) / len(good)) <= 0.5
        assert not {n for n, y in zip(q["names"], q["y"]) if not y} & set(w.p[q["id"]]["used"]["package"])
    assert {round(sum(n not in known for n in q["names"]) / 20, 1) for q in qs} == {0, 0.5, 1}
    assert qs == jl.gate_questions(w, late, rest)[0]


def test_questions_never_share_any_repository_with_the_taught_papers():
    """대표 이름(가나다로 가장 앞)이 서로 달라도, 다른 논문을 거쳐 이어져도 뺌. 대소문자는 같게 봄"""
    repos = {"taught": {"a/first", "z/shared"}, "same": {"b/own", "Z/Shared"}, "between": {"a/first", "m/link"}, "far": {"m/link", "c/own"}, "free": {"d/own"}}
    assert min(repos["taught"]) != min(repos["same"], key=str.lower)
    assert jl.unlinked(["same", "far", "free", "unknown"], {"taught"}, repos) == ["free", "unknown"]


def test_exam_papers_linked_by_any_repository_are_one_sample():
    """대표 저장소가 a 와 b 로 달라도 z 를 함께 쓰면 한 그룹. 관문은 그룹마다 하나로 셈"""
    w, late, rest = two_ages()
    qs, _ = jl.gate_questions(w, late, rest)
    one, two, *others = sorted({q["id"] for q in qs})
    repos = {one: {"a/own", "z/shared"}, two: {"b/own", "z/Shared"}}
    group = jl.jm.groups_of({*late, *repos}, repos)
    lines = {r["paper"]: r for r in jl.exam_lines(qs, w, repos, group)}
    assert (lines[one]["repo"], lines[two]["repo"]) == ("a/own", "b/own") and lines[one]["group"] == lines[two]["group"] == one
    assert all(lines[i]["group"] == i for i in others)


@pytest.mark.parametrize("repo,held", [("Seat/a", {"seat/a"}), ("blocked/a", set()), ("other/a", {"seat/b"})])
def test_final_seat_and_excluded_work_never_enter(repo, held):
    """새 시험 자리: 저장소가 같거나, 같은 논문의 다른 저장소가 거기 있어도 멈춤"""
    exclude = {"sources": {"eval_repos": {"ids": ["blocked/a"]}}}
    repos = {"p1": {repo, "seat/b"} if repo == "other/a" else {repo}}
    with pytest.raises(SystemExit):
        jl.stop_if_shared(["p1"], repos, exclude, [], held)
    jl.stop_if_shared(["p1"], {"p1": {"free/a"}}, exclude, [], {"seat/a"})


def test_paper_of_the_old_devset_never_enters():
    dev = [{"purpose": "논문 「Fake Clouds」의 결과를 다시 내고 싶다"}]
    with pytest.raises(SystemExit):
        jl.stop_if_shared([jl.jq.ident("fake clouds")], {}, {"sources": {}}, dev, set())
