"""다른 조사 이력과 맞춰 보기 계약(결정 026, 이슈 #108).

우리 기록은 conftest의 지어낸 기록(항목 1~5, 모은 주소는 모두 https://example.org/list). 이력은 아래 history()가 만든 옮긴 기록:
  1 검색 줄 / 2 "A "(이름이 우리 항목 1 a와 같음) 고름 / 3 새 자료 고름 / 4 새 지표 고름(3과 같은 주소) / 5 열어 봄(주소만 남음)
  6 이유를 적고 버림 / 7 이름만 봄 / 8 열지 못함 / 9 열었는지 모름
맞춰 볼 줄은 2·3·4·5·9 다섯, 뺀 것은 버림·이름만·열지 못함 하나씩(검색 줄은 세지 않음).
"""

import copy
import json

import pytest

from conftest import AT, renumber, rows_of
from fogmap import history as h
from fogmap.check import check_events
from fogmap.count import count_events, report
from fogmap.record import CONVERT_BY, HISTORY_PREFIX, Builder, dump

TOOL = "다른도구 1(model)"
LIST = HISTORY_PREFIX + TOOL
PAPER = "https://paper.example.org/1"


def history(run="other", tool=TOOL):
    b = Builder(run)

    def add(step, result, source="found.md", by="ai:" + tool, **kw):
        b.add(step, result, by, source, AT, **kw)
    add("scope", "옮긴 기록", "실행 기록", CONVERT_BY, plan={"purpose": "시험 목적", "sources": ["기록 없음"], "verify_lists": [],
                                                       "stop_rule": "기록 없음", "unexplored": [], "converted_from": tool})
    for i, (name, url) in enumerate([("검색: q", "웹 검색"), ("A ", "https://a.example.org/"), ("새 자료", PAPER), ("새 지표", PAPER),
                                     ("열어 본 쪽", "https://open.example.org/x"), ("버린 것", "https://drop.example.org/"),
                                     ("이름만", "https://seen.example.org/"), ("못 연 것", "https://fail.example.org/"),
                                     ("모름", "https://unknown.example.org/")], 1):
        add("collect", "candidate", url, item=i, name=name, **({"query": "q"} if i == 1 else {}))
    for i, result in ((5, "read"), (8, "open-failed"), (9, "open-unknown")):
        add("read", result, "https://x.example.org/", item=i)
    for i in (2, 3, 4):
        add("pick", "picked", item=i, reason=f"까닭 {i}")
    add("filter", "drop", item=6, stage=1, reason="맞지 않음")
    assert check_events(rows_of(b.events)) == []
    return b.events


@pytest.fixture
def made(tmp_path, events):
    """(우리 기록 파일, 이력 파일)"""
    ours, theirs = tmp_path / "r.jsonl", tmp_path / "other.jsonl"
    dump(events, ours)
    dump(history(), theirs)
    return ours, theirs


def read(path):
    return [json.loads(x) for x in path.read_text(encoding="utf-8").splitlines()]


def new_events(ours, n=32):
    return read(ours)[n:]


def codes(events):
    return [p.code for p in check_events(rows_of(events))]


def test_which_lines_are_compared(made):
    got = h.read_history(made[1])
    assert got["list"] == LIST
    assert [(e["id"], e["kind"]) for e in got["entries"]] == [("other#2", h.PICKED), ("other#3", h.PICKED), ("other#4", h.PICKED),
                                                              ("other#5", h.OPENED), ("other#9", h.OPENED)]
    assert sorted(got["left"].values()) == [1, 1, 1]


def test_write_records_found_missing_and_rescue(made, events):
    """이름이 같은 것만 있음. 같은 주소의 자료와 지표는 다른 것이라 번호가 따로. 되살림의 출처는 그 도구."""
    ours, theirs = made
    assert h.main(["write", str(ours), str(theirs)]) == 0
    assert read(ours)[:len(events)] == events                       # 있던 줄은 그대로
    new = new_events(ours, len(events))
    cross = [(e["entry_id"], e["result"], e.get("item")) for e in new if e["step"] == "crosscheck"]
    assert cross == [("other#2", "found", 1), ("other#3", "missing", None), ("other#4", "missing", None),
                     ("other#5", "missing", None), ("other#9", "missing", None)]
    back = [e for e in new if e["step"] == "rescue"]
    assert [(e["item"], e["name"], e["source"], e["list"]) for e in back] == [
        (6, "새 자료", TOOL, LIST), (7, "새 지표", TOOL, LIST), (8, "열어 본 쪽", TOOL, LIST), (9, "모름", TOOL, LIST)]
    assert "까닭 3" in back[0]["reason"] and PAPER in back[0]["note"]


