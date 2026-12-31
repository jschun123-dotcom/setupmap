"""학습 데이터 그 자체의 표 (이슈 #636): CI 가 올리고 운영자가 봄. 자료와 이름은 지어낸 것."""
import json
import re
import threading
import time
from pathlib import Path

import pytest
from apikit import Caller
from fogmap_web.auth.policy import Principal
from fogmap_web.db.connection import Db
from fogmap_web.modules.m18_training import service, table

CI = Principal("ci", 9, "operator")
UP, SEE = "/ops/pipeline/training-tables", "/ops/training/table"
HEAD = {"data_hash": "a" * 64, "web_data": None, "base_rows": 4, "row_count": 6, "study_count": 2, "exam_count": 561, "features": ["name", "desc"]}
STUDIES = [{"no": 1, "purpose": "구름을 가린다\n땅을 본다\n지도를 얻는다", "domain": "space", "month": "2022-03", "repo": "Me/Sky", "fold": 0},
           {"no": 2, "purpose": "소리를 다듬는다\n크게 한다\n파일을 얻는다", "domain": "other", "month": "", "repo": "you/sound", "fold": 4}]
ROWS = [{"no": n, "study": 1 if n < 5 else 2, "item": f"tool_{n}", "kind": "package" if n % 2 else "method", "label": int(n in (1, 5)), "role": {1: "record", 2: "left"}.get(n, "taught"), "values": [n / 10, None]} for n in range(1, 7)]


class Two:
    def __init__(self, ci, ops):
        self.ci, self.ops = ci, ops

    def send(self, parts=None, **head):
        got = self.ci.post(UP, {**HEAD, **head})
        assert got.status_code == 201, got.text
        no = got.json()["table_no"]
        for n, (studies, rows) in enumerate([(STUDIES, ROWS[:3]), ([], ROWS[3:])] if parts is None else parts, 1):
            assert self.part(no, n, studies, rows).status_code == 200
        return no

    def part(self, no, n, studies, rows):
        return self.ci.post(f"{UP}/{no}/rows", {"part": n, "studies": studies, "rows": rows})

    def done(self, no):
        return self.ci.post(f"{UP}/{no}/finish", {})

    def up(self, **head):
        no = self.send(**head)
        assert self.done(no).status_code == 200
        return no

    def see(self, query=""):
        got = self.ops.get(SEE + query)
        assert got.status_code == 200, got.text
        return got.json()


@pytest.fixture
def two(db, people, call):
    return Two(call(CI), call(people.operator))


def test_rows_labels_and_features_are_seen_as_they_were_sent(two):
    assert two.see()["table"] is None
    no = two.send()
    assert two.see()["table"] is None  # 다 받기 전에는 보이지 않음
    two.done(no)
    got = two.see()
    head = got["table"]
    assert (head["hash"], head["row_count"], head["added_count"], head["study_count"], head["exam_count"], head["ones"], head["zeros"], head["record_only"], head["left_out"]) == ("aaaaaaaa", 6, 2, 2, 561, 2, 4, 1, 1)
    assert [f["key"] for f in got["features"]] == ["name", "desc"] and all(f["name"] and f["meaning"] for f in got["features"])
    assert [(r["row_no"], r["item_name"], r["label"], r["state"], r["values"]) for r in got["rows"]] == [(r["no"], r["item"], r["label"], "base" if r["no"] < 5 else "added", r["values"]) for r in ROWS]
    assert (got["rows"][0]["purpose"], got["rows"][0]["repo"], got["rows"][5]["fold"]) == (STUDIES[0]["purpose"], "Me/Sky", 4)


@pytest.mark.parametrize(("query", "want"), [("?kind=method", [2, 4, 6]), ("?label=1", [1, 5]), ("?label=0&kind=package", [3]), ("?state=added", [5, 6]), ("?state=base&label=1", [1]),
                                             ("?q=TOOL_3", [3]), ("?q=소리를", [5, 6]), ("?q=me/sky", [1, 2, 3, 4]), ("?q=%25", []), ("?q=toolx3", []), ("?q=!", []), ("?q=%20", [1, 2, 3, 4, 5, 6])])
