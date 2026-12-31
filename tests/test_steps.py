"""조사 순서 계약(이슈 #295): 앞 단계가 남으면 다음 단계를 받지 않고, 거절하면 아무것도 붙지 않고, 끝은 기록에서만 나온다."""
import json
import re
import sqlite3
from pathlib import Path

import pytest

from fogmap import steps
from fogmap.check import check_events
from fogmap.record import ALL_SLOTS, FOURTEEN_SLOTS, INFRA_KEYS, MEANS, OLD_SLOTS, SLOT_NO, SLOTS, TWELVE_SLOTS, closed_slots, slots_of
from fogmap.steps import Refused, missing, submit, where

PLAN = {"purpose": "저녁 요리 고르기", "sources": ["요리법 목록", "웹 검색"], "verify_lists": ["요리 자료 모음"], "stop_rule": "새 것이 없으면",
        "unexplored": [], "useful_rule": "재료로 고를 수 있음"}
SCOPE = {"step": "scope", "source": "대화", "note": "전체 판단: 재료를 넣으면 요리가 나온다", "plan": PLAN}
OK = {"step": "human", "result": "scope-ok", "by": "human:사용자", "source": "대화", "quote": "좋아요"}
SITE = "https://r.example.org/"


def collect(name, frm="요리법 목록"):
    return {"step": "collect", "name": name, "from": [frm], "source": SITE + name, "from_memory": False}


# 고른 것은 데이터 하나뿐이라 나머지 자리를 모두 끝맺는다
CLOSED = {k: f"필요 없음: {name} 없이도 됨" for k, name in SLOTS.items() if k != "data"} | {"metric": "못 찾음: 요리 점수로 찾았으나 없음. 직접 써 봄"}


# 단계마다 옳은 사건 묶음. 1·2번 통과, 3번 버림, 4번은 견줄 목록에서 되살림
GOOD = [
    ("scope", [SCOPE]),
    ("confirm", [OK]),
    ("collect", [collect("a"), collect("b", "웹 검색"), collect("c")]),
    ("filter", [{"step": "filter", "result": "pass", "item": 1}, {"step": "filter", "result": "pass", "item": 2},
                {"step": "filter", "result": "drop", "item": 3, "reason": "식당 예약 도구"}]),
    ("sample", [{"step": "sample", "result": "right-drop", "item": 3, "source": SITE + "c"}]),
    ("crosscheck", [{"step": "crosscheck", "result": "found", "list": "요리 자료 모음", "entry": "a", "entry_id": "m#1", "item": 1, "source": SITE},
                    {"step": "crosscheck", "result": "missing", "list": "요리 자료 모음", "entry": "d", "entry_id": "m#2", "source": SITE},
                    {"step": "rescue", "name": "d", "list": "요리 자료 모음", "entry_id": "m#2", "reason": "목록에만 있음", "source": SITE},
                    {"step": "filter", "result": "pass", "item": 4}]),
    ("read", [{"step": "read", "result": "read", "item": 1, "source": SITE + "a"}, {"step": "read", "result": "read", "item": 2, "source": SITE + "b"},
              {"step": "skip", "item": 4, "reason": "가입해야 볼 수 있음"}]),
    ("judge", [{"step": "judge", "result": "쓸모 있음", "useful": True, "item": 1, "reason": "재료 칸이 있음"},
               {"step": "judge", "result": "쓸모 있음", "useful": True, "item": 2, "reason": "검색이 됨"}]),
    ("pick", [{"step": "pick", "result": "picked", "item": 1, "slot": "data", "reason": "첫째: 바로 씀"},
              {"step": "pick", "result": "unpicked", "item": 2, "reason": "1번 대신 쓰지 않음. 재료가 글 속에 있음"}]),
    ("stop", [{"step": "stop", "reason": "새 것이 없음", "closed": CLOSED}]),
]


def upto(phase, events=()):
    """그 단계 바로 앞까지 한 기록."""
    made = list(events)
    for name, batch in GOOD:
        if name == phase:
            return made
        made, _ = submit(made, batch, "r", "ai:시험")
    return made