def test_write_again_adds_nothing(made):
    ours, theirs = made
    h.main(["write", str(ours), str(theirs)])
    before = ours.read_bytes()
    assert h.main(["write", str(ours), str(theirs)]) == 0 and ours.read_bytes() == before


def test_show_does_not_write_and_names_shows_only_names(made, capsys):
    before = made[0].read_bytes()
    assert h.main(["show", *map(str, made)]) == 0 and made[0].read_bytes() == before
    assert "other#3" in capsys.readouterr().out
    assert h.main(["names", str(made[1])]) == 0
    assert capsys.readouterr().out.strip() == LIST                  # 거르기 전에 내용이 보이지 않게


def test_lines_carry_the_fields_of_events(made, capsys, events):
    """명령 없이 손으로 적는 실행이 그대로 옮길 칸: write가 만드는 crosscheck의 값과 같음."""
    assert h.main(["lines", str(made[1])]) == 0
    lines = [json.loads(x) for x in capsys.readouterr().out.splitlines()]
    h.main(["write", *map(str, made)])
    cross = [e for e in new_events(made[0], len(events)) if e["step"] == "crosscheck"]
    keys = ("list", "source", "entry_id", "entry", "subsets")
    assert [[x[k] for k in keys] for x in lines] == [[e[k] for k in keys] for e in cross]
    assert lines[1]["url"] == PAPER and lines[1]["why"] == "까닭 3" and "url" in lines[4] and "why" not in lines[4]


def test_picked_with_same_address_is_not_the_same_thing(made, events):
    """고른 것은 주소가 같아도 자동으로 "있음"이 되지 않음(겹침 부풀림 방지). 열어 본 쪽은 같은 주소면 같은 쪽."""
    events[1]["source"] = PAPER
    events[2]["source"] = "https://open.example.org/x/"
    lines = {x["entry"]["id"]: x for x in h.compare(events, [h.read_history(made[1])])}
    assert lines["other#3"]["new"] and lines["other#3"]["hint"] == [1]
    assert (lines["other#5"]["new"], lines["other#5"]["item"]) == (False, 2)


def test_same_pair_decides_and_needs_who(made, events, capsys):
    ours, theirs = made
    args = ["write", str(ours), str(theirs), "--same", "other#3=2", "other#9=other#4"]
    before = ours.read_bytes()
    assert h.main(args) == 1 and ours.read_bytes() == before
    assert "--by" in capsys.readouterr().err
    assert h.main(args + ["--by", "ai:model-x(1)"]) == 0
    new = new_events(ours, len(events))
    line = next(e for e in new if e["entry_id"] == "other#3")
    assert (line["result"], line["item"], line["by"]) == ("found", 2, "ai:model-x(1)")
    items = {e["entry_id"]: e["item"] for e in new if e["step"] == "rescue"}
    assert items == {"other#4": 6, "other#5": 7, "other#9": 6}      # 두 줄이 같은 것이면 번호 하나


@pytest.mark.parametrize("pair", ["other#99=1", "other#3=99", "other#3=other#99", "other#3", "other#3=other#3"])
def test_wrong_pair_stops_without_writing(made, pair):
    before = made[0].read_bytes()
    assert h.main(["write", *map(str, made), "--same", pair, "--by", "ai:m(1)"]) == 1
    assert made[0].read_bytes() == before


def test_two_tools_found_the_same_new_thing(tmp_path, made, events):
    """둘째 도구의 같은 것도 "없음"(우리가 스스로 찾은 것이 아님), 번호는 하나. 한 번에 쓰든 나눠 쓰든 같음."""
    ours, first = made
    second = tmp_path / "b.jsonl"
    dump(history("b", "둘째 2(model)"), second)
    apart = tmp_path / "apart.jsonl"
    dump(events, apart)
    assert h.main(["write", str(ours), str(first), str(second)]) == 0
    assert h.main(["write", str(apart), str(first)]) == 0 and h.main(["write", str(apart), str(second)]) == 0
    for path in (ours, apart):
        new = new_events(path, len(events))
        assert [e["result"] for e in new if e["step"] == "crosscheck"] == (["found"] + ["missing"] * 4) * 2
        assert {e["item"] for e in new if e["step"] == "rescue" and e["name"] == "새 자료"} == {6}