def test_filters_and_search(two, query, want):
    two.up()
    got = two.see(query)
    assert [r["row_no"] for r in got["rows"]] == want and got["total"] == len(want)


SCORED = [{**r, "score": s, "doubts": d} for r, s, d in zip(ROWS, [0.2, 0.9, 0.85, None, 0.5, 0.05], [["low1", "short"], ["high0"], ["high0"], [], [], []], strict=True)]
VALUES = [[0.5, None], [-0.25, 1.0], [None, 0.0], [0.125, 0.3], [-1.0, None], [10.5, 0.0001]]  # 음수, 두 자리, 아주 작은 값이 글자 차례가 아니라 값의 차례로 서나


def scored(two):
    no = two.send([(STUDIES, [{**r, "values": v} for r, v in zip(SCORED, VALUES, strict=True)])])
    assert two.done(no).status_code == 200


@pytest.mark.parametrize(("query", "want"), [("?domain=space", [1, 2, 3, 4]), ("?domain=bio", []), ("?fold=4", [5, 6]), ("?since=2022-03", [1, 2, 3, 4]), ("?since=2022-04", []), ("?until=2022-03", [1, 2, 3, 4]), ("?until=2022-02", []),
                                             ("?blank=name", [3]), ("?blank=desc", [1, 5]), ("?blank=desc&domain=other", [5]), ("?doubt=high0", [2, 3]), ("?doubt=low1", [1]), ("?doubt=split", []), ("?doubt=high0&kind=package", [3]),
                                             ("?sort=name", [5, 2, 4, 1, 6, 3]), ("?sort=name&down=true", [6, 1, 4, 2, 5, 3]), ("?sort=desc", [3, 6, 4, 2, 1, 5]), ("?sort=desc&down=true", [2, 4, 6, 3, 1, 5]),
                                             ("?sort=score&down=true", [2, 3, 5, 1, 6, 4]), ("?sort=score", [6, 1, 5, 3, 2, 4]), ("?sort=month", [1, 2, 3, 4, 5, 6]), ("?sort=row&down=true", [6, 5, 4, 3, 2, 1]), ("?sort=score&label=1", [1, 5])])
def test_wider_filters_and_order(two, query, want):
    """모르는 값은 어느 쪽으로 세워도 뒤. 달을 모르는 줄은 날로 거르면 빠짐"""
    scored(two)
    got = two.see(query)
    assert [r["row_no"] for r in got["rows"]] == want and got["total"] == len(want)


def test_what_was_sent_is_what_is_seen_with_scores(two):
    scored(two)
    got = two.see()
    assert got["table"]["tools"] is True and [(r["values"], r["score"], r["doubts"]) for r in got["rows"]] == [(v, r["score"], r["doubts"]) for r, v in zip(SCORED, VALUES, strict=True)]


def test_the_summary_is_of_what_was_filtered(two):
    scored(two)
    whole = two.see()["summary"]
    assert whole["kinds"] == [{"key": "method", "ones": 0, "zeros": 3}, {"key": "package", "ones": 2, "zeros": 1}]
    assert whole["domains"] == [{"key": "space", "ones": 1, "zeros": 3}, {"key": "other", "ones": 1, "zeros": 1}]
    assert whole["blank_rate"] == pytest.approx(3 / 12) and whole["doubts"] == {"high0": 2, "low1": 1, "split": 0, "short": 1}
    some = two.see("?domain=other&page=9")["summary"]  # 쪽과 상관없음
    assert some["kinds"] == [{"key": "method", "ones": 0, "zeros": 1}, {"key": "package", "ones": 1, "zeros": 0}] and some["blank_rate"] == pytest.approx(1 / 4) and some["doubts"]["high0"] == 0
    assert two.see("?domain=bio")["summary"] == {"kinds": [], "domains": [], "blank_rate": None, "doubts": {"high0": 0, "low1": 0, "split": 0, "short": 0}}


