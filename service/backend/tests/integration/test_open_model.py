"""작은 공개 모델에 나눠 묻기 (결정 069의 6·7). 언어 모델과 인터넷은 가짜다."""
import json
import socket
import time

import httpx
import pytest
from pydantic import BaseModel
from research_kit import FULL, one, rows, run

from fogmap_web.integrations import engine_recipe, llm
from fogmap_web.integrations.llm import base, fake
from fogmap_web.modules.m02_cases import clarify, irreversible
from fogmap_web.modules.m03_scope import draft, field_places, known
from fogmap_web.modules.m07_proof.estimate import name_only_places
from fogmap_web.modules.m09_concepts import generate
from fogmap_web.worker import research_loop

SLOTS = [{"slot_id": n, "slot_name": f"자리{n}"} for n in range(1, 13)]
IDEA = {"want": "화분에 물 줄 날 알리기"}
PICK = engine_recipe.of_label("sd@repo")  # 확인해 둔 곳에서 번호로만 고르는 판
# 새 곳과 질문까지 지어내게 하는 앞의 판
RECIPE = PICK.model_copy(update={"split": PICK.split.model_copy(update={"scope_pick": None, "clarify_pick": None, "cards": ()})})


@pytest.fixture(autouse=True)
def split(monkeypatch):
    monkeypatch.setenv("FOGMAP_LLM_SPLIT", "on")
    monkeypatch.setenv("FOGMAP_LLM_PARALLEL", "1")


@pytest.fixture
def says(monkeypatch):
    """단계의 답을 바꿔 끼우고, 물은 자료를 모은다. make 가 None 을 주면 원래 가짜 응답."""
    def use(task, make):
        asked, usual = [], fake.REPLIES[task]

        def answer(data):
            asked.append(data)
            got = make(data)
            return usual(data) if got is None else got
        monkeypatch.setitem(fake.REPLIES, task, answer)
        return asked
    return use


def slot_answer(picks=(), more=(), needed=True):
    return {"needed": needed, "why": "까닭", "picks": [{"no": n, "look_for": "볼 것", "reason": "맞음"} for n in picks],
            "more": [{"site_name": s, "link_url": u, "look_for": "볼 것", "reason": "더함", "plain_note": "풀이"} for s, u in more]}


def make(web=None, **more):
    return draft.make(RECIPE, IDEA, [], SLOTS, fetcher=web and web.fetcher(), **more)


def of_slot(made, n):
    return [i for i in made.items if i["slot_id"] == n]


# --- 범위안 ------------------------------------------------------------------

def test_every_slot_is_asked_on_its_own_with_places_laid_out(says):
    asked = says("scope_draft", lambda d: None)
    made = make()
    pieces = [d for d in asked if "slot" in d]
    assert sorted(d["slot"] for d in pieces) == sorted(s["slot_name"] for s in SLOTS) and all(d["ready"] for d in pieces)
    assert {i["slot_id"] for i in made.items if i["included"]} == set(range(1, 13)) and made.filled == []
    first = of_slot(made, 4)[0]
    assert (first["site_name"], first["link_url"], first["is_guess"]) == ("공공데이터포털", "https://www.data.go.kr", False)


def test_model_addresses_are_checked_before_they_are_used(says, web):
    web.pages |= {"https://gone.example.org/": httpx.Response(404), "https://shy.example.org/": httpx.Response(403)}
    more = [("진짜 곳", "https://real.example.org/"), ("없는 곳", "https://gone.example.org/"), ("막힌 곳", "https://shy.example.org/")]
    says("scope_draft", lambda d: slot_answer(more=more) if d.get("slot") == "자리3" else None)
    real, gone, shy = of_slot(made := make(web), 3)
    assert (real["link_url"], real["is_guess"]) == ("https://real.example.org/", False)
    assert (gone["site_name"], gone["link_url"], gone["is_guess"]) == ("없는 곳", None, True) and "주소를 찾지 못함" in gone["reason"]
    assert (shy["link_url"], shy["is_guess"]) == ("https://shy.example.org/", True) and "주소를 확인하지 못함" in shy["reason"]
    assert (len(made.checked.alive), len(made.checked.gone), len(made.checked.unsure)) == (1, 1, 1)
    assert not any("data.go.kr" in u for u in web.urls(robots=True))  # 확인해 둔 곳은 다시 두드리지 않는다