def test_only_converted_records_are_accepted(tmp_path, made, events):
    dump(events, tmp_path / "x.jsonl")
    assert h.main(["write", str(made[0]), str(tmp_path / "x.jsonl")]) == 1
    assert h.main(["write", str(made[0]), str(made[1]), str(made[1])]) == 1      # 같은 이력 둘
    assert h.main(["write", str(made[0]), str(tmp_path / "없음.jsonl")]) == 1


def finished(ours):
    """되살린 6~9를 거르고(6·7 통과, 8·9 버림) 6은 읽어 고르고 7은 안 읽음."""
    events = read(ours)

    def add(step, result, item, **kw):
        events.append({"seq": len(events) + 1, "run": "t", "step": step, "result": result, "by": "ai:m(1)", "source": PAPER,
                       "at": events[-1]["at"], "item": item, **kw})
    for stage in (1, 2):
        add("filter", "pass", 6, stage=stage)
        add("filter", "pass", 7, stage=stage)
    add("filter", "drop", 8, stage=1, reason="목적과 다름")
    add("filter", "drop", 9, stage=1, reason="목적과 다름")
    add("read", "read", 6)
    add("judge", "쓸모 있음", 6, useful=True, reason="바로 씀")
    add("skip", "skipped", 7, reason="예산 끝")
    add("pick", "picked", 6, reason="첫째: 바로 씀", slot="data")
    return events


def test_rescued_must_be_filtered(made):
    h.main(["write", *map(str, made)])
    assert codes(read(made[0])) == ["E_HISTORY_NO_FILTER"] * 4
    assert codes(finished(made[0])) == []


def test_filter_before_rescue_does_not_count(made):
    """앞서 거른 적이 있어도 다시 되살렸으면 다시 걸러야 함."""
    h.main(["write", *map(str, made)])
    events = finished(made[0])
    again = next(e for e in events if e["step"] == "rescue" and e["item"] == 8)
    events.append({**again, "seq": len(events) + 1, "at": events[-1]["at"]})
    assert codes(events) == ["E_HISTORY_NO_FILTER"]


def test_missing_line_must_be_rescued(made):
    h.main(["write", *map(str, made)])
    events = [e for e in finished(made[0]) if e.get("item") != 9 and e.get("entry_id") != "other#9"]
    line = {k: v for k, v in next(e for e in events if e.get("entry_id") == "other#5").items()}
    events.append({**line, "seq": 0, "entry_id": "other#77", "at": events[-1]["at"]})
    for n, e in enumerate(events, 1):
        e["seq"] = n
    assert codes(events) == ["E_HISTORY_LEFT"]


def test_other_lists_are_not_touched_by_history_rules(events):
    """검증 목록 W의 되살리지 않은 줄(x)과 되살린 뒤의 흐름은 전과 같음."""
    assert codes(events) == []
    assert all("history" not in v for v in count_events(rows_of(events))["three"]["overlap"].values())


def test_count_shows_overlap_and_what_became_of_rescued(made):
    h.main(["write", *map(str, made)])
    c = count_events(rows_of(finished(made[0])))
    got = c["three"]["overlap"][LIST]
    assert (got["found"], got["entries"]) == (1, 5)
    assert {k: (v["found"], v["entries"]) for k, v in got["subsets"].items()} == {h.PICKED: (1, 3), h.OPENED: (0, 2)}
    assert got["history"] == {"rescued": 4, "passed": 2, "read": 1, "useful": 1, "picked": 1}
    assert c["three"]["seen"]["known_unseen"] == {"W": 1}           # 이력의 줄은 모두 번호를 받음
    assert "새로 되살림 4 → 거르기 통과 2 → 읽음 1 → 쓸모 1 → 고름 1" in report(c)