def refused(events, *new):
    before = json.dumps(events, ensure_ascii=False)
    with pytest.raises(Refused) as e:
        submit(events, list(new), "r", "ai:시험")
    assert json.dumps(events, ensure_ascii=False) == before
    return " ".join(e.value.problems)


def test_every_phase_in_order_and_the_record_is_clean():
    events = []
    for name, batch in GOOD:
        assert where(events).phase == name and not where(events).done
        events, added = submit(events, batch, "r", "ai:시험")
        assert len(added) == len(batch)
    assert where(events).done and missing(events) == missing(events, core=True) == []
    assert check_events([(n, e, None) for n, e in enumerate(events, 1)]) == []
    assert [e["seq"] for e in events] == list(range(1, len(events) + 1)) and [e["item"] for e in events if e["step"] == "collect"] == [1, 2, 3]


AHEAD = [(now, later, batch) for i, (now, _) in enumerate(GOOD) for later, batch in GOOD[i + 1:]
         if later != "confirm" and not (now == "read" and later == "judge")]


@pytest.mark.parametrize("now, later, batch", AHEAD, ids=[f"{a}-{b}" for a, b, _ in AHEAD])
def test_nothing_can_be_skipped(now, later, batch):
    """지금 단계를 남겨 두고 뒤 단계의 사건을 넣으면 거절하고, 무엇이 먼저인지 말한다."""
    said = refused(upto(now), batch[0])
    assert steps.NAMES[now] in said


def test_half_done_phase_still_blocks():
    events = upto("filter")
    events, _ = submit(events, GOOD[3][1][:1], "r", "ai:시험")  # 셋 가운데 하나만 거름
    assert "2, 3" in refused(events, {"step": "read", "result": "read", "item": 1, "source": SITE})


def test_whole_batch_or_nothing():
    said = refused(upto("filter"), {"step": "filter", "result": "pass", "item": 1}, {"step": "filter", "result": "drop", "item": 2})
    assert "E_NO_REASON" in said


def test_going_back_for_new_names_is_allowed_and_reopens_the_middle():
    events = upto("judge")
    events, added = submit(events, {**collect("읽다 나온 것"), "from": ["읽은 항목 #1에서"]}, "r", "ai:시험")
    assert added[0]["item"] == 5 and where(events).phase == "filter"
    assert "거르기" in refused(events, {"step": "judge", "result": "x", "useful": True, "item": 1, "reason": "y"})


def test_stopped_research_reopens_when_more_is_found():
    events = upto("없는 단계")
    assert where(events).done
    events, _ = submit(events, collect("e"), "r", "ai:시험")
    assert not where(events).done and "stop" in where(events).left


@pytest.mark.parametrize("change, word", [
    ({"sources": ["하나"]}, "볼 곳"), ({"verify_lists": []}, "견줄 목록"), ({"verify_lists": ["웹 검색"]}, "같은 것")])
def test_weak_scope_is_refused(change, word):
    assert word in refused([], {**SCOPE, "plan": {**PLAN, **change}})


def test_first_scope_needs_the_whole_judgement():
    assert "전체 판단" in refused([], {k: v for k, v in SCOPE.items() if k != "note"})


@pytest.mark.parametrize("answer, phase", [("scope-ok", "collect"), ("scope-fix", "confirm"), ("also-this", "confirm")])
def test_only_a_yes_confirms(answer, phase):
    events, _ = submit(upto("confirm"), {**OK, "result": answer}, "r", "ai:시험")
    assert where(events).phase == phase


@pytest.mark.parametrize("answer", ["scope-ok", "scope-fix"])
def test_an_ai_cannot_confirm_as_itself_but_may_say_nobody_is_there(answer):
    # 거절해야 범위안 바로 뒤 자리가 남아, 이어서 확인을 건너뛴 까닭을 적을 수 있다
    said = refused(upto("confirm"), {k: v for k, v in OK.items() if k != "by"} | {"result": answer})
    assert "human:사용자" in said and "scope-unconfirmed" in said
    events, _ = submit(upto("confirm"), {"step": "human", "result": "scope-unconfirmed", "source": "지시문", "reason": "사람이 없음"}, "r", "ai:시험")
    assert where(events).phase == "collect"