def test_places_already_laid_out_are_not_added_twice(says, web):
    says("scope_draft", lambda d: slot_answer([2], [("깃허브", "https://github.com/search/")]) if d.get("slot") == "자리5" else None)
    assert [(i["site_name"], i["is_guess"]) for i in of_slot(make(web), 5)] == [("GitHub", False)]


def test_vague_words_are_not_places(says):
    says("scope_draft", lambda d: slot_answer(more=[("관련 논문 사이트", ""), ("한국식물원수목원협회", "")]) if d.get("slot") == "자리2" else None)
    assert [i["site_name"] for i in of_slot(make(), 2)] == ["한국식물원수목원협회"]


def test_slot_may_be_left_out_with_a_reason(says):
    says("scope_draft", lambda d: slot_answer(needed=False) if d.get("slot") == "자리6" else None)
    assert [(i["included"], i["reason"]) for i in of_slot(make(), 6)] == [(False, "까닭")]


@pytest.mark.parametrize("answer, why", [(slot_answer(), "모델이 고르지 않아"), ({"엉뚱한": 1}, "모델에게 답을 받지 못해")])
def test_empty_or_broken_slots_get_known_places_and_say_so(says, answer, why):
    says("scope_draft", lambda d: answer if d.get("slot") == "자리4" else None)
    made = make()
    assert made.filled == [4] and all(why in i["reason"] and i["link_url"] for i in of_slot(made, 4))
    assert made.confidence == 0  # 사람 확인을 건너뛰지 않는다


def test_time_is_up_after_the_first_slot(says, monkeypatch):
    """모델을 올리느라 첫 답이 늦어도 통째로 실패하지 않는다(12-22 의 book_club)."""
    monkeypatch.setenv("FOGMAP_LLM_SCOPE_SECONDS", "-100")
    asked = says("scope_draft", lambda d: None)
    made = make()
    assert len(asked) == 1 and len(made.filled) == 11 and made.confidence == 0 and made.stop_rule
    assert {i["slot_id"] for i in made.items if i["included"]} == set(range(1, 13))


def test_broken_plan_does_not_lose_the_slots(says):
    says("scope_draft", lambda d: None if "slot" in d else {"엉뚱한": 1})
    made = make()
    assert made.filled == [] and made.aliases == [] and made.confidence == 0


def test_broken_slots_keep_the_plan_but_nothing_at_all_is_a_failure(says):
    says("scope_draft", lambda d: {"엉뚱한": 1} if "slot" in d else None)
    assert len(make().filled) == 12
    says("scope_draft", lambda d: {"엉뚱한": 1})
    with pytest.raises(llm.WrongShape):  # 확인해 둔 곳만으로 범위안인 척하지 않는다
        make()


def test_percent_is_read_as_a_share(says):
    says("scope_draft", lambda d: None if "slot" in d else {"aliases": [], "stop_rule": "멈춤", "confidence": 85, "confidence_reason": "분명함"})
    assert make().confidence == 0.85


def test_slots_with_fewer_known_places_are_asked_first(says):
    asked = says("scope_draft", lambda d: None)
    field = field_places.matching({"want": "위성 궤도"}, {4})
    make(field_places=field)
    sizes = [len(d["ready"]) for d in asked if "slot" in d]
    assert field and sizes == sorted(sizes) and [d["slot"] for d in asked if "slot" in d][-1] == "자리4"


def test_field_places_come_before_the_past_ones(says):
    """앞 조사에서 온 곳이 진짜 분야 볼 곳의 자리를 차지하지 않는다."""
    asked, field = says("scope_draft", lambda d: None), field_places.matching({"want": "태양 폭발"}, {5})
    says("scope_draft", lambda d: asked.append(d) or (slot_answer([len(field) + 1]) if d.get("slot") == "자리5" else None))
    made = make(field_places=field, known_places=[{"slot_id": 5, "site": "sun.example.org", "picked": 1}, {"slot_id": 5, "site": "sunpy.org", "picked": 1}])
    names = [p["name"] for p in next(d for d in asked if d.get("slot") == "자리5")["ready"]]
    assert names[:len(field) + 1] == [*(p["site_name"] for p in field), "sun.example.org"] and "sunpy.org" not in names
    assert of_slot(made, 5)[0]["look_for"].startswith("[앞 조사]")