def test_a_table_without_scores_is_seen_but_not_ordered(two):
    """이 칸을 모르는 CI 가 올린 표"""
    two.up()
    got = two.see("?domain=space")
    assert got["table"]["tools"] is False and got["total"] == 4 and got["rows"][0]["score"] is None and got["rows"][0]["doubts"] == []
    for query in ("?sort=name", "?blank=name", "?doubt=high0"):
        assert two.ops.get(SEE + query).status_code == 409


def test_unknown_columns_and_months_are_refused(two):
    scored(two)
    for query in ("?sort=desc2", "?blank=score", "?sort=r.row_no;--", "?since=2022", "?until=22-1", "?doubt=all", "?fold=-1"):
        assert two.ops.get(SEE + query).status_code == 422, query


def test_rows_of_one_purpose_become_one(two):
    """한 줄이 목적 글과 후보의 짝이라 같은 글이 되풀이된다. 묶으면 글마다 하나이고, 그 안의 줄은 goal 로 받는다"""
    two.up()
    got = two.see("?group=true")
    assert got["rows"] == [] and got["total"] == 6 and (got["groups"]["total"], got["groups"]["repeats"]) == (2, 0)
    assert [(g["purpose"], g["count"], g["ones"], g["domain"], g["repo"]) for g in got["groups"]["list"]] == [(STUDIES[0]["purpose"], 4, 1, "space", "Me/Sky"), (STUDIES[1]["purpose"], 2, 1, "other", "you/sound")]
    first, second = (g["goal"] for g in got["groups"]["list"])
    assert [r["row_no"] for r in two.see(f"?goal={first}")["rows"]] == [1, 2, 3, 4] and [r["row_no"] for r in two.see(f"?goal={second}&label=0")["rows"]] == [6]
    some = two.see("?group=true&label=1&q=소리를")["groups"]  # 거른 것 안에서만 센다
    assert [(g["count"], g["ones"]) for g in some["list"]] == [(1, 1)] and some["total"] == 1
    assert two.see("?group=true&domain=bio")["groups"] == {"total": 0, "repeats": 0, "list": []} and two.see()["groups"] is None
    assert two.ops.get(SEE + "?group=true&sort=month").status_code == 422 and two.ops.get(SEE + "?goal=x").status_code == 422


def test_real_repeats_are_the_same_purpose_kind_and_item(two):
    """다른 연구가 같은 글을 적었어도(빈칸과 줄바꿈만 다름) 한 묶음이다. 종류가 다르면 중복이 아니다"""
    again = {**STUDIES[0], "no": 3, "purpose": "구름을 가린다 땅을 본다\n지도를 얻는다", "repo": "me/other"}
    more = [{**ROWS[0], "no": 7, "study": 3}, {**ROWS[0], "no": 8, "study": 3, "item": "TOOL_1"}, {**ROWS[0], "no": 9, "study": 3, "kind": "method"}, {**ROWS[0], "no": 10, "study": 2}]
    no = two.send([([*STUDIES, again], [*ROWS, *more])], row_count=10, study_count=3)
    two.done(no)
    got = two.see("?group=true")["groups"]
    assert (got["total"], got["repeats"], [g["count"] for g in got["list"]]) == (2, 2, [7, 3])
    assert two.see("?group=true&domain=other")["groups"]["repeats"] == 2  # 거르는 것과 상관없이 표 전체의 수


def test_groups_come_fifty_at_a_time(two):
    studies = [{**STUDIES[0], "no": n, "purpose": f"글 {n}", "repo": f"a/r{n}"} for n in range(1, 121)]
    no = two.send([(studies, [{**ROWS[1], "no": n, "study": n} for n in range(1, 121)])], row_count=120, base_rows=120, study_count=120)
    two.done(no)
    got = two.see("?group=true&page=3")["groups"]
    assert (got["total"], len(got["list"]), got["list"][0]["purpose"]) == (120, 20, "글 101") and two.see("?group=true&page=9")["groups"]["list"] == []


