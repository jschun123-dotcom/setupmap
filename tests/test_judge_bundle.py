"""자료 판 묶기: 가르치는 짝, 다른 도메인의 기록, 시험이 같은 이름 규칙을 쓰고 서로 겹치지 않는가. 모두 지어낸 것"""
import argparse
import json
import random

import pytest

from fogmap import judge_bundle as jb
from fogmap import judge_pack as jp
from fogmap import judge_release as jl

TOOLS = [f"tool-{c}{d}" for c in "abcdef" for d in "klmnop"]


def study(n, month, names, new=None):
    return {"text": f"상황 {n}\n하고 싶은 것 {n}\n바라는 결과 {n}", "month": month, "fold": n % 5, "title": f"t{n}", "used": {"package": {x.lower(): x for x in names}}}


def pick(n, k=3):
    return random.Random(n).sample(TOOLS, k)


@pytest.fixture
def made(tmp_path):
    """우주: 앞 40편(가르침)과 나중 12편. 생명과학: 기록 40편, 시험 10편"""
    w = jl.jm.write
    space = {f"{n:08x}": study(n, "2020-01" if n < 40 else "2024-03", pick(n)) for n in range(52)}
    raw = json.loads(json.dumps(space))
    raw["00000000"]["used"]["package"] |= {"termcolor": "termcolor", "tool_ak": "tool_ak"}
    raw["00000001"]["used"]["task"] = {"astronomy": "Astronomy"}
    for d, x in (("clean", space), ("raw", raw)):
        (tmp_path / d).mkdir()
        w(tmp_path / d / "world.json", {"projects": x, "keywords": {}})
        w(tmp_path / d / "public.json", {f"package|{t}": f"about {t} pypi" for t in TOOLS[:20]})
    base, dev = [], []
    for i, x in space.items():
        n = int(i, 16)
        if n < 40:
            bad = [t for t in random.Random(100 + n).sample(TOOLS, 20) if t not in x["used"]["package"]][:9]
            repo = "own/shared" if n in (3, 4) else f"own/s{n}"
            base += [{"repo": repo, "paper": i, "fold": x["fold"], "month": x["month"], "purpose": x["text"], "candidate": c, "kind": "package", "label": y, "sure": 1, "domain": "space",
                      "label4": "used" if y else "unknown", "tags": {}} for y, cs in ((1, x["used"]["package"].values()), (0, bad)) for c in cs]
        else:
            dev.append({"repo": f"own/late{n}", "paper": i, "month": x["month"], "domain": "space", "purpose": x["text"],
                        "candidates": [{"id": "c1", "text": "tool_ak", "kind": "package", "label4": "used"}]})
    src = {"final_test": ["own/final"], "hand_labels": ["own/hand"], "eval_repos": ["blocked/a"], "human_eval": []}
    files, man = pack(base, dev, src)
    out = tmp_path / "packs"
    folder, _ = jp.write_pack(files, man, out)
    bio = {jl.jq.ident(f"bio {n}"): study(100 + n, "2021-05", [x.replace("-", "_") for x in pick(200 + n)] + ["Protobuf"]) for n in range(40)}
    (tmp_path / "bio").mkdir()
    for f, x in {"ready.json": {"projects": bio}, "world.json": {"projects": bio}, "texts.json": dict.fromkeys(bio, ""), "public.json": {"package|tool_fp": "cells"}}.items():
        w(tmp_path / "bio" / f, x)
    lines = [{"title_key": f"bio {n}", "repos": [f"bio/r{n}" if n else "exam/e0"]} for n in range(39)]  # 0: 시험과 저장소가 같음, 39: 저장소를 모름
    (tmp_path / "used.jsonl").write_text("".join(json.dumps(x) + "\n" for x in lines))
    exam = tmp_path / "exam"
    exam.mkdir()
    use = [{"title_key": f"exam {n}", "month": "2024-02", "repos": [f"exam/e{n}"], "used": {"package": {"x": "TOOL_" + t[5:].upper() for t in [pick(300 + n)[0]]} | {t: t for t in pick(300 + n)[1:]} | {"p": "protobuf"}}} for n in range(10)]
    pur = [{"title_key": f"exam {n}", "lines": [f"가 {n}", "나", "다"], "field": "off" if n == 9 else "on"} for n in range(10)]
    for name, xs in (("used.jsonl", use), ("purposes.jsonl", pur)):
        (exam / name).write_text("".join(json.dumps(x, ensure_ascii=False) + "\n" for x in xs), encoding="utf-8")
    w(tmp_path / "hold.json", {"ids": ["seat/a"]})
    w(tmp_path / "papers.json", {"00000005": {"repos": ["own/s6", "own/s5"]}})
    w(tmp_path / "writers.json", {"space": "시험"})
    return argparse.Namespace(base=folder, late=folder, clean=tmp_path / "clean", before_clean=tmp_path / "raw", hold=[tmp_path / "hold.json"], papers=tmp_path / "papers.json",
                              others=[f"bio={tmp_path / 'bio'}"], used=[tmp_path / "used.jsonl"], exam=[f"bio={exam}"], writers=tmp_path / "writers.json", teach=False, frozen=None, drop=None, limits=None, official=None, tmp=tmp_path)