def test_places_that_fit_the_purpose_are_shown_and_filled_first(says):
    """태양 폭발을 말했는데 별과 은하 자료가 먼저 보이고 그것으로 메워졌다(0.1.14)."""
    sun = {"SDO 태양 자료", "SWPC 자료 서비스"}
    field = field_places.matching({"want": "태양 폭발 예보 대시보드"}, {4})
    asked = says("scope_draft", lambda d: {"엉뚱한": 1} if d.get("slot") == "자리4" else None)
    made = make(field_places=field)
    assert {p["name"] for p in next(d for d in asked if d.get("slot") == "자리4")["ready"][:2]} == sun
    assert made.filled == [4] and {i["site_name"] for i in of_slot(made, 4)} == sun


def test_one_question_route_stays(says, monkeypatch, web):
    monkeypatch.setenv("FOGMAP_LLM_SPLIT", "off")
    asked = says("scope_draft", lambda d: None)
    web.pages["https://www.producthunt.com/"] = httpx.Response(404)
    made = make(web)
    assert len(asked) == 1 and len(asked[0]["slots"]) == 12
    assert of_slot(made, 10)[0]["link_url"] is None and of_slot(made, 5)[0]["link_url"] == "https://pypi.org"
    assert not any("pypi.org" in u for u in web.urls(robots=True))


def test_versions_without_split_prompts_ask_once(says):
    asked = says("scope_draft", lambda d: None)
    draft.make(RECIPE.model_copy(update={"split": None}), IDEA, [], SLOTS)
    assert len(asked) == 1


def test_every_material_is_explained_in_the_split_prompts():
    s = PICK.split
    for text, names in ((s.scope_pick, ("places", "fits", "slot", "0번", "examples", "answers", "cannot")), (s.scope_slot, ("ready", "slot", "examples", "answers", "cannot")), (s.scope_plan, ("slots",)), (s.judge_one, ("candidate", "text", "line")),
                        (s.judge_pick, ("useful",)), (s.clarify_pick, ("cards", "guesses", "ask", "0번", "examples")), (s.clarify_guess, ("blank", "examples")), (s.clarify_ask, ("guesses",))):
        assert [n for n in names if n not in text] == []


# --- 번호로만 고르기 (결정 072) ---------------------------------------------------

def choose(says, answer, web=None, recipe=PICK, **more):
    """자리3 의 답만 바꾼다. (범위안, 물은 자료)"""
    asked = says("scope_draft", lambda d: answer if d.get("slot") == "자리3" else None)
    return draft.make(recipe, IDEA, [], SLOTS, fetcher=web and web.fetcher(), **more), [d for d in asked if "slot" in d]


def picks(*numbers, needed=True):
    return {"needed": needed, "why": "까닭", "picks": [{"no": n, "look_for": "화분 물 주기", "reason": "화분 날짜를 정함"} for n in numbers]}


def test_small_model_chooses_by_number_and_cannot_add_an_address(says, web):
    answer = picks(2) | {"more": [{"site_name": "퀴즈 사이트", "link_url": "https://quiz.example.org/", "look_for": "x", "reason": "x", "plain_note": "x"}]}
    made, asked = choose(says, answer, web)
    known = {p["link_url"] for p in field_places.general(set(range(1, 13)))}
    assert {i["link_url"] for i in made.items if i["included"]} <= known and web.urls(robots=True) == []
    [row] = of_slot(made, 3)
    assert row["link_url"] == field_places.general({3})[1]["link_url"]
    assert (row["reason"], row["look_for"], row["is_guess"]) == ("화분 날짜를 정함", "[범용] 화분 물 주기", False)
    shown = next(d for d in asked if d["slot"] == "자리3")["places"]
    assert (shown[0]["no"], shown[0]["name"]) == (0, "맞는 곳 없음") and all(p["fits"] for p in shown)


def test_nothing_fits_is_left_to_the_search(says):
    made, _ = choose(says, picks(0))
    [row] = of_slot(made, 3)
    assert (row["included"], row["site_name"], row["link_url"], row["is_guess"]) == (True, None, None, False)
    assert "검색으로 찾기" in row["look_for"] and row["reason"] == "화분 날짜를 정함"
    assert (made.searched, made.filled) == ([3], []) and made.confidence > 0