def test_pages_of_fifty(two):
    rows = [{**ROWS[1], "no": n} for n in range(1, 121)]
    no = two.send([(STUDIES, rows)], row_count=120, base_rows=120)
    two.done(no)
    got = two.see("?page=3")
    assert (got["total"], len(got["rows"]), got["rows"][0]["row_no"]) == (120, 20, 101) and two.see("?page=9")["rows"] == []


def test_parts_come_in_order_and_twice_is_once(two):
    no = two.send([(STUDIES, ROWS[:3])])
    assert two.part(no, 3, [], ROWS[3:]).status_code == 409
    assert two.part(no, 1, STUDIES, ROWS[:3]).json() == {"parts": 1}  # 답을 못 받아 다시 보냄
    assert two.done(no).status_code == 409  # 줄이 모자람
    assert two.part(no, 2, [], [{**ROWS[3], "values": [1]}]).status_code == 422
    assert two.part(no, 2, [], ROWS[3:]).status_code == 200 and [two.done(no).status_code for _ in range(2)] == [200, 200]
    assert two.part(no, 3, [], ROWS[3:]).status_code == 409 and two.see()["total"] == 6
    assert two.ci.post(UP, {**HEAD, "features": ["name", "secret"]}).status_code == 422


def test_a_new_table_takes_the_place_of_the_same_data_and_old_ones_go(two, db):
    first = two.up()
    half = two.send()  # 올리는 동안에는 앞의 것이 보임
    assert two.see()["table"]["table_no"] == first
    second = two.up()  # 새로 시작하면 올리다 만 것은 버림
    assert two.done(half).status_code == 404 and [t["table_no"] for t in two.see()["tables"]] == [second]
    others = [two.up(data_hash=x * 64) for x in "bcd"]
    assert [t["table_no"] for t in two.see()["tables"]] == others[::-1]  # 최근 세 판
    assert two.see(f"?table_no={others[0]}")["table"]["hash"] == "bbbbbbbb" and two.ops.get(f"{SEE}?table_no={second}").status_code == 404
    with db.read() as t:
        assert t.scalar("SELECT COUNT(*) FROM training_table_row") == 18 and t.scalar("SELECT COUNT(*) FROM training_table_study") == 6


def test_augmented_rows_say_so_and_go_with_their_source(two):
    """증강한 줄은 '증강'으로 보이고 저장소 이름에는 표시가 없음. 지워 달라는 요청은 바탕 줄과 함께"""
    more = {**STUDIES[1], "no": 3, "purpose": "소리를 다듬는다\n파일을 얻는다", "repo": "you/sound#augment-drop2"}
    no = two.send([([*STUDIES, more], [*ROWS, {**ROWS[4], "no": 7, "study": 3}])], row_count=7, study_count=3)
    two.done(no)
    assert [(r["row_no"], r["repo"]) for r in two.see("?state=augmented")["rows"]] == [(7, "you/sound")] and [r["row_no"] for r in two.see("?state=added")["rows"]] == [5, 6]
    draft = two.ops.post("/ops/training/uploads", {"file_name": "a.jsonl", "text": web_row("https://github.com/you/sound", "아주\n다른\n글")}).json()["draft_id"]
    two.ops.post("/ops/training/rows", {"draft_id": draft, "row_nos": [1], "removed": True, "erase": True, "reason": "본인 요청"})
    assert two.see()["total"] == 4


def web_row(source, purpose):
    return json.dumps({"목적 글": purpose, "쓴 것": "x", "종류": "도구", "공개된 날": "2022-03", "출처": source, "써도 되는 자료": "예"}, ensure_ascii=False)


