"""대안 등급 점수 계약(결정 031, 이슈 #145). 기대값은 규칙에서 계산:
더 나음 = 한 칸 이상 낫고 못한 칸 없음, 섞였거나 모두 같음 → 비슷함, 못한 칸만 → 못함, related false → 무관.
두 판정이 갈리면 낮은 쪽(무관 < 못함 < 비슷함 < 더 나음). 점수 같음·더 나음 1, 비슷함 0.5, 못함·무관 0, 100% 상한."""

import json
from pathlib import Path

import pytest

from fogmap import graded as gr

ROOT = Path(__file__).resolve().parents[1]
EX = ROOT / "examples" / "graded"


def cells(**kw):
    base = {k: "A=B" for k in gr.CELL_KEYS}
    base["tested"] = "-"
    base.update(kw)
    return {k: {"v": v, "why": "이유"} for k, v in base.items()}


def v(pid, related=True, **kw):
    return {"id": pid, "related": related, **({"cells": cells(**kw)} if related else {})}


def pairs(*ids, demo=()):
    return [{"id": i, "purpose": "목적", "a": "가상 A", "b": "가상 B", **({"demo": True} if i in demo else {})} for i in ids]


COMPANY = {"claude": "anthropic", "codex": "openai"}


def judgment(name, *verdicts, company=None):
    return {"judge": name, "company": company or COMPANY.get(name, name), "verdicts": list(verdicts)}


# ---------- 한 판정의 등급 ----------

@pytest.mark.parametrize("cell", gr.CELL_KEYS)
def test_one_cell_better_rest_same_is_better(cell):
    # 원래가 B, 후보 A가 한 칸만 나음 → 더 나음
    assert gr.grade_side(v("p", **{cell: "A>B"}), "B") == "better"
    # 같은 판정을 A가 원래로 읽으면 후보 B가 그 칸에서 못함 → 못함
    assert gr.grade_side(v("p", **{cell: "A>B"}), "A") == "worse"


def test_mixed_is_similar():
    assert gr.grade_side(v("p", does="A>B", terms="A<B"), "A") == "similar"
    assert gr.grade_side(v("p", does="A>B", terms="A<B"), "B") == "similar"


def test_all_same_and_untested_is_similar():
    assert gr.grade_side(v("p"), "A") == "similar"


@pytest.mark.parametrize("cell", gr.REQUIRED)
@pytest.mark.parametrize("rest", [{}, {"alive": "A>B"}, {"does": "A>B"}])
def test_unknown_required_cell_is_pending_not_same(cell, rest):
    # 가릴 수 없음("?")은 같음이 아님: 나머지가 같음(비슷함 0.5)이든 한 칸 나음(더 나음 1)이든 등급을 매기지 않음
    verdict = v("p", **{**rest, cell: "?"})
    assert gr.grade_side(verdict, "A") == gr.PENDING
    assert gr.grade_side(verdict, "B") == gr.PENDING


def test_unknown_only_in_required_cells():
    # 검사 칸은 "-"(띄워 보지 않음)만, 앞 네 칸은 "?"만 → 바꿔 쓰면 거부
    with pytest.raises(gr.GradedError, match="값이"):
        gr.check_judgment({"judge": "c", "company": "x", "verdicts": [v("p1", tested="?")]}, ["p1"], "판정")


def test_unrelated():
    assert gr.grade_side(v("p", related=False), "A") == "unrelated"
    assert gr.grade_side(v("p", related=False), "B") == "unrelated"


# ---------- 합치기 ----------

def test_split_takes_lower():
    ps = pairs("p1", "p2")
    j1 = judgment("claude", v("p1", alive="A>B"), v("p2", alive="A>B"))
    j2 = judgment("codex", v("p1", alive="A>B", fits="A<B"), v("p2", related=False))
    m = {r["id"]: r for r in gr.merge(ps, [j1, j2])["pairs"]}
    assert m["p1"]["merged"]["original_B"] == "similar"      # 더 나음 vs 비슷함 → 비슷함
    assert m["p1"]["merged"]["original_A"] == "worse"        # 못함 vs 비슷함 → 못함
    assert m["p2"]["merged"] == {"original_A": "unrelated", "original_B": "unrelated"}
    assert m["p1"]["split"] and m["p2"]["split"]


