"""지표와 라이선스 목록의 계약(fogmap/measures.py, fogmap/licenses.py)."""
from collections import Counter
from pathlib import Path

import pytest

from fogmap import licenses, measures


def test_every_task_has_measures_and_every_line_is_full():
    assert {m.task for m in measures.MEASURES} == set(measures.TASKS) and len({(m.task, m.name) for m in measures.MEASURES}) == len(measures.MEASURES)
    for task in measures.TASKS:
        assert len(measures.of_task(task)) >= 3, task
    for m in measures.MEASURES:
        assert len(m) == 8 and all(x and x == x.strip() and "\n" not in x for x in m) and m.url.startswith("https://"), m.name


def test_what_was_not_confirmed_is_not_shown_as_known():
    """출처를 열지 못한 지표는 칸을 채우지 않고, 채운 지표는 상태를 말한다. 쓰임은 아무도 확인하지 않았으므로 '확인'이 없다."""
    for m in measures.MEASURES:
        assert m.defined in (measures.CONFIRMED, measures.INFERRED, measures.UNKNOWN) and m.advised in (measures.INFERRED, measures.UNKNOWN), m.name
        blank = {measures.ASK} == {m.what, m.use, m.avoid}
        assert blank == (m.defined == measures.UNKNOWN) == (m.advised == measures.UNKNOWN), m.name
        assert blank or measures.ASK not in (m.what, m.use, m.avoid), m.name
    assert [m.name for m in measures.MEASURES if m.defined == measures.UNKNOWN] == ["MASE"]


def test_average_precision_and_pr_auc_are_two_measures():
    """한쪽은 계단으로 더하고 한쪽은 곧은 선으로 이어 재므로 값이 다르다."""
    ap, = [m for m in measures.of_task("분류") if "average precision" in m.name]
    pr, = [m for m in measures.of_task("분류") if "PR-AUC" in m.name]
    assert ap.name != pr.name and ap.what != pr.what and "더한" in ap.what and "선으로 이어" in pr.what
    assert "PR-AUC" in ap.avoid and "AP" in pr.avoid


def test_mrr_and_map_are_means_over_queries():
    """질의 하나의 값(RR, AP)과 가른다. 예와 답(0.75, 0.7917)은 출처로 적은 TorchMetrics 문서의 것."""
    queries = (((0.2, 0), (0.3, 0), (0.5, 1)), ((0.1, 0), (0.3, 1), (0.5, 0), (0.2, 1)))
    ranks = [[n for n, (_, right) in enumerate(sorted(q, reverse=True), 1) if right] for q in queries]
    rr, ap = [1 / r[0] for r in ranks], [sum(n / at for n, at in enumerate(r, 1)) / len(r) for r in ranks]
    assert sum(rr) / 2 == pytest.approx(0.75) and sum(ap) / 2 == pytest.approx(0.7917, abs=1e-4)
    assert rr[1] == 0.5 and ap[1] == pytest.approx(0.5833, abs=1e-4)  # 질의 하나의 값은 평균과 다르다
    what = {m.name: m.what for m in measures.of_task("순위")}
    for name, one in (("MRR", "(RR)"), ("MAP", "(AP)")):
        assert what[name].startswith("질의마다") and one in what[name] and "모든 질의에 걸쳐" in what[name] and what[name].endswith("평균한 것"), name


def test_rules_copied_from_a_secondary_source_are_not_shown_as_confirmed():
    assert {r.state for r in licenses.LICENSES if "choosealicense.com" in r.url} == {"추론(2차 자료)"}
    assert licenses.look("mit").state == "추론(2차 자료)" and licenses.look("KOGL-1").state == "확인"
    assert licenses.look("bigscience-openrail-m").state == licenses.look("Sleepycat").state == licenses.look("").state == "미확인"
    said = (Path(__file__).parents[1] / "docs/research/라이선스_목록_2026-12-23.md").read_text(encoding="utf-8")
    for r in licenses.LICENSES:
        assert any(line.startswith(f"| {r.name} |") and f"| {r.state} |" in line for line in said.splitlines()), r.name


