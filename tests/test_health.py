"""후보 건강도 계약(이슈 #241). 바깥에 나가지 않음: 요청은 모두 가짜 get, 실제 urlopen은 막음."""

import json
import urllib.error
import urllib.request
from email.message import Message
from io import BytesIO

import pytest

from fogmap import graded, health

AT = "2026-12-22T13:00:00+09:00"


@pytest.fixture(autouse=True)
def no_network(monkeypatch):
    def blocked(*a, **k):
        raise AssertionError("시험이 바깥으로 나가려 함")
    monkeypatch.setattr(urllib.request, "urlopen", blocked)


def gh(repo="o/r", pushed="2026-12-01T02:03:04Z", archived=False):
    return {"full_name": repo, "pushed_at": pushed, "archived": archived}


def sc(maintained=10, score=5.2):
    return {"date": "2026-11-30", "score": score,
            "checks": [{"name": "Code-Review", "score": 3}, {"name": "Maintained", "score": maintained, "reason": "14 commit(s)"}]}


class Web:
    """주소 → dict(200) 또는 (상태, 머리말, 본문) 또는 예외. 부른 주소를 남김."""

    def __init__(self, pages):
        self.pages, self.calls = pages, []

    def __call__(self, url):
        self.calls.append(url)
        p = self.pages.get(url, (404, {}, b"{}"))
        if isinstance(p, Exception):
            raise p
        return (200, {}, json.dumps(p).encode()) if isinstance(p, dict) else p


def g(repo):
    return f"https://api.github.com/repos/{repo}"


def s(repo):
    return f"https://api.scorecard.dev/projects/github.com/{repo}"


def cand(item, address, picked=False):
    return {"item": item, "name": f"후보{item}", "address": address, "from_step": "collect", "picked": picked}


def run(web, *cands):
    return health.collect(list(cands), web, clock=lambda: AT, sleep=lambda _: None)


def values(row):
    return {k: c["value"] for k, c in row["cells"].items()}


def test_all_cells_with_source_and_time():
    row, = run(Web({g("o/r"): gh(), s("o/r"): sc()}), cand(1, "https://github.com/o/r"))
    assert values(row) == {"last_change": "2026-12-01", "archived": False, "maintained": 10, "score": 5.2}
    for k, src in (("last_change", g("o/r")), ("archived", g("o/r")), ("maintained", s("o/r")), ("score", s("o/r"))):
        c = row["cells"][k]
        assert (c["source"], c["at"], c["reason"]) == (src, AT, None)
    assert row["cells"]["score"]["measured"] == "2026-11-30"


def test_missing_score_is_unknown_not_zero():
    row, = run(Web({g("o/r"): gh()}), cand(1, "https://github.com/o/r"))
    assert values(row) == {"last_change": "2026-12-01", "archived": False, "maintained": None, "score": None}
    assert "404" in row["cells"]["score"]["reason"] and row["cells"]["score"]["at"] == AT


@pytest.mark.parametrize("raw", [-1, None, "7", True, 11])
def test_unmeasured_or_wrong_score_is_unknown(raw):
    row, = run(Web({g("o/r"): gh(), s("o/r"): sc(maintained=raw)}), cand(1, "https://github.com/o/r"))
    assert row["cells"]["maintained"]["value"] is None and row["cells"]["maintained"]["reason"]
    assert row["cells"]["score"]["value"] == 5.2


def test_zero_is_a_score():
    row, = run(Web({g("o/r"): gh(archived=True), s("o/r"): sc(0, 0)}), cand(1, "https://github.com/o/r"))
    assert values(row)["maintained"] == 0 and values(row)["score"] == 0 and values(row)["archived"] is True


@pytest.mark.parametrize("page", [(200, {}, b"<html>"), (200, {}, b"[]"), {"pushed_at": None, "archived": "no"},
                                  (500, {}, b""), OSError("끊김")])
def test_broken_github_answer_is_unknown_and_score_still_asked(page):
    row, = run(Web({g("o/r"): page, s("o/r"): sc()}), cand(1, "https://github.com/o/r"))
    assert values(row) == {"last_change": None, "archived": None, "maintained": 10, "score": 5.2}
    assert row["cells"]["last_change"]["reason"] and row["cells"]["archived"]["reason"]