def test_skill_tells_the_same_commands_and_codes(made, events):
    """스킬 글의 명령·검사 이름이 실제와 같고, 예시 사건의 모양이 명령이 만드는 것과 같음."""
    from fogmap.check import __doc__ as rules
    from test_field_types import ROOT, _skill_examples
    text = (ROOT / "eval" / "old_skill" / "SKILL.md").read_text(encoding="utf-8")
    assert all(f"fogmap.history {c} " in text for c in ("names", "show", "write"))
    assert all(code in text and code in rules for code in ("E_HISTORY_EARLY", "E_HISTORY_LEFT", "E_HISTORY_NO_FILTER"))
    shown = {ev["step"]: ev for ev in _skill_examples() if str(ev.get("list", "")).startswith(HISTORY_PREFIX)}
    h.main(["write", *map(str, made)])
    real = {e["step"]: e for e in new_events(made[0], len(events)) if e["result"] in ("missing", "rescued")}
    assert set(shown) == set(real) == {"crosscheck", "rescue"}
    for step, ev in shown.items():
        assert set(ev) == set(real[step]) and ev["by"] == h.BY and ev["list"] == HISTORY_PREFIX + ev["source"]


def written(tmp_path, events, stage=1):
    """우리 기록에 이력을 맞춰 붙인 사건들. stage 2면 범위를 2단계로 하고 2단계에서 버린 2번도 표본으로 봄."""
    if stage == 2:
        events[0]["plan"]["scope_stage"] = 2
        events.append({**next(e for e in events if e["step"] == "sample"), "seq": len(events) + 1, "item": 2})
    ours, theirs = tmp_path / "r2.jsonl", tmp_path / "o2.jsonl"
    dump(events, ours)
    dump(history(), theirs)
    assert h.main(["write", str(ours), str(theirs)]) == 0
    return read(ours)


def test_history_early_needs_every_first_candidate_filtered(tmp_path, events):
    """거르기 사건이 하나 있어도, 처음 모은 후보 가운데 거르지 않은 것이 남아 있으면 이르다. 알림은 한 번."""
    events = renumber([e for e in events if not (e["step"] == "filter" and e["item"] in (2, 4) and e["stage"] == 1)
                       and e["step"] != "sample"])
    got = codes(written(tmp_path, events))
    assert got.count("E_HISTORY_EARLY") == 1


def test_history_early_needs_the_drop_sample(tmp_path, events):
    """처음 후보를 다 걸렀어도 버린 쪽 표본을 보기 전이면 이르다. 표본이 있으면 괜찮다."""
    without = renumber([e for e in copy.deepcopy(events) if e["step"] != "sample"])
    assert "E_HISTORY_EARLY" in codes(written(tmp_path, without))
    assert "E_HISTORY_EARLY" not in codes(written(tmp_path, events))


def test_history_early_counts_every_scope_stage(tmp_path, events):
    """범위가 2단계면 2단계 거르기까지 끝나야 한다."""
    two = copy.deepcopy(events)
    assert "E_HISTORY_EARLY" not in codes(written(tmp_path, two, stage=2))
    missing = [e for e in copy.deepcopy(events) if not (e["step"] == "filter" and e["item"] == 1 and e["stage"] == 2)]
    assert "E_HISTORY_EARLY" in codes(written(tmp_path, renumber(missing), stage=2))


def test_rescued_must_pass_every_scope_stage(tmp_path, events):
    """범위가 2단계면 되살린 것도 단계마다 걸러야 한다. 1단계에서 버리면 2단계는 없어도 된다."""
    got = written(tmp_path, events, stage=2)

    def add(item, stage, result, **kw):
        got.append({"seq": len(got) + 1, "run": "t", "step": "filter", "result": result, "by": "ai:m(1)", "source": PAPER,
                    "at": got[-1]["at"], "item": item, "stage": stage, **kw})
    add(6, 1, "pass")                                            # 2단계가 빠짐
    add(7, 1, "pass")
    add(7, 2, "pass")
    add(8, 1, "drop", reason="목적과 다름")
    add(9, 1, "pass")
    add(9, 2, "drop", reason="글 없음")
    problems = [p for p in check_events(rows_of(got)) if p.code == "E_HISTORY_NO_FILTER"]
    assert len(problems) == 1 and "항목 6" in problems[0].message and "단계 2" in problems[0].message