def pack(base, dev, src):
    sources = {k: jp.source_entry(v) if v else {**jp.source_entry([]), "status": "confirmed_empty", "confirmed_by": "시험"} for k, v in src.items()}
    sources["devset"] = jp.source_entry({e["repo"].lower() for e in dev})
    files = {"pairs.jsonl": jp.rows_bytes(base), "devset.jsonl": jp.rows_bytes(dev), "exclude_ids.json": jp.json_bytes({"sources": sources})}
    shas = {n: jp._sha(b) for n, b in files.items()}
    return files, {"data_hash": jp.data_hash(shas), "before": "2024-01", "files": {
        "pairs.jsonl": {"sha256": shas["pairs.jsonl"], "count": len(base)}, "devset.jsonl": {"sha256": shas["devset.jsonl"], "count": len(dev)},
        "exclude_ids.json": {"sha256": shas["exclude_ids.json"], "sources": {s: {k: e[k] for k in ("status", "count", "sha256")} for s, e in sources.items()}}}}


def read(files, name):
    return [json.loads(x) for x in files[name].decode("utf-8").splitlines()]


def test_all_three_parts_share_one_name_for_one_thing(made):
    files, man, counts = jb.bundle(made)
    rows, dev = read(files, "pairs.jsonl"), read(files, "devset.jsonl")
    names = {r["candidate"] for r in rows} | {c["text"] for e in dev for c in e["candidates"]}
    assert names <= set(TOOLS)  # 밑줄, 대문자 꼴이 모두 가르치는 짝의 꼴로. protobuf 와 Protobuf 는 어디에도 없음
    bio = [r for r in rows if r["domain"] == "bio"]
    assert bio and all(r["only_record"] and r["label4"] == "used" for r in bio) and not any(r.get("only_record") for r in rows if r["domain"] == "space")
    assert next(r for r in rows if r["candidate"] == "tool-ak")["about"] == "about tool-ak" and {r["about"] for r in rows if r["candidate"] == "tool-fp"} == {"cells"}
    assert counts["기록 bio"] == {"씀": 38, "저장소를 모름": 1, "제외 목록이나 시험과 이어짐": 1} and counts["시험 bio"] == {"씀": 9, "분야가 아님": 1}
    assert man["files"]["devset.jsonl"]["domains"] == {n: {"questions": len({e["paper"] for e in dev if e["domain"] == n}), "papers": len({e["paper"] for e in dev if e["domain"] == n})} for n in ("space", "bio")}
    assert all(len(e["candidates"]) == 20 and e["month"] >= "2024-01" for e in dev) and len(dev) > 15


def test_nothing_of_the_exam_is_in_the_records(made):
    files, *_ = jb.bundle(made)
    rows, dev = read(files, "pairs.jsonl"), read(files, "devset.jsonl")
    assert not {r["paper"] for r in rows} & {e["paper"] for e in dev} and not {r["repo"] for r in rows} & {e["repo"] for e in dev}
    assert max(r["month"] for r in rows) < min(e["month"] for e in dev)


