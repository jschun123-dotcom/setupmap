"""웹에서 더한 줄을 바탕 자료 판에 합치기(scripts/training_merge.py): 뒤의 검사와 학습이 받는 꼴인가 (이슈 #582)."""
import importlib.util
import json
from pathlib import Path

import judgekit as kit
import prepare_exclude as pe
import pytest
import train

_spec = importlib.util.spec_from_file_location("training_merge", Path(__file__).resolve().parents[2] / "scripts" / "training_merge.py")
tm = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(tm)


def row(n, name, kind="도구", **more):
    return {"purpose": f"상황 {n}\n하고 싶은 것 {n}\n결과 {n}", "item_name": name, "kind": kind, "opened_on": "2022-03-01", "source": f"https://github.com/Web{n}/App", "allowed": "예", **more}


def body(*rows):
    return "".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows)


@pytest.fixture
def base(tmp_path):
    return kit.write_pack(tmp_path / "base")


def merged(base, tmp_path, *rows, out="out"):
    made, man = tm.merge(base[0], body(*rows), tmp_path / out)
    return made, man, [json.loads(x) for x in (made / "pairs.jsonl").read_text(encoding="utf-8").splitlines()]


MANY = [row(n, name) for n in range(4) for name in (f"tool{n}", f"tool{n + 1}", "shared")]


def test_merged_pack_passes_the_same_checks_as_a_built_one(base, tmp_path):
    made, man, pairs = merged(base, tmp_path, *MANY)
    seen = pe.check(made, base[1])
    assert (seen.code, seen.leak_overlap, seen.data_hash) == (0, 0, man["data_hash"]) and made.name == man["data_hash"][:8]
    old = (base[0] / "pairs.jsonl").read_bytes()
    assert (made / "pairs.jsonl").read_bytes().startswith(old)  # 바탕의 줄은 바이트 그대로
    for name in ("devset.jsonl", "exclude_ids.json"):
        assert (made / name).read_bytes() == (base[0] / name).read_bytes()
    record, folds = train.make_record(pairs, kit.FakeEncoder(), ["name", "near20r"])
    assert len(record.used) == 48 + 4 and len(folds) == 52


def test_added_rows_get_what_the_file_does_not_have(base, tmp_path):
    new = merged(base, tmp_path, *MANY)[2][len(kit.train_rows()):]
    used = {(r["repo"], r["candidate"]) for r in new if r["label"]}
    wrong = [(r["repo"], r["candidate"]) for r in new if not r["label"]]
    assert used == {(f"web{n}/app", name) for n in range(4) for name in (f"tool{n}", f"tool{n + 1}", "shared")}
    assert wrong and not set(wrong) & used and len(wrong) == len(set(wrong))  # 자기가 쓴 것은 안 쓴 것으로 나오지 않는다
    assert {r["domain"] for r in new} == {"other"} and {r["month"] for r in new} == {"2022-03"}
    assert all(len({(r["fold"], r["group"], r["paper"]) for r in new if r["repo"] == repo}) == 1 for repo, _ in used)


def test_same_data_gives_the_same_version_whatever_the_order(base, tmp_path):
    a, b = merged(base, tmp_path, *MANY, out="a"), merged(base, tmp_path, *reversed(MANY), out="b")
    assert a[1]["data_hash"] == b[1]["data_hash"] != pe.load_pack(base[0])[0]["data_hash"]


def test_one_project_alone_still_gets_wrong_answers(base, tmp_path):
    """함께 올린 다른 출처가 없으면 바탕 판에서 채운다. 비면 학습은 조용히 돌고 뒤의 점검도 못 잡는다(시험 T1)"""
    new = merged(base, tmp_path, row(1, "tool1"), row(1, "tool2"))[2][len(kit.train_rows()):]
    assert sum(not r["label"] for r in new) == 5 and tm.without_wrong(new) == 0


def test_an_empty_side_stops_with_a_count(base, tmp_path):
    with pytest.raises(tm.MergeError, match="안 쓴 것이 빈 질문 1개"):  # 바탕 판에 '방법'이 하나도 없다
        merged(base, tmp_path, row(1, "attention", kind="방법"))


def test_a_version_with_everything_removed_is_the_base(base, tmp_path):
    made, man, pairs = merged(base, tmp_path)
    assert made.name == base[0].name and len(pairs) == len(kit.train_rows()) and pe.check(made, base[1]).code == 0


def test_what_most_projects_use_is_only_recorded(base, tmp_path):
    new = merged(base, tmp_path, *[row(n, name) for n in range(25) for name in ("everyone", f"tool{n}")])[2]
    mine = [r for r in new if r["candidate"] == "everyone"]
    assert len(mine) == 25 and all(r["label"] == 1 and r["only_record"] for r in mine)


OTHER = "다른 상황\n다른 일\n다른 결과"