def test_changed_scope_needs_a_new_yes():
    events, _ = submit(upto("filter"), {**SCOPE, "reason": "볼 곳을 바꿈"}, "r", "ai:시험")
    assert where(events).phase == "confirm" and "확인" in refused(events, collect("z"))


def test_dropped_sample_is_ten_at_most():
    events = upto("collect")
    events, _ = submit(events, [collect(f"n{i}", "웹 검색" if i else "요리법 목록") for i in range(13)], "r", "ai:시험")
    events, _ = submit(events, [{"step": "filter", "result": "drop", "item": i, "reason": f"까닭 {i}"} for i in range(1, 13)]
                       + [{"step": "filter", "result": "pass", "item": 13}], "r", "ai:시험")
    seen = [{"step": "sample", "result": "right-drop", "item": i, "source": SITE} for i in range(1, 11)]
    nine, _ = submit(events, seen[:9], "r", "ai:시험")
    assert where(nine).phase == "sample"
    assert where(submit(nine, seen[9:], "r", "ai:시험")[0]).phase == "crosscheck"


def test_wrongly_dropped_must_be_filtered_again():
    events, _ = submit(upto("sample"), {"step": "sample", "result": "wrong-drop", "item": 3, "reason": "맞는 것", "source": SITE}, "r", "ai:시험")
    assert where(events).phase == "filter"
    events, _ = submit(events, {"step": "filter", "result": "pass", "item": 3}, "r", "ai:시험")
    assert where(events).phase == "crosscheck"


def test_read_needs_a_real_address():
    assert "연 주소" in refused(upto("read"), {"step": "read", "result": "read", "item": 1, "source": "검색 결과"})


def test_empty_slots_need_a_reason():
    said = refused(upto("stop"), {"step": "stop", "reason": "끝", "note": "평가지표: 필요 없음", "closed": {"tool": "필요 없음: 손으로 함"}})
    assert "metric(평가지표·기준선)" in said and "practice(일하는 방식)" in said and "architecture(아키텍처)" in said and "process(" not in said and "tool(" not in said and "data(" not in said


@pytest.mark.parametrize("change, word", [
    ({"data": "필요 없음: 고른 것이 있는데도"}, "고른 것이 있는 자리"), ({"model": "없음"}, "closed"), ({"model": "필요 없음: "}, "closed"),
    ({"모델": "필요 없음: 없는 자리"}, "closed"), ({"model": "필요 없음: 쓸 데 없음", "skill": "못 찾음: 쓸 데 없음"}, "같은 까닭")])
def test_a_slot_is_closed_with_its_own_reason(change, word):
    assert word in refused(upto("stop"), {"step": "stop", "reason": "끝", "closed": CLOSED | change})


def before_sets(events):
    """자리의 묶음을 적기 전에 만든 기록. 첫 범위안에 slot_set 이 없다."""
    return [{k: v for k, v in e.items() if k != "slot_set"} for e in events]


def test_a_finished_record_from_when_slots_were_four_reads_the_same_but_is_not_done():
    """옛 기록: 검사는 통과하고 네 자리로 세고, 웹의 규칙으로는 끝. 새 지도와 셋업에는 남은 자리를 말한다."""
    old, _ = submit(upto("stop"), GOOD[-1][1], "r", "ai:시험")
    old = [{k: v for k, v in e.items() if k not in ("closed", "from_memory")} for e in before_sets(old)]
    assert check_events([(n, e, None) for n, e in enumerate(old, 1)]) == [] and slots_of(old) == OLD_SLOTS and closed_slots(old) == {}
    assert missing(old, core=True) == [] and "끝맺지 않은 자리 11개" in " ".join(missing(old))
    made, _ = submit(old, {"step": "stop", "reason": "끝", "closed": OLD_CLOSED}, "r", "ai:시험")
    assert where(made).done and slots_of(made) == TWELVE_SLOTS and list(closed_slots(made)) == [k for k in TWELVE_SLOTS if k != "data"]


