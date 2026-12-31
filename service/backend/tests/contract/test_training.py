"""학습 자료 올리기, 점검, 고치기, 저장 (이슈 #582 단계 1). 기대값은 규칙대로 손으로 센 것. 시험 묶음의 이름은 지어낸 것으로 바꿔 끼운다."""
import importlib.util
import json
from datetime import timedelta
from pathlib import Path

import pytest
import yaml
from apikit import Caller
from fogmap_web.auth.policy import Principal
from fogmap_web.modules.m18_training import retrain, rules, service
from fogmap_web.worker import __main__ as worker
from fogmap_web.worker import retention

ROOT = Path(__file__).resolve().parents[3]
HEAD = "목적 글,쓴 것,종류,공개된 날,출처,써도 되는 자료\n"
WHY = "시험 까닭"


@pytest.fixture(autouse=True)
def keys(monkeypatch):
    one = rules.Keys({"base_version": "ba5eba5e", "exam_sha": "e" * 64, "before": "2024-01",
                      "exam": {"repos": [rules.key("repo", "exam/one")], "owners": [rules.key("owner", "exam")], "urls": [rules.key("url", "exam.example/page")]},
                      "base": {"repos": [rules.key("repo", "old/repo")], "purposes": [rules.key("goal", "옛 상황 옛 일 옛 결과")]}})
    monkeypatch.setattr(rules, "keys", lambda: one)
    return one


def line(i, **more):
    row = {"목적 글": f"상황 {i}\n하고 싶은 것 {i}\n결과 {i}", "쓴 것": f"tool{i}", "종류": "도구", "공개된 날": "2022-03", "출처": f"https://github.com/me/p{i}", "써도 되는 자료": "예", **more}
    return json.dumps(row, ensure_ascii=False)


def send(op, *lines, name="a.jsonl"):
    return op.post("/ops/training/uploads", {"file_name": name, "text": "\n".join(lines)})


def counts(draft):
    return {x["key"]: x["count"] for x in draft["lines"] if x["count"]}


class Screen:
    """운영자의 화면 하나. 바꾸는 요청에 지금 열린 임시 자리의 번호를 저절로 싣는다. looking 을 주면 그 번호를 계속 본다(오래 열어 둔 탭)."""

    def __init__(self, caller, looking=None):
        self.raw, self.looking = caller, looking

    def draft(self):
        return self.looking or (self.raw.get("/ops/training").json()["draft"] or {"draft_id": 0})["draft_id"]

    def get(self, path):
        return self.raw.get(path)

    def patch(self, path, body):
        return self.raw.patch(path, {"draft_id": self.draft(), **body})

    def post(self, path, body=None):
        return self.raw.post(path, {"draft_id": self.draft(), **body} if path in ("/ops/training/rows", "/ops/training/versions", "/ops/training/augment") else body)

    def delete(self, path):
        return self.raw.delete(f"{path}?draft_id={self.draft()}")


@pytest.fixture
def op(people, call):
    return Screen(call(people.operator))


# ---------- 권한 ----------

ALL = [("get", "/ops/training"), ("get", "/ops/training/rows"), ("post", "/ops/training/uploads"), ("post", "/ops/training/rows"), ("patch", "/ops/training/rows/1"),
       ("delete", "/ops/training/draft"), ("post", "/ops/training/versions"), ("get", "/ops/training/versions/1"), ("post", "/ops/training/versions/1/draft"), ("post", "/ops/training/rows/new"), ("post", "/ops/training/augment")]


@pytest.mark.parametrize("who", [None, Principal("session", 1), Principal("agent", 9, "operator", 1), Principal("ci", 9, "operator", 1), Principal("tour", 900000001, "operator"), Principal("session", 1, "user", guest=True)])
def test_nobody_but_an_operator_reaches_it(db, people, who):
    caller = Caller(who)
    for method, path in ALL:
        assert caller.request(method.upper(), path, **({} if method in ("get", "delete") else {"json": {}})).status_code in (401, 403), path
    caller.close()


# ---------- 올리기 ----------

def test_csv_and_jsonl_and_many_names_in_one_cell(op):
    first = send(op, HEAD + '"가\n나\n다",numpy; scipy,도구,2022-03,https://github.com/a/b,예', name="a.CSV")
    assert first.status_code == 200 and first.json()["kept"] == 2 and first.json()["why_not_save"] is None
    assert [r["item_name"] for r in op.get("/ops/training/rows").json()["rows"]] == ["numpy", "scipy"]
    assert send(op, line(1)).json()["kept"] == 3  # 같은 임시 자리에 더해진다


@pytest.mark.parametrize(("name", "text", "said"), [
    ("a.csv", "목적 글,쓴 것\n가,나", "1번째 줄"), ("a.csv", HEAD + "가,나,도구,2022-03,출처,예\n가,나,도구", "3번째 줄"), ("a.csv", HEAD + '"가\n나\n다",x,도구,2022-03,u,예\n가,나', "5번째 줄"),
    ("a.csv", HEAD + '가,"나,도구,2022-03,u,예', "따옴표"), ("a.jsonl", line(1) + "\n{", "2번째 줄"), ("a.jsonl", '{"목적 글": 1}', "1번째 줄"), ("a.jsonl", line(1, 비밀="값"), "모르는 칸"),
    ("a.xlsx", "PK", "CSV"), ("a.csv", "목적 \ufffd", "UTF-8"), ("a.csv", HEAD, "자료 줄이 없습니다"), ("a.jsonl", line(1, **{"쓴 것": "가" * 301}), "300자")])
def test_a_file_of_another_shape_is_refused_whole_with_its_line(op, name, text, said):
    got = op.post("/ops/training/uploads", {"file_name": name, "text": text})
    assert got.status_code == 422 and said in got.json()["message"]
    assert op.get("/ops/training").json()["draft"] is None


KEY = "0" * 8 + "-0000-4000-8000-" + "0" * 12


def piece(op, part, parts, *lines, key=KEY, **more):
    return op.post("/ops/training/uploads", {"file_name": "a.jsonl", "text": "\n".join(lines), "upload_key": key, "part": part, "parts": parts, **more})


def left_pieces(db):
    with db.read() as t:
        return t.scalar("SELECT COUNT(*) FROM training_piece")


def test_pieces_of_a_big_file_go_in_all_at_once(op, db):
    first = piece(op, 1, 3, line(1))
    assert first.status_code == 202 and first.json() == {"received": 1, "parts": 3}
    assert piece(op, 2, 3, line(2)).status_code == 202
    assert op.get("/ops/training").json()["draft"] is None  # 마지막 조각 전에는 아무것도 들지 않았다
    assert piece(op, 3, 3, line(3)).json()["kept"] == 3 and left_pieces(db) == 0
    assert [r["item_name"] for r in op.get("/ops/training/rows").json()["rows"]] == ["tool1", "tool2", "tool3"]


def test_a_piece_that_does_not_fit_throws_all_of_them_away(op, db, monkeypatch):
    send(op, line(0))
    monkeypatch.setattr(service, "MAX_ROWS", 3)
    assert piece(op, 1, 3, line(1)).status_code == 202
    assert piece(op, 2, 3, line(2, **{"쓴 것": "a;b"})).status_code == 422  # 1 + 1 + 2 > 3. 마지막 조각까지 가지 않아도 안다
    assert left_pieces(db) == 0 and op.get("/ops/training").json()["draft"]["kept"] == 1
    assert piece(op, 1, 2, line(1)).status_code == 202 and piece(op, 2, 2, line(2)).json()["kept"] == 3  # 다시 올려도 겹치지 않는다