def test_the_documents_say_the_same_counts():
    docs = Path(__file__).parents[1] / "docs/research"
    said, count = (docs / "평가지표_목록_2026-12-23.md").read_text(encoding="utf-8"), Counter(m.defined for m in measures.MEASURES)
    assert f"지표 {len(measures.MEASURES)}개" in said and f"확인 {count['확인']}개" in said and f"추론 {count['추론']}개(논문" in said and f"미확인 {count['미확인']}개(MASE)" in said
    said, count = (docs / "라이선스_목록_2026-12-23.md").read_text(encoding="utf-8"), Counter(r.basis for r in licenses.LICENSES)
    full = sum(licenses.ASK not in r[2:6] for r in licenses.LICENSES)
    assert f"목록 {len(licenses.LICENSES)}개. 네 칸을 모두 채운 것 {full}개, 한 칸 이상이 '원문 확인'인 것 {len(licenses.LICENSES) - full}개" in said
    assert f"'규칙표' {count[licenses.C]}개" in said and f"'원문' {count[licenses.T]}개" in said and f"'못 읽음' {count[licenses.U]}개" in said


def test_every_name_is_in_spdx_or_said_to_be_ours():
    names = [r.name for r in licenses.LICENSES]
    assert len(names) == len(set(names)) and len(licenses.spdx()) == 745
    for r in licenses.LICENSES:
        assert (r.name in licenses.spdx()) != (r.name in licenses.OURS), r.name
        assert all((r.of, r.commercial, r.modify, r.share, r.credit)) and r.url.startswith("https://") and r.basis in (licenses.C, licenses.T, licenses.U), r.name
        assert ({r.commercial, r.modify, r.share, r.credit} == {licenses.ASK}) == (r.basis == licenses.U), r.name  # 읽지 못했으면 칸도 비운다


# 라이선스의 글에서 바로 정해지는 값
@pytest.mark.parametrize("name,commercial,modify,share,credit", (
    ("MIT", "됨", "됨", "없음", "밝힘"), ("mit", "됨", "됨", "없음", "밝힘"), ("0BSD", "됨", "됨", "없음", "없음"), ("cc0-1.0", "됨", "됨", "없음", "없음"),
    ("cc-by-nc-4.0", "안 됨", "됨", "없음", "밝힘"), ("CC-BY-ND-4.0", "됨", "고친 것을 나눠 줄 수 없음", "없음", "밝힘"), ("KOGL-1", "됨", "됨", "없음", "밝힘"), ("KOGL-4", "안 됨", "안 됨", "없음", "밝힘")))
def test_known_answers(name, commercial, modify, share, credit):
    r = licenses.look(name)
    assert (r.commercial, r.modify, r.share, r.credit) == (commercial, modify, share, credit)


def test_copyleft_is_told_apart():
    assert "전체" in licenses.look("gpl-3.0").share and "소스" in licenses.look("gpl-3.0").share and "서버" not in licenses.look("gpl-3.0").share
    assert "서버" in licenses.look("agpl-3.0").share and "파일만" in licenses.look("mpl-2.0").share and "라이브러리" in licenses.look("lgpl-3.0").share
    assert "소스" not in licenses.look("cc-by-sa-4.0").share and "같은 조건" in licenses.look("cc-by-sa-4.0").share


@pytest.mark.parametrize("name", ("CC-BY-NC-3.0", "Sleepycat", "내 마음대로 라이선스", "", None, "CC-BY", "other"))
def test_what_we_do_not_know_is_not_guessed(name):
    r = licenses.look(name)
    assert {r.commercial, r.modify, r.share, r.credit} == {licenses.ASK}
    assert r.url == (f"https://spdx.org/licenses/{name}.html" if name in ("CC-BY-NC-3.0", "Sleepycat") else "")


def test_it_says_it_is_not_legal_advice():
    assert "법률 조언이 아닙니다" in licenses.NOTICE