LIMITS = [(403, {"x-ratelimit-remaining": "0"}, b"{}"), (429, {}, b""), (403, {"retry-after": "60"}, b""),
          (403, {}, b'{"message": "You have exceeded a secondary rate limit"}')]


@pytest.mark.parametrize("page", LIMITS)
def test_limit_stops_that_place_only(page):
    web = Web({g("o/a"): page, g("o/b"): gh("o/b"), s("o/a"): sc(), s("o/b"): sc()})
    a, b = run(web, cand(1, "https://github.com/o/a"), cand(2, "https://github.com/o/b"))
    assert web.calls.count(g("o/a")) == 1 and g("o/b") not in web.calls
    assert "한도" in a["cells"]["archived"]["reason"] and a["cells"]["archived"]["at"] == AT
    assert "한도" in b["cells"]["archived"]["reason"] and b["cells"]["archived"]["at"] is None
    assert values(b)["score"] == 5.2


def test_plain_403_is_not_a_limit():
    web = Web({g("o/a"): (403, {"x-ratelimit-remaining": "40"}, b"{}"), g("o/b"): gh("o/b")})
    a, b = run(web, cand(1, "https://github.com/o/a"), cand(2, "https://github.com/o/b"))
    assert "한도" not in a["cells"]["archived"]["reason"] and values(b)["archived"] is False


def test_last_allowed_answer_is_used_then_stops():
    web = Web({g("o/a"): (200, {"x-ratelimit-remaining": "0"}, json.dumps(gh("o/a")).encode()), g("o/b"): gh("o/b")})
    a, b = run(web, cand(1, "https://github.com/o/a"), cand(2, "https://github.com/o/b"))
    assert values(a)["last_change"] == "2026-12-01" and values(b)["last_change"] is None and g("o/b") not in web.calls


def test_picked_first_but_output_keeps_order():
    web = Web({})
    rows = run(web, cand(1, "https://github.com/o/a"), cand(2, "https://github.com/o/b", picked=True))
    assert web.calls[0] == g("o/b") and [r["item"] for r in rows] == [1, 2]


@pytest.mark.parametrize("address, word", [
    ("https://celestrak.org/", "저장소 아님"), ("https://arxiv.org/abs/2101.00001", "저장소 아님"),
    ("https://github.com/topics/webgl", "저장소 아님"), ("https://github.com/orgs/x/repositories", "저장소 아님"),
    ("https://docs.github.com/en/pages", "저장소 아님"), ("https://github.com/someone", "저장소 아님"),
    ("https://gitlab.com/a/b", "GitHub 밖"), (None, "주소가 없음")])
def test_not_a_github_repo_is_not_asked(address, word):
    web = Web({})
    row, = run(web, cand(1, address))
    assert web.calls == [] and row["repo"] is None
    for c in row["cells"].values():
        assert c["value"] is None and word in c["reason"] and c["at"] is None


@pytest.mark.parametrize("url, want", [
    ("https://github.com/o/r", ("o/r", False)), ("https://www.github.com/o/r/", ("o/r", False)),
    ("https://github.com/o/r.git", ("o/r", False)), ("http://github.com/o/r.js?tab=readme#top", ("o/r.js", False)),
    ("https://github.com/o/r/blob/main/x.html", ("o/r", True)),
    ("https://raw.githubusercontent.com/o/r/main/x.html", ("o/r", True)), ("https://gist.github.com/o/abc", None),
    ("https://github.com/o/r/issues/19", None), ("https://github.com/o/r/pull/2", None), ("https://github.com/o/r/issues", ("o/r", True)), ("https://evilgithub.com/o/r", None),
    ("https://github.com/o/..", None)])
def test_repo_address(url, want):
    assert health.repo_of(url) == want


def test_same_repo_asked_once_and_marked():
    web = Web({g("o/r"): gh(), s("o/r"): sc()})
    a, b = run(web, cand(1, "https://github.com/o/r"), cand(2, "https://github.com/O/R/tree/main/ex"))
    assert len(web.calls) == 2
    assert (a["shared_with"], b["shared_with"], a["inside_repo"], b["inside_repo"]) == ([2], [1], False, True)
    assert "확인 필요" in health.evidence(a) and "저장소 전체" in health.evidence(b)


