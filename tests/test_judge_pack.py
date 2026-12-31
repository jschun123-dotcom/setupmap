"""#239 판정 모델 자료 판 계약: 같은 입력 같은 해시, 겹침 거부, 제외 목록 상태, 정답이 새지 않는 주소 모으기"""
import hashlib
import json

import pytest

from fogmap import judge_pack as jp


def purpose(title, head="우주"):
    return f"어떤 상황인가: {head} 연구를 하고 있다.\n어떻게 되면 좋은가: 논문 「{title}」의 결과를 다시 낼 수 있으면 좋겠다."


def row(repo, cand, label=1, title=None, head="우주"):
    return {"repo": repo, "group": repo, "domain": "space", "purpose": purpose(title or f"Paper {repo}", head),
            "candidate": cand, "kind": "package", "src": "dep-file", "sure": 1, "label": label}


ROWS = [row("t/a", "astropy https://pypi.org/project/astropy"), row("t/a", "scanpy https://pypi.org/project/scanpy", 0),
        row("t/b", "numpy https://pypi.org/project/numpy"), row("d/one", "photutils https://pypi.org/project/photutils")]
KW = {"t/a": "galax", "t/b": "galax", "d/one": "galax"}
DEV = [{"repo": "d/one", "domain": "space", "purpose": purpose("Paper d/one"),
        "candidates": [{"id": "c1", "text": "photutils", "kind": "package", "label4": "used"},
                       {"id": "c2", "text": "numpy", "kind": "package", "label4": "unknown"}]}]


def ready():
    return {s: jp.source_entry({f"x/{s}"}) for s in ("final_test", "hand_labels", "eval_repos", "human_eval")}


def make(tmp_path, rows=ROWS, sources=None, dev=DEV):
    files, man = jp.build(rows, KW, dev, sources or ready())
    return jp.write_pack(files, man, tmp_path)[0], man


def repack(folder, tmp_path, name, change):
    """판 하나를 고치고 해시까지 맞춰 다시 씀(해시 검사를 지나 겹침 검사에 닿게)"""
    files = {n: (folder / n).read_bytes() for n in jp.FILES}
    files[name] = change(files[name])
    man = json.loads((folder / "MANIFEST.json").read_text(encoding="utf-8"))
    for n, b in files.items():
        man["files"][n]["sha256"] = hashlib.sha256(b).hexdigest()
    man["files"]["pairs.jsonl"]["count"] = len(files["pairs.jsonl"].splitlines())
    man["data_hash"] = jp.data_hash({n: man["files"][n]["sha256"] for n in jp.FILES})
    return jp.write_pack(files, man, tmp_path / "changed")[0]


def add_row(r):
    return lambda b: b + jp.rows_bytes([dict(r, label4="used")])


# ---------- 만들기 ----------

def test_same_input_same_bytes_and_lf_only(tmp_path):
    a, ma = make(tmp_path / "1")
    b, mb = make(tmp_path / "2")
    assert a.name == b.name == ma["data_hash"][:8] and ma == mb
    for n in jp.FILES + ("MANIFEST.json",):
        assert (a / n).read_bytes() == (b / n).read_bytes()
        assert b"\r" not in (a / n).read_bytes()


def test_data_change_keeps_devset_hash(tmp_path):
    _, m1 = make(tmp_path)
    _, m2 = make(tmp_path, ROWS + [row("t/c", "sunpy https://pypi.org/project/sunpy")])
    assert m1["data_hash"] != m2["data_hash"]
    assert m1["files"]["devset.jsonl"]["sha256"] == m2["files"]["devset.jsonl"]["sha256"]


def test_build_drops_every_kind_of_overlap(tmp_path):
    src = dict(ready(), eval_repos=jp.source_entry({"e/task", "https://ex.org/data"}))
    rows = ROWS + [row("E/Task", "a"), row("t/a", "b https://ex.org/data/x.csv"),
                   row("t/z", "c", title="PAPER: D/One", head="별")]
    folder, man = make(tmp_path, rows, src)
    assert man["dropped_pairs"] == {"devset_repo": 1, "excluded_repo": 1, "excluded_candidate": 1, "devset_paper": 1}
    assert man["files"]["pairs.jsonl"]["count"] == 3
    assert jp.check(folder) == (0, [])


