"""프로젝트의 종류 열과, 의도 글에서 낱말로 짐작하는 규칙(결정 110, 116, 134, 이슈 #484, #549). 언어 모델을 부르지 않는다.

    python -m fogmap.kinds "사람이 말한 의도"     짐작한 종류 한 줄

이름, 낱말, 점수, 규칙은 웹의 것(m02_cases/kind_words.py, project_type)과 같아야 한다. KIND_WORDS 부터 guess 까지는 한 글자도 다르지 않다. 두 곳은 따로 배포되어 서로 부르지 못하므로 tests/test_kinds.py 가 같은지 본다.
종류는 범위안의 project_types 에 적는다. 칸이 없으면 짐작하지 못한 것, 빈 목록이면 사람이 고를 수 있는 것에 없다고 한 것이다. 조사 결과를 바꾸지 않는다.
사람이 고친 값인지는 따로 적지 않고 바로 옆의 사람 답 사건에서 가린다(answer). AI 가 까닭만 적고 바꾼 것은 사람의 고침이 아니다.
"""
import re
import sys

KINDS = {"web": "웹 서비스", "desktop": "설치형 프로그램", "mobile": "휴대전화 앱", "library": "라이브러리", "research": "연구 코드", "data": "자료 처리",
         "cli": "CLI 도구", "plugin": "플러그인·MCP", "server": "서버와 API", "notebook": "분석 노트북"}
# (낱말, 점수)
KIND_WORDS = {
    "mobile": ((r"휴대폰|휴대전화|핸드폰|스마트폰|안드로이드|아이폰|모바일", 3), (r"앱을", 1)),
    "library": ((r"라이브러리|꾸러미|패키지", 4), (r"가져다 (?:쓸|쓰|분석)|불러 (?:쓸|쓰)|코드에서|코드로|함수 하나|(?:합쳐지는|그릴 수 있는|나눠 주는) 틀|앱 만들 때|개발자가", 3), (r"틀을|도구 모음", 1)),
    "web": ((r"사이트|웹앱|웹 ?서비스|브라우저에서|홈페이지|웹을", 4), (r"커뮤니티|관리(?:하는|할 수 있는)? 시스템|게시판|온라인", 2), (r"시스템|서비스|올리면", 1)),
    "desktop": ((r"데스크톱|컴퓨터 프로그램|내 컴퓨터|PC", 4), (r"프로그램", 3), (r"작업 공간|플레이어|폴더", 1)),
    "research": ((r"학습시켜|배우는 AI|실험|강화학습|벤치마크|논문의 방법", 3), (r"AI 모델|모델을 만들", 2)),
    "data": ((r"데이터베이스(?:의|에 넣|에서)|옮겨 주는|복사해 주는|파이프라인|수집", 3), (r"자동으로 모아|모아서|합쳐|정리한|깨끗하게|데이터 작업|자료", 2)),
}

