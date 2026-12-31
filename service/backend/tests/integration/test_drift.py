"""드리프트 관제 (이슈 #635, 12-29 수업의 화면 5). 기대값은 수업 12절의 셈에서 온다."""
import hashlib
import importlib.util
import json
import logging
import sys
from datetime import timedelta

import httpx
import pytest

from fogmap_web.auth.policy import Principal
from fogmap_web.integrations import judge_client
from fogmap_web.modules.m05_judging import drift, record
from fogmap_web.modules.m15_release import service

SECRET, NAME = "아무도 모르는 구상 zq81", "비밀스러운 후보 xk77"
LESSON = ({"부정": 0.3, "중립": 0.3, "긍정": 0.4}, {"부정": 0.5, "중립": 0.2, "긍정": 0.3})
MODEL, DATA = "m1", "d1"
SAY = {"use": 0.9, "unclear": 0.3, "irrelevant": 0.1}


@pytest.fixture
def judge(db, monkeypatch):
    """현행 판과 가짜 판정 모델. 후보 이름의 첫 낱말이 답이다."""
    def answer(request):
        if request.url.path == "/health":
            return httpx.Response(200, json={"version": "1"})
        asked = json.loads(request.content)["candidates"]
        return httpx.Response(200, json={"order": [{"index": i, "confidence": SAY.get(c["name"].split()[0], 0.5)} for i, c in enumerate(asked)], "model_version": MODEL})
    monkeypatch.setattr(judge_client, "_client", lambda timeout: httpx.Client(base_url="http://judge", transport=httpx.MockTransport(answer)))
    monkeypatch.setattr(drift, "word_list", lambda: None)
    with db.tx() as t:
        t.insert("engine_version", engine_version_id=5, kind="judge_model", version_label="judge@1", status="promoted", irreversible=False, created_at=db.now())
        service.set_champion(t, "judge_model", 5)
        # 학습 때: 쓸모 있음 30, 뚜렷하지 않음 40, 무관 30. 자신 없는 답 20
        t.insert("release_record", release_id=5, engine_version_id=5, release_name="judge@1", change_kind="baseline", code_commit="c", data_hash=DATA, devset_sha="v",
                 model_version=MODEL, base_image_id="b", deployed=False, created_at=db.now())
        t.insert("judge_answer_base", engine_version_id=5, model_version=MODEL, data_hash=DATA, use_count=30, unclear_count=40, irrelevant_count=30, unsure_count=20)


def ask(use=0, unclear=0, irrelevant=0, purpose="목적"):
    names = [f"{kind} {i}" for kind, n in (("use", use), ("unclear", unclear), ("irrelevant", irrelevant)) for i in range(n)]
    judge_client.rank(purpose, [{"name": n} for n in names])


@pytest.fixture
def look(call, people):
    ops = call(people.operator)
    return lambda: ops.get("/ops/drift").json()


def test_psi_is_the_lesson_formula():
    assert drift.psi(*LESSON) == pytest.approx(0.171, abs=5e-4) and drift.psi(LESSON[0], LESSON[0]) == 0
    assert drift.psi({"a": 1.0}, {"a": 0.5, "b": 0.5}) == pytest.approx(3.4478, abs=1e-3)  # 0 은 0.001 로 받침


@pytest.mark.parametrize("value, state", [(0, "normal"), (0.0999, "normal"), (0.1, "warning"), (0.2499, "warning"), (0.25, "danger")])
def test_limits(value, state):
    assert drift.state_of(value) == state


def test_leaning_answers_turn_the_screen_to_warning(db, judge, look):
    """수업의 완료 확인 5번: 한쪽으로 쏠린 연습 요청을 넣으면 '주의'."""
    ask(30, 40, 30)
    calm = look()
    assert (calm["state"], calm["psi"], calm["answers"], calm["requests"]) == ("normal", 0, 100, 1)
    ask(70, 20, 10)  # 합쳐서 100, 60, 40 = 0.5, 0.3, 0.2
    got = look()
    assert got["state"] == "warning" and got["psi"] == pytest.approx(0.2 * 0.5108 + 0.1 * 0.2877 + 0.1 * 0.4055, abs=1e-3)
    assert [(s["answer"], s["train"], s["recent"]) for s in got["shares"]] == [("use", 0.3, 0.5), ("unclear", 0.4, 0.3), ("irrelevant", 0.3, 0.2)]
    assert got["daily"][-1]["psi"] == got["psi"] and [d["psi"] for d in got["daily"][:-1]] == [None] * 6
    assert (got["version_label"], got["why_unknown"]) == ("judge@1", None)
    with db.read() as t:  # 경보가 떠도 아무것도 시작하지 않는다
        assert [t.scalar(f"SELECT COUNT(*) FROM {x}") for x in ("training_run", "ops_action", "ops_notification")] == [0, 0, 0]