def test_given_lines_must_all_be_in_the_record(made):
    """넘겨준 맞춰 볼 줄을 기록이 빠짐없이, 더하지 않고 적었나(줄을 빼면 ②의 분모가 줄어 겹침이 부풂)."""
    h.main(["write", *map(str, made)])
    events = read(made[0])
    given = h.lines_of(h.read_histories([made[1]]))
    assert h.given_problems(events, given) == []
    dropped = [e for e in events if not (e["step"] == "crosscheck" and e.get("entry_id") == "other#3")]
    assert [c for c, _ in h.given_problems(dropped, given)] == ["E_HISTORY_GIVEN"]
    assert "other#3" in h.given_problems(dropped, given)[0][1]
    assert [c for c, _ in h.given_problems(events, given[1:])] == ["E_HISTORY_NOT_GIVEN"]


def test_failed_drop_samples_do_not_count(tmp_path, events):
    """열지 못한 표본은 확인한 수에 안 셈(검토 2/2 지적 4). 버린 것이 10개 이하면 모두 보려 하고 하나는 확인."""
    failed = copy.deepcopy(events)
    next(e for e in failed if e["step"] == "sample")["result"] = "open-failed"
    assert "E_HISTORY_EARLY" in codes(written(tmp_path, failed))


def many_drops(events, samples):
    """처음 후보 6~17(12개)을 더 모아 버리고, samples의 (항목, 결과)로 표본을 봄. 지금 버린 것은 4와 6~17로 13개."""
    at = next(i for i, e in enumerate(events) if e["step"] == "crosscheck")
    base = {k: events[0][k] for k in ("run", "at")}
    add = [{**base, "step": "collect", "result": "candidate", "by": "rule:test", "source": "https://example.org/list", "item": i, "name": f"n{i}", "from": ["A"]}
           for i in range(6, 18)]
    add += [{**base, "step": "filter", "result": "drop", "by": "rule:test", "source": "https://example.org/list", "item": i, "stage": 1, "reason": "주제 밖"}
            for i in range(6, 18)]
    add += [{**base, "step": "sample", "result": r, "by": "human:tester", "source": "https://example.org/list", "item": i} for i, r in samples]
    return renumber(events[:at] + add + events[at:])


def test_more_than_ten_drops_need_ten_confirmed(tmp_path, events):
    """버린 것이 10개를 넘으면 열어 확인한 표본 10개. 열지 못한 것은 다른 것을 더 뽑아 채워야 함."""
    ten_with_fails = [(i, "right-drop") for i in range(6, 13)] + [(i, "open-failed") for i in range(13, 16)]
    assert "E_HISTORY_EARLY" in codes(written(tmp_path, many_drops(copy.deepcopy(events), ten_with_fails)))
    replaced = ten_with_fails + [(16, "right-drop"), (17, "right-drop")]           # 기본 기록의 4번 확인과 합쳐 10개
    assert "E_HISTORY_EARLY" not in codes(written(tmp_path, many_drops(copy.deepcopy(events), replaced)))


def test_given_line_content_must_match(made):
    """같은 줄 번호라도 entry·source·subsets가 넘겨준 것과 다르면 문제(검토 2/2 지적 5). 목록과 칸마다 한 줄."""
    h.main(["write", *map(str, made)])
    events = read(made[0])
    given = h.lines_of(h.read_histories([made[1]]))
    for key, value in (("entry", "다른 이름"), ("source", "history/lines.jsonl"), ("subsets", [h.OPENED])):
        changed = copy.deepcopy(events)
        for e in [e for e in changed if e["step"] == "crosscheck" and e.get("entry_id") in ("other#2", "other#3")]:
            e[key] = value
        got = h.given_problems(changed, given)
        assert [c for c, _ in got] == ["E_HISTORY_GIVEN_CHANGED"] and f"2줄의 {key}" in got[0][1]


def test_rescued_must_be_filtered_before_use(made):
    """되살린 것을 읽고 판정하고 고른 뒤에 거르기를 붙여도 순서 위반(검토 3/3 지적 4). 알림은 그 항목의 첫 사용에서 한 번."""
    h.main(["write", *map(str, made)])
    events = finished(made[0])
    used = [e for e in events if e.get("item") == 6 and e["step"] in ("read", "judge", "pick")]
    rest = [e for e in events if e not in used]
    at = next(i for i, e in enumerate(rest) if e["step"] == "filter" and e.get("item") == 6)
    moved = renumber(copy.deepcopy(rest[:at] + used + rest[at:]))
    problems = [p for p in check_events(rows_of(moved)) if p.code == "E_HISTORY_NO_FILTER"]
    assert len(problems) == 1 and "항목 6" in problems[0].message and "read" in problems[0].message
    assert codes(events) == []