# 새 넷의 이름. '서버', '도구', '노트북'처럼 뜻이 여럿인 홑낱말은 넣지 않는다
SHELL = r"(?:명령줄|커맨드 ?라인|(?<![a-z])cli(?![a-z]))"
TOOL = r"(?:도구|툴|프로그램|명령어?|스크립트)"
STATION = r"(?:버스|여객|공항|항만|항구|화물|고속|시외|컨테이너|물류|항공|부두|종합|택배|페리) ?터미널"
PORT = r"버스|여객|승객|공항|항만|항구|화물|컨테이너|물류|부두|하역|선박|택배|배차|승차|탑승"  # '터미널'만 적힌 글에 이 말이 있으면 타고 싣는 터미널이다
DOES = r"(?:(?!데스크톱|컴퓨터 프로그램|휴대|폰|사이트|웹|앱|라이브러리|패키지|꾸러미|플러그인|확장|스킬|서버|백엔드|대신|말고|없이|벗어|하던|치던|쓰던|소개|추천|배우|연습|가르)[^,])*?"  # '명령줄에서'와 '도구' 사이의 하는 일. 다른 결과물이나 명령줄을 떠나는 말이 끼면 세지 않는다
MADE = {
    "cli": rf"{SHELL}(?: ?(?:{TOOL}|앱))?|터미널용 {DOES}{TOOL}|터미널용{TOOL}|{SHELL}(?:에서|로|용) {DOES}{TOOL}|터미널(?:에서|로) ?(?:쓰|쓸|돌|치|실행){DOES}{TOOL}",
    "plugin": r"플러그인|애드온|확장 ?프로그램|확장 기능|(?:크롬|브라우저|vs ?code) 확장|mcp ?서버(?: 프로그램)?|(?:claude|클로드|codex|코덱스|에이전트)[^,]{0,20}스킬",
    "server": r"api ?서버|(?:rest(?:ful)? ?api|graphql)(?: ?서버)?(?: 프로그램)?|api(?=를 (?:만들|제공))|백엔드(?: ?(?:서버|api))?|웹 ?서버|(?<!mcp )(?<!mcp)서버(?: 프로그램|(?=를 (?:만들|구축|개발|구현)))",
    "notebook": r"(?:주피터|jupyter|코랩|colab)(?: ?노트북)?|ipynb|분석 노트북",
}
# 이름 바로 뒤에 이것이 와야 만들 것이다. "플러그인을 추천해 주는", "웹 서버 로그", "백엔드는 파이썬으로"는 만들 것이 아니다. "만들지 않고", "만들 때 쓰는", "만들고 싶은 사람"도 뺀다
MAKING = r"(?:을|를)? ?(?:(?:하나|직접|새로|따로) )?(?:만들(?!지|었| ?때| 줄| 수|려는 (?!것|데)|고 싶은 (?!것|데))|만드는 (?:것|게|일)|(?:개발|구현|구축|제작|제공)(?:하고|하기|하려고|하는 것|해 ?보)|짜(?:고|기|려고| ?보)|갖고 싶|원[해하]|(?:이|가) (?:필요(?! ?없)|있으면))"
# MAKING 바로 뒤에 이것이 오면 만들 것이 아니다
NOT = "|".join((
    r"(?: ?싶| ?하|고 ?싶|려고 ?하|기?(?:를|는)? ?원하|기로 ?하|고자 ?하|(?:은|는|을|를) (?:원)?하)?지(?:는|도|를)? ?(?:않|못|말)",  # "만들고 싶지 않다", "필요하지 않다"
    r"(?:고 ?싶은|려는|은|는|한)? ?(?:것|게|건)?(?:은|는|이|가)? ?아니|기?(?:는|가)? ?싫",  # "만들고 싶은 것이 아니다", "만들기 싫다"
    r"(?:고 ?싶은|려는|할|한)? ?(?:필요|생각|마음|계획|뜻|이유|시간|여유)(?:이|가|은|는|도)? ?없| 안 [되돼된]",  # "만들 필요가 없다", "있으면 안 된다"
    r"어 ?(?:둔|두었|뒀|본|봤|놓은|놓았|놨|준|줬|주었|져)",  # "만들어 둔 것이 있다"
    r"(?:(?:어서? ?)?[가-힣]*고)? ?(?:있|계[시신십세])",  # "제공하고 있다", "만들어 쓰고 있다"
))
NOT_USING = r"지(?:는|도)? ?않|(?:이|가) 있|고 있"  # "코랩에서 돌리고 싶지 않다", "주피터 노트북으로 분석한 것이 있다"
ENDING = r"(?:이에요|예요|입니다|이다)?\s*$"
# 쓰는 곳이나 방법으로 적은 것("코랩에서 돌리는 분석", "VS Code 확장으로 고쳐 주기"). 다른 결과물의 낱말이 글에 없을 때만 센다
USING = {"cli": rf"{TOOL}로 ", "plugin": r"으로 ", "notebook": r"(?:으로|로|에서) "}
# 앞의 여섯의 낱말에 없는 결과물과 연구, 자료 처리의 말
OTHER = r"앱(?![가-힣])|앱[을이은으에]|블로그|대시보드|페이지|게시판|커뮤니티|시스템|서비스|플레이어|모델|학습|논문|모으|모아|표로|게임|챗봇|에이전트"
NOW = r"지금|현재|요즘|여태|그동안|평소"  # "지금은 웹사이트에서 찾는다"는 만들 것이 아니다