def test_a_later_piece_of_another_shape_leaves_nothing_and_names_its_line(op, db):
    piece(op, 1, 2, line(1))
    got = piece(op, 2, 2, "{", line_offset=10)
    assert got.status_code == 422 and "11번째 줄" in got.json()["message"]
    assert left_pieces(db) == 0 and op.get("/ops/training").json()["draft"] is None
    csv = op.post("/ops/training/uploads", {"file_name": "a.csv", "text": HEAD + "가,나", "line_offset": 100})
    assert "102번째 줄" in csv.json()["message"]


def test_dropping_or_saving_throws_away_the_pieces_and_refuses_the_rest(op, db):
    for close in (lambda: op.delete("/ops/training/draft"), lambda: op.post("/ops/training/versions", {})):
        send(op, line(1))
        assert piece(op, 1, 2, line(2, **{"목적 글": "secret@b.co\n둘\n셋"})).status_code == 202
        assert close().status_code in (201, 204) and left_pieces(db) == 0
        assert piece(op, 2, 2, line(3)).status_code == 409  # 남은 조각만 와도 아무것도 들지 않는다
        assert op.get("/ops/training").json()["draft"] is None


def test_pieces_do_not_go_into_another_draft(op, db):
    piece(op, 1, 2, line(1))  # 임시 자리가 없을 때 시작
    send(op, line(5))  # 그 사이 다른 탭이 새로 엶
    assert piece(op, 2, 2, line(2)).status_code == 409 and left_pieces(db) == 0
    assert op.get("/ops/training").json()["draft"]["kept"] == 1


def test_old_pieces_are_not_joined(op, db):
    piece(op, 1, 2, line(1))
    with db.tx() as t:
        t.run("UPDATE training_piece SET created_at = %s", db.now() - service.PIECE_LIFE * 2)
    assert piece(op, 2, 2, line(2)).status_code == 409


def test_old_pieces_are_thrown_away_even_if_nobody_comes_back(op, db):
    """뒤의 올리기도, 저장도, 버리기도 없다. worker 가 주기로 도는 것만 있다."""
    assert retention in worker.LOOPS
    piece(op, 1, 3, line(1, **{"목적 글": "secret@b.co\n둘\n셋"})), piece(op, 2, 3, line(2))
    retention.run_once()
    assert left_pieces(db) == 2  # 아직 올리는 중
    with db.tx() as t:
        t.run("UPDATE training_piece SET created_at = %s WHERE part_no = 1", db.now() - service.PIECE_LIFE - timedelta(seconds=1))
    retention.run_once()
    with db.read() as t:
        assert [p["part_no"] for p in t.all("SELECT part_no FROM training_piece")] == [2]  # 때가 지난 것만
    assert piece(op, 3, 3, line(3)).status_code == 409  # 남은 조각만으로는 들지 않는다


def test_pieces_must_follow_each_other(op, db, people, call):
    assert piece(op, 2, 2, line(2)).status_code == 409
    piece(op, 1, 3, line(1))
    assert piece(op, 3, 3, line(3)).status_code == 409 and left_pieces(db) == 0
    piece(op, 1, 3, line(1))
    assert piece(op, 2, 2, line(2)).status_code == 409  # 조각의 수가 바뀜
    piece(op, 1, 2, line(1))
    other = "1" + KEY[1:]
    assert piece(op, 1, 2, line(5), key=other).status_code == 202 and left_pieces(db) == 1  # 새로 올리면 하다 만 것은 버린다
    assert piece(op, 2, 2, line(6), key=other).json()["kept"] == 2
    assert piece(op, 2, 2, line(6), key=other).status_code == 409  # 마지막 조각을 두 번 보내도 두 번 들지 않는다
    assert op.post("/ops/training/uploads", {"file_name": "a.jsonl", "text": line(1), "parts": 2}).status_code == 422


def test_limits(op, monkeypatch):
    monkeypatch.setattr(service, "MAX_ROWS", 2)
    assert send(op, line(1), line(2)).status_code == 200
    assert send(op, line(3)).status_code == 422 and op.get("/ops/training").json()["draft"]["kept"] == 2
    monkeypatch.setattr(rules, "MAX_BYTES", 10)
    assert send(op, line(3)).status_code == 422


# ---------- 점검표 ----------

@pytest.mark.parametrize(("key", "change"), [
    ("allowed", {"써도 되는 자료": "모름"}), ("personal", {"목적 글": "a@b.co 로 옴\n둘\n셋"}), ("personal", {"목적 글": "010-1234-5678\n둘\n셋"}), ("personal", {"쓴 것": "ghp_" + "a" * 24}),
    ("form", {"쓴 것": ""}), ("form", {"종류": "데이터"}), ("form", {"공개된 날": "22년"}), ("form", {"공개된 날": "2022-13"}), ("form", {"목적 글": "한 줄"}), ("form", {"출처": "사내 문서"}), ("form", {"목적 글": "표가 많다\nTool2 로 정리\n빠르게"}),
    ("exam", {"출처": "https://github.com/Exam/One.git"}), ("exam", {"출처": "https://github.com/exam/other"}), ("exam", {"공개된 날": "2024-01"}), ("exam", {"목적 글": "https://exam.example/page/3 처럼\n둘\n셋"}), ("exam", {"목적 글": "github.com/exam/one 처럼\n둘\n셋"}),
    ("duplicate", {"출처": "https://github.com/me/p1", "쓴 것": " TOOL1 ", "목적 글": "상황 1\n하고 싶은 것 1\n결과 1"}), ("duplicate", {"목적 글": "상황 1\n하고 싶은 것 1\n결과 1"}), ("duplicate", {"출처": "https://github.com/Old/Repo"}), ("duplicate", {"목적 글": "옛 상황\n옛 일\n옛 결과"}),
    ("conflict", {"출처": "https://github.com/me/p1"})])
def test_each_line_of_the_checklist_catches_its_row(op, key, change):
    draft = send(op, line(1), line(2, **change)).json()
    assert counts(draft) == {key: 1} and draft["why_not_save"]
    got = op.get(f"/ops/training/rows?line={key}").json()
    assert got["row_nos"] == ([1, 2] if key == "conflict" else [2]) and got["rows"][-1]["problems"][0]["line"] == key  # 충돌은 부딪친 두 줄을 함께
    assert op.post("/ops/training/versions", {}).status_code == 409


def test_all_seven_lines_are_shown_even_at_zero_and_balance_only_warns(op):
    draft = send(op, *(line(i) for i in range(20))).json()
    assert [x["name"] for x in draft["lines"]] == ["허락", "개인 정보", "중복", "라벨 충돌", "빈칸과 형식", "균형", "묶음"]
    assert counts(draft) == {"balance": 1} and draft["why_not_save"] is None  # 모두 도구
    assert counts(send(op, *(line(i, 종류="방법") for i in range(20, 24))).json()) == {}  # 20/24 는 90% 아래


# ---------- 고치기와 빼기 ----------