def test_a_closed_slot_opens_no_more_and_a_later_pick_wins():
    events = upto("없는 단계")
    events, _ = submit(events, [{**collect("순서도 책", "웹 검색"), "slot": "practice"}, {"step": "filter", "result": "pass", "item": 5}], "r", "ai:시험")
    events, _ = submit(events, [{"step": "read", "result": "read", "item": 5, "source": SITE + "5"},
                                {"step": "judge", "result": "쓸모 있음", "useful": True, "item": 5, "reason": "차례가 있음"},
                                {"step": "pick", "result": "picked", "item": 5, "slot": "practice", "reason": "첫째: 차례가 짧음"}], "r", "ai:시험")
    assert "하나만 봄" in steps.guide(events)
    events, _ = submit(events, {"step": "stop", "reason": "끝"}, "r", "ai:시험")   # 앞에서 적은 까닭은 다시 적지 않아도 된다
    assert where(events).done and "practice" not in closed_slots(events)


def test_slots_without_candidates_are_told_while_collecting():
    events, _ = submit(upto("collect"), [{**collect("a"), "slot": "practice"}, {**collect("b", "웹 검색"), "slot": "data"}], "r", "ai:시험")
    said = steps.guide(events)
    assert "아직 후보가 없는 자리 16개" in said and "18 settings(설정과 비밀값의 이름)" in said and "6 model(사전학습 모델)" in said and "13 architecture(아키텍처)" in said and "14 practice" not in said


@pytest.mark.parametrize("name, query, known", [
    ("DBOS Transact (Postgres 위 작업 흐름)", "durable workflow DBOS postgres", "DBOS"), ("GEPA (프롬프트 고치기)", "DSPy GEPA prompt optimization", "GEPA"),
    ("trafilatura (본문 뽑기)", "web content extraction trafilatura", "trafilatura"), ("docker-rollout", "zero downtime docker rollout", "docker-rollout"),
    ("공공데이터포털", "공공데이터포털 급식", "공공데이터포털"), ("SearXNG", "self hosted metasearch", None), ("Deep Research Bench", "deep learning", None),
    ("Star names", "startup", None), ("gradio", None, None)])
def test_a_name_in_the_query_was_known_before_searching(name, query, known):
    assert steps.named_in_query(name, query) == known


def test_the_tool_asks_where_a_name_came_from():
    events, given = upto("collect"), {**collect("DBOS (작업 흐름)"), "query": "DBOS postgres workflow"}
    assert "from_memory 가 없음" in refused(events, {k: v for k, v in given.items() if k != "from_memory"})
    assert "true 로" in refused(events, given)
    for ok in ({"from_memory": True}, {"note": f"{steps.SEEN_AT} 앞 검색의 셋째 결과"}, {"query": "durable workflow"}):
        assert submit(events, given | ok, "r", "ai:시험")[1][0]["name"] == "DBOS (작업 흐름)"
    person = {k: v for k, v in given.items() if k != "from_memory"} | {"by": "human:사용자"}
    assert submit(events, person, "r", "ai:시험")          # 사람이 준 이름은 모델 기억이 아니다