def test_measured_overrides_tested_cell():
    ps = pairs("p1", demo=("p1",))
    j1 = judgment("claude", v("p1", tested="A>B"))
    j2 = judgment("codex", v("p1", tested="A>B"))
    m = gr.merge(ps, [j1, j2], {"p1": "A<B"})["pairs"][0]
    assert m["merged"]["original_A"] == "better"             # 실측으로 B가 나음 → 원래 A일 때 후보 B 더 나음
    assert m["measured_tested"] == "A<B"


# ---------- 검사 칸은 시연 과제에서만 ----------

def test_tested_cell_counts_only_in_demo_pair():
    # 두 판정 모두 검사 칸만 A>B, 나머지 같음. 시연 과제면 후보 A 더 나음, 아니면 검사 칸을 "-"로 세어 비슷함
    j1 = judgment("claude", v("p1", tested="A>B"), v("p2", tested="A>B"))
    j2 = judgment("codex", v("p1", tested="A>B"), v("p2", tested="A>B"))
    m = {r["id"]: r for r in gr.merge(pairs("p1", "p2", demo=("p1",)), [j1, j2])["pairs"]}
    assert m["p1"]["merged"] == {"original_A": "worse", "original_B": "better"} and "tested_ignored" not in m["p1"]
    assert m["p2"]["merged"] == {"original_A": "similar", "original_B": "similar"}
    assert m["p2"]["tested_ignored"] == ["claude", "codex"]


def test_tested_cell_ignored_in_one_judgment_only():
    j1 = judgment("claude", v("p1", alive="A>B"))
    j2 = judgment("codex", v("p1", alive="A>B", tested="A<B"))    # 시연 과제가 아니므로 섞임이 되지 않음
    m = gr.merge(pairs("p1"), [j1, j2])["pairs"][0]
    assert m["merged"] == {"original_A": "worse", "original_B": "better"} and not m["split"]
    assert m["tested_ignored"] == ["codex"]


@pytest.mark.parametrize("demo", [False, None])
def test_measured_on_non_demo_pair_rejected(demo):
    ps = pairs("p1") if demo is None else [{**pairs("p1")[0], "demo": demo}]
    with pytest.raises(gr.GradedError, match="시연 과제가 아님"):
        gr.merge(ps, [judgment("claude", v("p1")), judgment("codex", v("p1"))], {"p1": "A<B"})


@pytest.mark.parametrize("bad", ["yes", 1, None, []])
def test_demo_not_bool_rejected(bad):
    with pytest.raises(gr.GradedError, match="demo"):
        gr.check_pairs({"pairs": [{**pairs("p1")[0], "demo": bad}]})


def test_prompts_say_tested_only_in_demo():
    text = gr.prompts(pairs("p1", "p2", demo=("p1",)))
    assert "검사 칸은 시연 과제에서만" in text
    p1, p2 = text.split("### p1")[1].split("### p2")
    assert "시연 과제: 예" in p1 and "시연 과제: 아니오" in p2


# ---------- 칸 설명: 지시문과 기준표 문서가 같은 말(이슈 #151) ----------

UNKNOWN_ONLY_WHEN = "찾아봐도 근거가 없을 때만"


def _criteria_rows():
    """eval/대안등급_기준표.md 다섯 칸 표 → {키: (무엇을 보나, 예 한 줄)}."""
    rows = {}
    for line in (ROOT / "eval" / "대안등급_기준표.md").read_text(encoding="utf-8").splitlines():
        cols = [c.strip() for c in line.strip().strip("|").split("|")]
        if len(cols) == 4 and cols[0].startswith("`") and cols[0].strip("`") in gr.CELL_KEYS:
            rows[cols[0].strip("`")] = (cols[2], cols[3])
    return rows


def test_criteria_doc_and_cell_help_same_words():
    rows = _criteria_rows()
    assert set(rows) == set(gr.CELL_KEYS)
    for k in gr.CELL_KEYS:
        what, example = rows[k]
        assert gr.CELL_HELP[k].startswith(what), k
        if "(예: " in gr.CELL_HELP[k]:
            assert gr.CELL_HELP[k].endswith(f"(예: {example})"), k