def test_all_on_one_side_is_danger(judge, look):
    ask(use=100)
    assert look()["state"] == "danger"


def test_below_a_hundred_answers_is_unknown(judge, look):
    ask(use=99)
    got = look()
    assert (got["state"], got["why_unknown"], got["psi"], got["answers"]) == ("unknown", "few", None, 99)
    ask(use=1)
    assert look()["state"] == "danger"


def test_unknown_without_a_base_or_a_model(db, call, people, judge, look):
    with db.tx() as t:
        t.run("DELETE FROM judge_answer_base")
    ask(use=100)
    got = look()
    assert (got["state"], got["why_unknown"], got["base"]) == ("unknown", "no_base", None)
    with db.tx() as t:
        t.run("DELETE FROM champion WHERE kind = 'judge_model'")
    got = look()
    assert (got["why_unknown"], got["version_label"], got["answers"]) == ("no_model", None, 0)


def test_only_seven_days_and_only_the_champion(db, judge, look):
    day = drift.date.fromisoformat(drift.today())
    zero = dict.fromkeys(drift.COUNTS, 0)
    with db.tx() as t:
        t.insert("engine_version", engine_version_id=6, kind="judge_model", version_label="judge@2", status="stopped", irreversible=False, created_at=db.now())
        for ago, version_id, use in ((0, 6, 500), (6, 5, 150), (7, 5, 400)):
            t.insert("judge_answer_day", answered_on=(day - timedelta(days=ago)).isoformat(), engine_version_id=version_id, **{**zero, "requests": 1, "use_count": use})
    got = look()
    assert got["answers"] == 150 and [d["day"] for d in got["daily"]] == [(day - timedelta(days=i)).isoformat() for i in range(6, -1, -1)]
    assert all(d["psi"] for d in got["daily"])


def test_unsure_answers_and_words(db, judge, look, monkeypatch):
    monkeypatch.setattr(drift, "word_list", lambda: {"model_version": MODEL, "data_hash": DATA, "words": {drift.word_key(w) for w in ("use", "numpy")}, "rate": 0.04})
    judge_client.rank("목적", [{"name": "use numpy https://github.com/a/zzz 12"}, {"name": "gibberish numpy"}])
    got = look()
    assert got["unsure"] == {"train": 0.2, "recent": 0.5}  # 0.9 와 0.5
    assert got["new_words"] == {"train": 0.04, "recent": 0.25}  # use numpy gibberish numpy 가운데 하나
    monkeypatch.setattr(drift, "word_list", lambda: None)
    with db.tx() as t:
        t.run("DELETE FROM judge_answer_day")
    ask(use=3)
    assert look()["new_words"] == {"train": None, "recent": None}


def test_no_words_are_kept_anywhere(db, judge, look, caplog):
    caplog.set_level(logging.DEBUG)
    judge_client.rank(SECRET, [{"name": NAME}, {"name": "use"}])
    with db.read() as t:
        [row] = t.all("SELECT * FROM judge_answer_day")
        tables = [r["name"] for r in t.all("SELECT name FROM sqlite_master WHERE type = 'table'")] if t.kind == "sqlite" else ["judge_answer_day"]
        kept = json.dumps([t.all(f"SELECT * FROM {n}") for n in tables], default=str, ensure_ascii=False)
    assert (row["purpose_chars"], row["name_chars"]) == (len(SECRET), len(NAME) + 3)
    for text in (kept, caplog.text, json.dumps(look(), ensure_ascii=False)):
        assert not any(w in text for w in (SECRET, NAME, "zq81", "xk77"))


def test_answers_go_out_even_when_counting_fails(db, judge, monkeypatch, caplog):
    def broken(*_):
        raise ValueError(SECRET)
    monkeypatch.setattr(drift, "add", broken)
    assert judge_client.rank(SECRET, [{"name": "use"}]) == [{"index": 0, "confidence": 0.9}]
    assert "ValueError" in caplog.text and SECRET not in caplog.text


def test_the_fixed_check_is_not_recent_data(judge, look):
    judge_client.check()
    assert look()["requests"] == 0


def test_people_who_disagree(db, demo_candidates, judge, look):
    with db.tx() as t:
        for n, model, human in zip(demo_candidates, ("use", "use", "irrelevant"), ("irrelevant", "use", "unknown"), strict=True):
            record.add(t, n, "judge_model", model, 0.9, 5)
            record.add(t, n, "human", human)
    assert look()["corrected"] == {"answered": 2, "changed": 1, "rate": 0.5}