def test_edit_and_remove_need_a_reason_and_leave_a_record_without_the_text(op):
    send(op, line(1), line(2, **{"목적 글": "secret@b.co\n둘\n셋"}), line(3, 종류="데이터"), line(4, 종류="데이터"))
    assert op.patch("/ops/training/rows/3", {"kind": "방법"}).status_code == 422
    assert op.patch("/ops/training/rows/3", {"kind": "방법", "reason": "  "}).status_code == 422
    assert op.post("/ops/training/rows", {"row_nos": [2, 4], "removed": True, "reason": ""}).status_code == 422
    assert counts(op.patch("/ops/training/rows/3", {"kind": "방법", "reason": WHY}).json()) == {"personal": 1, "form": 1}
    after = op.post("/ops/training/rows", {"row_nos": [2, 4, 4], "removed": True, "reason": WHY}).json()
    assert (after["kept"], after["removed"], counts(after)) == (2, 2, {})
    saved = op.post("/ops/training/versions", {"note": "첫 판"}).json()
    assert [(e["row_no"], e["action"], e["changed"], e["reason"], e["actor"]) for e in saved["edits"]] == [(3, "edit", "종류", WHY, "박**"), (2, "remove", None, WHY, "박**"), (4, "remove", None, WHY, "박**")]
    assert "secret" not in json.dumps(saved, ensure_ascii=False)


def test_text_of_a_removed_row_is_gone_after_saving(op, db):
    send(op, line(1), line(2, **{"목적 글": "secret@b.co\n둘\n셋"}))
    op.post("/ops/training/rows", {"row_nos": [2], "removed": True, "reason": WHY})
    op.post("/ops/training/versions", {})
    with db.read() as t:
        assert t.scalar("SELECT COUNT(*) FROM training_row") == 0
        assert "secret" not in t.scalar("SELECT body FROM training_version")


def test_restore_and_refusals(op):
    send(op, line(1), line(2))
    assert op.post("/ops/training/rows", {"row_nos": [1, 99], "removed": True, "reason": WHY}).status_code == 404
    assert op.get("/ops/training").json()["draft"]["removed"] == 0  # 하나라도 없으면 아무것도 바꾸지 않는다
    op.post("/ops/training/rows", {"row_nos": [1], "removed": True, "reason": WHY})
    assert op.patch("/ops/training/rows/1", {"kind": "방법", "reason": WHY}).status_code == 409
    assert op.post("/ops/training/rows", {"row_nos": [1], "removed": True, "reason": WHY}).status_code == 409
    assert op.get("/ops/training/rows?removed=true").json()["row_nos"] == [1]
    assert op.post("/ops/training/rows", {"row_nos": [1], "removed": False, "reason": WHY}).json()["kept"] == 2
    assert op.patch("/ops/training/rows/1", {"kind": "도구", "reason": WHY}).status_code == 409  # 바뀐 칸이 없음
    assert op.patch("/ops/training/rows/7", {"kind": "방법", "reason": WHY}).status_code == 404


@pytest.mark.parametrize("bad", ["가\x00\n나\n다", "가\ufffd\n나\n다", "가\x07\n나\n다"])
def test_unreadable_letters_are_refused_by_upload_edit_and_save(op, db, bad):
    assert send(op, line(1, **{"목적 글": bad})).status_code == 422  # JSON 안에서 \\u0000 으로 적혀 있어도
    send(op, line(1))
    got = op.patch("/ops/training/rows/1", {"purpose": bad, "reason": WHY})
    assert got.status_code == 422 and "읽을 수 없는 글자" in got.json()["message"]
    assert op.patch("/ops/training/rows/1", {"kind": "방법", "reason": bad}).status_code == 422
    assert op.post("/ops/training/versions", {"note": bad}).status_code == 422
    with db.tx() as t:  # 다른 길로 들어왔더라도 저장에서 걸린다
        t.run("UPDATE training_row SET purpose = %s", bad)
    assert counts(op.get("/ops/training").json()["draft"]) == {"form": 1}
    assert op.post("/ops/training/versions", {}).status_code == 409


def test_too_long_a_cell_is_refused_by_edit_as_by_upload(op):
    send(op, line(1))
    assert "300자" in op.patch("/ops/training/rows/1", {"item_name": "가" * 301, "reason": WHY}).json()["message"]


def test_rows_come_fifty_at_a_time(op):
    send(op, *(line(i) for i in range(60)))
    second = op.get("/ops/training/rows?page=2").json()
    assert (second["total"], len(second["rows"]), len(second["row_nos"]), second["rows"][0]["row_no"]) == (60, 10, 60, 51)


# ---------- 화면 둘 ----------

@pytest.mark.parametrize("two_people", [False, True])
@pytest.mark.parametrize("closed_by", ["save", "drop"])
def test_an_old_screen_cannot_touch_the_next_draft(op, db, call, two_people, closed_by):
    who = Principal("session", 9, "operator")
    if two_people:
        with db.tx() as t:
            t.insert("app_user", user_id=8, display_name="최운영", user_role="operator", created_at=db.now())
        who = Principal("session", 8, "operator")
    first = send(op, line(1), line(2)).json()["draft_id"]
    old = Screen(call(who), looking=first)
    assert op.post("/ops/training/versions", {}).status_code == 201 if closed_by == "save" else op.delete("/ops/training/draft").status_code == 204
    gone = [old.patch("/ops/training/rows/1", {"kind": "방법", "reason": WHY}), old.post("/ops/training/versions", {})]  # 열린 것이 없을 때
    send(op, line(7), line(8))
    before = op.get("/ops/training").json(), op.get("/ops/training/rows").json()
    gone += [old.patch("/ops/training/rows/1", {"kind": "방법", "reason": WHY}), old.post("/ops/training/rows", {"row_nos": [1], "removed": True, "reason": WHY}),
             old.post("/ops/training/rows", {"row_nos": [1], "removed": True, "erase": True, "reason": WHY}), old.post("/ops/training/versions", {}), old.delete("/ops/training/draft")]
    assert [g.status_code for g in gone] == [409] * 7
    assert (op.get("/ops/training").json(), op.get("/ops/training/rows").json()) == before
    assert before[1]["draft_id"] == before[0]["draft"]["draft_id"] != first


def test_every_change_must_say_which_draft(op):
    send(op, line(1))
    for got in (op.raw.patch("/ops/training/rows/1", {"kind": "방법", "reason": WHY}), op.raw.post("/ops/training/rows", {"row_nos": [1], "removed": True, "reason": WHY}),
                op.raw.post("/ops/training/versions", {}), op.raw.delete("/ops/training/draft")):
        assert got.status_code == 422


# ---------- 저장 ----------

def test_saving_makes_a_version_and_the_next_one_builds_on_it(op, keys):
    send(op, line(1), line(2))
    one = op.post("/ops/training/versions", {}).json()
    assert one.pop("training") == {"started": False, "why_not": retrain.NO_KEY}  # 열쇠가 없으면 저장만 되고 까닭을 알린다
    assert (one["version_no"], one["from_version"], one["base_version"], one["exam_print"], one["row_count"], one["added_count"], one["removed_count"]) == (1, None, "ba5eba5e", "eeeeeeee", 2, 2, 0)
    assert op.get("/ops/training").json()["draft"] is None
    draft = send(op, line(3)).json()  # 앞 판의 두 줄에 더해진다
    assert (draft["from_version"], draft["kept"]) == (1, 3)
    op.post("/ops/training/rows", {"row_nos": [1], "removed": True, "reason": "지워 달라는 요청"})
    two = op.post("/ops/training/versions", {}).json()
    assert (two["version_no"], two["from_version"], two["row_count"], two["added_count"], two["removed_count"]) == (2, 1, 2, 1, 1)
    assert two["data_hash"] != one["data_hash"] and op.get("/ops/training/versions/1").json() == one  # 앞 판은 그대로
    assert [v["version_no"] for v in op.get("/ops/training").json()["versions"]] == [2, 1]