def test_duplicate_rows_removed_and_counted(tmp_path):
    _, man = make(tmp_path, ROWS + [ROWS[0]])
    assert man["duplicates_removed"] == 1 and man["files"]["pairs.jsonl"]["count"] == 3


def test_train_labels_do_not_use_devset_repos(tmp_path):
    """비교 묶음 저장소만 쓴 후보는 학습 라벨에서 '모름'(그 쓰임이 라벨로 새지 않음)"""
    other = [dict(r, domain="bio") for r in ROWS if r["repo"] == "d/one"]
    folder, _ = make(tmp_path, ROWS[:3] + other + [row("t/a", "photutils https://pypi.org/project/photutils", 0)])
    got = [json.loads(x) for x in (folder / "pairs.jsonl").read_text(encoding="utf-8").splitlines()]
    assert [r["label4"] for r in got if r["candidate"].startswith("photutils")] == ["unknown"]


def test_two_answer_columns_must_agree():
    """어긋남: 안 쓴 것(label 0)인데 label4 는 '실제로 씀'. 다른 줄에서 그 저장소가 쓴 이름을 틀린 답으로 넣으면 생김"""
    bad = row("t/a", next(r["candidate"] for r in ROWS if r["repo"] == "t/a" and r["label"] == 1), 0)
    with pytest.raises(jp.PackError, match="어긋난 학습 줄 1건, 첫 줄 4"):
        jp.build(ROWS + [bad], KW, DEV, ready())
    line = {"label": 1, "sure": 1, "label4": "used"}
    assert jp.label_clash([line, dict(line, label=0, label4="unknown"), dict(line, sure=0, label4="unknown")]) == []
    assert jp.label_clash([dict(line, label4="unknown"), dict(line, label=0), dict(line, label=0, sure=0)]) == [1, 2, 3]


def test_devset_overlapping_final_test_is_refused():
    with pytest.raises(jp.PackError, match="final_test"):
        jp.build(ROWS, KW, DEV, dict(ready(), final_test=jp.source_entry({"d/one"})))


def test_existing_pack_is_not_overwritten(tmp_path):
    folder, _ = make(tmp_path)
    (folder / "pairs.jsonl").write_bytes(b"{}\n")
    with pytest.raises(jp.PackError):
        make(tmp_path)
    assert (folder / "pairs.jsonl").read_bytes() == b"{}\n"


# ---------- 검사 ----------

@pytest.mark.parametrize("bad", [
    row("D/One", "new"), row("x/eval_repos", "new"), row("x/final_test", "new"), row("x/hand_labels", "new"),
    row("x/human_eval", "new"), row("t/q", "y https://github.com/x/eval_repos/tree/main"), row("t/q", "new", title="Paper d/one", head="별")])
def test_mixed_in_row_is_rejected(tmp_path, bad):
    folder, _ = make(tmp_path)
    code, why = jp.check(repack(folder, tmp_path, "pairs.jsonl", add_row(bad)))
    assert code == 1 and "1건" in why[0]


def test_manifest_file_hash_must_match(tmp_path):
    """MANIFEST 의 파일별 sha256 만 틀려도 보류(관문이 이 칸의 비교 묶음 해시를 읽음)"""
    folder, man = make(tmp_path)
    man["files"]["devset.jsonl"]["sha256"] = "0" * 64
    (folder / "MANIFEST.json").write_bytes(jp.json_bytes(man))
    assert jp.check(folder)[0] == 2


@pytest.mark.parametrize("source", ["final_test", "hand_labels", "eval_repos", "human_eval"])
def test_check_rejects_devset_inside_another_source(tmp_path, source):
    """만들 때를 거치지 않고 다시 포장한 묶음도 검사에서 막힘(러너에서는 검사만 돎)"""
    folder, _ = make(tmp_path)

    def leak(b):
        ex = json.loads(b)
        ex["sources"][source] = jp.source_entry({"d/one"})
        return jp.json_bytes(ex)
    code, why = jp.check(repack(folder, tmp_path, "exclude_ids.json", leak))
    assert code == 1 and why == [f"비교 묶음 저장소가 다른 제외 목록에도 있음: {source} 1"]