@pytest.mark.parametrize("name", ["tool7", "tool1"])  # 쓴 것이 다른 줄, 같은 줄(중복으로 조용히 사라지던 것)
def test_two_purposes_of_one_repository_are_refused(base, tmp_path, name):
    for n, rows in enumerate([(row(1, "tool1"), row(1, name, purpose=OTHER)), (row(1, name, purpose=OTHER), row(1, "tool1"))]):
        with pytest.raises(tm.MergeError, match="목적 글이 둘 이상인 출처 1개"):
            merged(base, tmp_path, *rows, *MANY[3:], out=f"o{n}")
        assert not (tmp_path / f"o{n}").exists()


def test_one_purpose_written_with_other_spaces_is_one_purpose(base, tmp_path):
    """웹의 점검과 같은 셈: 띄어쓰기와 대소문자만 다르면 같은 글이라 저장된다. 합칠 때 멈추면 안 된다"""
    same = row(1, "tool2", purpose=row(1, "x")["purpose"].replace("\n", " \n ") + " ", source="https://github.com/web1/app.git")
    new = merged(base, tmp_path, row(1, "tool1"), same)[2][len(kit.train_rows()):]
    assert {r["candidate"] for r in new if r["label"]} == {"tool1", "tool2"} and len({(r["paper"], r["purpose"]) for r in new}) == 1


def test_a_known_repository_or_a_leak_is_stopped(base, tmp_path):
    with pytest.raises(tm.MergeError, match="이미 든 출처"):
        merged(base, tmp_path, row(1, "x", source="https://github.com/fake-train/t1"))
    made = merged(base, tmp_path, *MANY, row(9, "tool1", source="https://github.com/fake-dev/r0"), out="leak")[0]
    assert pe.check(made, base[1]).code == pe.LEAK


def grown(n, name, how="drop1", **more):
    """증강한 줄: 같은 저장소, 표시, 조금 다른 목적 글"""
    return row(n, name, purpose=f"하고 싶은 것 {n}\n결과 {n}", source=f"https://github.com/web{n}/app#augment-{how}", **more)


def test_augmented_rows_are_other_questions_of_the_same_group(base, tmp_path):
    """바탕 줄과 같은 그룹, 같은 묶음이라 나눔이 새지 않음. 질문은 따로"""
    made, man, pairs = merged(base, tmp_path, *MANY, grown(1, "tool1"), grown(1, "tool2"), grown(1, "shared"))
    assert pe.check(made, base[1]).code == 0
    mine = [r for r in pairs if r["repo"] == "web1/app"]
    assert len({r["paper"] for r in mine}) == 2 and len({(r["group"], r["fold"]) for r in mine}) == 1
    assert {r.get("augment") for r in mine} == {None, "augment-drop1"} and not any("augment" in r for r in kit.train_rows())
    record, folds = train.make_record(pairs, kit.FakeEncoder(), ["name", "near20r"])
    assert folds and all(tm.without_wrong([r for r in mine if r["paper"] == p]) == 0 for p in {r["paper"] for r in mine})


def test_what_the_source_used_is_never_a_wrong_answer_of_its_augmented_row(base, tmp_path):
    """증강한 줄 하나를 빼도, 바탕 줄이 쓴 것이 '안 쓴 것'으로 나오지 않음"""
    pairs = merged(base, tmp_path, *MANY, grown(1, "tool1"))[2]
    assert not {"tool2", "shared"} & {r["candidate"] for r in pairs if r["repo"] == "web1/app" and not r["label"]}


def test_augmenting_does_not_make_a_tool_look_common(base, tmp_path):
    rows = [row(n, f"tool{n}") for n in range(21)] + [grown(n, f"tool{n}", how) for n in range(5) for how in ("drop1", "polite")]
    assert not any(r.get("only_record") for r in merged(base, tmp_path, *rows)[2])
    five = [row(n, name) for n in range(21) for name in ([f"tool{n}", "half"] if n < 4 else [f"tool{n}"])]
    assert not any(r.get("only_record") for r in merged(base, tmp_path, *five, *[grown(n, "half") for n in range(4)], out="b")[2])


def test_the_mark_is_the_same_on_both_sides():
    """웹(m18_training/rules.py)이 붙이는 표시를 합치는 쪽이 읽음"""
    text = (Path(__file__).resolve().parents[2] / "backend/src/fogmap_web/modules/m18_training/rules.py").read_text(encoding="utf-8")
    assert 'AUGMENT = re.compile(r"#augment-(drop[123]|polite|line1)$")' in text and tm.AUGMENT.pattern == "#(augment-(?:drop[123]|polite|line1))$"


@pytest.mark.parametrize("gone", [0, 5])
def test_the_merged_pack_tells_how_many_rows_came_from_the_base(tmp_path, gone):
    """바탕에서 줄이 지워진 판이어도 실제로 이은 수. 화면의 표가 이것으로 바탕과 더한 줄을 가름"""
    base = kit.write_pack(tmp_path / "base", kit.train_rows()[gone:])
    man, pairs = merged(base, tmp_path, *MANY)[1:]
    n = man["base_rows"]
    assert n == len(kit.train_rows()) - gone and {r["repo"].startswith("fake-train/") for r in pairs[:n]} == {True} and {r["repo"].startswith("web") for r in pairs[n:]} == {True}
    assert "base_rows" not in merged(base, tmp_path, out="none")[1]  # 더한 것이 없으면 바탕 판 그대로