def test_everything_linked_to_the_exam_leaves_the_pairs_and_the_records(made):
    """시험 논문 → 저장소 → 가르치는 논문 5 → 다른 저장소 → 6 → 생명과학 기록까지 이어진 것을 모두 뺌"""
    (made.tmp / "exam" / "used.jsonl").write_text(json.dumps({"title_key": "exam 1", "month": "2024-02", "repos": ["Own/S5"], "used": {"package": {t: t for t in pick(301)}}}) + "\n", encoding="utf-8")
    with (made.tmp / "used.jsonl").open("a") as f:
        f.write(json.dumps({"title_key": "bio 7", "repos": ["own/s6"]}) + "\n")
    files, _, counts = jb.bundle(made)
    left = {r["paper"] for r in read(files, "pairs.jsonl")}
    assert not left & {"00000005", "00000006", jl.jq.ident("bio 7")} and {"00000004", "00000007", jl.jq.ident("bio 8")} <= left
    assert counts["가르치는 짝"] == {"연구": 38, "시험과 저장소가 이어져 뺀 연구": 2}


def test_exam_study_itself_in_the_taught_pairs_stops(made):
    rows, dev = (read({n: (made.base / n).read_bytes()}, n) for n in ("pairs.jsonl", "devset.jsonl"))
    made.late = jp.write_pack(*pack(rows, [{**dev[0], "paper": rows[0]["paper"]}], {"final_test": ["own/final"], "hand_labels": ["own/hand"], "eval_repos": ["blocked/a"], "human_eval": []}), made.tmp / "late")[0]
    with pytest.raises(SystemExit):
        jb.bundle(made)


@pytest.mark.parametrize("repo", ["seat/a", "blocked/a"])
def test_exam_never_takes_the_final_seat_or_excluded_work(made, repo):
    x = json.loads((made.tmp / "exam" / "used.jsonl").read_text(encoding="utf-8").splitlines()[0])
    (made.tmp / "exam" / "used.jsonl").write_text(json.dumps({**x, "repos": [repo]}) + "\n", encoding="utf-8")
    with pytest.raises(SystemExit):
        jb.bundle(made)


def test_everything_linked_to_the_final_seat_leaves_too(made):
    """마지막 시험 자리(seat/a)와 제외 목록(blocked/a)의 저장소를 쓰는 판에 없는 논문 → 그 논문의 다른 저장소 → 기록과 가르치는 논문"""
    with (made.tmp / "used.jsonl").open("a") as f:
        for key, repos in (("not in the pack", ["Seat/A", "BIO/r12"]), ("neither", ["blocked/a", "own/s20"])):
            f.write(json.dumps({"title_key": key, "repos": repos}) + "\n")
    one, _, counts = jb.bundle(made)
    left = {r["paper"] for r in read(one, "pairs.jsonl")}
    assert not left & {jl.jq.ident("bio 12"), "00000014"} and {jl.jq.ident("bio 13"), "00000013"} <= left
    assert counts["가르치는 짝"]["시험과 저장소가 이어져 뺀 연구"] == 1 and counts["기록 bio"]["제외 목록이나 시험과 이어짐"] == 2


def test_frozen_exam_stays_byte_for_byte_when_the_records_shrink(made):
    first, man, _ = jb.bundle(made)
    made.frozen = jp.write_pack(first, man, made.tmp / "first")[0]
    with (made.tmp / "used.jsonl").open("a") as f:
        f.write("".join(json.dumps({"title_key": f"link {n}", "repos": ["seat/a", f"bio/r{n}"]}) + "\n" for n in range(10, 30)))
    second, man2, counts = jb.bundle(made)
    assert counts["기록 bio"]["제외 목록이나 시험과 이어짐"] == 21 and first["pairs.jsonl"] != second["pairs.jsonl"]
    assert first["devset.jsonl"] == second["devset.jsonl"] and man["files"]["devset.jsonl"] == man2["files"]["devset.jsonl"] and first["exclude_ids.json"] == second["exclude_ids.json"]
    made.frozen = None
    assert jb.bundle(made)[0]["devset.jsonl"] != first["devset.jsonl"]  # 새로 만들면 틀린 답이 달라짐