def others(text):
    """앞의 여섯 가운데 하나를 뜻하는 낱말이 있는가. '실험 결과', '자료'는 분석할 거리일 수도 있어 세지 않는다."""
    text = re.sub(r"실험 결과|자료를? (?:살펴|분석|그려)|정리한", "", text)
    return re.search(OTHER, text) or any(p >= 2 and re.search(like, text) for words in KIND_WORDS.values() for like, p in words)


def made(text):
    """만들 것이 새 넷 가운데 하나라고 적혀 있으면 그 종류. 앞에서부터 한 문장씩 보고, 다른 결과물이 먼저 나오면 그만둔다."""
    parts = [s.strip() for s in re.split(r"[.!?](?:\s|$)|\n", text) if s.strip()]
    for n, part in enumerate(parts):
        if found := in_sentence(part, " ".join(parts[:n] + parts[n + 1:])):
            return found
        if others(part) and not re.search(NOW, part):
            return None
    return None


def in_sentence(part, rest):
    found = []
    for kind, name in MADE.items():
        for how in (MAKING, ENDING, USING.get(kind)):
            for m in re.finditer(f"(?:{name}){how}", part, re.I) if how else ():
                before, after = part[:m.start()], part[m.end():]
                if others(after) or re.search(r"(?:와|과|랑|하고|및|,|그리고) ?$|만들", before) and others(before):  # "명령줄 도구를 만들 때 쓰는 라이브러리", "웹사이트와 백엔드"
                    continue
                if how == MAKING and re.match(NOT, after) or how == USING.get(kind) and re.search(NOT_USING, after):
                    continue
                if how != MAKING and re.search(MAKING, rest) and others(rest) or how == USING.get(kind) and others(before + rest):
                    continue
                if kind == "cli" and (re.search(STATION, part) or m[0].startswith("터미널") and re.search(PORT, part + rest)) or kind == "server" and re.search(r"디스코드|마인크래프트|(?:폰|휴대전화|모바일)(?:으로|로|에서) ", before):
                    continue
                found.append((m.end(), kind))
    return max(found)[1] if found else None


def guess(text: str) -> str | None:
    """만들 것이 새 넷이라고 적혀 있으면 그것. 아니면 점수가 가장 높은 종류 하나, 같으면 앞의 것. 맞는 낱말이 없으면 None. 모르는 것을 웹 서비스라고 하지 않는다."""
    if kind := made(text):
        return kind
    points = {t: sum(p for like, p in words if re.search(like, text)) for t, words in KIND_WORDS.items()}
    best = max(points, key=points.get)
    return best if points[best] else None


# 짐작의 낱말에는 없지만 사람이 종류를 짧게 부르는 말
SAID_AS = {"web": "웹", "desktop": "설치형|설치해서", "mobile": r"앱(?!\s*만들)", "library": "", "research": "연구용", "data": ""}
# 뒤의 넷을 부르는 말. 짐작보다 넓게 봐도 된다: 종류를 보인 뒤의 답이고, 다른 종류의 말이 함께 나오면 고침으로 보지 않는다
SAID_MADE = {"cli": rf"{SHELL}(?: ?(?:{TOOL}|앱))?|터미널(?:용)? ?{TOOL}", "plugin": rf"끼우는 부품|(?:크롬|브라우저|vs ?code) 확장 ?프로그램|{MADE['plugin']}|확장(?:이|으)|스킬", "server": r"서버와 api|(?<!mcp )(?<!mcp)서버(?: ?프로그램)?|백엔드|(?<![a-z])api(?![a-z])", "notebook": MADE["notebook"]}


def told(types):
    """사람에게 보이는 말. 빈 목록의 말은 사람이 그대로 답할 수 있어 _names 가 알아듣는다. types 는 범위안의 project_types(칸이 없으면 None)."""
    if types is None:
        return "짐작하지 못함(맞는 낱말이 없음)"
    return ", ".join(f"{KINDS[t]}({t})" for t in types) or "고를 수 있는 것에 없음"