def test_moved_repo_uses_new_name_for_score():
    web = Web({g("old/r"): gh("new/r"), s("new/r"): sc()})
    row, = run(web, cand(1, "https://github.com/old/r"))
    assert row["moved_to"] == "new/r" and values(row)["score"] == 5.2


def ev(step, item, source, **k):
    return {"step": step, "item": item, "source": source, "result": k.pop("result", "x"), **k}


def addr(*events):
    return [(r["address"], r["from_step"]) for r in health.candidates(events)]


def test_rescued_candidate_address_is_in_note():
    """되살린 후보의 주소는 note의 '주소 …'. source(찾은 도구)와 reason의 주소는 그 후보의 것이 아님"""
    assert addr(ev("rescue", 1, "도구 https://github.com/tool/tool", name="satvis", note="주소 https://github.com/Flowm/satvis",
                   reason="https://github.com/other/other 와 비슷")) == [("https://github.com/Flowm/satvis", "rescue")]
    assert addr(ev("rescue", 1, "도구 https://github.com/tool/tool", name="가", note="주소 없음(이력 줄에 주소 없음)",
                   reason="https://github.com/other/other")) == [(None, None)]


def test_rescued_first_line_with_address_wins():
    """형식 후보에 딸린 구현 예의 저장소는 그 후보의 주소가 아님. 첫 줄에 주소가 없으면 다음 줄"""
    first = ev("rescue", 1, "도구가", name="OMM 형식", note="주소 https://celestrak.org/omm")
    second = ev("rescue", 1, "도구나", note="주소 https://github.com/o/satellite-js")
    assert addr(first, second) == [("https://celestrak.org/omm", "rescue")]
    assert addr({**first, "note": "주소 없음"}, second) == [("https://github.com/o/satellite-js", "rescue")]


def test_later_page_used_only_when_repo_name_matches():
    later = ev("read", 1, "https://github.com/nsat/jspredict")
    assert addr(ev("collect", 1, "모음.md (https://example.org/a)", name="JSPredict(궤도 계산)"), later) == [
        ("https://github.com/nsat/jspredict", "read")]
    assert addr(ev("collect", 1, "https://example.org/a", name="프레임률 재기"), later) == [("https://example.org/a", "collect")]
    copy = ev("rescue", 1, "도구", note="주소 https://github.com/someone/sgp4/blob/master/SGP4-VER.TLE")
    assert addr(ev("rescue", 1, "도구", name="SGP4 시험 사례", note="주소 https://example.org/a"), copy) == [
        ("https://example.org/a", "rescue")]


def test_confirmed_target_repo_comes_first():
    name = ev("collect", 1, "https://github.com/list/list", name="가")
    assert addr(name, ev("target", 1, "https://github.com/o/r")) == [("https://github.com/o/r", "target")]
    assert addr(name, ev("target", 1, "https://www.npmjs.com/package/r")) == [("https://github.com/list/list", "collect")]


def test_candidate_rows_from_record():
    rows = health.candidates([
        ev("collect", 2, "https://github.com/o/b", name="나"), ev("collect", 1, "https://example.org", name="가"),
        ev("pick", 1, "x", result="picked"), ev("pick", 2, "x", result="picked"), ev("pick", 2, "x", result="unpicked"),
        ev("filter", 1, "https://github.com/z/z"), {"step": "stop", "source": "x"}])
    assert [(r["item"], r["name"], r["picked"]) for r in rows] == [(1, "가", True), (2, "나", False)]
    assert rows[0]["address"] == "https://example.org"


def test_low_score_never_drops_or_reorders():
    web = Web({g("o/a"): gh("o/a", "2015-01-01T00:00:00Z", True), s("o/a"): sc(0, 0), g("o/b"): gh("o/b"), s("o/b"): sc()})
    rows = run(web, cand(1, "https://github.com/o/a"), cand(2, "https://github.com/o/b"), cand(3, None))
    assert [r["item"] for r in rows] == [1, 2, 3]