@pytest.mark.parametrize("change", [{"paper": "ffffffff"}, {"group": "ffffffff"}])
def test_frozen_exam_that_does_not_fit_stops(made, change):
    first, man, _ = jb.bundle(made)
    dev = read(first, "devset.jsonl")
    dev[0] = {**dev[0], **change}
    files = {**first, "devset.jsonl": jp.rows_bytes(dev)}
    shas = {n: jp._sha(b) for n, b in files.items()}
    man["files"]["devset.jsonl"]["sha256"] = shas["devset.jsonl"]
    made.frozen = jp.write_pack(files, {**man, "data_hash": jp.data_hash(shas)}, made.tmp / "bad")[0]
    with pytest.raises(SystemExit):
        jb.bundle(made)


def official_folder(made, fixes, more=()):
    """judge_official pack 이 내는 꼴"""
    d = made.tmp / "official"
    d.mkdir()
    for name, rows in {"우주와_생명과학_고침": fixes, "교통과 도시": more, "언어와 글": (), "의료 영상": ()}.items():
        (d / f"{name}.jsonl").write_text("".join(json.dumps(x, ensure_ascii=False) + "\n" for x in rows), encoding="utf-8")
    jl.jm.write(d / "MANIFEST.json", {n: {"read": 170} for n in ("교통과 도시", "언어와 글", "의료 영상")})
    return d


def fix(domain, paper, repo=None, tools=()):
    return {"domain": domain, "paper": paper, "repo": repo, "used": {"package": {t.lower(): t for t in tools}} if tools else {}}


def test_only_the_tools_of_the_fixed_papers_change(made):
    """공식이 아닌 저장소에서 온 도구만 빼거나 바꿈. 다른 논문의 줄은 한 글자도 그대로"""
    first, _, _ = jb.bundle(made)
    bio = jl.jq.ident("bio 5")
    made.official = official_folder(made, [fix("space", "00000001"), fix("space", "00000002", "true/two", ["tool_ak", "tool-bl", "brand-new"]), fix("bio", bio, "true/bio", ["tool-cm"])])
    second, man, _ = jb.bundle(made)
    old, new = read(first, "pairs.jsonl"), read(second, "pairs.jsonl")
    touched = {"00000001", "00000002", bio}
    assert [r for r in old if r["paper"] not in touched] == [r for r in new if r["paper"] not in touched]
    used = {i: {r["candidate"] for r in new if r["paper"] == i and r["label"] == 1} for i in touched}
    assert used == {"00000001": set(), "00000002": {"tool-ak", "tool-bl", "brand-new"}, bio: {"tool-cm"}}  # 이름은 앞 자료의 꼴로
    again = [r for r in new if r["paper"] == "00000002"]
    assert sum(r["label"] == 0 for r in again) == 9 and not {r["candidate"] for r in again if r["label"] == 0} & used["00000002"]
    was = next(r for r in old if r["paper"] == "00000002")
    assert all(r[k] == was[k] for r in again for k in ("purpose", "fold", "month", "repo", "group"))
    assert man["quality"]["official_tools"]["space"]["papers_changed"] == 2 and man["quality"]["official_tools"]["bio"]["papers_changed"] == 1


def test_a_newly_known_repository_links_papers_too(made):
    """다시 읽은 공식 저장소가 시험이나 마지막 시험 자리의 것이면 그 논문은 학습에서 빠짐"""
    made.official = official_folder(made, [fix("space", "00000001", "exam/e1", ["tool-ak"]), fix("space", "00000002", "Seat/a", ["tool-ak"]), fix("space", "00000006", "true/six", ["tool-ak"])])
    papers = {r["paper"] for r in read(jb.bundle(made)[0], "pairs.jsonl")}
    assert not {"00000001", "00000002"} & papers and "00000006" in papers


