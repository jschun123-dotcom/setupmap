"""PC 에서 도는 조사의 프로젝트 종류(결정 110, 116, 이슈 #484): 낱말 규칙의 짐작이 범위 확인에 보이고, 고친 값이 기록에 남고, 묻는 횟수는 그대로다."""
import ast
import importlib.util
import json
import re
import sqlite3
from pathlib import Path

import pytest
from test_steps import GOOD, OK, PLAN, SCOPE, refused, submit
from test_toolbox import box, record

from fogmap import kinds, steps, view
from fogmap.check import check_events

ROOT = Path(__file__).resolve().parents[1]
M02 = ROOT / "service/backend/src/fogmap_web/modules/m02_cases"
LIBRARY = "날짜를 다루는 파이썬 라이브러리를 만들고 싶어요"
FIXED = "좋아요. 그런데 웹사이트로 만들 거예요"


def asked(quote):
    return {"step": "human", "result": "asked", "by": "human:사용자", "source": "대화", "quote": quote}


def scope(**plan):
    return {**SCOPE, "plan": {**PLAN, **plan}}


def begun(quote, *new):
    return submit([], [asked(quote), *new], "r", "ai:시험")[0]


def kind_of(events):
    return [e["plan"] for e in events if e["step"] == "scope"][-1].get("project_types")


def rules(path):
    """파일에 정한 것들 {이름: 코드}. 설명 글은 빼고 본다."""
    out = {}
    for node in ast.parse(path.read_text(encoding="utf-8")).body:
        if isinstance(node, (ast.Assign, ast.FunctionDef)):
            out[node.name if isinstance(node, ast.FunctionDef) else node.targets[0].id] = ast.dump(node)
    return out


def test_the_rule_is_the_same_as_the_web():
    spec = importlib.util.spec_from_file_location("web_kind_words", M02 / "kind_words.py")
    web = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(web)
    assert web.KIND_WORDS == kinds.KIND_WORDS and list(web.KIND_WORDS) == list(kinds.KIND_WORDS)      # 점수가 같으면 앞의 것
    assert rules(M02 / "kind_words.py") == {name: code for name, code in rules(ROOT / "fogmap/kinds.py").items() if name in rules(M02 / "kind_words.py")}
    assert {*kinds.KIND_WORDS, *kinds.MADE} == set(kinds.KINDS) and list(kinds.KINDS) == [*kinds.SAID_AS, *kinds.SAID_MADE]
    for text in (LIBRARY, "안드로이드 앱", "동네 웹사이트", "데스크톱 프로그램", "강화학습 실험", "기록을 모으는 파이프라인", "앱을 만드는 사이트", "저녁 고르기", ""):
        assert kinds.guess(text) == web.guess(text)


def test_the_keys_names_and_order_are_the_same_as_the_web():
    """열쇠는 웹이 받는 목록(project_type.Type)과, 이름과 차례는 웹의 DB 와 같다. 다르면 올린 기록과 화면의 말이 갈라진다."""
    listed = re.search(r"^Type = Literal\[(.+)\]$", (M02 / "project_type.py").read_text(encoding="utf-8"), re.M)[1]
    assert re.findall(r'"(\w+)"', listed) == list(kinds.KINDS)
    db = sqlite3.connect(":memory:")
    db.executescript("CREATE TABLE project_type (type_key TEXT, type_name TEXT, show_no INTEGER);")
    for p in sorted((ROOT / "service/db/migrations").glob("*.sql")):
        for made in re.findall(r"(?:INSERT INTO|UPDATE) project_type [^;]*;", p.read_text(encoding="utf-8")):
            db.execute(made)
    assert db.execute("SELECT type_key, type_name FROM project_type ORDER BY show_no").fetchall() == list(kinds.KINDS.items())


SENTENCES = json.loads((ROOT / "tests/fixtures/kind_sentences.json").read_text(encoding="utf-8"))


@pytest.mark.parametrize("part, kind", [(part, kind) for part in ("new", "keep") for kind in SENTENCES[part]])
def test_the_sentences_written_before_the_rule_are_guessed_right(part, kind):
    wrong = [text for text in SENTENCES[part][kind] if (kinds.guess(text) or "") != kind]
    assert SENTENCES[part][kind] and wrong == []