def test_prompts_show_where_to_look_for_alive_and_fits():
    text = gr.prompts(pairs("p1"))
    for k, name in gr.CELLS:
        assert f"- {k} / {name} / {gr.CELL_HELP[k]}" in text
    # 지금도 관리되나: 확인할 곳, 맞물림: 목적에 적힌 조건으로 가림(특정 부품 목록 없음)
    assert "공식 저장소의 커밋·릴리스" in gr.CELL_HELP["alive"] and "갱신 시각·변경 공지·상태 페이지" in gr.CELL_HELP["alive"]
    assert "목적에 적힌 조건" in gr.CELL_HELP["fits"] and "특정 부품 목록은 주지 않으니" in gr.CELL_HELP["fits"]
    assert UNKNOWN_ONLY_WHEN in text
    assert UNKNOWN_ONLY_WHEN in (ROOT / "eval" / "대안등급_기준표.md").read_text(encoding="utf-8")


# ---------- 실측 파일 형식 ----------

@pytest.mark.parametrize("bad", [False, [], [["p1", "A<B"]], 0, "", "A<B"])
def test_measured_not_dict_rejected(bad):
    with pytest.raises(gr.GradedError, match="사전이 아님"):
        gr.merge(pairs("p1", demo=("p1",)), [judgment("claude", v("p1")), judgment("codex", v("p1"))], bad)


def test_measured_omitted_is_empty():
    m = gr.merge(pairs("p1", demo=("p1",)), [judgment("claude", v("p1")), judgment("codex", v("p1"))], None)
    assert "measured_tested" not in m["pairs"][0]


@pytest.mark.parametrize("text", ["null", "false", "[]", "0", '""'])
def test_measured_file_not_dict_exit_1(tmp_path, capsys, text):
    files = {"pairs.json": {"pairs": pairs("p1", demo=("p1",))},
             "j1.json": judgment("claude", v("p1")), "j2.json": judgment("codex", v("p1"))}
    for name, data in files.items():
        (tmp_path / name).write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    (tmp_path / "m.json").write_text(text, encoding="utf-8")
    assert gr.main(["merge", *(str(tmp_path / n) for n in files), "--measured", str(tmp_path / "m.json"),
                    "--out", str(tmp_path / "out.json")]) == 1
    assert "실측 파일" in capsys.readouterr().err and not (tmp_path / "out.json").exists()


def test_unknown_in_one_judgment_makes_pair_pending():
    ps = pairs("p1", "p2")
    j1 = judgment("claude", v("p1", alive="A>B"), v("p2", alive="A>B"))
    j2 = judgment("codex", v("p1", alive="A>B", terms="?"), v("p2", alive="A>B"))
    m = {r["id"]: r for r in gr.merge(ps, [j1, j2])["pairs"]}
    assert m["p1"]["merged"] == {"original_A": gr.PENDING, "original_B": gr.PENDING}
    assert m["p1"]["pending"] == {"codex": ["terms"]}
    assert m["p2"]["merged"] == {"original_A": "worse", "original_B": "better"} and "pending" not in m["p2"]


def test_same_judge_twice_rejected():
    ps = pairs("p1")
    with pytest.raises(gr.GradedError, match="judge가 같음"):
        gr.merge(ps, [judgment("claude", v("p1")), judgment("claude", v("p1"))])


@pytest.mark.parametrize("company", ["anthropic", "Anthropic", " anthropic "])
def test_same_company_twice_rejected(company):
    # 이름은 달라도 같은 회사 모델 둘이면 독립 판정이 아님(결정 031 '서로 다른 회사 모델 둘')
    ps = pairs("p1")
    with pytest.raises(gr.GradedError, match="company가 같음"):
        gr.merge(ps, [judgment("claude", v("p1")), judgment("claude-haiku", v("p1"), company=company)])


def test_different_companies_accepted():
    m = gr.merge(pairs("p1"), [judgment("claude", v("p1")), judgment("codex", v("p1"))])
    assert m["companies"] == ["anthropic", "openai"]


@pytest.mark.parametrize("bad, msg", [
    (judgment("codex"), "빠진 쌍"),
    (judgment("codex", v("p1"), v("p1")), "두 번"),
    (judgment("codex", v("zz")), "없는 쌍"),
    (judgment("codex", {"id": "p1", "related": True, "cells": {**cells(), "does": {"v": "A>>B", "why": "x"}}}), "값이"),
    (judgment("codex", {"id": "p1", "related": True, "cells": {**cells(), "does": {"v": "-", "why": "x"}}}), "값이"),
    (judgment("codex", {"id": "p1", "related": True, "cells": {**cells(), "does": {"v": "A>B", "why": ""}}}), "이유"),
    (judgment("codex", {"id": "p1", "related": True, "cells": {k: c for k, c in cells().items() if k != "fits"}}), "다섯"),
    (judgment("codex", {"id": "p1", "related": "yes"}), "related"),
    ({"verdicts": []}, "judge"),
    ({"judge": "codex", "verdicts": [v("p1")]}, "company"),
    ({"judge": "codex", "company": " ", "verdicts": [v("p1")]}, "company"),
])
def test_bad_judgment_rejected(bad, msg):
    with pytest.raises(gr.GradedError, match=msg):
        gr.merge(pairs("p1"), [judgment("claude", v("p1")), bad])


