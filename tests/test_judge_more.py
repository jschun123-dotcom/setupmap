"""자료 늘리기(결정 076): 겹침 빼기, 고르기, 읽는 차례, 합치기. 이름은 지어낸 것"""
from fogmap import judge_more as jr


def paper(key, linked=True, repos=(), kw="galax", n=2):
    return {"key": key, "title": key, "linked": linked, "repos": list(repos), "keyword": kw, "month": "2020-01",
            "used": {"task": {f"t{i}": f"T{i}" for i in range(n)}}}


def test_same_paper_or_same_repo_is_left_out():
    papers = {"a": paper("one"), "b": paper("two", repos=["x/y"]), "c": paper("three", repos=["z/z"])}
    assert set(jr.fresh(papers, {"one"}, {"x/y"})) == {"c"}


def test_choose_keeps_all_with_code_and_caps_satellite():
    papers = {f"s{i:02d}": paper(f"s{i}", False, kw="satellite") for i in range(30)}
    papers |= {f"z{i:02d}": paper(f"z{i}", False) for i in range(30)} | {"code": paper("code", n=1), "few": paper("few", False, n=1)}
    got = jr.choose(papers, 10, 0.2)
    assert "code" in got and "few" not in got and len(got) == 11
    assert sum(p["keyword"] == "satellite" for p in got.values()) == 2


def test_reading_starts_with_old_papers_and_skips_known_tools():
    papers = {"n1": paper("a", repos=["n/1"]), "n2": paper("b", repos=["n/2"]), "n3": paper("c")}
    world = {"o1": {"used": {"task": {}}}, "o2": {"used": {"package": {"p": "p"}}}}
    assert jr.reading_order(papers, world, {"o1": "o/1", "o2": "o/2"}) == [("o1", "o/1"), ("n1", "n/1"), ("n2", "n/2")]


def test_tools_keep_names_only_and_drop_common_ones():
    row = {"repo": "a/b", "status": "ok", "files": ["requirements.txt"], "deps": ["astrofake", "pip", "pytest"], "fails": [], "struct": [], "imports": []}
    assert jr.tool_names(row) == {"astrofake": "astrofake"}


def test_merge_leaves_the_old_world_alone():
    old = {"projects": {"o": {"text": "글", "month": None, "fold": 0, "used": {"task": {"t": "T"}}}}, "keywords": {}}
    deps = [{"id": "o", "names": {"p": "P", "q": "Q"}}, {"id": "gone", "names": {"p": "P"}}, {"id": "n", "names": {}}]
    got = jr.merged(old, {"n": paper("new"), "x": paper("off")}, {"n": "새 글"}, {"x"}, deps)
    assert set(got["projects"]) == {"o", "n"} and got["projects"]["o"]["used"]["package"] == {"p": "P", "q": "Q"}
    assert "package" not in old["projects"]["o"]["used"] and got["projects"]["n"]["new"] and "new" not in got["projects"]["o"]


def test_new_paper_of_an_old_repository_joins_its_fold():
    old = {"projects": {"o": {"text": "글", "month": None, "fold": 0, "repos": ["same/repo"], "used": {}}}, "keywords": {}}
    for n in range(8):  # 제목이 달라도 저장소가 같으면 늘 같은 묶음
        got = jr.merged(old, {"n": {**paper(f"new {n}"), "repos": ["Same/Repo"]}}, {"n": "새 글"}, set(), [])
        assert got["projects"]["n"]["fold"] == 0


def test_old_name_of_the_same_tool_is_one_tool():
    old = {"projects": {"o": {"text": "글", "month": None, "fold": 0, "used": {}}}, "keywords": {}}
    got = jr.merged(old, {}, {}, set(), [{"id": "o", "names": {"sklearn": "sklearn", "scikit-learn": "scikit-learn", "p": "P"}}])
    assert got["projects"]["o"]["used"]["package"] == {"scikit-learn": "scikit-learn", "p": "P"}


def rows(vals, seed=1):
    return [{"seed": seed, "group": g, "kind": "task", "3|all": v, "5|all": v} for g, v in vals.items()]


def test_differences_are_paired_and_skip_empty_parts():
    base, new = rows({"a": 0.5, "b": 1.0, "c": None}), rows({"c": None, "b": 0.5, "a": 0.5})
    assert sorted(jr.diffs(new, base, "3|all")) == [("a", 0.0), ("b", -0.5)]


def test_clear_gain_and_no_gain_are_told_apart():
    base = rows({f"p{i}": 0.8 for i in range(40)})
    text, what = jr.compare(rows({f"p{i}": 0.6 for i in range(40)}), base)
    assert what == "뚜렷이 나음" and text.startswith("40 | +20.0")
    assert jr.compare(base, base)[1] == "뚜렷하지 않음"


def test_source_names_the_three_kinds_of_papers():
    assert [jr.source(p) for p in ({}, {"new": True, "linked": True}, {"new": True, "linked": False})] == ["앞 프로젝트", "새 프로젝트", "코드 없는 논문"]


def test_shapes_are_the_ones_fixed_in_the_plan():
    from fogmap import judge_new as jn
    assert jr.NEAR in jn.SHAPES["near"] and jr.FIELDS in jn.SHAPES["fields"]
    assert jr.WAYS == {"base": [], "near": [(["near20r"], 5.0)], "fields": [(["fit_task", "fit_data", "fit_lang"], 5.0)],
                       "near+fields": [(["near20r"], 5.0), (["fit_task", "fit_data", "fit_lang"], 5.0)],
                       "mark": [(["near20r"], 5.0)]}


def test_splits_mark_only_questions_asked_before(tmp_path, monkeypatch):
    import argparse
    import json
    from fogmap import judge_mix as jm
    p = {f"p{i:03d}": {"text": f"목적 {i}", "month": "2020-01", "fold": i % 5, "new": i >= 60, "linked": True,
                       "used": {"task": {f"이름{(i * 7 + j * j) % 60:02d}": f"이름{(i * 7 + j * j) % 60:02d}" for j in range(3)}}} for i in range(120)}
    old = {"new": {"0": {"dev": [{"id": "p000", "kind": "task"}, {"id": "p000", "kind": "method"}]}}}
    for name, obj in (("world", {"projects": p, "keywords": {}}), ("old", old), ("names", []), ("public", {})):
        (tmp_path / f"{name}.json").write_text(json.dumps(obj), encoding="utf-8")
    jr.cmd_splits(argparse.Namespace(work=tmp_path, world=tmp_path / "old.json", names=tmp_path / "names.json", public=tmp_path / "public.json"))
    got = jm.read(tmp_path / "splits.json")["new"]
    for f, v in got.items():
        assert v["dev"] and {p[q["id"]]["fold"] for q in v["dev"]} == {int(f)} and int(f) not in {p[r["id"]]["fold"] for r in v["train"]}
    assert jm.read(tmp_path / "asked.json") == ["p000|method", "p000|task"]