def test_a_row_of_an_unknown_study_is_refused_and_never_counted(two, db):
    """잘못된 묶음은 통째로 받지 않음. 저장된 줄이 모자라면 다 올라온 것이 되지 않음"""
    no = two.send([(STUDIES, ROWS[:3])])
    got = two.part(no, 2, [], [*ROWS[3:5], {**ROWS[5], "study": 9}])
    assert got.status_code == 422 and "없는 연구" in got.json()["message"]
    with db.read() as t:
        assert t.scalar("SELECT COUNT(*) FROM training_table_row") == 3
    assert two.done(no).status_code == 409 and two.see()["table"] is None
    assert two.part(no, 2, [], ROWS[3:]).status_code == 200 and two.done(no).status_code == 200


def test_missing_studies_are_not_ready(two):
    no = two.send(study_count=3)
    assert two.done(no).status_code == 409


def test_the_head_counts_what_is_left(two):
    def agrees():
        got = two.see()
        head = got["table"]
        assert head["row_count"] == got["total"] == head["ones"] + head["zeros"] == got["tables"][0]["row_count"] and head["added_count"] == two.see("?state=added")["total"]
        assert head["study_count"] == len({r["purpose"] for r in got["rows"]})
        return head["row_count"], head["added_count"], head["study_count"]
    two.up()
    assert agrees() == (6, 2, 2)
    ask_erase(two)
    assert agrees() == (4, 0, 1)
    two.up()
    assert agrees() == (4, 0, 1)


def test_a_request_that_comes_while_loading_does_not_break_it(two, db):
    """그 연구의 줄이 요청 뒤에 와도 잘못된 줄로 보지 않고, 글은 남지 않음"""
    no = two.send([(STUDIES, ROWS[:5])])
    ask_erase(two)
    assert two.part(no, 2, [], ROWS[5:]).status_code == 200 and two.done(no).status_code == 200
    assert [r["row_no"] for r in two.see()["rows"]] == [1, 2, 3, 4]
    with db.read() as t:
        assert "소리" not in json.dumps(t.all("SELECT * FROM training_table_study"), ensure_ascii=False)


def test_loading_and_erasing_take_turns(two, monkeypatch):
    """둘 다 표의 줄을 먼저 잠근 뒤에 상대가 적은 것을 읽음. 순서가 바뀌면 함께 올 때 지운 글이 남음. SQLite 는 쓰기를 하나씩 하므로 잠그는 차례를 봄"""
    seen, read_all, read_one = [], Db.all, Db.one

    def spy(real):
        def ask(self, sql, *args, lock=False):
            seen.append((" ".join(sql.split()), lock))
            return real(self, sql, *args, lock=lock)
        return ask
    monkeypatch.setattr(Db, "all", spy(read_all))
    monkeypatch.setattr(Db, "one", spy(read_one))
    at = lambda table_name, locked=None: next(n for n, (sql, lock) in enumerate(seen) if f"FROM {table_name} " in sql + " " and locked in (None, lock))  # noqa: E731
    no = two.send([(STUDIES, ROWS[:3])])
    assert at("training_table", True) < at("training_erasure")
    seen.clear()
    ask_erase(two)
    assert at("training_table", True) < at("training_table_study") and all(lock for sql, lock in seen if "FROM training_table_study" in sql)
    assert two.part(no, 2, [], ROWS[3:]).status_code == 200 and two.done(no).status_code == 200 and two.see("?q=소리")["total"] == 0