def test_pairs_with_original_marker_rejected():
    with pytest.raises(gr.GradedError, match="모르는 칸"):
        gr.check_pairs({"pairs": [{**pairs("p1")[0], "original": "A"}]})


# ---------- 점수 ----------

def merged_of(grades):
    """{쌍: (원래 A일 때, 원래 B일 때)} → merge 결과 꼴."""
    return {"judges": ["claude", "codex"], "pairs": [
        {"id": p, "merged": {"original_A": a, "original_B": b}, "judges": {}, "split": False} for p, (a, b) in grades.items()]}


def key(tasks, pairs_):
    return {"tasks": {t: {"answer_total": n, "hit_strict": h} for t, (n, h) in tasks.items()},
            "pairs": {p: {"task": t, "item": i, "original": o} for p, (t, i, o) in pairs_.items()}}


def test_score_points_and_counts():
    m = merged_of({"p1": ("worse", "better"), "p2": ("similar", "similar"), "p3": ("better", "worse")})
    k = key({"t": (5, 1)}, {"p1": ("t", "i1", "B"), "p2": ("t", "i2", "A"), "p3": ("t", "i3", "B")})
    (r,) = gr.score(m, k)
    # 엄격 1 + 더 나음 1 + 비슷함 0.5 + 못함 0 = 2.5 / 5
    assert r["graded_points"] == 2.5 and r["graded"] == 0.5
    assert r["strict"] == 0.2
    assert (r["better"], r["similar"], r["worse"], r["unrelated"], r["no_candidate"]) == (1, 1, 1, 0, 1)


def test_same_item_takes_best_candidate():
    m = merged_of({"p1": ("unrelated", "unrelated"), "p2": ("similar", "similar")})
    k = key({"t": (2, 0)}, {"p1": ("t", "i1", "A"), "p2": ("t", "i1", "B")})
    (r,) = gr.score(m, k)
    assert r["graded_points"] == 0.5 and r["similar"] == 1 and r["unrelated"] == 0 and r["no_candidate"] == 1


def test_pending_counted_apart_with_zero_points():
    P = gr.PENDING
    m = merged_of({"p1": ("better", "better"), "p2": (P, P), "p3": (P, P), "p4": ("better", "better")})
    # i1: 더 나음 1, i2: 보류 쌍만 → 항목 보류 0점, i3: 보류 쌍과 더 나음 쌍이 함께 → 확인된 더 나음 1(미확인 후보 있음)
    k = key({"t": (5, 1)}, {"p1": ("t", "i1", "A"), "p2": ("t", "i2", "A"), "p3": ("t", "i3", "A"), "p4": ("t", "i3", "B")})
    (r,) = gr.score(m, k)
    assert r["graded_points"] == 3 and r["graded"] == 0.6        # 엄격 1 + 더 나음 2, 보류는 0
    assert (r["better"], r["similar"], r["pending"], r["unconfirmed_too"], r["no_candidate"]) == (2, 0, 1, 1, 1)
    head, _, row = gr.table([r]).splitlines()[:3]
    assert "| 보류 | 미확인 후보 있음 | 후보 없음 |" in head and row.endswith("| 1 | 1 | 1 |")