def test_devset_repo_url_as_candidate_is_dropped_and_rejected(tmp_path):
    bad = row("t/q", "one https://github.com/D/One/tree/main")
    folder, man = make(tmp_path, ROWS + [bad])
    assert man["dropped_pairs"]["devset_candidate"] == 1 and jp.check(folder) == (0, [])
    assert jp.check(repack(folder, tmp_path, "pairs.jsonl", add_row(bad))) == (1, ["학습 줄 겹침 1건: devset_candidate 1"])


@pytest.mark.parametrize("written, why", [
    ("https://ex.org/paper/1", "excluded_purpose"), ("https://ex.org/paper/1의 결과", "excluded_purpose"),
    ("논문(ex.org/paper/1)을", "excluded_purpose"), ("https://github.com/E/Task.", "excluded_purpose"),
    ("https://github.com/D/One 처럼", "devset_purpose"), ("https://ex.org/paper/10", None)])
def test_address_in_purpose_is_dropped_and_rejected(tmp_path, written, why):
    src = dict(ready(), final_test=jp.source_entry({"e/task", "https://ex.org/paper/1"}))
    bad = dict(row("t/q", "c"), purpose=f"{written} 를 다시 내고 싶다")
    folder, man = make(tmp_path, ROWS + [bad], src)
    assert man["dropped_pairs"].get(why, 0) == (1 if why else 0)
    assert man["files"]["pairs.jsonl"]["count"] == (3 if why else 4) and jp.check(folder) == (0, [])
    if why:
        assert jp.check(repack(folder, tmp_path, "pairs.jsonl", add_row(bad))) == (1, [f"학습 줄 겹침 1건: {why} 1"])


def test_empty_training_rows_are_held(tmp_path):
    """해시와 건수를 맞춘 빈 학습 자료도 보류(러너가 빈 자료로 학습을 시작하지 않게)"""
    folder, _ = make(tmp_path)
    assert jp.check(repack(folder, tmp_path, "pairs.jsonl", lambda b: b"")) == (2, ["학습 짝이나 비교 묶음이 비었음"])


def test_devset_source_must_match_devset_file(tmp_path):
    folder, _ = make(tmp_path)

    def other(b):
        ex = json.loads(b)
        ex["sources"]["devset"] = jp.source_entry({"z/z"})
        return jp.json_bytes(ex)
    assert jp.check(repack(folder, tmp_path, "exclude_ids.json", other))[0] == 2


def test_overlap_wins_over_missing(tmp_path):
    folder, _ = make(tmp_path, sources={"eval_repos": jp.source_entry({"x/e"})})
    assert jp.check(folder)[0] == 2
    assert jp.check(repack(folder, tmp_path, "pairs.jsonl", add_row(row("x/e", "new"))))[0] == 1


def test_broken_file_or_devset_hash_is_held(tmp_path):
    folder, man = make(tmp_path)
    sha = man["files"]["devset.jsonl"]["sha256"]
    assert jp.check(folder, sha)[0] == 0
    assert jp.check(folder, "0" * 64)[0] == 2
    (folder / "pairs.jsonl").write_bytes((folder / "pairs.jsonl").read_bytes() + b"\n")
    assert jp.check(folder)[0] == 2
    assert jp.check(tmp_path / "none")[0] == 2


def test_empty_source_is_missing_until_a_person_confirms(tmp_path):
    assert jp.source_entry()["status"] == "missing"
    assert jp.source_entry(set())["status"] == "missing"
    e = jp.source_entry(None, "사람")
    assert (e["status"], e["confirmed_by"], e["count"]) == ("confirmed_empty", "사람", 0)
    with pytest.raises(jp.PackError):
        jp.source_entry({"a/b"}, "사람")
    folder, _ = make(tmp_path, sources=dict(ready(), human_eval=jp.source_entry()))
    code, why = jp.check(folder)
    assert code == 2 and why == ["제외 목록 준비 안 됨: human_eval"]


# ---------- 주소 모으기 ----------

def test_ids_are_comparable_with_repo_column(tmp_path):
    p = tmp_path / "ids.txt"
    p.write_text("# 머리\nhttps://github.com/Own/Name.git 메모\n\nhttps://www.ex.org/A/\nown/name\n", encoding="utf-8")
    assert jp.read_ids(p) == {"own/name", "https://ex.org/a"}