def test_command_writes_json_and_counts(tmp_path, capsys):
    rec, out = tmp_path / "r.jsonl", tmp_path / "x" / "h.json"
    rec.write_text("\n".join(json.dumps(e) for e in [
        ev("collect", 1, "https://github.com/o/a", name="a|b"), ev("collect", 2, "https://github.com/o/b", name="b"),
        ev("collect", 3, "https://example.org", name="c")]), encoding="utf-8")
    web = Web({g("o/a"): gh("o/a"), s("o/a"): sc(), g("o/b"): gh("o/b")})
    assert health.main(["record", str(rec), "--out", str(out)], get=web, sleep=lambda _: None) == 0
    data = json.loads(out.read_text(encoding="utf-8"))
    assert data["summary"] == {"candidates": 3, "repos": 2, "full": 1, "partial": 1, "unknown": 1, "unknown_by_cell": {
        "last_change": 1, "archived": 1, "maintained": 2, "score": 2}}
    assert all(r["evidence"] for r in data["candidates"])
    text = capsys.readouterr().out
    assert "후보 3개(저장소 2곳): 다 받음 1, 일부만 받음 1, 모름 1" in text and "a\\|b" in text


def test_command_bad_input(tmp_path):
    bad = tmp_path / "b.jsonl"
    bad.write_text("{깨짐", encoding="utf-8")
    web = Web({})
    assert health.main(["record", str(bad)], get=web) == 1
    assert health.main(["record", str(tmp_path / "없음.jsonl")], get=web) == 2
    assert web.calls == []


def test_http_get_plain_client_and_error_status(monkeypatch):
    seen = []

    def fake(req, timeout):
        seen.append((dict(req.header_items()), timeout))
        h = Message()
        h["X-RateLimit-Remaining"] = "0"
        raise urllib.error.HTTPError(req.full_url, 403, "no", h, BytesIO(b"{}"))
    monkeypatch.setattr(urllib.request, "urlopen", fake)
    assert health.http_get(g("o/r")) == (403, {"x-ratelimit-remaining": "0"}, b"{}")
    headers, timeout = seen[0]
    assert set(headers) == {"User-agent", "Accept"} and timeout
    assert "fogmap" not in headers["User-agent"] and "@" not in headers["User-agent"]


# ---------- 기준표 '지금도 관리되나' 칸에 붙이기 ----------

PAIR = {"id": "g1", "purpose": "목적", "a": "가", "b": "나"}


def test_evidence_goes_into_prompt_without_repo_name():
    x, y = run(Web({g("own/rep"): gh("own/rep"), s("own/rep"): sc()}), cand(1, "https://github.com/own/rep"), cand(2, None))
    ea, eb = health.evidence(x), health.evidence(y)
    assert "2026-12-01" in ea and "10/10" in ea and "5.2/10" in ea and "2026-12-22" in ea and "own" not in ea
    assert "모름" in eb
    text = graded.prompts(graded.check_pairs({"pairs": [{**PAIR, "alive_a": ea, "alive_b": eb}]}))
    assert ea in text and eb in text
    assert ea not in graded.prompts(graded.check_pairs({"pairs": [PAIR]}))


@pytest.mark.parametrize("more", [{"alive_a": "근거"}, {"alive_b": "근거"}, {"alive_a": "근거", "alive_b": " "},
                                  {"alive_a": 1, "alive_b": "근거"}])
def test_one_sided_evidence_refused(more):
    """한쪽에만 근거가 있으면 어느 쪽이 후보인지 드러남"""
    with pytest.raises(graded.GradedError):
        graded.check_pairs({"pairs": [{**PAIR, **more}]})


def test_evidence_does_not_change_merge():
    cells = {k: {"v": "A=B", "why": "x"} for k in graded.CELL_KEYS}
    cells["tested"] = {"v": "-", "why": "x"}
    js = [{"judge": j, "company": j, "verdicts": [{"id": "g1", "related": True, "cells": cells}]} for j in ("p", "q")]
    bad = {**PAIR, "alive_a": "보관됨 예, 종합 점수 0/10", "alive_b": "보관됨 아니오, 종합 점수 10/10"}
    assert graded.merge(graded.check_pairs({"pairs": [bad]}), js) == graded.merge(graded.check_pairs({"pairs": [PAIR]}), js)