@pytest.mark.parametrize("confirmed", ["better", "similar", "worse", "unrelated"])
@pytest.mark.parametrize("pending_first", [True, False])
def test_pending_pair_never_lowers_confirmed_best(confirmed, pending_first):
    # 같은 항목에 확인된 후보가 있으면 보류 쌍을 더해도 점수·등급이 그대로(확인된 최고가 하한), 미확인 후보 있음만 표시
    P = gr.PENDING
    alone = gr.score(merged_of({"p1": (confirmed, confirmed)}), key({"t": (3, 0)}, {"p1": ("t", "i1", "A")}))[0]
    order = ["p2", "p1"] if pending_first else ["p1", "p2"]
    grades = {"p1": (confirmed, confirmed), "p2": (P, P)}
    m = merged_of({p: grades[p] for p in order})
    k = key({"t": (3, 0)}, {p: ("t", "i1", "A") for p in order})
    (r,) = gr.score(m, k)
    assert r["graded_points"] == alone["graded_points"] == gr.GRADE_POINTS[confirmed]
    assert r[confirmed] == 1 and r["pending"] == 0 and r["unconfirmed_too"] == 1
    assert alone["unconfirmed_too"] == 0


def test_score_capped_at_100():
    m = merged_of({"p1": ("better", "better"), "p2": ("better", "better")})
    k = key({"t": (3, 1)}, {"p1": ("t", "i1", "A"), "p2": ("t", "i2", "A")})
    (r,) = gr.score(m, k)
    assert r["graded"] == 1.0
    # 정답 수보다 많이 셀 수는 없음(엄격 + 쌍이 있는 항목 > 정답 수 → 거부)
    k2 = key({"t": (2, 1)}, {"p1": ("t", "i1", "A"), "p2": ("t", "i2", "A")})
    with pytest.raises(gr.GradedError, match="정답 수"):
        gr.score(m, k2)


def test_duplicate_pair_in_merged_rejected():
    # 같은 쌍이 서로 다른 등급으로 두 번 → 마지막 것으로 덮어쓰지 않고 거부
    m = merged_of({"p1": ("worse", "worse")})
    m["pairs"].append({**m["pairs"][0], "merged": {"original_A": "better", "original_B": "better"}})
    with pytest.raises(gr.GradedError, match="쌍 p1가 두 번"):
        gr.score(m, key({"t": (3, 0)}, {"p1": ("t", "i1", "A")}))


@pytest.mark.parametrize("name, text", [
    ("key.json", '{"tasks": {"t": {"answer_total": 3, "hit_strict": 0}}, "pairs": {'
                 '"p1": {"task": "t", "item": "i1", "original": "A"}, "p1": {"task": "t", "item": "i1", "original": "B"}}}'),
    ("merged.json", '{"judges": ["claude", "codex"], "pairs": [], "pairs": []}'),
])
def test_duplicate_key_in_file_rejected(tmp_path, capsys, name, text):
    # 열쇠의 같은 쌍 번호처럼 JSON 사전에 같은 키가 두 번이면 만들지 않음(끝 코드 1)
    files = {"key.json": json.dumps(key({"t": (3, 0)}, {"p1": ("t", "i1", "A")})),
             "merged.json": json.dumps(merged_of({"p1": ("better", "worse")}))}
    files[name] = text
    for n, body in files.items():
        (tmp_path / n).write_text(body, encoding="utf-8")
    assert gr.main(["score", str(tmp_path / "merged.json"), str(tmp_path / "key.json")]) == 1
    assert "두 번" in capsys.readouterr().err


def test_pair_without_key_rejected():
    m = merged_of({"p1": ("better", "better"), "p2": ("better", "better")})
    with pytest.raises(gr.GradedError, match="열쇠가 없는 쌍: p2"):
        gr.score(m, key({"t": (3, 0)}, {"p1": ("t", "i1", "A")}))


def test_key_without_verdict_rejected():
    m = merged_of({"p1": ("better", "better")})
    with pytest.raises(gr.GradedError, match="판정이 없는 쌍: p2"):
        gr.score(m, key({"t": (3, 0)}, {"p1": ("t", "i1", "A"), "p2": ("t", "i2", "A")}))


@pytest.mark.parametrize("k, msg", [
    (key({"t": (3, 0)}, {"p1": ("t", "i1", "C")}), "original"),
    (key({"t": (3, 0)}, {"p1": ("u", "i1", "A")}), "tasks에 없음"),
    (key({"t": (0, 0)}, {"p1": ("t", "i1", "A")}), "answer_total"),
    (key({"t": (3, 4)}, {"p1": ("t", "i1", "A")}), "hit_strict"),
])
def test_bad_key_rejected(k, msg):
    with pytest.raises(gr.GradedError, match=msg):
        gr.score(merged_of({"p1": ("better", "better")}), k)