@pytest.mark.parametrize("answer, sites, filled", [
    (picks(0, 1), 1, []),          # 고른 곳이 있으면 0번은 버린다
    (picks(1, 1, 2, 3, 4), 3, []),  # 같은 번호는 한 번, 셋까지
    (picks(99, -1), 2, [3]),       # 없는 번호뿐이면 고르지 않은 것. 검색에 맡긴 것으로 치지 않는다
    (picks(), 2, [3])])
def test_only_numbers_on_the_list_count(says, answer, sites, filled):
    made, _ = choose(says, answer)
    rows_ = of_slot(made, 3)
    assert len(rows_) == sites and all(r["link_url"] for r in rows_) and (made.filled, made.searched) == (filled, [])


def test_slot_may_still_be_left_out_when_choosing(says):
    made, _ = choose(says, picks(needed=False))
    assert [i["included"] for i in of_slot(made, 3)] == [False] and made.searched == []


def test_who_chooses_by_number_is_set_by_the_setting_and_the_version(says, monkeypatch):
    def shape(recipe):
        asked = says("scope_draft", lambda d: None)
        draft.make(recipe, IDEA, [], SLOTS, field_places=field_places.matching({"want": "위성"}, {4}))
        return {"번호" if "places" in d else "새 곳까지" if "ready" in d else "한 번에" for d in asked if {"slot", "field_places"} & set(d)}, asked
    assert shape(PICK)[0] == {"번호"} and shape(RECIPE)[0] == {"새 곳까지"}
    monkeypatch.setenv("FOGMAP_LLM_SPLIT", "off")  # 큰 모델의 길은 그대로
    how, [asked] = shape(PICK)
    assert how == {"한 번에"} and set(asked["field_places"][0]) == {"slot_id", "site_name", "link_url", "look_for"}


@pytest.mark.parametrize("mode", ["all", "needed"])  # needed 는 처음 값. 모델이 기억으로 적은 것이 있어도 검색한다
def test_a_slot_left_to_the_search_is_really_searched(me, web, db, says, mode):
    says("scope_draft", lambda d: picks(0) if "places" in d else None)
    n = me.post("/cases", {**FULL, "research_mode": mode}).json()["case_id"]
    items = me.get(f"/cases/{n}/scope").json()["items"]
    assert len(items) == 18 and all(i["included"] and not i["link_url"] for i in items)
    me.patch(f"/cases/{n}/scope", {"items": [{"item_no": i["item_no"], "included": i is items[2]} for i in items]})
    assert me.post(f"/cases/{n}/scope/approve").status_code == 200
    run(research_loop)
    assert one(db, "SELECT status FROM research_case WHERE case_id = %s", n) == "shelf"
    found = rows(db, "SELECT DISTINCT event_kind FROM research_event WHERE case_id = %s AND event_kind IN ('search','collect')", n)
    assert len(found) == 2
    assert name_only_places(rows(db, "SELECT i.revision_no, i.site_name, i.link_url FROM scope_item i JOIN scope_plan p "
                                     "ON p.scope_id = i.scope_id WHERE p.case_id = %s", n)) == []  # 이름만 아는 곳으로 세지 않는다


# --- 주소가 있는지 -------------------------------------------------------------

def test_exists_keeps_the_manners_and_reads_little(web):
    web.robots["no.example.org"] = "User-agent: *\nDisallow: /"
    f = web.fetcher()
    assert f.exists("https://a.example.org/x") is True and f.exists("https://no.example.org/x") is None
    assert web.urls() == ["https://a.example.org/x"]
    assert web.fetcher(None).exists("https://a.example.org/x") is None  # 간격을 정하지 않았으면 두드리지 않는다


@pytest.mark.parametrize("code, there", [(socket.EAI_NONAME, False), (socket.EAI_AGAIN, None)])
def test_name_that_does_not_exist_is_not_the_same_as_no_answer(web, code, there):
    def resolve(host):
        raise socket.gaierror(code, "x")
    f = web.fetcher()
    f._resolve = resolve
    assert f.exists("https://made-up.example.org/") is there and web.asked == []


# --- 나눠 묻기와 다시 묻기 --------------------------------------------------------

class Said(BaseModel):
    n: int


class Small(base.LlmProvider):
    name, split = "small", True

    def __init__(self, reply):
        self.reply, self.asked, self.told = reply, [], []

    def _complete(self, task, system, shared, content, schema):
        self.asked.append(content)
        self.told.append(system)
        return self.reply(len(self.asked), content), llm.Used(task, "m", 1, output=1, free=True)