@pytest.mark.parametrize("said, kind", [("터미널에서 쓰는 변환 도구를 만들고 싶다", "cli"), ("Claude에 붙이는 스킬을 만들고 싶다", "plugin"),
                                        ("REST API 서버를 만들고 싶다", "server"), ("주피터 노트북으로 분석하고 싶다", "notebook")])
def test_a_new_kind_goes_from_the_words_to_the_map(tmp_path, said, kind):
    """짐작, 범위안과 함께 보이는 줄, 고침, 지도까지. 사람에게 묻는 일은 늘지 않는다."""
    tools = box(tmp_path)
    tools.start(said, "r")
    told = tools.add([SCOPE], "r")
    assert kind_of(of(tmp_path, "r")) == [kind] and f"범위안과 함께 보일 종류: {kinds.KINDS[kind]}({kind})" in told
    assert all(f"{name}({key})" in told for key, name in kinds.KINDS.items())
    tools.add([OK], "r")
    events = of(tmp_path, "r")
    assert steps.where(events).phase == "collect" and clean(events) and kinds.KINDS[kind] in view._plan(events)
    tools.start(LIBRARY, "r2")
    tools.add([SCOPE], "r2")
    answer = f"아니요, {kinds.KINDS[kind]}예요"
    tools.add([fix([kind]), {**OK, "quote": answer}], "r2")
    assert kinds.source(of(tmp_path, "r2")) == f"사람이 고친 값: {answer}" and kind_of(of(tmp_path, "r2")) == [kind]


def test_the_guess_is_written_by_the_tool_from_what_the_person_said():
    assert kind_of(begun(LIBRARY, SCOPE)) == ["library"]
    assert kind_of(begun(LIBRARY, scope(project_types=["mobile"]))) == ["library"]      # AI 의 생각은 쓰지 않는다
    assert kind_of(submit([], [scope(purpose="안드로이드 앱")], "r", "ai:시험")[0]) == ["mobile"]      # 사람의 말이 기록에 없으면 목적에서


def test_no_word_means_no_kind():
    events = begun("저녁 고르기", scope(project_types=["web"]))
    assert "project_types" not in events[-1]["plan"] and "짐작하지 못함" in steps.guide(events)


def test_the_guess_is_shown_with_the_scope(tmp_path):
    tools = box(tmp_path)
    tools.start(LIBRARY, "r")
    said = tools.add([SCOPE], "r")
    assert "범위안과 함께 보일 종류: 라이브러리(library)" in said and "따로 묻지 않는다" in said


def test_a_corrected_kind_stays_and_is_not_asked_again(tmp_path):
    """사람의 답 하나로 고친 종류와 확인이 함께 끝난다."""
    tools = box(tmp_path)
    tools.start(LIBRARY, "r")
    tools.add([SCOPE], "r")
    tools.add([{**scope(project_types=["web"]), "reason": FIXED}, {**OK, "quote": FIXED}], "r")
    events = steps.read_events(record(tmp_path))
    assert kind_of(events) == ["web"] and steps.where(events).phase == "collect"
    assert [e["result"] for e in events if e["step"] == "human"] == ["asked", "scope-ok"]
    assert check_events([(n, e, None) for n, e in enumerate(events, 1)]) == []


WEB = "프로젝트의 종류는 웹 서비스예요"
YES = {**OK, "quote": WEB}
UNSURE = {"step": "human", "result": "scope-unconfirmed", "source": "대화", "reason": "답한 쪽이 사람이 아니라 프로그램이라고 밝힘. 종류는 웹 서비스"}


def fix(types=("web",), reason="종류를 고침"):
    return {**scope(project_types=list(types)), "reason": reason}


def of(tmp_path, run):
    return steps.read_events(tmp_path / f"fogmap-runs/{run}/record.jsonl")


def clean(events):
    return check_events([(n, e, None) for n, e in enumerate(events, 1)]) == []