@pytest.fixture
def demo_candidates(db, people):
    with db.tx() as t:
        t.insert("research_case", case_id=1, channel="web", owner_user_id=1, idea_text="x", status="shelf", engine_version_id=1, created_at=db.now())
        t.insert("scope_plan", scope_id=1, case_id=1, version_no=1, status="draft", stop_criterion="x", confidence_label="inferred")
        for n in (1, 2, 3):
            t.insert("candidate", candidate_id=n, case_id=1, first_scope_id=1, slot_id=1, cand_name=f"c{n}", origin="search", generality="domain",
                     item_key=f"c{n}", created_at=db.now())
    return [1, 2, 3]


def test_operators_only(call, people, judge):
    for who, code in ((None, 401), (people.user, 403), (Principal("ci", 9, "operator"), 403), (Principal("agent", 1), 403)):
        assert call(who).get("/ops/drift").status_code == code


# --- 기준 -------------------------------------------------------------------

def told(**change):
    return {"model_version": MODEL, "data_hash": DATA, "answers": {"use": 3, "unclear": 33, "irrelevant": 19, "unsure": 11}} | change


def test_gate_report_becomes_the_base(db, judge):
    with db.tx() as t:
        drift.save_base(t, 5, told())
        got = drift._base(t, 5)
        assert [got[k] for k in ("use", "unclear", "irrelevant", "unsure")] == [3, 33, 19, 11]
        answers = told()["answers"]
        for wrong in ({}, told(answers=None), told(answers="x"), told(answers={"use": 1}), told(answers=dict.fromkeys(answers, 0)), told(answers=answers | {"use": -1}),
                      told(answers=answers | {"use": True}), told(answers=answers | {"unsure": 34}), told(model_version=None), told(data_hash=None)):
            drift.save_base(t, 5, wrong)
            assert t.scalar("SELECT COUNT(*) FROM judge_answer_base") == 0  # 다시 잰 판에 앞의 기준이 남지 않는다


@pytest.fixture
def gate():
    """judge/evaluate.py. 서비스와 따로 도는 코드라 파일로 읽는다"""
    folder = str(drift.HERE.parents[4] / "judge")
    sys.path.insert(0, folder)
    try:
        yield importlib.import_module("evaluate")
    finally:
        sys.path.remove(folder)


@pytest.mark.parametrize("confidence, answer, unsure", [
    (0.2, "irrelevant", 0), (0.2001, "unclear", 0), (0.4, "unclear", 0), (0.4001, "unclear", 1), (0.5999, "unclear", 1),
    (0.6, "unclear", 0), (0.7999, "unclear", 0), (0.8, "use", 0), (0, "irrelevant", 0), (1, "use", 0)])
def test_the_base_and_recent_answers_share_one_boundary(db, judge, gate, confidence, answer, unsure):
    """경계의 값이 기준과 요즘에서 다른 칸에 들면 모델이 그대로여도 PSI 가 오른다."""
    base = gate.answers([[confidence]])
    with db.tx() as t:
        drift.add(t, 5, "목적", ["후보"], [confidence])
        recent, box = t.one("SELECT * FROM judge_answer_day"), t.all("SELECT bin_no, answer_count FROM judge_score_day")
    want = {"use": 0, "unclear": 0, "irrelevant": 0} | {answer: 1, "unsure": unsure}
    assert {i: n for i, n in enumerate(base.pop("bins")) if n} == {b["bin_no"]: b["answer_count"] for b in box} and len(box) == 1  # 분포 곡선의 칸도
    assert base == want and {k: recent[f"{k}_count"] for k in want} == want


@pytest.mark.parametrize("change", [{"model_version": "m2"}, {"data_hash": "d2"}])
def test_a_base_of_another_model_is_not_used(db, judge, look, monkeypatch, change):
    """다시 학습한 모델의 분포는 현행 모델의 기준이 아니다."""
    ask(use=100)
    assert look()["state"] == "danger"
    with db.tx() as t:
        drift.save_base(t, 5, told(**change))
    monkeypatch.setattr(drift, "measured_bases", lambda: [{"model_version": MODEL, "data_hash": DATA, **change, "use": 1, "unclear": 1, "irrelevant": 1, "unsure": 0}])
    got = look()
    assert (got["state"], got["why_unknown"], got["psi"], got["base"], got["unsure"]["train"]) == ("unknown", "no_base", None, None, None)
    assert all(s["train"] is None for s in got["shares"]) and all(d["psi"] is None for d in got["daily"])


def test_a_base_measured_apart_with_the_same_model_is_used(db, judge, look, monkeypatch):
    with db.tx() as t:
        t.run("DELETE FROM judge_answer_base")
    monkeypatch.setattr(drift, "measured_bases", lambda: [{"model_version": MODEL, "data_hash": DATA, "use": 30, "unclear": 40, "irrelevant": 30, "unsure": 20}])
    ask(30, 40, 30)
    got = look()
    assert (got["state"], got["base"]) == ("normal", {"source": drift.MEASURED, "answers": 100})