def test_new_domains_gain_tools(made):
    """도구가 없던 도메인의 논문에 도구를 더함. 자료에 없는 논문은 넣지 않음"""
    folder = made.tmp / "bio"
    for name in ("ready.json", "world.json"):
        d = json.loads((folder / name).read_text(encoding="utf-8"))
        for x in d["projects"].values():
            x["used"] = {"task": {"seg": "Seg", "track": "Track"}}
        jl.jm.write(folder / name, d)
    made.others, made.exam, made.teach = [f"traffic={folder}"], [], True
    more = [{"paper": "x", "title_key": f"bio {n}", "repo": f"true/{n}", "used": {"package": {"tool_ak": "tool_ak", "tool-bl": "tool-bl"}}} for n in (5, 6, 77)]
    made.official = official_folder(made, [], more)
    files, man, _ = jb.bundle(made)
    has = {r["paper"] for r in read(files, "pairs.jsonl") if r["domain"] == "traffic" and r["kind"] == "package" and r["label"] == 1}
    assert has == {jl.jq.ident("bio 5"), jl.jq.ident("bio 6")}
    assert man["quality"]["official_tools"]["traffic"] == {"papers": 2, "answers": 4, "papers_read": 170}


def dropping(made, change=lambda x: x):
    first, man, _ = jb.bundle(made)
    made.frozen, dev = jp.write_pack(first, man, made.tmp / "first")[0], read(first, "devset.jsonl")
    gone, made.drop = dev[1], made.tmp / "drop.json"
    item = {"paper": gone["paper"], "domain": gone["domain"], "kind": gone["candidates"][0]["kind"]}
    jl.jm.write(made.drop, change({"test_hash": man["files"]["devset.jsonl"]["sha256"], "why": "공식 저장소가 아님", "items": [item]}))
    return first, man, item


def test_dropping_a_question_leaves_every_other_byte_and_says_why(made):
    first, man, item = dropping(made)
    jl.jm.write(made.tmp / "limits.json", {"official": "일부 아님"})
    made.limits = made.tmp / "limits.json"
    second, man2, _ = jb.bundle(made)
    lines = first["devset.jsonl"].splitlines(keepends=True)
    assert second["devset.jsonl"] == b"".join(lines[:1] + lines[2:]) and second["pairs.jsonl"] == first["pairs.jsonl"]
    old, new = man["files"]["devset.jsonl"], man2["files"]["devset.jsonl"]
    assert new["count"] == old["count"] - 1 and new["sha256"] != old["sha256"]
    note = [{"why": "공식 저장소가 아님", "questions": 1, "kinds": {item["kind"]: 1}, "domains": {item["domain"]: 1}, "from_test": old["sha256"]}]
    assert man2["quality"]["exam_dropped"] == note and man2["quality"]["known_limits"] == {"official": "일부 아님"}
    # 다음 판이 이 판을 고정하면 뺀 채로 이어지고 기록도 남음
    made.frozen, made.drop = jp.write_pack(second, man2, made.tmp / "second")[0], None
    third, man3, _ = jb.bundle(made)
    assert third["devset.jsonl"] == second["devset.jsonl"] and man3["quality"]["exam_dropped"] == note


@pytest.mark.parametrize("change", [lambda x: {**x, "test_hash": "0" * 64}, lambda x: {**x, "items": []}, lambda x: {**x, "items": x["items"] * 2},
                                    lambda x: {**x, "items": [{**x["items"][0], "paper": "ffffffff"}]}])
def test_a_drop_list_that_does_not_fit_stops(made, change):
    dropping(made, change)
    with pytest.raises(SystemExit):
        jb.bundle(made)


def test_every_repository_of_an_exam_paper_is_looked_at(made):
    """시험 줄에는 대표 저장소 하나만 적혀 있어도, 그 논문의 다른 저장소가 마지막 시험 자리에 있으면 멈춤"""
    papers = json.loads((made.papers).read_text(encoding="utf-8"))
    jl.jm.write(made.papers, {**papers, f"{41:08x}": {"repos": ["zz/other", "Seat/a"]}})
    with pytest.raises(SystemExit):
        jb.bundle(made)