@pytest.mark.parametrize("confirm, mark", [(YES, f"사람이 고친 값: {WEB}"), (UNSURE, "사람이 고친 것이 아님")])
def test_a_new_record_after_the_answer_tells_what_was_dropped_and_keeps_the_correction(tmp_path, confirm, mark):
    """견줌의 3-star-new 가 보낸 차례: 첫 기록에 범위안, 답을 받고 새 기록, 고친 종류와 확인을 첫 범위안에 한 번에."""
    tools = box(tmp_path)
    tools.start(LIBRARY, "r")
    assert "알림" not in tools.add([SCOPE], "r")
    tools.start(LIBRARY, "r2")
    said = tools.add([scope(project_types=["web"]), confirm], "r2")
    assert "알림: 적은 종류 웹 서비스(web)" in said and "라이브러리(library)" in said and "다시 넣는다" in said
    assert kind_of(of(tmp_path, "r2")) == ["library"]
    assert "알림" not in tools.add([fix(), confirm], "r2")      # 알림이 시킨 대로
    events = of(tmp_path, "r2")
    assert kind_of(events) == ["web"] and mark in kinds.source(events) and steps.where(events).phase == "collect" and clean(events)


@pytest.mark.parametrize("wrote", [{}, {"project_types": ["mobile"]}])
def test_a_correction_already_written_is_carried_with_the_answer(tmp_path, wrote):
    tools = box(tmp_path)
    tools.start(LIBRARY, "r")
    tools.add([SCOPE], "r")
    tools.add([fix(), YES], "r")
    for before, now in (("r", "r2"), ("r2", "r3")):      # 이은 것도 다시 이어진다
        tools.start(LIBRARY, now)
        assert f"앞 조사 {before}에서 고쳐 준 종류" in tools.add([scope(**wrote), OK], now)
        events = of(tmp_path, now)
        assert [e["plan"]["project_types"] for e in events if e["step"] == "scope"] == [["library"], ["web"]]
        told = next(e for e in events if e["result"] == "scope-fix")
        assert (told["by"], told["quote"]) == ("human:사용자", WEB) and f"앞 조사 {before}" in told["source"]
        assert kinds.answer(events) == told and steps.where(events).phase == "collect" and clean(events)


@pytest.mark.parametrize("confirm", [UNSURE, OK, {**YES, "result": "scope-unconfirmed", "by": "ai:시험", "reason": WEB}])
def test_a_kind_the_ai_changed_itself_is_not_a_correction_and_is_not_carried(tmp_path, confirm):
    """까닭만 적은 것, 종류가 나오지 않는 "좋아요", 사람이 아닌 쪽이 적은 답은 사람의 고침이 아니다."""
    tools = box(tmp_path)
    tools.start(LIBRARY, "r")
    tools.add([SCOPE], "r")
    tools.add([fix(reason=f"사람이 '{WEB}'라고 함"), confirm], "r")
    events = of(tmp_path, "r")
    assert kind_of(events) == ["web"] and kinds.answer(events) is None and "사람이 고친 것이 아님" in steps.kind_line(events)
    tools.start(LIBRARY, "r2")
    assert "알림" not in tools.add([SCOPE], "r2") and kind_of(of(tmp_path, "r2")) == ["library"]


def test_an_answer_the_ai_wrote_into_a_record_by_hand_is_not_the_persons():
    """도구를 거치지 않고 쓴 기록에서도 답한 쪽이 사람이어야 한다."""
    events = submit(begun(LIBRARY, SCOPE), [fix(), YES], "r", "ai:시험")[0]
    assert kinds.answer(events) == events[-1]
    assert kinds.answer([*events[:-1], {**events[-1], "by": "ai:시험"}]) is None


