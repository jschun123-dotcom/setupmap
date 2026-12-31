"""가짜 응답(처음 값). 돈도 인터넷도 쓰지 않고, 같은 물음에는 늘 같은 답을 한다.

지어낸 답이라는 표시는 조사 건 이름의 [연습용], 화면 위의 안내, 내려받는 README 에 한 번씩 있다. 줄마다 되풀이하지 않는다.
일마다 답을 만드는 함수가 하나 있다. 나눠 묻는 길(FOGMAP_LLM_SPLIT=on)은 같은 일을 다른 자료로 물으므로
자료의 칸을 보고 가른다. 새 일을 더하는 이슈는 @reply("이름") 함수를 더한다.
"""
import json
from collections.abc import Callable

from .base import LlmProvider
from .usage import Used

REPLIES: dict[str, Callable[[dict], dict]] = {}


def reply(task: str):
    def keep(make):
        REPLIES[task] = make
        return make
    return keep


class FakeProvider(LlmProvider):
    name = "fake"
    practice = True

    def _complete(self, task, system, shared, content, schema):
        text = json.dumps(REPLIES[task](json.loads(shared or "{}") | json.loads(content)), ensure_ascii=False)
        # 토큰 수도 흉내 낸 어림이다
        return text, Used(task, self.name, (len(system) + len(shared) + len(content)) // 4, output=len(text) // 4, free=True)


GUESSES = {
    "situation": "혼자 처음 만들어 보는 상황",
    "want": "적은 상황을 풀어 주는 작은 도구 만들기",
    "outcome": "브라우저에서 바로 써 볼 수 있는 화면 하나",
    "who_where": "나와 가까운 몇 사람이 집과 학교에서",
    "scope_when": "핵심 기능 하나만, 한 달 안",
    "have": "따로 가진 자료 없음",
    "cannot": "돈이 드는 서비스와 가입이 까다로운 곳",
}
QUESTIONS = {
    "situation": "지금 어떤 점이 가장 불편한가요?",
    "want": "가장 먼저 되어야 하는 일은 무엇인가요?",
    "outcome": "어떤 모습이면 다 됐다고 볼까요?",
    "who_where": "누가 어디서 쓰나요?",
    "scope_when": "어디까지, 언제까지 만들까요?",
    "cannot": "쓰지 않을 것이 있나요?",
}


@reply("idea_plan")
def _idea_plan(data: dict) -> dict:
    if "cards" in data:  # 써 둔 질문에서 첫 보기로 짐작하고, 앞의 셋을 묻는다
        return {"guesses": [{"field": c["field"], "no": 1} for c in data["cards"]], "ask": [c["field"] for c in data["cards"][:3]], "irreversible": False, "irreversible_because": ""}
    if "blank" in data:
        return {"guesses": [{"field": f, "value": GUESSES[f]} for f in data["blank"]]}
    if "guesses" in data:
        whole = _idea_plan({"inputs": data["inputs"]})
        return {k: whole[k] for k in ("questions", "irreversible", "irreversible_because")}
    blank = [f for f in GUESSES if not data["inputs"].get(f)]
    return {
        "guesses": [{"field": f, "value": GUESSES[f]} for f in blank],
        "questions": [{"field": f, "question": QUESTIONS[f], "suggested_answer": GUESSES[f],
                       "asks_fact": False, "changes_scope": True, "hard_to_guess": True}
                      for f in QUESTIONS if f in blank],
        "irreversible": False, "irreversible_because": "",
    }


# 자리 번호 → (범용, 분야 고유). 각각 (사이트, 링크, 볼 내용, 이유, 쉬운 말)
_PLACES = {
    13: (("C4 모델", "https://c4model.com/", "구성 요소를 그리는 법", "무엇이 무엇과 이어지는지 먼저 정함", "프로그램의 짜임을 그리는 법"),
         ("비슷한 서비스의 구성", "", "구성 요소와 DB의 모양", "처음부터 짜지 않으려고", "먼저 만든 사람의 짜임")),
    15: (("OpenAPI 명세", "https://spec.openapis.org/oas/latest.html", "API를 적는 약속", "다른 프로그램과 이으려고", "주고받는 모양을 적는 표준"),
         ("분야의 파일 형식", "", "이 분야에서 자료를 담는 형식", "다른 도구와 자료를 나누려고", "자료를 담는 약속")),
    16: (("Python 지원 플랫폼", "https://peps.python.org/pep-0011/", "지원하는 운영체제와 칩", "무엇 위에서 돌지 먼저 정함", "프로그램이 도는 컴퓨터의 종류"),
         ("비슷한 프로젝트가 도는 곳", "", "설명서에 적힌 운영체제와 칩", "가진 컴퓨터에서 도는지 봄", "먼저 만든 사람의 컴퓨터")),
    17: (("Public APIs", "https://github.com/public-apis/public-apis", "이어 쓸 수 있는 서비스", "무엇에 닿아야 하는지 먼저 앎", "공개 서비스 모음"),
         ("분야에서 이어 쓰는 서비스", "", "비슷한 프로젝트가 닿는 서비스", "끊기면 멈추는 곳을 앎", "프로그램이 물어보는 바깥 서비스")),
    18: (("The Twelve-Factor App", "https://12factor.net/config", "설정을 코드와 나누는 법", "켜기 전에 정할 것을 앎", "설정을 두는 방법 안내"),
         ("비슷한 프로젝트의 설정 이름", "", "환경 변수와 설정 열쇠의 이름", "빠진 설정을 막음", "값이 아니라 이름만 봄")),
    19: (("XDG 기본 폴더 명세", "https://specifications.freedesktop.org/basedir-spec/latest/", "설정과 임시 파일을 두는 폴더", "어디에 쌓이는지 앎", "파일을 두는 자리의 약속"),
         ("비슷한 프로젝트의 폴더", "", "로그와 자료를 두는 폴더", "지울 것과 남길 것을 가름", "먼저 만든 사람의 폴더")),
    20: (("VS Code 확장 API", "https://code.visualstudio.com/api", "부품이 붙는 편집기와 맞는 판", "어디에 끼울지 먼저 정함", "다른 프로그램에 붙이는 법 안내"),
         ("분야에서 많이 끼워 쓰는 프로그램", "", "비슷한 부품이 붙는 프로그램", "쓸 사람이 이미 쓰는 것에 붙임", "부품을 끼우는 프로그램")),
    21: (("MCP 서버를 붙이는 법", "https://modelcontextprotocol.io/docs/develop/connect-local-servers", "설정에 적는 열쇠의 이름", "붙이다 막히는 일을 줄임", "설정 파일을 고치는 차례"),
         ("비슷한 부품의 설치 안내", "", "설치와 설정의 차례", "쓰는 사람이 따라 할 수 있게", "먼저 만든 사람의 안내")),
    22: (("JSON-RPC 2.0 규격", "https://www.jsonrpc.org/specification", "물음과 답을 주고받는 약속", "맞지 않으면 붙지 않음", "두 프로그램이 말하는 약속"),
         ("비슷한 부품의 통로", "", "표준 입출력인지 HTTP인지", "쓰는 곳에 맞는 통로를 고름", "말이 오가는 길")),
    23: (("명령줄 도구 지침", "https://clig.dev/", "명령과 선택지를 정하는 법", "외우기 쉬운 명령이 되게", "명령을 짓는 안내"),
         ("비슷한 도구의 명령", "", "하위 명령과 선택지의 이름", "쓰던 이름과 어긋나지 않게", "먼저 만든 사람의 명령")),
    1: (("위키백과 소프트웨어 개발 과정", "https://ko.wikipedia.org/wiki/소프트웨어_개발_과정", "일을 나누고 확인하는 순서",
         "먼저 진행 방법을 정해야 되돌아가는 일이 적음", "일을 어떤 차례로 할지 정한 방법"),
        ("같은 분야의 진행 사례 모음", "", "이 분야에서 쓰는 절차", "분야마다 지키는 순서가 다름", "먼저 해 본 사람의 순서")),
    2: (("OpenAlex", "https://openalex.org", "비슷한 문제를 푼 논문", "핵심 방법을 고르는 바탕", "논문을 찾는 공개 목록"),
        ("arXiv", "https://arxiv.org", "이 분야 이름으로 찾은 새 방법", "최근 방법은 여기 먼저 올라옴", "논문을 미리 올리는 곳")),
    3: (("AskNature", "https://asknature.org", "자연과 다른 분야의 같은 원리", "인공지능 없이 풀 수 있는지 먼저 봄", "자연에서 배운 해결책 모음"),
        ("옆 분야의 손으로 하는 방법", "", "지금 사람이 하는 방법", "자동으로 바꿀 값이 있는지 견줌", "도구 없이 하던 방법")),
    4: (("공공데이터포털", "https://www.data.go.kr", "바로 받을 수 있는 자료", "자료가 있어야 만들 수 있음", "나라가 여는 자료 모음"),
        ("Hugging Face 데이터셋", "https://huggingface.co/datasets", "이 분야 이름이 붙은 자료", "정답이 붙은 자료가 있는지 확인", "공개 자료 모음")),
    5: (("PyPI", "https://pypi.org", "가져다 쓸 부품", "처음부터 만들지 않으려고", "파이썬 부품 가게"),
        ("GitHub", "https://github.com", "이 분야에서 많이 쓰는 저장소", "실제로 돌아가는 코드를 봄", "코드를 함께 쓰는 곳")),
    6: (("Hugging Face 모델", "https://huggingface.co/models", "바로 쓸 수 있는 모델", "학습 없이 될 수 있는지 봄", "미리 배운 모델 모음"),
        ("분야 이름이 붙은 모델", "", "이 분야 자료로 배운 모델", "범용 모델보다 나은지 견줌", "한 분야만 배운 모델")),
    7: (("MCP 서버 모음", "https://github.com/modelcontextprotocol/servers", "이미 있는 연결 도구", "만들지 않고 이을 수 있는지 봄", "AI가 쓰는 연결 도구"),
        ("분야 전용 스킬", "", "이 분야 일을 적은 스킬", "있으면 조사와 만들기가 빨라짐", "AI에게 주는 작업 설명서")),
    8: (("Docker 문서", "https://docs.docker.com", "한 번에 띄우는 방법", "다른 컴퓨터에서도 같게 돌리려고", "프로그램을 상자에 담는 도구"),
        ("분야에서 쓰는 배치 예", "", "비슷한 규모의 배치", "크기를 어림하려고", "프로그램을 올려 두는 방식")),
    9: (("scikit-learn 평가 안내", "https://scikit-learn.org/stable/modules/model_evaluation.html", "잘됐는지 재는 방법",
         "무엇이 되면 끝인지 먼저 정함", "잘했는지 재는 자"),
        ("분야의 기준선", "", "지금 방법의 점수", "나아졌는지 견줄 값", "견주어 볼 처음 점수")),
    10: (("Product Hunt", "https://www.producthunt.com", "비슷한 서비스", "이미 있으면 가져다 씀", "새 서비스를 소개하는 곳"),
         ("분야 커뮤니티 후기", "", "써 본 사람의 불만", "실제로 쓰이는지 확인", "먼저 써 본 사람의 글")),
    11: (("Choose a License", "https://choosealicense.com", "가져다 써도 되는 조건", "나중에 못 쓰게 되는 일을 막음", "사용 허락 조건 안내"),
         ("분야의 규칙", "", "이 분야에서 지켜야 할 법과 규칙", "어기면 내놓을 수 없음", "지켜야 하는 약속")),
    12: (("위키백과", "https://ko.wikipedia.org", "꼭 알아야 할 낱말", "모르면 고를 수 없음", "누구나 쓰는 사전"),
         ("분야 입문서", "", "이 분야의 기본 개념", "틀린 전제를 막음", "처음 배우는 책")),
}
_PLACES[14] = _PLACES[1]  # 일하는 방식은 나누기 전의 1번에 있던 것


@reply("scope_draft")
def _scope_draft(data: dict) -> dict:
    items = []
    about = {"aliases": ["기술 스카우팅", "유추 검색", "도구 추천"], "stop_rule": "자리마다 새 후보가 연달아 나오지 않으면 멈춤",
             "confidence": 0.5, "confidence_reason": "연습용 답이라 확신을 절반으로 둠"}
    if "places" in data:  # 자리 하나를 번호로만. 0번(맞는 곳 없음) 다음의 첫째
        return {"needed": True, "why": "먼저 볼 만함", "picks": [{"no": p["no"], "look_for": p["look_for"], "reason": "먼저 볼 만함"}
                                                         for p in data["places"][1:2] or data["places"]]}
    if "slot" in data:  # 자리 하나. 깔아 둔 것의 첫째를 고르고 이름만 아는 곳을 하나 더한다
        return {"needed": True, "why": "먼저 볼 만함", "picks": [{"no": p["no"], "look_for": p["look_for"], "reason": "먼저 볼 만함"}
                                                         for p in data["ready"][:1]],
                "more": [{"site_name": f"연습용 {data['slot']}", "link_url": "", "look_for": "이 분야에서 쓰는 것", "reason": "분야마다 다름", "plain_note": "연습용"}]}
    if "field_places" not in data:
        return about
    for slot in data["slots"]:
        ready = next((p for p in data["field_places"] if p["slot_id"] == slot["slot_id"]), None)
        for kind, place in zip(("general", "domain"), _PLACES.get(slot["slot_id"], ())):
            site, link, look, reason, note = place
            if kind == "domain" and ready:
                site, link, look = ready["site_name"], ready["link_url"], ready["look_for"]
            items.append({"slot_id": slot["slot_id"], "flow_stage": slot["flow_stage"], "generality": kind,
                          "included": True, "site_name": site, "link_url": link, "look_for": look, "reason": reason,
                          "plain_note": note, "is_guess": not link})
    return {**about, "items": items}


@reply("known_draft")
def _known_draft(data: dict) -> dict:
    """볼 곳마다 하나. 종류는 자리로 정해 규칙이 두 갈래로 나뉘는 것을 보인다."""
    kinds = {2: "method", 4: "data", 5: "tool", 6: "model", 7: "tool", 8: "tool", 10: "service", 11: "rule"}
    return {"items": [{"item_no": p["item_no"], "name": f"연습용 {p['slot_name']} 항목",
                       "note": f"{p['site_name'] or '이름 모를 곳'}에서 흔히 말하는 것",
                       "kind": kinds.get(p["slot_id"], "concept"), "depends_on": [], "unsure": False}
                      for p in data["places"]]}


@reply("setup_plan")
def _setup_plan(data: dict) -> dict:
    grade = {4: "required", 5: "required", 6: "required", 7: "recommended", 8: "recommended"}
    banned = [w for w in data["cannot"].replace(",", " ").split() if len(w) > 1]
    return {"parts": [{"candidate_id": c["candidate_id"], "grade": grade.get(c["slot_id"], "optional"),
                       "breaks_cannot": any(w in c["name"] for w in banned), "breaks_card": False,
                       "conflict": ""}
                      for c in data["candidates"]]}


@reply("first_example")
def _first_example(data: dict) -> dict:
    """깔린 꾸러미의 수를 세어 찍는다."""
    names = [p["name"] for p in data["packages"]]
    code = {"python": "import json\nfrom importlib import metadata\n"
                      f"found = [metadata.version(name) for name in {json.dumps(names)}]\nprint(json.dumps({{'found': len(found)}}))\n",
            "node": "import fs from 'node:fs'\n"
                    f"const found = {json.dumps(names)}.filter((name) => fs.existsSync(`node_modules/${{name}}`) || fs.existsSync(`/work/node/node_modules/${{name}}`))\n"
                    "console.log(JSON.stringify({ found: found.length }))\n"}[data["language"]]
    return {"possible": True, "title": "연습용 예제: 깔린 부품 세기", "explain": "연습용 답이라 깔린 부품의 수만 셉니다.", "code": code,
            "expect": [{"key": "found", "min": len(names), "max": len(names)}]}


@reply("search_queries")
def _search_queries(data: dict) -> dict:
    if "slot" in data:  # 영어로만 다시 물음
        return {"english": ["plant", "watering"]}
    names = data["aliases"]
    if data["source"] != "papers":
        return {"queries": ["plant watering"], "alias_no": 0 if names else -1, "alias_query": "irrigation schedule" if names else "", "purpose": ["plant", "watering"]}
    return {"purpose": ["plant", "watering"], "queries": ["plant watering schedule from soil moisture"],
            "alias_no": 0 if names else -1, "alias_query": "irrigation timing methods" if names else ""}


@reply("judge_candidates")
def _judge_candidates(data: dict) -> dict:
    """앞의 둘을 고르고, 그 뒤는 하나씩 번갈아 모름과 무관."""
    if "candidate" in data:
        return {"label": "use", "confidence": 0.9, "reason": "이 자리에서 먼저 볼 만함"}
    if "useful" in data:
        return {"picked": [c["candidate_id"] for c in data["useful"][:2]], "why": "먼저 볼 만함"}
    made = []
    for n, c in enumerate(data["candidates"]):
        label, confidence = ("use", 0.9) if n < 2 else ("unknown", 0.4) if n % 2 == 0 else ("irrelevant", 0.8)
        reason = "이 자리에서 먼저 볼 만함" if n < 2 else "앞의 둘보다 쓰임이 적음"
        made.append({"candidate_id": c["candidate_id"], "label": label, "confidence": confidence, "picked": n < 2,
                     "reason": reason})
    return {"candidates": made}


@reply("compare_list")
def _compare_list(data: dict) -> dict:
    return {"names": [{"name": n, "url": ""} for n in ("연습용 비교 하나", "연습용 비교 둘", "연습용 비교 셋")]}


@reply("general_ai")
def _general_ai(data: dict) -> dict:
    """채점의 견줄 상대(scripts/engine_eval.py). 두 번째 물음에는 더 없다고 답한다."""
    return {"names": [] if data["already"] else [{"name": "연습용 일반 하나", "url": ""}]}


@reply("extra_places")
def _extra_places(data: dict) -> dict:
    return {"places": [{"n": n, "slot_id": 5 if "github" in t else 10, "site_name": t.split("//")[-1].split("/")[0],
                        "link_url": "", "look_for": t, "reason": "사용자가 더함", "plain_note": ""}
                       for n, t in enumerate(data["targets"])]}


@reply("concept_cards")
def _concept_cards(data: dict) -> dict:
    """후보 둘까지 하나씩. 첫 문단은 연 화면의 글을 그대로 옮기고, 둘째 문단은 근거 없이 둔다."""
    if "title" in data:
        c = data["candidates"][0]
        nothing = {"body": "이 문단에는 근거가 없다.", "source_id": None, "quote": None}
        return {"first": {"body": f"열어 본 화면에는 '{c['line']}'라고 적혀 있다.", "source_id": c["candidate_id"], "quote": c["line"]},
                "heard": nothing, "used": nothing, "question": f"'{data['title']}'을 어디에서 보았나요?", "answer": "열어 본 화면",
                "wrong": ["열지 않은 화면", "본 적 없음"]}
    made = []
    for c in data["candidates"][:2]:
        name = c["name"].replace("|", " ")[:60]
        made.append({"title": f"{name}의 쓰임", "used_in": [c["candidate_id"]], "question": f"'{name}'을 어디에서 보았나요?",
                     "choices": ["열어 본 화면", "열지 않은 화면", "본 적 없음"], "answer": "열어 본 화면",
                     "paragraphs": [{"level": "first", "body": f"열어 본 화면에는 '{c['line']}'라고 적혀 있다.",
                                     "source_id": c["candidate_id"], "quote": c["line"]},
                                    {"level": "heard", "body": "이 일에서 쓰이는 곳. 이 문단에는 근거가 없다.", "source_id": None, "quote": None},
                                    {"level": "used", "body": "써 본 사람이 따질 것. 근거가 없다.", "source_id": None, "quote": None}]})
    return {"concepts": [m for m in made if m["title"] not in data["have"]]}


@reply("example_facts")
def _example_facts(data: dict) -> dict:
    """의존성 파일에 적힌 이름을 라이브러리 자리(5)에 그대로."""
    return {"does": "연습용 답: 예시로 준 서비스", "uses": [{"name": p, "slot_id": 5} for p in data["example"]["packages"]]}


@reply("item_needs")
def _item_needs(data: dict) -> dict:
    """앞의 것이 먼저 있어야 뒤의 것이 된다. 첫째에는 조사 밖의 준비물 하나."""
    items = data["items"]
    return {"items": [{"candidate_id": i["candidate_id"], "needs": [
        {"needs_id": items[n - 1]["candidate_id"], "what": items[n - 1]["name"], "why": "앞의 것이 있어야 이어진다"} if n else
        {"needs_id": None, "what": "연습용 준비물", "why": "시작하기 전에 손에 있어야 한다"}]} for n, i in enumerate(items)]}


@reply("name_gloss")
def _name_gloss(data: dict) -> dict:
    """이름마다 같은 말. 숫자와 이름을 넣으면 규칙(m08_shelf/gloss_rules)이 버린다."""
    return {"items": [{"n": i["n"], "ko": "연습용으로 적은 우리말 풀이"} for i in data["items"]]}


@reply("method_template")
def _method_template(data: dict) -> dict:
    name = data["methods"][0]["name"] if data["methods"] else "작게 만들어 자주 견주기"
    steps = (("목표", "무엇이 되면 끝인지 한 문장으로 적기", "목표 한 문장", "눈으로 볼 수 있는 모습이 들어 있음", "읽은 사람이 같은 뜻으로 말하는지"),
             ("자료", "쓸 자료를 모으고 출처 적기", "자료 이름과 주소", "주소를 열면 같은 자료가 나옴", "모은 수"),
             ("만들기", "가장 쉬운 방법으로 먼저 만들기", "쓴 방법과 날짜", "처음부터 끝까지 한 번 돌아감", "걸린 시간"),
             ("견주기", "지금 방법과 나란히 견주기", "앞뒤 숫자", "같은 자료로 견줌", "나아진 만큼"))
    keys = ("cell_name", "instruction", "record_field", "check_rule", "measure")
    return {"method_name": name, "spec_weight": "가볍게 - 한 쪽 분량", "verify_weight": "무겁게 - 바꿀 때마다 다시 잼",
            "cells": [dict(zip(keys, s)) for s in steps],
            "conditions": {"people": "solo", "period": "weeks", "familiarity": "new", "ai_share": "most", "risk": "none", "outside": "none"},
            "found": [{"candidate_id": m["candidate_id"], "condition": c, "value": v, "fits": ok, "why": why}
                      for m in data["methods"] for c, v, ok, why in (("people", "solo", True, "혼자서도 할 수 있음"),
                                                                     ("outside", "contract", False, "정해진 날짜를 맞추기 어려움"))]}
