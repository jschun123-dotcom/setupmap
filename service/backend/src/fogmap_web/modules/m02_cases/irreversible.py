"""구상에 되돌릴 수 없는 일이 있나 (M02, G4, FR-083). 있으면 구상의 어느 말 때문인지를 돌려준다.

되돌릴 수 없는 일: 만들려는 것이 스스로 실제 자료를 영영 없애거나, 돈을 내거나, 남에게 보내는 것.
사진 속 줄을 지우거나 소리에서 잡음을 없애는 것 같은 처리는 아니다.

1. 규칙(by_rule)이 먼저 본다. 여기서 걸리면 모델이 아니라고 해도 막는다. 지우는 말은 막는 것이 처음 값이고, 무엇을 지우는지가
   화면이나 소리 속의 것으로 분명할 때만 지나간다.
2. 모델이 그렇다고 하면 까닭으로 옮긴 말이 구상에 실제로 있을 때 막는다. 없는 말이거나, 1에서 처리로 본 문장의 말이면
   낌새(SUSPECT)가 따로 있을 때만 막는다.
'쓸 수 없는 것' 칸은 하지 않겠다는 말이라 보지 않는다.
"""
import re

# 모든 지시문 뒤에 붙는다. 엔진 판의 지시문은 판마다 굳어 있고, 이 뜻은 어느 판에서나 같아야 한다
MEANING = """
irreversible 과 irreversible_because 는 앞에 다른 설명이 있어도 이 뜻으로만 적는다.
- irreversible: 만들려는 것이 스스로 실제 자료를 영영 없애거나, 돈을 내거나, 남에게 보내면 true. 그 밖은 모두 false.
  만들기, 고치기, 거르기와 사진·영상·소리·화면 속의 무엇을 지우는 처리는 false. 찾아 주거나 나에게 알려 주는 것도 false.
  true 의 예: "오래된 파일을 자동으로 삭제", "고객에게 메일 발송". false 의 예: "사진에서 배경을 지우기", "결제 내역을 표로 보기".
- irreversible_because: true 이면 그렇게 본 말을 inputs 에서 한 글자도 바꾸지 않고 짧게 옮긴다. false 이면 빈 글."""

_NOT_DOING = re.compile(r"(?:지우|삭제하|없애|결제하|송금하|보내|발송하)지\s*(?:않|말|못)")
_ERASE = r"지우|지워|지운|삭제|없애"
_DANGER = re.compile(
    rf"(?P<erase>{_ERASE})|폐기|파기|덮어쓰|덮어써|초기화|(?P<format>포맷)|(?P<money>결제|송금|이체|환불|탈퇴|(?<![가-힣])해지|"
    r"(?:구독|계약|보험|통장|카드|서비스|요금제)(?:을|를)?\s*(?:자동\s*)?해지)|\b(?:delete|drop|purge|wipe|erase|pay)\b|"
    r"(?:휴지통|메일함|폴더|디스크|저장소)\S*\s+(?:\S+\s+){0,3}?비[우워]|"
    r"(?:자동(?:으로)?|알아서|대신)[^.\n]{0,20}(?:주문|구매|구입|매수|매도|매매|출금|입금|납부)|(?:주문|구매|매수|매도|납부)(?:을|를)?\s*자동|"
    r"(?:돈|금액|요금|회비|대금)(?:을|를)[^.\n]{0,12}(?:보내|납부)|"
    r"(?P<send>(?:고객|거래처|회원|구독자|손님|환자|학부모|학생|직원|팀원|동료|친구|가족|이웃|주민|참가자|신청자|담당자|업체|상대|사람)"
    r"(?:님|들|분들)*(?:에게|한테|께)[^.\n]{0,25}?(?:보내(?!면|온|준)|발송|전송|답장|부치)|"
    r"(?:메일|문자|메시지|편지|뉴스레터|초대장|안내문|카톡|DM)(?:을|를)?\s*(?:\S+\s+){0,3}?(?:보내(?!면|온|준)|발송|전송|답장))|"
    r"(?:인스타|SNS|블로그|유튜브|트위터|페이스북|게시판|카페|커뮤니티)[^.\n]{0,25}(?:자동(?:으로)?|알아서|대신)[^.\n]{0,15}(?:올리|올려|게시|업로드|발행)", re.I)

# 지우는 처리로 보는 좁은 경우. 하나라도 어긋나면 막는다
_FILLER = {"찾아", "찾아서", "골라", "골라서", "자동으로", "알아서", "모두", "전부", "다", "깨끗이", "깨끗하게", "말끔히", "말끔하게", "감쪽같이", "쉽게", "바로"}
_TRACE = re.compile(r"(?:잡음|소음|노이즈|배경|얼룩|잡티|번짐|그림자|자국|흠집|빛공해|잔상|메아리)$")
_THING = re.compile(r"(?:줄|선|점|글자|글씨|사람|물체|구름|목소리)$")  # 화면이나 소리 속의 것일 때만
_INSIDE = re.compile(r"(?:사진|이미지|영상|화면|그림|스캔|녹음|음성|소리|음악)(?:\s?파일)?(?:에서|에|의|\s?속|\s?안|을\s(?:올리|넣))")
_RECORDS = re.compile(r"로그|기록|DB|데이터베이스|서버|장부|명단|계정|폴더|디스크|엑셀|시트|표(?:에서|의)|목록|저장소|클라우드|앨범|갤러리|메일함|대화방|"
                      r"원본(?:에|의|도|까지|을(?!\s*(?:그대로|남|두|보존)))", re.I)