@pytest.mark.parametrize("first", ["load", "erase"])
def test_loading_and_erasing_at_the_same_time_leaves_nothing(two, db, monkeypatch, first):
    """한쪽이 상대의 기록을 읽은 뒤 끝내기 전에 다른 쪽이 옴. 어느 쪽이 먼저여도 지운 연구의 글과 줄이 남지 않음"""
    no = two.ci.post(UP, HEAD).json()["table_no"]
    draft = two.ops.post("/ops/training/uploads", {"file_name": "a.jsonl", "text": web_row("https://github.com/you/sound", "아주\n다른\n글")}).json()["draft_id"]
    inside, failed, put, forget = threading.Event(), [], table._put, table.forget

    def hold(real, mine):
        def slow(*args):
            real(*args)
            if first == mine and not inside.is_set():
                inside.set()
                time.sleep(0.8)  # 다른 쪽이 들어와 부딪칠 시간
        return slow
    monkeypatch.setattr(table, "_put", hold(put, "load"))
    monkeypatch.setattr(table, "forget", hold(forget, "erase"))

    def load():
        with db.tx() as t:
            table.take(t, no, 1, STUDIES, ROWS)

    def erase():
        with db.tx() as t:
            service.mark(t, draft, [1], True, "본인 요청", 9, erase=True)

    def run(work, waits):
        try:
            if waits:
                assert inside.wait(10)
            work()
        except Exception as e:
            failed.append(repr(e))
    threads = [threading.Thread(target=run, args=(load, first == "erase")), threading.Thread(target=run, args=(erase, first == "load"))]
    for t in threads:
        t.start()
    for t in threads:
        t.join(30)
    assert failed == [] and two.done(no).status_code == 200
    with db.read() as t:
        assert "소리" not in json.dumps(t.all("SELECT * FROM training_table_study"), ensure_ascii=False)
        assert t.scalar("SELECT COUNT(*) FROM training_table_row WHERE study_no = 2") == 0
    assert two.see()["table"]["row_count"] == two.see()["total"] == 4


def ask_erase(two):
    draft = two.ops.post("/ops/training/uploads", {"file_name": "a.jsonl", "text": web_row("https://github.com/you/sound", "아주\n다른\n글")}).json()["draft_id"]
    assert two.ops.post("/ops/training/rows", {"draft_id": draft, "row_nos": [1], "removed": True, "erase": True, "reason": "본인 요청"}).status_code == 200


@pytest.mark.parametrize("asked", [("https://github.com/YOU/sound", "아주\n다른\n글"), ("https://github.com/else/where", STUDIES[1]["purpose"])])
def test_erased_data_leaves_the_table_and_does_not_come_back(two, asked):
    """지워 달라는 요청은 출처나 목적 글이 같은 줄을 이 표에서도 지움"""
    two.up()
    draft = two.ops.post("/ops/training/uploads", {"file_name": "a.jsonl", "text": web_row(*asked)}).json()["draft_id"]
    assert two.ops.post("/ops/training/rows", {"draft_id": draft, "row_nos": [1], "removed": True, "erase": True, "reason": "본인 요청"}).status_code == 200
    assert [r["row_no"] for r in two.see()["rows"]] == [1, 2, 3, 4] and two.see("?q=소리를")["total"] == 0
    two.up()
    assert [r["row_no"] for r in two.see()["rows"]] == [1, 2, 3, 4]


@pytest.mark.parametrize("who", [None, Principal("session", 1), Principal("agent", 9, "operator", 1), CI, Principal("tour", 900000001, "operator"), Principal("session", 1, "user", guest=True)])
def test_only_an_operator_sees_it(two, who):
    two.up()
    caller = Caller(who)
    got = caller.get(SEE)
    assert got.status_code in (401, 403) and "sound" not in got.text
    caller.close()


@pytest.mark.parametrize("who", [None, Principal("session", 9, "operator")])
def test_only_ci_sends_it(db, people, who):
    caller = Caller(who)
    assert all(caller.post(path, HEAD).status_code in (401, 403) for path in (UP, f"{UP}/1/rows", f"{UP}/1/finish"))
    caller.close()


def test_every_feature_of_the_model_has_a_name_and_a_meaning():
    text = (Path(__file__).resolve().parents[3] / "judge/app/model.py").read_text(encoding="utf-8")
    assert set(re.findall(r'"(\w+)": "', text.split("FEATURES = {")[1].split("}")[0])) == set(table.FEATURES)