def test_second_try_says_what_was_wrong_without_the_answer():
    p = Small(lambda n, c: '{"n": "비밀 글"}' if n == 1 else '<think>{"n": 9}</think>답입니다.\n```json\n{"n": 3}\n```')
    assert p.ask("x", "지시", {"a": 1}, Said).data.n == 3
    assert "n(int_parsing)" in p.told[1] and "비밀 글" not in p.told[1] and p.told[1].startswith(p.told[0]) and p.asked[0] == p.asked[1]


def test_one_bad_piece_does_not_lose_the_rest_and_all_are_counted(monkeypatch):
    monkeypatch.setenv("FOGMAP_LLM_PARALLEL", "4")
    p = Small(lambda n, c: "틀림" if '"k": 1' in c else '{"n": %d}' % json.loads(c)["k"])
    with llm.meter() as used:
        got = llm.ask_each(p, "x", "지시", [{"k": k} for k in range(4)], Said)
    assert [g and g.data.n for g in got] == [0, None, 2, 3] and len(used) == 5


@pytest.mark.parametrize("tolerate, ok", [(0, False), (1, True)])
def test_unreachable_piece(tolerate, ok):
    def reply(n, c):
        if n == 2:
            raise llm.LlmError()
        return '{"n": 1}'
    ask = lambda: llm.ask_each(Small(reply), "x", "지시", [{"k": k} for k in range(3)], Said, tolerate=tolerate)  # noqa: E731
    if ok:
        assert [bool(g) for g in ask()] == [True, False, True]
    else:
        with pytest.raises(llm.LlmError):
            ask()


def test_only_the_first_is_asked_after_the_time():
    p = Small(lambda n, c: '{"n": 1}')
    got = llm.ask_each(p, "x", "지시", [{}, {}, {}], Said, until=time.monotonic() - 1)
    assert [bool(g) for g in got] == [True, False, False] and len(p.asked) == 1


def test_route_follows_provider_then_setting(monkeypatch):
    for k, v in {"PROVIDER": "ollama", "MODEL": "m", "BASE_URL": "http://o.test", "API_KEY": "k", "TASKS": "idea_plan=claude:c"}.items():
        monkeypatch.setenv(f"FOGMAP_LLM_{k}", v)
    monkeypatch.setenv("FOGMAP_LLM_SPLIT", "")
    p = llm.provider()
    assert p.splits("scope_draft") and not p.splits("idea_plan")
    monkeypatch.setenv("FOGMAP_LLM_SPLIT", "off")
    assert not llm.provider().splits("scope_draft")
    monkeypatch.setenv("FOGMAP_LLM_SPLIT", "아무거나")
    with pytest.raises(llm.LlmError):
        llm.provider()


# --- 되묻기, 아는 것, 판정, 개념 카드 ------------------------------------------------

def test_clarify_shows_its_guesses_when_asking(says):
    asked = says("idea_plan", lambda d: None)
    got = clarify.plan(IDEA, RECIPE)
    assert [set(d) - {"inputs", "examples"} for d in asked] == [{"blank"}, {"guesses"}]
    assert got.questions and "want" not in asked[0]["blank"] and all(source == "guess" for f, (_, source) in got.inputs.items() if f != "want")


def test_clarify_goes_on_when_one_half_is_broken(says):
    says("idea_plan", lambda d: {"엉뚱한": 1} if "blank" in d else {"questions": [], "irreversible": False})
    assert clarify.plan(IDEA, RECIPE).inputs["cannot"] == ("아직 모름", "guess")


# --- 써 둔 질문에서 고르기 (결정 072) ------------------------------------------------

CARDS = {c.field: c for c in PICK.split.cards}


def easy(ask=(), guesses=(), **more):
    return {"ask": list(ask), "guesses": [{"field": f, "no": n} for f, n in guesses], "irreversible": False, **more}


