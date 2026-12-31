"""의도 글에서 프로젝트의 종류를 낱말로 짐작함 (M02, 결정 110). 언어 모델을 부르지 않는다.

앞의 여섯(KIND_WORDS)은 eval/guess_kinds/guess.py 에서 잰 그대로다. 고치면 eval/guess_kinds/service_rule.py 로 다시 잰다. 그 도구가 이 파일만 따로 읽으므로 다른 모듈을 부르지 않는다.
뒤의 넷(MADE, 결정 134, 이슈 #549)은 잰 것이 아니라 시험 문장(tests/fixtures/kind_sentences.json)으로 정했다. 만들 것이 그 넷이라고 분명히 적힌 글에서만 넷으로 짐작하고, 나머지는 여섯의 짐작을 그대로 둔다.
"""
import re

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