@pytest.mark.parametrize("url", ["github.com/Own/Name", "www.github.com/own/name/tree/main", "http://github.com/own/name.git", "own/name"])
def test_every_github_spelling_becomes_repo_id(url):
    assert jp.to_id(url) == "own/name"


def test_answer_ids_take_task_addresses_only():
    data = {"source": "과제 https://ex.org/task", "block_urls": ["https://github.com/Own/Task", "https://ex.org/paper"],
            "items": [{"name": "비밀도구", "url": "https://github.com/secret/tool", "source": "https://ex.org/answer"}]}
    assert jp.answer_ids(data) == {"own/task", "https://ex.org/task", "https://ex.org/paper"}


def lab(item, source):
    return {"task": "g", "run_dir": "r", "item": item, "source": source}


def test_hand_label_ids_and_missing_pair():
    labels, hand = [lab(1, "https://github.com/Own/T"), lab(2, "https://github.com/not/hand")], [lab(1, None)]
    assert jp.hand_label_ids(labels, hand) == ({"own/t"}, 0, 0)
    with pytest.raises(jp.PackError):
        jp.hand_label_ids(labels, [lab(9, None)])


def test_hand_label_without_address_uses_record_or_stays_unresolved():
    """주소가 빈 줄: 기록 속 주소 → 채움, '주소 없음' 기록 → 따로 셈, 둘 다 아니거나 주소 꼴이 아니면 못 찾음"""
    events = [{"item": 2, "step": "collect", "source": "pack.md (https://ex.org/In)"},
              {"item": 3, "step": "rescue", "source": "도구", "note": "주소 없음(방법)"},
              {"item": 4, "step": "read", "source": "https://ex.org/read-only"}]
    labels = [lab(1, "https://ex.org/a"), lab(2, None), lab(3, ""), lab(4, None), lab(5, "어떤 문서")]
    got = jp.hand_label_ids(labels, [lab(i, None) for i in range(1, 6)], lambda t, r: events)
    assert got == ({"https://ex.org/a", "https://ex.org/in"}, 1, 2)


def test_partly_unresolved_source_is_held(tmp_path):
    part = jp.source_entry({"x/h"}, unresolved=1)
    assert part["status"] == "missing" and part["count"] == 1
    assert jp.source_entry({"x/h"}, no_address=1)["status"] == "ready"
    folder, _ = make(tmp_path, sources=dict(ready(), hand_labels=part))
    assert jp.check(folder) == (2, ["제외 목록 준비 안 됨: hand_labels"])
    forged = repack(folder, tmp_path, "exclude_ids.json", lambda b: b.replace(b'"missing"', b'"ready"'))
    assert jp.check(forged)[0] == 2


# ---------- 명령 ----------

def _write(p, rows):
    p.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows), encoding="utf-8")
    return str(p)


def test_cli_build_and_check(tmp_path, capsys):
    (tmp_path / ".git").mkdir()
    out = tmp_path / "incoming" / "judge-data"
    (tmp_path / "eval.txt").write_text("https://github.com/Eval/Repo\n", encoding="utf-8")
    args = ["build", "--pairs", _write(tmp_path / "p", ROWS), "--devset", _write(tmp_path / "d", DEV),
            "--repos", _write(tmp_path / "r", [{"repo": k, "keyword": v} for k, v in KW.items()]),
            "--labels", _write(tmp_path / "l", [{"task": "g", "run_dir": "r", "item": 1, "source": "https://ex.org/h"}]),
            "--hand", _write(tmp_path / "h", [{"task": "g", "run_dir": "r", "item": 1}]), "--eval-repos", str(tmp_path / "eval.txt")]
    assert jp.main(args + ["--out", str(tmp_path / "docs")]) == 2
    assert jp.main(args + ["--out", str(out)]) == 0
    assert jp.main(args + ["--out", str(out)]) == 0
    folders = list(out.iterdir())
    assert len(folders) == 1
    assert jp.main(["check", str(folders[0])]) == 2
    text = "".join(capsys.readouterr())
    assert "final_test, human_eval" in text and "eval/repo" not in text and "d/one" not in text