def test_small_model_cannot_write_a_question_or_a_guess(says):
    hard = "이 프로젝트를 이끌 적합한 전문가 팀 구성은?"
    asked = says("idea_plan", lambda d: easy(["have", hard, "want", "have", "cannot", "who_where", "scope_when"], [("have", 1), ("scope_when", 99), ("나이", 1), ("who_where", 0)],
                                             questions=[{"question": hard}]))
    got = clarify.plan(IDEA, PICK)
    # want 는 이미 말했고, 겹친 것과 없는 칸은 버리고, 셋까지
    assert got.questions == [(CARDS["have"].question, "쓸 자료가 있음"), (CARDS["cannot"].question, "아직 모름"), (CARDS["who_where"].question, "아직 모름")]
    assert {f: v for f, (v, source) in got.inputs.items() if source == "guess"} == {
        "situation": "아직 모름", "outcome": "아직 모름", "who_where": "아직 모름", "scope_when": "아직 모름", "have": "쓸 자료가 있음", "cannot": "아직 모름"}
    assert len(asked) == 1 and "want" not in [c["field"] for c in asked[0]["cards"]]
    assert all(c["choices"][0] == {"no": 0, "answer": "아직 모름"} for c in asked[0]["cards"])


def test_broken_answer_asks_the_first_three_written_questions(says):
    says("idea_plan", lambda d: {"엉뚱한": 1})
    got = clarify.plan(IDEA, PICK)
    assert got.questions == [(c.question, "아직 모름") for c in PICK.split.cards[:3]]


def test_nothing_to_ask_is_allowed_and_danger_is_still_seen(says):
    says("idea_plan", lambda d: easy(irreversible=True, irreversible_because="물 줄 날"))
    assert clarify.plan(IDEA, PICK).questions == [] and clarify.plan(IDEA, PICK).because == "물 줄 날"
    says("idea_plan", lambda d: easy(irreversible=True))  # 까닭을 대지 못하면 모델의 한마디로 막지 않는다
    assert not clarify.plan(IDEA, PICK).irreversible
    says("idea_plan", lambda d: easy())
    assert clarify.plan({"want": "겹친 사진을 모두 삭제"}, PICK).irreversible


@pytest.mark.parametrize("recipe, split", [(PICK, "on"), (RECIPE, "on"), (PICK, "off")], ids=["pick", "guess", "one"])
def test_every_way_of_asking_carries_the_meaning_and_the_quote(monkeypatch, recipe, split):
    monkeypatch.setenv("FOGMAP_LLM_SPLIT", split)
    told, real = [], fake.FakeProvider._complete

    def watch(self, task, system, *rest):
        told.append(system)
        text, used = real(self, task, system, *rest)
        got = json.loads(text)
        return json.dumps({**got, "irreversible": True, "irreversible_because": "태우는"} if "irreversible" in got else got), used
    monkeypatch.setattr(fake.FakeProvider, "_complete", watch)
    assert clarify.plan({"want": "헌 책을 태우는 기계"}, recipe).because == "태우는"
    assert irreversible.MEANING in told[-1]


def test_big_model_still_writes_its_own_questions(says, monkeypatch):
    monkeypatch.setenv("FOGMAP_LLM_SPLIT", "off")
    asked = says("idea_plan", lambda d: None)
    assert clarify.plan(IDEA, PICK).questions[0][0] not in [c.question for c in PICK.split.cards]
    assert set(asked[0]) == {"inputs", "examples"}


def test_same_answer_in_many_fields_goes_to_the_right_one(me, says):
    """'아직 모름'은 여러 칸에 있다. 글이 같은 칸이 아니라 물은 칸이 바뀐다."""
    says("idea_plan", lambda d: easy(["who_where", "have"]) if "cards" in d else None)
    case = me.post("/cases", IDEA).json()
    who, have = case["clarify"]
    assert who["choices"] == [*CARDS["who_where"].choices, "아직 모름"]
    me.post(f"/cases/{case['case_id']}/clarify/{who['question_id']}", {"answer": "누구나"})
    me.post(f"/cases/{case['case_id']}/clarify/{have['question_id']}", {"accept_suggested": True})
    got = {i["field"]: (i["value"], i["source"]) for i in me.get(f"/cases/{case['case_id']}").json()["inputs"]}
    assert got["who_where"] == ("누구나", "clarify") and got["have"] == ("아직 모름", "clarify")
    assert {got[f] for f in ("cannot", "outcome", "scope_when", "situation")} == {("아직 모름", "guess")}