def test_hash_follows_the_content_not_the_order(keys):
    rows = [{c: f"{c}{i}" for c in rules.COLUMNS.values()} for i in range(3)]
    assert rules.canonical(rows) == rules.canonical(rows[::-1])
    body = rules.canonical(rows)
    assert rules.data_hash(body, keys) != rules.data_hash(rules.canonical(rows[:2]), keys)


def test_same_content_is_not_saved_twice(op):
    send(op, line(1))
    op.post("/ops/training/versions", {})
    assert op.post("/ops/training/versions/1/draft").json()["kept"] == 1
    assert op.post("/ops/training/versions", {}).status_code == 409


@pytest.mark.parametrize("saved_before", [0, 1])
def test_saving_stops_when_the_exam_print_changed_after_the_draft_opened(op, monkeypatch, keys, saved_before):
    for i in range(saved_before):
        send(op, line(i))
        op.post("/ops/training/versions", {})
    send(op, line(5))
    monkeypatch.setattr(keys, "exam_sha", "f" * 64)
    got = op.post("/ops/training/versions", {})
    assert got.status_code == 409 and "지문" in got.json()["message"]
    assert len(op.get("/ops/training").json()["versions"]) == saved_before


def test_saving_stops_when_the_exam_print_differs_from_the_version_it_builds_on(op, monkeypatch, keys):
    send(op, line(1))
    op.post("/ops/training/versions", {})
    monkeypatch.setattr(keys, "exam_sha", "f" * 64)
    send(op, line(2))  # 새 지문으로 열렸지만 앞 판은 옛 지문의 것
    got = op.post("/ops/training/versions", {})
    assert got.status_code == 409 and "앞 판" in got.json()["message"]


def test_one_draft_at_a_time_and_dropping_keeps_versions(op):
    assert op.delete("/ops/training/draft").status_code == 409
    send(op, line(1))
    op.post("/ops/training/versions", {})
    assert op.post("/ops/training/versions/9/draft").status_code == 404
    send(op, line(2))
    assert op.post("/ops/training/versions/1/draft").status_code == 409
    assert op.delete("/ops/training/draft").status_code == 204
    now = op.get("/ops/training").json()
    assert now["draft"] is None and len(now["versions"]) == 1
    op.post("/ops/training/versions/1/draft")
    op.post("/ops/training/rows", {"row_nos": [1], "removed": True, "reason": WHY})
    assert op.post("/ops/training/versions", {}).status_code == 201  # 앞 판에서 더한 것을 모두 뺀 판


# ---------- 지워 달라는 요청 ----------

def erase(op, *row_nos, why="본인 요청"):
    return op.post("/ops/training/rows", {"row_nos": list(row_nos), "removed": True, "erase": True, "reason": why})


def test_erased_data_does_not_come_back_from_an_older_version(op):
    send(op, line(1), line(2), line(3, **{"출처": "https://github.com/me/p2", "목적 글": "상황 2\n하고 싶은 것 2\n결과 2"}))
    op.post("/ops/training/versions", {})
    op.post("/ops/training/versions/1/draft")
    assert op.patch("/ops/training/rows/2", {"item_name": "renamed", "reason": WHY}).status_code == 200
    after = erase(op, 2).json()
    assert (after["kept"], after["removed"]) == (1, 2)  # 같은 출처의 다른 줄도 함께
    assert op.post("/ops/training/versions", {}).json()["row_count"] == 1
    old = op.post("/ops/training/versions/1/draft").json()  # 지우기 전의 판. 고치기 전의 모습까지 빠진 채로 열린다
    assert (old["kept"], old["removed"], counts(old)) == (1, 2, {})
    no = op.get("/ops/training/rows?removed=true").json()["row_nos"]
    assert op.post("/ops/training/rows", {"row_nos": no, "removed": False, "reason": WHY}).status_code == 409
    send(op, line(9))
    three = op.post("/ops/training/versions", {}).json()
    assert (three["from_version"], three["row_count"]) == (1, 2)
    assert {e["reason"] for e in three["edits"]} == {"지워 달라는 요청이 있던 자료"}


@pytest.mark.parametrize("again", [{}, {"목적 글": "다른\n글\n임"}, {"출처": "https://github.com/me/copy", "쓴 것": "x"}, {"출처": "HTTPS://github.com/Me/P1.git"}])
def test_erased_data_uploaded_again_stops_the_save(op, again):
    send(op, line(1), line(2))
    erase(op, 1)
    op.post("/ops/training/versions", {})
    assert counts(send(op, line(1, **again)).json()) == {"allowed": 1}
    assert op.post("/ops/training/versions", {}).status_code == 409


def test_editing_a_row_into_erased_data_stops_the_save(op):
    send(op, line(1), line(2))
    erase(op, 1)
    assert counts(op.patch("/ops/training/rows/2", {"source": "https://github.com/me/p1", "reason": WHY}).json())["allowed"] == 1


def test_the_request_is_kept_with_what_why_who_when_and_outlives_a_dropped_draft(op, db):
    send(op, line(1), line(2))
    erase(op, 1)
    one = op.get("/ops/training").json()["erasures"]
    assert [(e["source_key"], e["reason"], e["asked_by"]) for e in one] == [(rules.key("source", "me/p1"), "본인 요청", "박**")] and one[0]["asked_at"]
    assert "me/p1" not in json.dumps(one) and erase(op, 1).status_code == 409
    op.delete("/ops/training/draft")
    assert op.get("/ops/training").json()["erasures"] == one
    assert counts(send(op, line(1)).json()) == {"allowed": 1}


def test_a_mistaken_request_can_be_taken_back_only_before_the_draft_closes(op):
    send(op, line(1), line(2))
    erase(op, 1)
    assert op.post("/ops/training/rows", {"row_nos": [1], "removed": False, "reason": "잘못 고름"}).json()["kept"] == 2
    assert op.get("/ops/training").json()["erasures"] == []
    assert op.post("/ops/training/versions", {}).status_code == 201
    assert op.post("/ops/training/rows", {"row_nos": [1], "removed": False, "erase": True, "reason": WHY}).status_code == 422


def test_blank_cells_are_not_the_same_data():
    blank = {c: "" for c in rules.COLUMNS.values()}
    assert not rules.Erased([rules.marks(blank)]).hits(blank)


def test_the_last_added_row_can_be_erased(op):
    send(op, line(1))
    assert op.post("/ops/training/rows", {"row_nos": [1], "removed": True, "reason": WHY}).json()["why_not_save"]  # 앞 판이 없으면 저장할 것이 없다
    op.delete("/ops/training/draft")
    send(op, line(1))
    op.post("/ops/training/versions", {})
    op.post("/ops/training/versions/1/draft")
    assert erase(op, 1).json()["why_not_save"] is None
    empty = op.post("/ops/training/versions", {}).json()
    assert (empty["row_count"], empty["added_count"], empty["removed_count"]) == (0, 0, 1)
    assert send(op, line(2)).json()["kept"] == 1  # 빈 판에서도 이어진다
    op.post("/ops/training/versions", {})
    op.post("/ops/training/versions/3/draft")
    erase(op, 1)
    assert op.post("/ops/training/versions", {}).json()["data_hash"] == empty["data_hash"]  # 더 앞의 판과 같아져도 저장된다