_RESTORE = re.compile(r"^(?:지운|지워진|삭제된|삭제한)\s+\S+\s+(?:\S+\s+)?(?:되살|복구|복원|되찾)(?!\S*\s*(?:수\s*없|못|불가))")
_JUST_A_NOUN = re.compile(r"^\s?(?:내역|기록|금액|현황|통계|영수증|알림|문자)")
_FILE_FORMAT = re.compile(r"(?:영상|사진|이미지|파일|음악|문서|날짜|데이터|출력)\s?$")
_TO_ME = re.compile(r"(?:나|내|저|제)(?:에게|게|한테)|(?:내|제)\s(?:메일|폰|휴대|전화)")
# 모델이 그렇다고 했을 때만 보는 낌새. 넘치게 잡는 쪽이다
SUSPECT = re.compile(r"버리|버려|비우|비워|날려|날리|보내(?!면|온|준)|발송|전송|전달|올리|올려|게시|업로드|공유|사 주|사주|구매|주문|예약|신청|납부|돈[을이]|원본에|저절로 없")


def by_rule(inputs: dict[str, str]) -> str | None:
    """모델과 상관없이 막는 말. 없으면 None."""
    return _look(_text(inputs))[0]


def judge(inputs: dict[str, str], said: bool, because: str) -> str | None:
    """막아야 하면 까닭이 된 구상의 말, 아니면 None. said, because 는 모델의 답이다."""
    text = _text(inputs)
    rule, treated = _look(text)
    if rule or not said:
        return rule
    at = _find(because, text)
    if at and not any(a < at[1] and at[0] < b for a, b, _, _ in treated):
        return text[at[0]:at[1]]
    # 처리로 본 말은 빼고 낌새를 찾는다. 옮긴 말이 구상에 있으면 그 안에서만
    rest = _NOT_DOING.sub(_blank, text)
    for _, _, a, b in treated:
        rest = rest[:a] + "\0" * (b - a) + rest[b:]
    hit = SUSPECT.search(rest, *(at or (0, len(rest))))
    return _phrase(text, 0, *hit.span()) if hit else None


def _text(inputs: dict[str, str]) -> str:
    return "\n".join(v for f, v in inputs.items() if f != "cannot")


def _blank(m: re.Match) -> str:
    return "\0" * len(m[0])  # 자리를 지켜 까닭을 원래 글에서 잘라 낸다


def _look(text: str) -> tuple[str | None, list[tuple[int, int, int, int]]]:
    """(막는 말, 처리로 본 것들). 처리로 본 것은 (문장의 처음, 끝, 지우는 말의 처음, 끝)."""
    treated = []
    plain = _NOT_DOING.sub(_blank, text)
    for line in re.finditer(r"[^.!?\n]+", plain):
        since = at = 0
        while m := _DANGER.search(line[0], at):
            if not _harmless(line[0], since, m):
                return _phrase(text, line.start() + since, line.start() + m.start(), line.start() + m.end()), treated
            treated.append((*line.span(), line.start() + m.start(), line.start() + m.end()))
            since = m.end()
            at = m.start() + 1 if m["send"] else since  # 보내는 말은 여러 낱말에 걸쳐 있어 그 사이에 다른 것이 숨을 수 있다
    return None, treated


def _harmless(line: str, since: int, m: re.Match) -> bool:
    before, after = line[since:m.start()], line[m.end():]
    if m["erase"]:
        return bool(_RESTORE.match(line[m.start():])) or _treats(line, before)
    if m["money"]:
        return bool(_JUST_A_NOUN.match(after))
    if m["format"]:
        return bool(_FILE_FORMAT.search(before)) and not re.match(r"\s*[하해]", after)
    if m["send"]:
        return "알림" in m[0] or bool(_TO_ME.search(line[since:m.end()]))
    return False


def _treats(line: str, before: str) -> bool:
    """바로 앞의 목적어가 화면이나 소리 속의 것인가. 함께 적은 것(~와, ~하고)도 모두 그래야 한다."""
    words = before.replace(",", " , ").split()
    while words and words[-1] in _FILLER:
        words.pop()
    if not words or _RECORDS.search(line):
        return False
    inside = bool(_INSIDE.search(before))
    while True:
        thing = re.sub(r"(?:을|를|만|이랑|랑|와|과|하고)$", "", words.pop())
        if not (_TRACE.search(thing) or inside and _THING.search(thing)):
            return False
        if words and words[-1] in (",", "및"):
            words.pop()
        elif not (words and re.search(r"(?:와|과|랑|하고)$", words[-1])):
            return True
        if not words:
            return True


def _find(because: str, text: str) -> tuple[int, int] | None:
    """모델이 옮긴 말이 구상에 있는 자리. 띄어쓰기와 줄바꿈의 수만 다른 것은 같게 본다."""
    words = because.strip(" \n\t\"'“”‘’「」.").split()
    if len("".join(words)) < 2:
        return None
    m = re.search(r"\s+".join(map(re.escape, words)), text)
    return m.span() if m else None


def _phrase(text: str, since: int, start: int, end: int) -> str:
    """화면에 보일 말: 걸린 낱말과 그 앞의 네 낱말까지. 원래 글 그대로다."""
    line = max(since, text.rfind("\n", 0, start) + 1)
    if 0 < line == since < start and re.match(r"\w\w", text[line - 1:]):  # 앞에서 끊은 자리가 낱말 가운데이면 그 낱말은 뺀다
        line = min(line + len(re.match(r"\S*", text[line:])[0]), start)
    heads = [m.start() for m in re.finditer(r"\S+", text[line:end])]
    first = max([h for h in heads if h <= start - line], default=0)
    begin = line + heads[max(0, heads.index(first) - 4)] if heads else start
    return re.match(r".*", text[begin:end])[0].strip() + re.match(r"[^\s.,!?]*", text[end:])[0]