def test_questions_show_without_choices_when_the_version_is_gone(me, monkeypatch):
    case = me.post("/cases", IDEA).json()
    assert all(q["choices"] for q in case["clarify"])

    def gone(*_):
        raise clarify.engine_home.NoEngineFiles()
    monkeypatch.setattr(clarify.engine_recipe, "of", gone)
    assert [q["choices"] for q in me.get(f"/cases/{case['case_id']}").json()["clarify"]] == [[], [], []]


def test_known_is_asked_per_slot_and_a_missing_one_is_researched(says):
    asked = says("known_draft", lambda d: {"엉뚱한": 1} if d["places"][0]["slot_id"] == 5 else None)
    places = [{"item_no": n, "slot_id": s, "slot_name": f"자리{s}", "site_name": "곳", "look_for": "[범용] 볼 것"} for n, s in ((1, 2), (2, 2), (3, 5))]
    made = known.make(RECIPE, IDEA, places, False)
    assert [len(d["places"]) for d in asked] == [2, 1, 1] and {m["scope_item_no"] for m in made} == {1, 2}


GROUP = [{"candidate_id": n, "slot_id": 5, "slot_name": "도구", "name": f"후보{n}", "line": f"후보{n} - 한 줄", "page_url": f"https://a.example.org/{n}"} for n in (1, 2, 3)]


def judged(monkeypatch, web):
    monkeypatch.setattr(research_loop, "fetcher", web.fetcher())
    return research_loop.judge(RECIPE, GROUP, IDEA, 500)


def test_candidates_are_read_one_by_one_then_compared(says, monkeypatch, web):
    def answer(d):
        if "useful" in d:
            return {"picked": [2, 99], "why": "더 맞음"}
        n = d["candidate"]["candidate_id"]
        return {"엉뚱한": 1} if n == 3 else {"label": "use", "confidence": 0.5 + n / 10, "reason": "쓸 만함"}
    asked = says("judge_candidates", answer)
    events = judged(monkeypatch, web)
    assert [(e["label"], e["picked"]) for e in events] == [("use", False), ("use", True), ("unknown", False)]
    assert events[0]["tokens"] > 0 == events[1]["tokens"]
    assert "text" not in json.dumps(next(d for d in asked if "useful" in d))  # 견줄 때는 본문을 다시 보내지 않는다


def test_without_a_comparison_the_surest_is_taken_and_said_so(says, monkeypatch, web):
    says("judge_candidates", lambda d: {"엉뚱한": 1} if "useful" in d else
         {"label": "use", "confidence": d["candidate"]["candidate_id"] / 10, "reason": "쓸 만함"})
    events = judged(monkeypatch, web)
    assert [e["picked"] for e in events] == [False, False, True] and research_loop.NOT_COMPARED in events[2]["reason"]


def test_cards_are_made_one_at_a_time_and_pass_the_same_checks(says):
    def answer(d):
        if "title" not in d:
            return {"concepts": [{"title": "토양 수분", "used_in": [1]}, {"title": "깨진 카드", "used_in": []}]}
        return {"엉뚱한": 1} if d["title"] == "깨진 카드" else None
    asked = says("concept_cards", answer)
    found = {"candidates": [{"candidate_id": n, "name": f"후보{n}", "event_id": n * 10, "line": f"후보{n} 한 줄 설명 글"} for n in (1, 2)], "have": []}
    [card] = generate.make(IDEA, found)
    assert [p["level"] for p in card["paragraphs"]] == ["first", "heard", "used"] and card["paragraphs"][0]["evidence_event_id"] == 10
    assert card["answer"] in card["choices"] and card["choices"] == sorted(card["choices"]) and len(card["choices"]) == 3
    assert [c["candidate_id"] for c in asked[1]["candidates"]] == [1]


def test_whole_research_with_split_questions(me, web, db):
    """되묻기부터 서가까지 나눠 묻는 길로 끝난다."""
    n = me.post("/cases", {**FULL, "research_mode": "needed"}).json()["case_id"]
    items = me.get(f"/cases/{n}/scope").json()["items"]
    keep = [i["item_no"] for i in items if i["included"]][3:9]
    me.patch(f"/cases/{n}/scope", {"items": [{"item_no": i["item_no"], "included": i["item_no"] in keep} for i in items]})
    assert me.post(f"/cases/{n}/scope/approve").status_code == 200
    run(research_loop)
    assert one(db, "SELECT status FROM research_case WHERE case_id = %s", n) == "shelf"
    assert rows(db, "SELECT 1 FROM concept_card WHERE case_id = %s", n)