def test_nothing_about_the_running_model_changes(op, db):
    def running():
        with db.read() as t:
            return [t.all(f"SELECT * FROM {n}") for n in ("engine_version", "champion", "ops_action", "ops_lock", "release_record")]
    before = running()
    send(op, line(1))
    op.post("/ops/training/versions", {})
    assert running() == before and op.get("/ops/training").json()["retrain"]["ready"] is False


def test_every_change_leaves_an_audit_line(op, db):
    send(op, line(1), line(2))
    op.patch("/ops/training/rows/1", {"kind": "방법", "reason": WHY})
    op.post("/ops/training/rows", {"row_nos": [2], "removed": True, "reason": WHY})
    op.post("/ops/training/versions", {})
    op.post("/ops/training/versions/1/draft")
    op.delete("/ops/training/draft")
    with db.read() as t:
        got = t.all("SELECT target_kind, after_value, actor_user_id FROM admin_audit ORDER BY audit_id")
    assert [(g["target_kind"], g["after_value"].split(":")[0]) for g in got] == [("training_draft", "올리기"), ("training_draft", "고치기"), ("training_draft", "빼기"), ("training_version", "저장"), ("training_version", "이어 고치기"), ("training_draft", "버리기")]
    assert {g["actor_user_id"] for g in got} == {9}


def test_saving_stops_when_only_the_base_data_changed_after_the_draft_opened(op, monkeypatch, keys):
    send(op, line(1))
    monkeypatch.setattr(keys, "base", "0ther000")
    got = op.post("/ops/training/versions", {})
    assert got.status_code == 409 and "바탕" in got.json()["message"]
    assert op.get("/ops/training").json()["versions"] == []
    op.delete("/ops/training/draft")
    send(op, line(1))  # 새 바탕에서 다시 올리면 된다
    assert op.post("/ops/training/versions", {}).json()["base_version"] == "0ther000"


def test_a_version_on_another_base_cannot_be_built_on(op, monkeypatch, keys):
    send(op, line(1))
    op.post("/ops/training/versions", {})
    monkeypatch.setattr(keys, "base", "0ther000")
    for got in (op.post("/ops/training/versions/1/draft"), send(op, line(2))):  # 올리기도 마지막 판에서 이어 연다
        assert got.status_code == 409 and "바탕" in got.json()["message"]
    assert op.get("/ops/training").json()["draft"] is None


# ---------- 같은 저장소의 다른 꼴 ----------

SAME = ["https://github.com/exam/one", "http://www.GitHub.com/EXAM/One/", "github.com/exam/one.git", "https://github.com/exam/one.git/", "https://github.com/%65xam/one", "https://github.com/exam/%6Fne", "https://github.com/%2565xam/one",
        "https://github.com/exam%2Fone", "https://%67ithub.com/exam/one", "https://github.com//exam//one", "https://github.com/./exam/one", "https://github.com:443/exam/one", "https://github.com./exam/one",
        "https://github.com/exam/one/tree/main?tab=readme#top", "https://github.com/ｅｘａｍ/one", "HTTPS://GITHUB.COM/exam/one.GIT", "https://github.com/exam/one%2Egit",
        "https://github.com/a/b/../../exam/one", "https://github.com/a/../exam/one", "https://github.com/a/b/%2e%2e/%2E%2E/exam/one", "https://github.com/../../exam/one", "https://github.com/exam/x/../one", "https://github.com/a\\..\\exam\\one"]


@pytest.mark.parametrize("url", SAME)
def test_every_shape_of_an_address_is_the_same_repo(op, url):
    assert rules.repo_of(url) == "exam/one"
    assert counts(send(op, line(1, 출처=url)).json()) == {"exam": 1}
    mine = url.replace("exam", "me").replace("EXAM", "ME").replace("%65xam", "%6De").replace("%2565xam", "%256De").replace("ｅｘａｍ", "ｍｅ")
    op.delete("/ops/training/draft")
    assert counts(send(op, line(2, 출처="https://github.com/me/one"), line(2, 출처=mine)).json()) == {"duplicate": 1}
    erase(op, 1)
    op.delete("/ops/training/draft")
    assert counts(send(op, line(3, 출처=mine)).json()) == {"allowed": 1}


@pytest.mark.parametrize("url", ["https://github.com/exam", "https://github.com/a/..", "https://github.com/../one", "https://github.com/a b/c", "https://github.com/한글/c", "https://github.com.evil.io/exam/one", "https://notgithub.com/exam/one", "https://gitlab.com/exam/one", "https://github.com/a/.git"])
def test_what_is_not_a_repo_address_is_a_form_problem(op, url):
    assert rules.repo_of(url) is None
    assert counts(send(op, line(1, 출처=url)).json()) == {"form": 1}


def test_a_path_that_climbs_back_is_caught_by_edit_and_save(op):
    send(op, line(1))
    around = "https://github.com/a/b/../../exam/one"
    assert counts(op.patch("/ops/training/rows/1", {"source": around, "reason": WHY}).json()) == {"exam": 1}
    assert op.post("/ops/training/versions", {}).status_code == 409


def test_a_user_name_in_the_address_does_not_hide_the_repo(op):
    assert counts(send(op, line(1, 출처="https://me@github.com/exam/one")).json()) == {"exam": 1, "personal": 1}  # 이메일 꼴로도 걸린다


@pytest.mark.parametrize("url", ["github.com/a/b/../../exam/one", "github.com/%65xam/one", "%67ithub.com/exam/one", "ｇｉｔｈｕｂ.com/exam/one"])
def test_an_encoded_address_inside_the_goal_is_seen(op, url):
    assert counts(send(op, line(1, **{"목적 글": f"{url} 처럼\n둘\n셋"})).json()) == {"exam": 1}


# ---------- 전화번호 ----------

PHONES = ["010-1234-5678", "01012345678", "+82 10-1234-5678", "02-1234-5678", "02-123-4567", "02)123-4567", "(02) 1234-5678", "0212345678", "031-123-4567", "064.123.4567", "070-1234-5678", "080-123-4567", "0505-123-4567", "+82-2-1234-5678", "+82 (0)2 1234 5678",
          "０２－１２３４－５６７８", "02–1234–5678", "+1 415-555-2671", "+1 (415) 555-2671"]


@pytest.mark.parametrize("phone", PHONES)
def test_phone_numbers_are_caught_by_upload_edit_and_save(op, phone):
    assert counts(send(op, line(1, **{"목적 글": f"문의는 {phone} 로 받는다\n둘\n셋"})).json()) == {"personal": 1}
    op.delete("/ops/training/draft")
    send(op, line(2))
    assert counts(op.patch("/ops/training/rows/1", {"purpose": f"{phone}\n둘\n셋", "reason": WHY}).json()) == {"personal": 1}
    assert op.post("/ops/training/versions", {}).status_code == 409


@pytest.mark.parametrize("text", ["2022-03-01 부터 2023-12-31", "버전 1.02.1234.5678", "0.0212345678", "1592-1598 의 기록", "사진 1024x1024 장 60000", "ISBN 978-89-01-23456-7", "arXiv 2205.07547", "번호 1020212345678"])
def test_other_numbers_are_not_phones(op, text):
    assert counts(send(op, line(1, **{"목적 글": f"{text}\n둘\n셋"})).json()) == {}


# ---------- 이미지에 굽는 열쇠 ----------