@pytest.mark.parametrize("field", ["task", "item", "original"])
@pytest.mark.parametrize("value", [["t"], {"t": 1}, 3, None])
def test_key_field_of_wrong_json_type_rejected_with_code_1(tmp_path, capsys, field, value):
    # 열쇠의 task·item·original이 배열·사전·수·null이면 TypeError로 죽지 않고 만들지 않음(끝 코드 1)
    k = key({"t": (3, 0)}, {"p1": ("t", "i1", "A")})
    k["pairs"]["p1"][field] = value
    (tmp_path / "key.json").write_text(json.dumps(k), encoding="utf-8")
    (tmp_path / "merged.json").write_text(json.dumps(merged_of({"p1": ("better", "worse")})), encoding="utf-8")
    assert gr.main(["score", str(tmp_path / "merged.json"), str(tmp_path / "key.json")]) == 1
    assert f"쌍 p1의 {field}가 비었거나 글이 아님" in capsys.readouterr().err


@pytest.mark.parametrize("value", [["p1"], {"p": 1}, 3, None])
def test_merged_pair_id_of_wrong_json_type_rejected_with_code_1(tmp_path, capsys, value):
    m = merged_of({"p1": ("better", "worse")})
    m["pairs"][0]["id"] = value
    (tmp_path / "key.json").write_text(json.dumps(key({"t": (3, 0)}, {"p1": ("t", "i1", "A")})), encoding="utf-8")
    (tmp_path / "merged.json").write_text(json.dumps(m), encoding="utf-8")
    assert gr.main(["score", str(tmp_path / "merged.json"), str(tmp_path / "key.json")]) == 1
    assert "쌍 형식이 틀림" in capsys.readouterr().err


# ---------- 관리 칸 뺀 점수(결정 042, 이슈 #184) ----------
# 기대값: 관리 칸(alive)을 없는 칸으로 보고 위 등급 규칙을 그대로. 보류도 남은 앞 세 칸의 "?"로만.

@pytest.mark.parametrize("rest, full, without", [
    ({}, "better", "similar"),                          # 관리 칸만 나음, 나머지 같음 → 빼면 비슷함
    ({"tested": "-"}, "better", "similar"),             # 검사 '-'도 같음으로 셈
    ({"does": "A>B"}, "better", "better"),              # 다른 칸에서도 나으면 그대로 더 나음
    ({"terms": "A<B"}, "similar", "worse"),             # 관리 칸 덕에 섞였던 것 → 빼면 못함
])
def test_only_alive_differs_changes_grade(rest, full, without):
    verdict = v("p", **{**rest, "alive": "A>B"})        # 원래가 B면 후보 A가 관리 칸에서 나음
    assert gr.grade_side(verdict, "B") == full
    assert gr.grade_side(verdict, "B", skip=(gr.DROPPED,)) == without


def test_alive_worse_only_becomes_similar_without_alive():
    verdict = v("p", alive="A<B")                       # 원래가 B, 후보 A가 관리 칸에서만 못함
    assert gr.grade_side(verdict, "B") == "worse"
    assert gr.grade_side(verdict, "B", skip=(gr.DROPPED,)) == "similar"


@pytest.mark.parametrize("cell", [c for c in gr.REQUIRED if c != "alive"])
def test_pending_without_alive(cell):
    # 관리 칸 "?"만 있으면 빼면 보류가 풀림, 다른 필요한 칸 "?"는 빼도 보류
    only_alive = v("p", alive="?", does="A>B")
    assert gr.grade_side(only_alive, "B") == gr.PENDING
    assert gr.grade_side(only_alive, "B", skip=(gr.DROPPED,)) == "better"
    other = v("p", alive="?", **{cell: "?"})
    assert gr.grade_side(other, "A", skip=(gr.DROPPED,)) == gr.PENDING