def test_the_slots_are_the_same_as_the_web():
    """웹의 DB를 실제로 만들어 묶음마다 번호, 이름, 차례를 견준다. 묶음 1은 열둘이던 때, 묶음 2는 열넷이던 때, 가장 큰 묶음 3은 지금(열여덟)."""
    root, db = Path(__file__).resolve().parents[1] / "service/db", sqlite3.connect(":memory:")
    db.executescript("CREATE TABLE taxonomy_slot (slot_id INTEGER, slot_name TEXT, parent_slot_id INTEGER);"
                     "CREATE TABLE id_sequence (seq_name TEXT, next_val INTEGER); CREATE TABLE research_case (case_id INTEGER PRIMARY KEY);"
                     "CREATE TABLE project_type (type_key TEXT); CREATE TABLE slot_type_fit (slot_id INTEGER, type_key TEXT, fit TEXT);")
    seed = (root / "seed/0003_seed.sql").read_text(encoding="utf-8")
    db.executescript("".join(re.findall(r"INSERT INTO taxonomy_slot [^;]*;", seed)))
    sets = [text for p in sorted((root / "migrations").glob("*.sql")) if "INSERT INTO slot_set" in (text := p.read_text(encoding="utf-8"))]
    db.executescript("".join(sets))      # 묶음을 더하는 마이그레이션 모두. 새 것이 생기면 저절로 읽는다
    web = "SELECT t.slot_id, t.slot_name FROM slot_set s JOIN taxonomy_slot t ON t.slot_id = s.slot_id WHERE s.set_no = ? ORDER BY s.show_no"
    last = db.execute("SELECT MAX(set_no) FROM slot_set").fetchone()[0]
    assert last == 3
    for set_no, slots in ((1, TWELVE_SLOTS), (2, FOURTEEN_SLOTS), (last, SLOTS)):
        assert db.execute(web, (set_no,)).fetchall() == [(SLOT_NO[k], name) for k, name in slots.items()]
    under = db.execute("SELECT slot_id FROM taxonomy_slot WHERE parent_slot_id = ?", (SLOT_NO["infra"],)).fetchall()
    assert [n for n, in under] == [SLOT_NO[k] for k in INFRA_KEYS]


def test_the_meanings_are_the_same_as_the_web():
    """조사하는 AI 에게 주는 새 자리의 뜻이 웹의 것(m03_scope/slots.py)과 글자까지 같다.
    웹에만 있는 것은 정확히 종류에 따라 찾는 넷이다(결정 138). CLI 가 따라오면 두 곳이 똑같은지로 되돌린다."""
    web = (Path(__file__).resolve().parents[1] / "service/backend/src/fogmap_web/modules/m03_scope/slots.py").read_text(encoding="utf-8")
    numbers = dict(zip(*(re.split(r", ", x) for x in re.search(r"^(INFRA[A-Z_, ]*) = ([\d, ]+)", web, re.M).groups())))
    only_web = dict(zip(*(re.split(r", ", x.strip()) for x in re.search(r"^(HOSTS[A-Z_, ]*) = ([\d, ]+)", web, re.M).groups())))
    assert sorted(only_web.values()) == ["20", "21", "22", "23"]
    block = re.search(r"^MEANS = \{(.*?)^\}", web, re.S | re.M)[1]
    said = dict(re.findall(r'(\w+): "(.+)",', block))
    assert said.keys() == {*list(numbers)[1:], *only_web}
    assert {int(numbers[k]): text for k, text in said.items() if k in numbers} == {SLOT_NO[k]: text for k, text in MEANS.items()}
    assert tuple(MEANS) == INFRA_KEYS


@pytest.mark.parametrize("phase", ["scope", "collect"])
def test_the_new_slots_are_explained_where_they_are_asked_for(phase):
    said = steps.guide(upto(phase))
    assert all(f"{SLOTS[k]}({k}): {MEANS[k]}." in said for k in INFRA_KEYS) and "값은 예시 값이라도 적지 않음" in said and f"자리 {len(SLOTS)}개" in said


FOURTEEN_CLOSED = {k: f"필요 없음: {name} 없이도 됨" for k, name in FOURTEEN_SLOTS.items() if k != "data"}


@pytest.mark.parametrize("written", [True, False])
def test_a_record_from_when_slots_were_fourteen_goes_on_with_its_own(written):
    """도구 0.5~0.7 의 기록(묶음 14)과, 묶음을 적기 전에 새 자리 셋을 쓴 기록. 도중에 열여덟을 요구하지 않고, 새 넷을 받지 않고, 열넷으로 끝난다."""
    events = [e | {"slot_set": 14} if "slot_set" in e else e for e in upto("collect")] if written else before_sets(upto("collect"))
    events, _ = submit(events[:2], [{**collect("a"), "slot": "practice"}], "r", "ai:시험") if written else (events + [{**submit(upto("collect"), {**collect("a"), "slot": "practice"}, "r", "ai:시험")[1][0]}], None)
    said = steps.guide(events)
    assert "자리 14개" in said and "platform" not in said and "도는 바탕" not in said and "예시 값" not in said
    assert "쓰지 않는 자리: settings" in refused(events, {**collect("z"), "slot": "settings"})
    for batch in ([collect("b", "웹 검색"), collect("c")], *(b for _, b in GOOD[3:-1])):
        events, _ = submit(events, batch, "r", "ai:시험")
    assert "platform" not in refused(events, {"step": "stop", "reason": "끝", "closed": {"tool": "필요 없음: 손으로 함"}})
    events, _ = submit(events, {"step": "stop", "reason": "끝", "closed": FOURTEEN_CLOSED}, "r", "ai:시험")
    assert where(events).done and slots_of(events) == FOURTEEN_SLOTS and check_events([(n, e, None) for n, e in enumerate(events, 1)]) == []