def test_the_key_maker_reads_addresses_as_the_screen_does(tmp_path):
    spec = importlib.util.spec_from_file_location("training_keys", ROOT / "scripts/training_keys.py")
    maker = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(maker)
    ids = {"devset": {"ids": ["Exam/%4Fne.git", "https://Exam.example/a%20b/"]}, "final_test": {"ids": []}}
    pair = {"repo": "Old/%52epo", "purpose": "옛  상황\n옛 일"}
    for name, body in (("MANIFEST.json", {"data_hash": "ba5eba5e" * 8, "before": "2024-01", "files": {"devset.jsonl": {"sha256": "e" * 64}}}), ("exclude_ids.json", {"sources": ids}), ("pairs.jsonl", pair)):
        (tmp_path / name).write_text(json.dumps(body, ensure_ascii=False), encoding="utf-8")
    k = rules.Keys(maker.build(tmp_path))
    assert k.exam_repo("https://github.com/exam/one") and k.exam_owner("exam/x") and k.exam_repo("http://exam.example/a b/c") and rules.key("repo", "old/repo") in k.had_repos
    (tmp_path / "exclude_ids.json").write_text(json.dumps({"sources": {"devset": {"ids": ["exam/나쁜 이름"]}}}), encoding="utf-8")
    with pytest.raises(SystemExit):  # 막지 못할 이름을 조용히 빠뜨리지 않는다
        maker.build(tmp_path)


def test_baked_keys_belong_to_the_current_data_and_hold_only_hashes():
    told = json.loads((ROOT / "backend/src/fogmap_web/modules/m18_training/exam_keys.json").read_text(encoding="utf-8"))
    gate = yaml.safe_load((ROOT / "judge/gate.yaml").read_text(encoding="utf-8"))
    assert told["exam_sha"] == gate["devset_sha256"] and told["base_version"] == (ROOT / "judge/DATA_VERSION").read_text().strip()
    lists = [*told["exam"].values(), *told["base"].values()]
    assert all(lists) and all(len(x) == 16 and set(x) <= set("0123456789abcdef") for one in lists for x in one)


# ---------- 한 화면: 새로 만들기, 증강, 줄마다의 상태 (이슈 #636, 강의안 5~6쪽) ----------

def cells(i, **more):
    return {"purpose": f"상황이 {i}이다.\n하고 싶은 것이 있다.\n결과를 본다.", "item_name": f"tool{i}", "kind": "도구", "opened_on": "2022-03", "source": f"https://github.com/me/p{i}", "allowed": "예", **more}


def new(op, i=1, **more):
    draft = op.get("/ops/training").json()["draft"]
    return op.raw.post("/ops/training/rows/new", {"draft_id": draft and draft["draft_id"], **cells(i, **more)})


def table(op, query=""):
    return op.get(f"/ops/training/rows{query}").json()["rows"]


def test_one_screen_shows_what_became_of_each_row(op):
    new(op, 1), new(op, 2), new(op, 3)
    op.post("/ops/training/versions", {})
    op.post("/ops/training/versions/1/draft")
    op.patch("/ops/training/rows/1", {"kind": "방법", "reason": WHY})
    op.post("/ops/training/rows", {"row_nos": [2], "removed": True, "reason": WHY})
    draft = new(op, 4).json()
    assert (draft["changes"], draft["stopped"]) == ({"added": 1, "edited": 1, "removed": 1, "augmented": 0}, 0)
    assert [(r["row_no"], r["state"], r["was"]) for r in table(op)] == [(1, "edited", {"kind": "도구"}), (3, "same", None), (4, "added", None)]
    assert [r["row_no"] for r in table(op, "?changed=true")] == [1, 4]
    saved = op.post("/ops/training/versions", {"note": "종류가 틀린 줄을 고침"}).json()
    assert [saved[f"{k}_count"] for k in ("added", "edited", "removed", "augmented")] == [1, 1, 1, 0] and saved["note"] and saved["saved_by"]
    # 원본 보존: 앞 판에서 옛 값이 보인다
    assert [r["kind"] for r in table(op, "?version_no=1")] == ["도구"] * 3 and op.get("/ops/training/rows?version_no=9").status_code == 404


def test_putting_a_value_back_is_no_change(op):
    new(op, 1)
    op.post("/ops/training/versions", {})
    op.post("/ops/training/versions/1/draft")
    op.patch("/ops/training/rows/1", {"kind": "방법", "reason": WHY})
    assert op.patch("/ops/training/rows/1", {"kind": "도구", "reason": WHY}).json()["changes"]["edited"] == 0


def test_new_row_opens_from_the_last_version_and_minds_the_open_draft(op):
    assert new(op, 1).status_code == 200
    assert op.raw.post("/ops/training/rows/new", {"draft_id": None, **cells(2)}).status_code == 409  # 화면이 옛것임
    op.post("/ops/training/versions", {})
    draft = new(op, 2, item_name="a; b").json()
    assert (draft["from_version"], draft["kept"], draft["changes"]["added"]) == (1, 3, 2)


# 강의안 6쪽: 서버가 막을 여섯 가지. 화면을 거치지 않고 바로 부른다

EXAM_ROW = {"source": "https://github.com/exam/one"}


def test_1_the_exam_set_is_locked(op):
    print_before = op.get("/ops/training").json()["base"]["exam_print"]
    assert new(op, 1, **EXAM_ROW).status_code == 422
    send(op, line(1, 출처="https://github.com/exam/one"))
    assert op.patch("/ops/training/rows/1", {"kind": "방법", "reason": WHY}).status_code == 409
    assert op.post("/ops/training/versions", {}).status_code == 409
    base = op.get("/ops/training").json()["base"]
    assert base["exam_print"] == print_before and base["exam_repos"] == 1


def test_2_only_training_rows_are_augmented(op):
    send(op, line(1), line(2, 출처="https://github.com/exam/one"))
    got = op.post("/ops/training/augment", {"row_nos": [2], "ways": ["drop"]})
    assert got.status_code == 409 and "시험 묶음과 이어진 줄 1" in got.json()["message"] and len(table(op)) == 2
    got = op.post("/ops/training/augment", {"row_nos": [1, 2], "ways": ["drop"]}).json()  # 섞여 있으면 시험 묶음의 것만 건너뜀
    assert (got["made"], got["skipped"]) == (1, [{"why": "시험 묶음과 이어진 줄", "count": 1}])
    assert [r["source"] for r in table(op) if r["augmented"]] == ["https://github.com/me/p1#augment-" + table(op)[2]["augmented"]]


def test_3_the_old_value_stays_in_the_old_version(op, db):
    new(op, 1)
    op.post("/ops/training/versions", {})
    op.post("/ops/training/versions/1/draft")
    op.patch("/ops/training/rows/1", {"item_name": "better", "reason": WHY})
    assert op.post("/ops/training/versions", {}).status_code == 201
    assert [table(op, f"?version_no={n}")[0]["item_name"] for n in (1, 2)] == ["tool1", "better"]


@pytest.mark.parametrize("other", [{"kind": "방법"}, {"item_name": "x", "purpose": "다른\n글\n임"}])
def test_4_two_answers_to_one_text_are_refused_and_both_rows_are_shown(op, other):
    assert new(op, 2).status_code == 200 and new(op, 1).status_code == 200
    got = new(op, 1, **other)
    assert got.status_code == 422 and "2번과 3번" in got.json()["message"] and len(table(op)) == 2
    named = {"kind": "종류", "item_name": "쓴 것", "purpose": "목적 글"}
    send(op, line(1, **{"목적 글": cells(1)["purpose"], **{named[k]: v for k, v in other.items()}}))  # 파일로 들어오면 담기지만 저장이 막힘
    assert "2번과 3번" in op.post("/ops/training/versions", {}).json()["message"]
    assert [(r["row_no"], r["rival"]) for r in table(op, "?line=conflict")] == [(2, None), (3, 2)]