@pytest.mark.parametrize("types, quote, right", [
    (["web"], WEB, True), (["web"], FIXED, True), (["web"], "아니요, 웹 서비스예요", True), (["web"], "아니에요. 웹이에요.", True),
    (["mobile"], "휴대전화 앱이에요", True), (["desktop"], "설치형이에요", True), (["library"], "라이브러리로 해 주세요", True), ([], "여섯 가운데 맞는 것이 없어요", True),
    (["web"], "웹 서비스가 아니라 휴대전화 앱이에요", False), (["mobile"], "웹 서비스가 아니라 휴대전화 앱이에요", False),
    (["web"], "웹 서비스는 아니에요", False), (["web"], "웹 말고 다른 거요", False), (["web"], "웹으로 하지 않을래요", False), (["web"], "웹 서비스인가요?", False),
    (["web"], "웹 서비스와 휴대전화 앱 둘 다요", False), (["web", "mobile"], "웹 서비스와 휴대전화 앱 둘 다요", False), (["web"], "웹 서비스예요. 라이브러리도 되고요", False),
    (["web"], "웹 서비스로 해 주세요", True), (["mobile"], "휴대전화 앱입니다", True), (["web"], "웹 서비스로 하겠습니다", True), (["web"], "좋아요. 종류는 웹 서비스예요. 그대로 진행해 주세요", True),
    *((["web"], q, True) for q in ("웹 서비스", "웹 서비스요", "웹 서비스로", "웹 서비스로요", "웹 서비스입니다.", "웹서비스")),
    (["mobile"], "휴대전화 앱으로", True), (["mobile"], "휴대전화 앱!", True), (["library"], "라이브러리", True), (["mobile"], "웹 서비스", False), (["web", "mobile"], "웹 서비스", False),
    *((["web"], q, False) for q in ("웹 서비스인가요", "웹 서비스인가", "웹 서비스일까요", "웹 서비스 맞나요", "웹 서비스죠", "웹 서비스지요", "웹 서비스입니까", "웹 서비스로 하나요", "웹 서비스로 할까요",
                                  "웹 서비스인지 알려 주세요", "웹 서비스예요. 맞나요", "혹시 웹 서비스예요", "is it a 웹 서비스", "웹 서비스, right", "should it be 웹 서비스예요", "is it a web service",
                                  "웹 서비스인 것 같아요", "웹 서비스일 수도 있어요", "웹 서비스라면 해 주세요", "웹 서비스면 좋겠어요", "웹 서비스?", "웹 서비스요?", "웹 서비스 휴대전화 앱", "웹 서비스 말고", "웹 서비스 같은 것", "웹 서비스가 아닙니다", "웹 서비스예요. 아니에요")),
    (["web"], "웹 서비스와 휴대전화 앱으로 해 주세요", False), (["web", "mobile"], "웹 서비스와 휴대전화 앱으로 해 주세요", False),
    ([], "여섯 중에 맞는 것이 없나요", False),
    ([], "고를 수 있는 것에 없어요", True), ([], kinds.told([]), True), ([], "고를 수 있는 것 중에 없습니다", True), ([], "고를 수 있는 것에 없나요", False), ([], "고를 수 있는 것에 없어요. 웹 서비스예요", False),
    ([], "열에 없어요", True), ([], "열 가지 중에 맞는 것이 없습니다", True), ([], "열어 봤는데 좋아요", False),
    (["cli"], "명령줄 프로그램으로 해 주세요", True), (["cli"], "CLI로 해 주세요", True), (["plugin"], "플러그인이에요", True), (["plugin"], "MCP 서버예요", True), (["plugin"], "크롬 확장 프로그램이에요", True),
    (["server"], "API 서버로 해 주세요", True), (["server"], "백엔드예요", True), (["notebook"], "주피터 노트북이에요", True), (["desktop"], "설치형 프로그램이에요", True),
    (["cli"], "CLI 도구", True), (["cli"], "CLI 도구예요", True), (["plugin"], "플러그인·MCP", True), (["plugin"], "플러그인·MCP로 해 주세요", True), (["plugin"], "끼우는 부품이에요", True), (["cli"], "플러그인·MCP예요", False),
    (["cli"], "명령줄 도구인가요", False), (["cli"], "명령줄 도구 말고요", False), (["server"], "MCP 서버예요", False), (["web"], "웹 서비스예요. API도 있어요", False), (["cli", "plugin"], "명령줄 도구와 플러그인이에요", False),
    (["web"], "좋아요", False), (["web"], "서비스가 잘 됐으면 해요", False), (["data"], "자료를 잘 찾아 주세요", False), (["mobile"], WEB, False),
    ([], "더 물을 것 없어요. 좋아요", False), ([], "웹 서비스가 아니에요", False), (["web"], "", False)])
def test_only_a_plain_answer_with_one_kind_is_a_correction(tmp_path, types, quote, right):
    """검토 2/2: 부정하는 말, 종류가 둘 이상인 말, 묻는 말(물음표가 없어도), 얼버무리는 말은 사람의 고침으로 굳히지 않고 다음 조사로 잇지 않는다. 다시 묻지도 않는다."""
    tools = box(tmp_path)
    tools.start("저녁 고르기 데이터베이스에서 옮겨 주는 것", "r")      # 짐작은 자료 처리
    tools.add([SCOPE], "r")
    tools.add([fix(types if types != ["data"] else ["data", "web"]), {**OK, "quote": quote or "네"}], "r")
    events = of(tmp_path, "r")
    assert (kinds.answer(events) is not None) is right and steps.where(events).phase == "collect"
    tools.start("저녁 고르기 데이터베이스에서 옮겨 주는 것", "r2")
    tools.add([SCOPE, OK], "r2")
    assert kind_of(of(tmp_path, "r2")) == (types if right else ["data"]) and steps.where(of(tmp_path, "r2")).phase == "collect"