OLD_CLOSED = {k: f"필요 없음: {name} 없이도 됨" for k, name in TWELVE_SLOTS.items() if k != "data"}


def test_a_record_from_when_slots_were_twelve_stays_as_it_was():
    """열둘을 모두 끝맺은 기록: 검사를 통과하고, 열둘로 보이고, 끝난 것이다."""
    old, _ = submit(upto("stop"), GOOD[-1][1], "r", "ai:시험")
    old = before_sets(old)
    old[-1] = old[-1] | {"closed": OLD_CLOSED}
    assert check_events([(n, e, None) for n, e in enumerate(old, 1)]) == []
    assert slots_of(old) == TWELVE_SLOTS and list(closed_slots(old)) == [k for k in TWELVE_SLOTS if k != "data"] and where(old).done
    assert list(TWELVE_SLOTS)[0] == "process" and TWELVE_SLOTS["process"] == "진행 방법론·표준" and len(TWELVE_SLOTS) == 12


@pytest.mark.parametrize("slot", ["process", "tool", None])
def test_an_unfinished_old_record_goes_on_with_its_own_slots(slot):
    """자리를 나누기 전에 시작한 기록은 process 가 아직 비어 있어도 그때의 열둘로 이어 한다. 도중에 열넷을 요구하지 않는다."""
    events, _ = submit(upto("collect"), collect("a"), "r", "ai:시험")
    events = before_sets(events)
    if slot:
        events[-1]["slot"] = slot
    said = steps.guide(events)
    assert "process(진행 방법론·표준)" in said and "자리 12개" in said and '"slot": "process"' in said and "practice" not in said and "architecture" not in said
    assert "쓰지 않는 자리: architecture" in refused(events, {**collect("b", "웹 검색"), "slot": "architecture"})
    events, _ = submit(events, [{**collect("b", "웹 검색"), "slot": "process"}, {**collect("c"), "slot": "data"}], "r", "ai:시험")
    for _name, batch in GOOD[3:-1]:
        events, _ = submit(events, batch, "r", "ai:시험")
    assert "practice" not in refused(events, {"step": "stop", "reason": "끝", "closed": {"tool": "필요 없음: 손으로 함"}})
    events, _ = submit(events, {"step": "stop", "reason": "끝", "closed": OLD_CLOSED}, "r", "ai:시험")
    assert where(events).done and slots_of(events) == TWELVE_SLOTS and not any("slot_set" in e for e in events)


def test_a_new_record_says_which_slots_it_uses():
    """첫 범위안에 도구가 적는다. 넣는 쪽이 다르게 적어도, 범위안을 바꿔도 그대로다. 자리를 하나도 적기 전부터 열여덟이다."""
    events, _ = submit([], {**SCOPE, "slot_set": 12}, "r", "ai:시험")
    assert events[0]["slot_set"] == 18 and slots_of(events) == SLOTS
    events, _ = submit(events, [OK, {**SCOPE, "reason": "볼 곳을 더함", "slot_set": 12}], "r", "ai:시험")
    assert [e.get("slot_set") for e in events] == [18, None, None] and "자리 18개" in steps.guide(submit(events, OK, "r", "ai:시험")[0])
    assert check_events([(n, e, None) for n, e in enumerate(events, 1)]) == []
    assert any("slot_set" in p.message for p in check_events([(1, events[0] | {"slot_set": 13}, None)]))