@pytest.mark.parametrize("cell", list(rules.COLUMNS.values()))
def test_5_blank_cells_are_refused_with_the_row_number(op, cell):
    got = new(op, 1, **{cell: " "})
    assert got.status_code == 422 and op.get("/ops/training").json()["draft"] is None  # 담기지 않음
    label = next(k for k, v in rules.COLUMNS.items() if v == cell)
    send(op, line(1), line(2, **{label: ""}))
    assert "2번" in op.post("/ops/training/versions", {}).json()["message"]


def test_6_personal_data_is_refused_and_leaves_no_trace(op, db):
    phone = "010-1234-5678"
    got = new(op, 1, purpose=f"문의는 {phone}이다.\n둘\n셋")
    assert got.status_code == 422 and "개인 정보" in got.json()["message"] and phone not in got.text
    with db.read() as t:
        for table_name in ("training_row", "training_edit", "training_piece", "admin_audit", "training_draft"):
            assert phone not in json.dumps(t.all(f"SELECT * FROM {table_name}"), default=str, ensure_ascii=False)
        assert t.scalar("SELECT COUNT(*) FROM training_draft") == 0


# ---------- 증강 ----------

def test_augmented_rows_say_the_same_thing_a_little_differently(op):
    new(op, 1, item_name="a; b"), new(op, 2)
    draft = op.post("/ops/training/augment", {"row_nos": [1], "ways": ["drop", "polite"]}).json()  # 같은 출처의 줄은 함께
    assert (draft["kept"], draft["changes"], draft["stopped"], draft["why_not_save"]) == (7, {"added": 7, "edited": 0, "removed": 0, "augmented": 4}, 0, None)
    made = table(op)[3:]
    assert sorted((r["item_name"], r["augmented"][:4]) for r in made) == [("a", "drop"), ("a", "poli"), ("b", "drop"), ("b", "poli")]
    lines = cells(1)["purpose"].splitlines()
    short, polite = (next(r["purpose"] for r in made if r["augmented"].startswith(w)) for w in ("drop", "polite"))
    assert len(short.splitlines()) == 2 and set(short.splitlines()) < set(lines)
    assert polite == "상황이 1입니다.\n하고 싶은 것이 있습니다.\n결과를 봅니다."
    assert op.post("/ops/training/augment", {"row_nos": [1], "ways": ["drop"]}).status_code == 409  # 두 번 누름
    assert op.post("/ops/training/augment", {"row_nos": [4], "ways": ["drop"]}).status_code == 409  # 증강한 것을 또 증강
    saved = op.post("/ops/training/versions", {}).json()
    assert (saved["added_count"], saved["augmented_count"]) == (7, 4)
    new(op, 3)
    assert op.post("/ops/training/versions", {}).json()["augmented_count"] == 0  # 이번 판에서 늘어난 것만


def test_augment_skips_what_it_cannot_do_and_says_why(op):
    """고른 것에 못 하는 줄이 섞여도 나머지는 한다(이슈 #657). 라벨 충돌은 부딪친 두 줄의 출처를 통째로 건너뛴다"""
    send(op, line(1), line(2), line(3), line(4), line(5, 출처="https://github.com/me/p4"), line(6))  # 4와 5: 같은 출처인데 목적 글이 다름
    op.post("/ops/training/augment", {"row_nos": [2], "ways": ["line"]})  # 7번
    op.post("/ops/training/rows", {"row_nos": [6], "removed": True, "reason": WHY})
    got = op.post("/ops/training/augment", {"row_nos": [1, 2, 3, 4, 5, 6, 7], "ways": ["line"]}).json()
    assert got["made"] == 2 and got["changes"]["augmented"] == 3 and got["stopped"] == 1  # 1번과 3번만. 걸린 줄은 늘지 않음
    assert {s["why"].split("(")[0]: s["count"] for s in got["skipped"]} == {"점검에 걸린 출처의 줄": 2, "뺀 줄": 1, "이미 증강한 줄": 1, "더 만들 것이 없는 줄": 1}
    assert sorted(r["source"] for r in table(op) if r["augmented"]) == [f"https://github.com/me/p{n}#augment-line1" for n in (1, 2, 3)]
    again = op.post("/ops/training/augment", {"row_nos": [1, 4], "ways": ["line"]})  # 할 수 있는 것이 하나도 없을 때만 실패
    assert again.status_code == 409 and "점검에 걸린 출처의 줄 1" in again.json()["message"] and "더 만들 것이 없는 줄" in again.json()["message"]
    assert op.post("/ops/training/augment", {"row_nos": [1], "ways": ["drop"]}).json()["skipped"] == []


def test_augment_never_makes_rows_that_block_the_save(op):
    """첫 줄이 같은 두 출처를 한 줄 의도로 늘리면 같은 글이 된다. 뒤의 것은 더하지 않고 까닭을 말한다"""
    send(op, line(1, **{"목적 글": "같은 상황\n일 1\n결과 1"}), line(2, **{"목적 글": "같은 상황\n일 2\n결과 2"}))
    got = op.post("/ops/training/augment", {"row_nos": [1, 2], "ways": ["line"]}).json()
    assert (got["made"], got["skipped"], got["stopped"], got["why_not_save"]) == (1, [{"why": "만든 글이 다른 줄과 겹치는 줄", "count": 1}], 0, None)


def test_the_stuck_rows_can_be_seen_and_picked_at_once(op):
    """저장을 막는 줄을 한 번에 본다. 부딪친 상대 줄은 함께 보이지만 걸린 줄에는 들지 않는다. 알림뿐인 균형은 빠진다"""
    send(op, line(1), line(2), line(3, 출처="https://github.com/me/p2"), line(4, 종류="데이터"), *(line(n) for n in range(10, 30)))
    got = op.get("/ops/training/rows?line=stops").json()
    assert ([r["row_no"] for r in got["rows"]], got["row_nos"], got["hit_nos"]) == ([2, 3, 4], [2, 3, 4], [3, 4])
    assert op.get("/ops/training/rows?line=form").json()["hit_nos"] == [4] and op.get("/ops/training/rows").json()["hit_nos"] == []
    assert op.post("/ops/training/rows", {"row_nos": got["hit_nos"], "removed": True, "reason": WHY}).json()["stopped"] == 0