def test_only_a_correction_for_the_same_words_is_carried(tmp_path):
    tools = box(tmp_path)
    tools.start(LIBRARY, "guess")
    tools.add([SCOPE], "guess")      # 짐작뿐인 앞 조사
    tools.start("안드로이드 앱을 만들고 싶어요", "other")
    tools.add([SCOPE], "other")
    tools.add([fix(), YES], "other")      # 고쳤으나 다른 말
    (tmp_path / "fogmap-runs/broken").mkdir()
    (tmp_path / "fogmap-runs/broken/record.jsonl").write_text("{깨짐\n", encoding="utf-8")
    tools.start(LIBRARY, "r")
    assert "알림" not in tools.add([SCOPE], "r") and kind_of(of(tmp_path, "r")) == ["library"]


def test_the_answer_may_come_before_the_fixed_scope_and_stays_with_later_scopes():
    before = submit(begun(LIBRARY, SCOPE), [{**YES, "result": "scope-fix"}, fix(), OK], "r", "ai:시험")[0]
    more = submit(before, [{**scope(sources=["요리법 목록", "웹 검색", "논문"]), "reason": "볼 곳을 더함"}, OK], "r", "ai:시험")[0]
    assert kinds.answer(before)["quote"] == kinds.answer(more)["quote"] == WEB
    own = submit(more, [fix(["mobile"]), OK], "r", "ai:시험")[0]      # 그 뒤 AI 가 스스로 바꿈
    assert kinds.answer(own) is None


@pytest.mark.parametrize("wrong", [["unknown"], ["web", "unknown"], "web", None, [["web"]]])
def test_a_wrong_kind_in_the_first_scope_is_refused_before_it_is_saved(tmp_path, wrong):
    tools = box(tmp_path)
    tools.start(LIBRARY, "r")
    saved = record(tmp_path).read_bytes()
    with pytest.raises(steps.Refused, match="project_types"):
        tools.add([scope(project_types=wrong)], "r")
    assert record(tmp_path).read_bytes() == saved
    assert "넣음 1개" in tools.add([SCOPE], "r")


def test_the_map_tells_a_correction_from_a_guess():
    assert "낱말로 짐작한 값" in view._plan(begun(LIBRARY, SCOPE))
    assert "사람이 고친 값" in view._plan(submit(begun(LIBRARY, SCOPE), [fix(), YES], "r", "ai:시험")[0])


def test_none_of_them_is_kept_and_a_later_scope_does_not_lose_the_kind():
    none = submit(begun(LIBRARY, SCOPE), [{**scope(project_types=[]), "reason": "여섯에 없다고 함"}, OK], "r", "ai:시험")[0]
    more = submit(none, [{**scope(sources=["요리법 목록", "웹 검색", "논문"]), "reason": "볼 곳을 더함"}, OK], "r", "ai:시험")[0]
    assert kind_of(none) == kind_of(more) == [] and "고를 수 있는 것에 없음" in steps.kind_line(more)


def test_the_kind_does_not_change_what_is_left_to_do():
    rest = [e for name, batch in GOOD if name != "scope" for e in batch]
    with_kind, without = begun(LIBRARY, SCOPE, *rest), begun("저녁 고르기", SCOPE, *rest)
    assert kind_of(with_kind) and not kind_of(without) and steps.where(with_kind).done and steps.where(without).done


@pytest.mark.parametrize("wrong", [["웹"], "web", ["web", "web"], None])
def test_a_kind_outside_the_ten_is_refused(wrong):
    assert "project_types" in refused(begun(LIBRARY, SCOPE), {**scope(project_types=wrong), "reason": "고침"})


def test_a_record_from_before_goes_on_without_a_kind():
    old = [{k: v for k, v in e.items()} for e in json.loads(json.dumps(begun("저녁 고르기", SCOPE)))]
    old[0]["quote"] = LIBRARY      # 종류를 적기 전에 시작한 기록
    assert kind_of(submit(old, [{**SCOPE, "reason": "다시 적음"}], "r", "ai:시험")[0]) is None