def test_papers_that_share_a_repository_share_a_fold(made):
    files, man, _ = jb.bundle(made)
    group = {r["paper"]: r["group"] for r in read(files, "pairs.jsonl")}
    assert group["00000004"] == "00000003" and group["00000006"] == "00000005" and group["00000007"] == "00000007" and all(e["group"] for e in read(files, "devset.jsonl"))
    fold = {r["paper"]: r["fold"] for r in read(files, "pairs.jsonl")}
    assert fold["00000003"] == fold["00000004"] and fold["00000005"] == fold["00000006"]  # 줄에 적힌 저장소로, papers.json 에만 적힌 저장소로
    assert man["quality"]["groups"] == {"papers_sharing_a_repository": 4, "papers_moved_to_one_fold": 2}


def test_teaching_five_domains_changes_the_pairs_but_not_the_exam(made):
    one, m1, _ = jb.bundle(made)
    made.teach = True
    two, m2, _ = jb.bundle(made)
    assert one["devset.jsonl"] == two["devset.jsonl"] and m1["data_hash"] != m2["data_hash"]  # R1 과 R3 의 TEST_HASH 가 같음
    assert any(r["domain"] == "bio" and not r.get("only_record") for r in read(two, "pairs.jsonl"))


def test_quality_counts(made):
    _, man, _ = jb.bundle(made)
    q = man["quality"]
    assert q["cleaning"]["space"] == {"names_merged": 1, "same_answer_twice": q["cleaning"]["space"]["same_answer_twice"], "broad_answers_removed": 2}
    assert q["cleaning"]["other_domains_and_exam"]["broad_answers_removed"] == 40 + 9 and q["label_conflicts"] == q["duplicate_pairs_left"] == 0
    assert set(q["sources"]) == {"GitHub 의존성"} and q["personal_data_found"] == dict.fromkeys(jb.PERSONAL, 0) and q["purpose_writers"] == {"space": "시험"}


@pytest.mark.parametrize("text,kind", [("문의 a.b@example.com 으로", "email"), ("010-1234-5678 로 전화", "phone"), ("+1 555-123-4567", "phone"), ("서울시 강남구 테헤란로 123", "address"),
                                       ("12 Baker Street", "address"), ("트위터 @fake_name", "account"), ("@fakescope/plot", None), ("scikit-learn 1.2.3 과 numpy", None), ("2024-01-02 03:04", None)])
def test_personal_shapes(text, kind):
    row = {"paper": "p", "kind": "task", "candidate": "x", "label": 1, "label4": "used", "purpose": text, "about": ""}
    found = jb.quality([row], [], {}, {})["personal_data_found"]
    assert {k for k, n in found.items() if n} == ({kind} if kind else set())


def test_put_changes_only_what_points_at_the_data(tmp_path):
    from pathlib import Path
    real = Path(jb.__file__).parents[1] / "service" / "judge" / "gate.yaml"
    (tmp_path / "gate.yaml").write_text(real.read_text(encoding="utf-8"), encoding="utf-8")
    jb.put(tmp_path, {"data_hash": "ab" * 32, "files": {"devset.jsonl": {"sha256": "cd" * 32, "domains": {"space": {}, "bio": {}}}}}, {"now": "잰 것"})
    old, new = (p.read_text(encoding="utf-8").splitlines() for p in (real, tmp_path / "gate.yaml"))
    changed = [n for o, n in zip(old, new, strict=True) if o != n]
    assert len(changed) == 2 and changed[0] == "devset_sha256: " + "cd" * 32 and changed[1].startswith("  domains: [space, bio]")
    man = json.loads((tmp_path / "MANIFEST.json").read_text(encoding="utf-8"))
    assert (tmp_path / "DATA_VERSION").read_text() == "abababab\n" and man["test_hash"] == "cdcdcdcd" and man["shape"] == {"now": "잰 것"}


@pytest.mark.parametrize("given", ["--service", "--before"])
def test_a_new_pack_is_always_compared_with_the_one_before(tmp_path, capsys, given):
    """서비스에 새 판을 놓을 때 앞 판을 주지 않으면 묶기 전에 멈춤(#522)"""
    need = [x for k in ("base", "clean", "before-clean", "late", "papers", "writers", "hold", "out") for x in ("--" + k, str(tmp_path / "x"))]
    with pytest.raises(SystemExit) as e:
        jb.main([*need, given, str(tmp_path)])
    assert e.value.code == 2 and "--before 는 함께" in capsys.readouterr().err