def test_augmented_count_is_what_was_added_not_the_difference(op):
    """앞 판의 증강한 줄을 빼고 새로 증강한 것이 함께 있어도, 이번에 더한 것만 셈"""
    new(op, 1), new(op, 2)
    op.post("/ops/training/augment", {"row_nos": [1], "ways": ["drop", "polite"]})
    assert op.post("/ops/training/versions", {}).json()["augmented_count"] == 2
    op.post("/ops/training/versions/1/draft")
    old = [r["row_no"] for r in table(op) if r["augmented"]]
    op.post("/ops/training/rows", {"row_nos": old, "removed": True, "reason": WHY})
    other = next(r["row_no"] for r in table(op) if r["item_name"] == "tool2")
    draft = op.post("/ops/training/augment", {"row_nos": [other], "ways": ["drop"]}).json()
    assert draft["changes"] == {"added": 1, "edited": 0, "removed": 2, "augmented": 1}
    saved = op.post("/ops/training/versions", {}).json()
    assert (saved["added_count"], saved["removed_count"], saved["augmented_count"]) == (1, 2, 1)
    assert [v["augmented_count"] for v in op.get("/ops/training").json()["versions"]] == [1, 2]
    new(op, 3)
    op.post("/ops/training/rows", {"row_nos": [r["row_no"] for r in table(op) if r["augmented"]], "removed": True, "reason": WHY})
    assert op.post("/ops/training/versions", {}).json()["augmented_count"] == 0  # 빼기만 함


def test_one_line_intent_keeps_only_the_first_line(op):
    """사용자가 실제로 적는 한 줄짜리 의도와 가깝게. 저장할 때의 점검(꼴, 바탕 줄과 같은지)도 지난다"""
    new(op, 1)
    draft = op.post("/ops/training/augment", {"row_nos": [1], "ways": ["line"]}).json()
    whole, made = table(op)
    assert (made["augmented"], made["purpose"]) == ("line1", whole["purpose"].splitlines()[0]) and "\n" not in made["purpose"]
    assert (draft["stopped"], draft["changes"]["augmented"]) == (0, 1)
    assert op.post("/ops/training/augment", {"row_nos": [1], "ways": ["line"]}).status_code == 409  # 두 번 누름
    assert op.post("/ops/training/versions", {}).json()["augmented_count"] == 1


def test_an_augmented_row_goes_with_its_source(op):
    new(op, 1), new(op, 2)
    op.post("/ops/training/augment", {"row_nos": [1], "ways": ["polite"]})
    gone = op.post("/ops/training/rows", {"row_nos": [1], "removed": True, "reason": WHY}).json()
    assert counts(gone) == {"form": 1} and gone["why_not_save"]  # 바탕 줄 없이 남지 않음
    op.post("/ops/training/rows", {"row_nos": [1], "removed": False, "reason": WHY})
    assert erase(op, 1).json()["kept"] == 1  # 지워 달라는 요청은 증강한 줄까지


def made_rows(op, *ways):
    """1번 줄과, 그것을 서버가 증강한 줄. 임시 자리는 비워 둔다"""
    new(op, 1)
    op.post("/ops/training/augment", {"row_nos": [1], "ways": list(ways)})
    made = [{c: r[c] for c in rules.COLUMNS.values()} for r in table(op)[1:]]
    op.raw.delete(f"/ops/training/draft?draft_id={op.draft()}")
    new(op, 1)
    return made


def as_line(values):
    return json.dumps({label: values[c] for label, c in rules.COLUMNS.items()}, ensure_ascii=False)


def forged(r, how):
    lines = cells(1)["purpose"].splitlines()
    other = int(r["source"][-1]) % 3  # 서버가 뺀 줄의 다음 줄
    return {"다른 글": {"purpose": "아무 글이다.\n바탕과 상관없다."},
            "한 글자 다름": {"purpose": r["purpose"] + "!"},
            "줄의 차례를 바꿈": {"purpose": "\n".join(reversed(r["purpose"].splitlines()))},
            "다른 줄을 뺌": {"purpose": "\n".join(x for n, x in enumerate(lines) if n != other), "source": r["source"][:-1] + str(other + 1)},
            "표시만 다름": {"source": r["source"][:-1] + str(other + 1)},
            "말투를 바꾸지 않음": {"purpose": cells(1)["purpose"], "source": r["source"].split("#")[0] + "#augment-polite"},
            "날이 다름": {"opened_on": "2021-01"}}[how]


@pytest.mark.parametrize("n", [1, 2, None])
def test_a_one_line_mark_on_another_text_is_refused(op, n):
    """둘째나 셋째 줄, 세 줄 모두에 한 줄 의도의 표시만 붙인 것"""
    [r] = made_rows(op, "line")
    whole = cells(1)["purpose"]
    send(op, as_line({**r, "purpose": whole if n is None else whole.splitlines()[n]}))
    draft = op.get("/ops/training").json()["draft"]
    assert counts(draft) == {"form": 1} and draft["why_not_save"]


@pytest.mark.parametrize("how", ["다른 글", "한 글자 다름", "줄의 차례를 바꿈", "다른 줄을 뺌", "표시만 다름", "말투를 바꾸지 않음", "날이 다름"])
def test_a_forged_augmented_row_is_refused(op, how):
    """바탕 줄과 저장소와 종류와 이름이 같아도, 서버가 만들었을 글이 아니면 증강으로 담지 않는다"""
    [r] = made_rows(op, "drop")
    fake = {**r, **forged(r, how)}
    got = op.raw.post("/ops/training/rows/new", {"draft_id": op.draft(), **fake})
    assert got.status_code == 422 and "바탕 줄에서 만든 것과 다른" in got.json()["message"] and len(table(op)) == 1
    send(op, as_line(fake))  # 파일로 들어오면 담기지만 저장이 막힘
    assert counts(op.get("/ops/training").json()["draft"]) == {"form": 1}
    assert op.post("/ops/training/versions", {}).status_code == 409


def test_a_file_with_true_augmented_rows_is_taken(op):
    """내려받은 줄을 그대로 다시 올리는 것은 된다"""
    made = made_rows(op, "drop", "polite")
    send(op, *map(as_line, made))
    assert op.post("/ops/training/versions", {}).json()["augmented_count"] == 2


def test_augmented_rows_do_not_outlive_the_text_they_came_from(op):
    """증강한 뒤 바탕 글을 고치면 옛 글에서 만든 줄이 걸린다. 빼고 다시 증강하면 저장된다"""
    new(op, 1)
    op.post("/ops/training/augment", {"row_nos": [1], "ways": ["polite"]})
    draft = op.patch("/ops/training/rows/1", {"purpose": "새 상황이다.\n새 일이 있다.\n새 결과를 본다.", "reason": WHY}).json()
    assert counts(draft) == {"form": 1} and draft["why_not_save"]
    op.post("/ops/training/rows", {"row_nos": [2], "removed": True, "reason": WHY})
    assert op.post("/ops/training/augment", {"row_nos": [1], "ways": ["polite"]}).status_code == 200
    assert op.post("/ops/training/versions", {}).json()["augmented_count"] == 1


@pytest.mark.parametrize("bad", [{"종류": "데이터"}, {"써도 되는 자료": "아니오"}])
def test_rows_with_problems_are_not_augmented(op, bad):
    send(op, line(1, **bad))
    assert op.post("/ops/training/augment", {"row_nos": [1], "ways": ["drop"]}).status_code == 409 and len(table(op)) == 1
    assert op.post("/ops/training/augment", {"row_nos": [7], "ways": ["drop"]}).status_code == 404


@pytest.mark.parametrize(("said", "want"), [("힘이 없다.", "힘이 없습니다."), ("글을 읽는다.", "글을 읽습니다."), ("그림을 만든다.", "그림을 만듭니다."), ("것이 아니다.", "것이 아닙니다."),
                                            ("보고 싶다", "보고 싶습니다"), ("서해 바다", "서해 바다"), ("이미 합니다.", "이미 합니다."), ("좋아요", "좋아요")])
def test_polite_words(said, want):
    got = rules.augmented(said, "me/p", "polite")
    assert (got[1] if got else said) == want