def test_kept_bases_name_their_model():
    for one in drift.measured_bases():
        assert set(one) == {"model_version", "data_hash", "use", "unclear", "irrelevant", "unsure", "bins"} and len(one["data_hash"]) == 64


@pytest.mark.parametrize("change", [{"model_version": "m2"}, {"data_hash": "d2"}])
def test_words_of_another_model_are_not_used(judge, look, monkeypatch, change):
    listed = {"model_version": MODEL, "data_hash": DATA, "words": {drift.word_key("use")}, "rate": 0.04}
    monkeypatch.setattr(drift, "word_list", lambda: listed | change)
    ask(use=3)
    assert look()["new_words"] == {"train": None, "recent": None}
    monkeypatch.setattr(drift, "word_list", lambda: listed)
    ask(use=3)
    assert look()["new_words"] == {"train": 0.04, "recent": 0.0}


@pytest.fixture(scope="module")
def made():
    spec = importlib.util.spec_from_file_location("drift_words", drift.HERE.parents[4] / "scripts/drift_words.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_word_list_keeps_only_hashes(made):
    pairs = [{"repo": f"me/p{i}", "candidate": f"common tool{i} https://github.com/x/secret"} for i in range(200)]
    got, apart = made.build(pairs), sum(map(made.apart, pairs))
    assert 0 < apart < 200 and len(got["words"]) == 201 - apart  # common 하나와, 떼어 두지 않은 tool. 주소는 낱말이 아니다
    assert got["rate"] == 0.5  # 떼어 둔 이름마다 common 은 알고 tool 은 모름
    assert drift.word_key("common") in got["words"] and not any("common" in w or "tool" in w for w in got["words"])
    with pytest.raises(SystemExit):
        made.build([])
    raw = "\n".join(json.dumps(p) for p in pairs).encode()
    card = {"pairs_sha": hashlib.sha256(raw).hexdigest(), "model_version": MODEL, "data_hash": DATA}
    assert drift._same(made.of_model(raw, card), (MODEL, DATA))
    with pytest.raises(SystemExit):  # 다른 모델이 배운 자료
        made.of_model(raw + b"\n", card)


def test_the_same_names_give_the_same_new_word_rate(judge, look, monkeypatch, made):
    """학습 때의 비율을 잰 그 이름들을 그대로 다시 물으면 요즘 비율도 같다."""
    pairs = [{"repo": f"me/p{i}", "candidate": f"common tool{i % 150} part{i % 7}"} for i in range(300)]
    listed = made.build(pairs)
    monkeypatch.setattr(drift, "word_list", lambda: {"model_version": MODEL, "data_hash": DATA, **listed, "words": frozenset(listed["words"])})
    judge_client.rank("목적", [{"name": p["candidate"]} for p in pairs if made.apart(p)])
    got = look()["new_words"]
    assert 0 < got["train"] < 1 and got["recent"] == got["train"]


# --- 커밋한 현행 0.1.7 의 기준 ----------------------------------------------

LIVE = ("21212426cee7", "7daac9f55787334e1cbb263b11c837ee19b4d149ef3f4694b0ce480a0aa9041d")  # deploy/judge_releases.md 의 R4


def test_the_live_model_has_a_base_and_words(db, judge, look):
    """게이트 보고에 답의 수가 없던 0.1.7 도 화면이 상태를 낸다."""
    base = next(b for b in drift.measured_bases() if (b["model_version"], b["data_hash"]) == LIVE)
    answers = sum(base[a] for a in drift.ANSWERS)
    assert answers == 38094 and base["unsure"] <= base["unclear"]  # MANIFEST.json 의 가르친 줄 전부
    with db.tx() as t:
        t.run("DELETE FROM judge_answer_base")
        t.run("UPDATE release_record SET model_version = %s, data_hash = %s WHERE engine_version_id = 5", *LIVE)
    ask(6, 92, 2)
    got = look()
    assert (got["state"], got["why_unknown"], got["base"]) == ("normal", None, {"source": drift.MEASURED, "answers": 38094})
    assert [s["train"] for s in got["shares"]] == [round(base[a] / answers, 4) for a in drift.ANSWERS]
    ask(use=100)
    assert look()["state"] == "danger"


def test_the_committed_word_list_is_of_the_live_model(monkeypatch):
    drift.word_list.cache_clear()
    told = drift.word_list()
    assert drift._same(told, LIVE) and 0 <= told["rate"] < 1 and all(len(w) == 12 for w in told["words"])