def test_merge_records_without_alive_and_score_shows_both():
    ps = pairs("p1", "p2")
    # p1: 두 판정 모두 관리 칸만 A가 나음 / p2: 한 판정이 관리 칸 "?" → 넣은 쪽은 보류, 뺀 쪽은 낮은 쪽(비슷함)
    j1 = judgment("claude", v("p1", alive="A>B"), v("p2", alive="?"))
    j2 = judgment("codex", v("p1", alive="A>B"), v("p2", does="A>B"))
    m = gr.merge(ps, [j1, j2])
    rows = {r["id"]: r for r in m["pairs"]}
    assert rows["p1"]["merged"] == {"original_A": "worse", "original_B": "better"}
    assert rows["p1"][gr.WITHOUT] == {"original_A": "similar", "original_B": "similar"}
    assert rows["p2"]["merged"]["original_B"] == gr.PENDING
    assert rows["p2"][gr.WITHOUT] == {"original_A": "worse", "original_B": "similar"}
    k = key({"t": (4, 1)}, {"p1": ("t", "i1", "B"), "p2": ("t", "i2", "B")})
    (r,) = gr.score(m, k)
    # 넣음: 엄격 1 + 더 나음 1 + 보류 0 = 2 / 4. 뺌: 엄격 1 + 비슷함 0.5 + 비슷함 0.5 = 2 / 4
    assert (r["graded_points"], r["better"], r["pending"]) == (2, 1, 1)
    w = r[gr.WITHOUT]
    assert (w["graded_points"], w["graded"], w["better"], w["similar"], w["pending"], w["no_candidate"]) == (2, 0.5, 0, 2, 0, 1)
    head, _, row = gr.table([r]).splitlines()[:3]
    assert "| 등급 점수 | 등급 점수(관리 칸 뺌) |" in head and "| 2 (50%) | 2 (50%) |" in row


def test_old_merged_without_field_gives_none():
    # 뺀 등급이 없는 옛 합친 판정: 원래 점수는 그대로, 뺀 점수는 None, 표에는 '없음'
    (r,) = gr.score(merged_of({"p1": ("better", "better")}), key({"t": (2, 0)}, {"p1": ("t", "i1", "A")}))
    assert r["graded_points"] == 1 and r[gr.WITHOUT] is None
    assert "| 없음 |" in gr.table([r]).splitlines()[2]


@pytest.mark.parametrize("bad", [None, [], {"original_A": "better"}, {"original_A": "best", "original_B": "better"}])
def test_bad_without_alive_rejected(bad):
    m = merged_of({"p1": ("better", "better")})
    m["pairs"][0][gr.WITHOUT] = bad
    with pytest.raises(gr.GradedError, match="합친 판정 파일"):
        gr.score(m, key({"t": (2, 0)}, {"p1": ("t", "i1", "A")}))


# ---------- 명령과 예시 ----------

def test_example_runs_end_to_end(tmp_path, capsys):
    out = tmp_path / "out"
    assert gr.main(["prompts", str(EX / "pairs.json"), "--out", str(out / "prompts.md")]) == 0
    text = (out / "prompts.md").read_text(encoding="utf-8")
    assert all(f"### g{i}" in text for i in range(1, 6)) and "original" not in text
    assert gr.main(["merge", str(EX / "pairs.json"), str(EX / "judge_claude.json"), str(EX / "judge_codex.json"),
                    "--measured", str(EX / "measured.json"), "--out", str(out / "merged.json")]) == 0
    assert gr.main(["score", str(out / "merged.json"), str(EX / "key.json"), "--json", "--out", str(out / "s.json")]) == 0
    rows = {r["task"]: r for r in json.loads((out / "s.json").read_text(encoding="utf-8"))}
    # 가상-갑: 엄격 1 + g1 더 나음 1 + g2 비슷함 0.5 + g3 갈림(더 나음·비슷함 → 비슷함) 0.5 = 3 / 4
    assert rows["가상-갑"]["graded_points"] == 3 and rows["가상-갑"]["better"] == 1
    # 가상-을: 항목 i1에 g4(무관 vs 못함 → 무관), g5(못함) → 가장 높은 못함 0. 나머지 둘은 후보 없음
    assert rows["가상-을"]["graded_points"] == 0 and rows["가상-을"]["worse"] == 1 and rows["가상-을"]["no_candidate"] == 2
    # 저장소의 예시 출력이 지금 명령 출력과 같음
    assert gr.main(["score", str(out / "merged.json"), str(EX / "key.json"), "--out", str(out / "score.md")]) == 0
    assert (out / "score.md").read_text(encoding="utf-8") == (EX / "out" / "score.md").read_text(encoding="utf-8")


def test_command_exit_codes(tmp_path, capsys):
    assert gr.main(["prompts", str(tmp_path / "없음.json")]) == 2
    bad = tmp_path / "bad.json"
    bad.write_text('{"pairs": []}', encoding="utf-8")
    assert gr.main(["prompts", str(bad)]) == 1
    assert "만들지 않음" in capsys.readouterr().err