# 사람의 말을 고침으로 볼지 가르는 규칙. 애매하면 고침으로 보지 않는다
DENY = r"아[니닌닐닙님냐]|않|말고|빼고|없|못|싫|대신|보다|보단|(?:^|\s)안 "
UNSURE = (r"\?|？|까|[인는은을할]지(?:\s|$)|[가나]요|[인은는한던]가(?:\s|$)|맞[나아]|죠|지요|냐|니(?:\s|$)|혹시|글쎄|아마|같아|같은데|같습|듯|수도|모르|어때|어떨|어떤가|궁금|[라이으하되]면(?:\s|$)"
          r"|\b(?:is|are|was|do|does|did|can|could|should|would|will|may|might|what|which|why|how|who|right|maybe|perhaps|or|if)\b")
PLAIN = r"(?:예요|에요|입니다|이다|겁니다|합니다|합시다|습니다|하자|할게요|할래요|해요|주세요|줘|줘요|드려요)$"


def _names(quote, types):
    """사람의 말이 그 종류 하나를 분명히 말한 서술문이거나 종류 이름 하나뿐인 답인가. "좋아요"처럼 종류가 없거나, 둘 이상 나오거나, 부정하거나 묻거나 얼버무리는 말이면 아니다.
    놓치는 쪽이 낫다: 놓치면 사람이 고친 값이라고 적지 않을 뿐이고 다시 묻지 않는다(결정 110)."""
    for t, name in KINDS.items():      # 범위와 함께 보인 종류에 이름 하나로만 답한 것. 가장 흔하고 분명한 답
        if re.fullmatch(r"\s*" + name.replace(" ", r"\s*") + r"(?:이?요|으?로요?|입니다)?[\s.!~]*", quote):
            return types == [t]
    named, plain = set(), True
    for part in re.split(r"[.!\n]+", quote):
        part = re.sub(r"^[\s\"'“‘(]*(?:아니요|아니오|아뇨|아니)[\s,]+", "", part).strip(" \t\"'”’)~,")      # "아니요, 웹 서비스예요"의 아니요는 짐작을 물리는 말
        found = {t for t, like in SAID_MADE.items() if re.search(like, part, re.I)}
        rest = re.sub("|".join(SAID_MADE.values()), " ", part, flags=re.I)      # "명령줄 프로그램"의 프로그램은 설치형 프로그램이 아니다
        found |= {t for t in KIND_WORDS if KINDS[t] in rest or SAID_AS[t] and re.search(SAID_AS[t], rest) or any(p >= 3 and re.search(like, rest) for like, p in KIND_WORDS[t])}
        named |= found
        plain &= not (found and not re.search(PLAIN, part)) and not (named and re.search(DENY, part))
    if re.search(UNSURE, quote, re.I):
        return False
    if not types:
        return not named and bool(re.search(r"(?:여섯|열 ?(?:에|개|가지)|종류|보기|가운데|중에|맞는 것|고를 ?수 ?있는).*없(?:어요|습니다|다|음)", quote))
    return plain and len(named) == 1 and named == set(types)


def _set_at(events):
    """지금 종류가 처음 적힌 범위안의 자리와 그것이 첫 범위안인지. 범위안이 없으면 (None, True)."""
    at, first, now = None, True, None
    for n, e in enumerate(events):
        if e.get("step") == "scope":
            types = e["plan"].get("project_types")
            if at is None or types != now:
                at, first, now = n, at is None, types
    return at, first


def answer(events):
    """지금 종류를 정한 사람의 답 사건. 고친 범위안 바로 앞의 scope-fix 나 바로 뒤의 scope-ok 이고, 그 말에 종류가 나와야 한다. 없으면 None."""
    at, first = _set_at(events)
    if at is None or first:
        return None
    types = events[at]["plan"].get("project_types") or []
    near = [(events[at - 1], "scope-fix")] + [(e, "scope-ok") for e in events[at + 1:at + 2]]
    return next((e for e, result in near if e.get("step") == "human" and e.get("result") == result and str(e.get("by", "")).startswith("human:")
                 and _names(str(e.get("quote") or ""), types)), None)


def source(events):
    """종류가 어디서 왔나."""
    at, first = _set_at(events)
    if said := answer(events):
        return f"사람이 고친 값: {said['quote']}"
    if first:
        return "사람이 적은 값" if at is not None and str(events[at].get("by", "")).startswith("human:") else "낱말로 짐작한 값"
    return "AI가 바꾼 값, 사람이 고친 것이 아님"


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    found = guess(" ".join(sys.argv[1:]))
    print(told([found] if found else None))
