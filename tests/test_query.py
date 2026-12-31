"""검색어 칸(collect의 query, 이슈 #77) 계약.

- 검색에서 나온 후보는 collect 사건에 query(비어 있지 않은 글)를 적을 수 있다. 없어도 된다(옛 기록).
- query는 셈을 바꾸지 않는다(같은 기록에 query만 더해도 count 결과가 같음).
- 조사 한 번 화면의 계보에 query가 보인다.
- DB에는 run_event.query 자리가 있어(이슈 #89) 빠진 칸으로 알리지 않는다(넣고 꺼내기는 tests/test_db_fields.py).
"""

import copy

from conftest import _events, rows_of
from fogmap import db
from fogmap.check import check_events
from fogmap.count import count_events
from fogmap.view import lineage

Q = "space image gallery public domain"


def with_query(events, item=1, query=Q):
    out = copy.deepcopy(events)
    ev = next(e for e in out if e["step"] == "collect" and e["item"] == item)
    ev["query"] = query
    return out


def test_collect_with_query_passes_check():
    assert check_events(rows_of(with_query(_events()))) == []


def test_old_record_without_query_still_passes():
    assert check_events(rows_of(_events())) == []


def test_query_does_not_change_counts():
    plain, q = _events(), with_query(_events())
    assert count_events(rows_of(q)) == count_events(rows_of(plain))


def test_empty_query_is_caught():
    codes = {p.code for p in check_events(rows_of(with_query(_events(), query=" ")))}
    assert codes, "빈 검색어가 통과함"


def test_query_shows_in_lineage():
    lin = lineage(with_query(_events()))
    item1 = next(x for x in lin["items"] if x[0] == 1)
    extras = [lin["E"][k][7] for k in item1[2]]
    assert {"query": Q}.items() <= next(e for e in extras if "query" in e).items()


def test_db_keeps_query():
    """이슈 #77 때는 {"query": 1}(DB에 자리 없음)이었음. 이슈 #89에서 자리를 만들어 빠지는 칸이 없음."""
    assert db.lost_fields(with_query(_events())) == {}
