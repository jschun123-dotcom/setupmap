"""목적 글 다시 쓰기(결정 076): 남은 이름 찾기, 꼴 검사, 요약 읽기, 정답을 보이지 않는 묶음. 이름은 지어낸 것"""
from argparse import Namespace

import pytest

from fogmap import judge_mix as jm
from fogmap import judge_purpose as jq


def old(title):
    return f"어떤 상황인가: 우주\n무엇을 하고 싶은가: 우주\n어떻게 되면 좋은가: 논문 「{title}」의 결과"


@pytest.mark.parametrize("name, text, left", [
    ("Fake Net", "fake net 으로", True), ("Fake Net", "fake network 로", False),
    ("Long Short Memory", "LSM을 써서", True), ("Long Short Memory", "lsm을 써서", False),       # 짧은 줄임말은 대문자까지 같아야
    ("Some Model (SoMo)", "SoMo로 보고", True), ("astrofake", "AstroFake가", True), ("sun", "sunset", False),
    ("Fake Net", "페이크넷으로", True), ("Image Sorting", "사진을 분류하고", False)])
def test_left_names(name, text, left):
    assert bool(jq.left_names(text, [name], {"fake net": ["페이크넷"]})) == left


def test_shape():
    line = "위성 사진에서 구름 때문에 땅이 잘 보이지 않아 어려움을 겪고 있어요."
    assert jq.shape_faults("\n".join([line] * 3)) == []
    assert jq.shape_faults(line) == ["세 줄이 아님", "길이"]
    assert jq.shape_faults("\n".join([line, line, line[:-3] + " 논문"])) == ["쓰지 않는 말"]


def test_read_summaries():
    xml = ('<feed xmlns="http://www.w3.org/2005/Atom"><entry><id>http://arxiv.org/abs/2401.00001v3</id><title>A\n B</title>'
           '<summary> one\n two </summary></entry></feed>')
    assert jq.arxiv_entries(xml) == [("2401.00001", "A B", "one two")]
    assert jq.plain_abstract({"b": [1], "a": [0, 2]}) == "a b a" and jq.plain_abstract(None) == ""
    assert jq.alike("A Fake: Title", "a fake title") == 1 and jq.alike("a b", "c d") == 0


def test_batches_show_title_and_summary_only(tmp_path):
    papers = {"0a": {"key": "k", "title": "제목", "arxiv": None, "abstract": "요약", "src": "arxiv"}, "0b": {"key": "z", "title": "둘", "arxiv": None, "abstract": None, "src": None}}
    jm.write(tmp_path / "papers.json", papers)
    jq.cmd_batches(Namespace(work=tmp_path))
    assert (tmp_path / "batches/00.txt").read_text(encoding="utf-8") == "[0a] 제목\n요약\n\n[0b] 둘\n(요약 없음)\n"


def test_swap_changes_only_the_purpose():
    line = {"space": True, "purpose": old("One"), "candidate": "a", "label": 1}
    q = {"group": "one", "kind": "task", "purpose": old("One"), "names": ["a", "b"], "y": [1, 0]}
    got = jq.swap({"train": [line, dict(line, space=False)], "dev": [q]}, {jq.ident("one"): "새 글"})
    assert got == {"train": [dict(line, purpose="새 글")], "dev": [dict(q, purpose="새 글")]}


def test_same_number_written_twice_stops(tmp_path):
    (tmp_path / "written").mkdir()
    for n in "ab":
        jm.write(tmp_path / f"written/{n}.json", {"0a": "글"})
    with pytest.raises(SystemExit, match="두 번"):
        jq.written(tmp_path)