def test_a_changed_scope_keeps_an_old_record_at_twelve():
    events = before_sets(upto("filter"))
    events, _ = submit(events, [{**SCOPE, "reason": "볼 곳을 더함"}, OK], "r", "ai:시험")
    assert "쓰지 않는 자리: practice" in refused(events, {**collect("y"), "slot": "practice"})


def test_a_new_record_does_not_take_the_old_slot():
    events = upto("collect")
    assert "쓰지 않는 자리: process" in refused(events, {**collect("a"), "slot": "process"})
    assert "자리 18개" in steps.guide(events) and set(ALL_SLOTS) - set(SLOTS) == {"process"}


@pytest.mark.parametrize("bad", [{"step": "없는 단계"}, {}, {"step": "collect"}, {"step": "filter", "result": "pass", "item": "하나"},
                                 {"step": "collect", "name": "a", "from": "글", "source": SITE}, {"step": "judge", "item": [1]}])
def test_broken_events_are_refused_not_crashed(bad):
    refused(upto("filter"), bad)


def test_core_rules_only_ask_for_what_every_caller_keeps():
    """웹이 지키는 것: 읽음이나 까닭, 고름이나 까닭, 멈춤. 견줄 목록이나 표본은 묻지 않는다."""
    events = upto("sample")
    base, _ = submit(upto("read"), GOOD[6][1], "r", "ai:시험")
    assert any("1, 2" in m for m in missing(events, core=True))
    assert not any("목록" in m or "다시 보지" in m for m in missing(events, core=True))
    assert any("고르지도" in m for m in missing(base, core=True))


def test_core_rules_leave_closed_research_alone():
    """앞 범위안에서 까닭 없이 남은 항목은 볼 곳을 더한 조사를 막지 않는다. 새로 들어온 것은 막는다."""
    old = [e for e in upto("stop") if e["step"] != "skip"]  # 4번에 읽음도 까닭도 없는 옛 기록
    again = [*old, {**SCOPE, "result": "written", "reason": "볼 곳을 더함"}]
    stop = {"step": "stop", "result": "stopped", "reason": "끝"}
    assert any("4" in m for m in missing([*old, stop], core=True)) and missing([*again, stop], core=True) == []
    new = {**collect("새것"), "result": "candidate", "item": 5}
    assert any("5" in m for m in missing([*again, new, {"step": "filter", "result": "pass", "item": 5, "stage": 1}, stop], core=True))


def test_guide_is_enough_for_the_next_step():
    """안내에 적힌 예의 단계는 그 단계에서 실제로 받는 단계다."""
    for name, _ in GOOD:
        text = steps.guide(upto(name))
        shown = [json.loads(x) for x in text.split("```json\n")[1].split("\n```")[0].split("\n")]
        assert steps.NAMES[name] in text and {steps.PHASE_OF.get(e["step"], "confirm") for e in shown} == {name}
    assert "조사 끝" in steps.guide(upto("없는 단계"))


def test_command_line(tmp_path, capsys):
    record, new = tmp_path / "r.jsonl", tmp_path / "e.json"
    new.write_text(json.dumps(SCOPE, ensure_ascii=False), encoding="utf-8")
    assert steps.main(["add", str(record), str(new)]) == 1  # 새 기록인데 이름이 없음
    assert not record.exists()
    assert steps.main(["add", str(record), str(new), "--run", "r", "--by", "ai:x"]) == 0
    assert steps.main(["next", str(record)]) == 0 and "범위안 확인받기" in capsys.readouterr().out
    size = record.stat().st_size
    new.write_text(json.dumps(collect("a"), ensure_ascii=False), encoding="utf-8")
    assert steps.main(["add", str(record), str(new)]) == 1 and record.stat().st_size == size
    record.write_text("깨진 줄\n", encoding="utf-8")
    assert steps.main(["next", str(record)]) == 1


def test_reading_says_which_pypi_page_opens():
    assert "https://pypi.org/pypi/이름/json" in steps.guide(upto("read"))
