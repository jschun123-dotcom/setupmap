"""원본에 글로 적힌 "이 주소를 열어 봤더니" 판정 읽기.

도구가 오류 없이 끝났다고 읽은 것은 아니다(403 쪽, 자바스크립트 껍데기, 글을 못 뽑은 PDF도 오류 없이 돌아옴). 그래서 원본
(스킬의 기록 파일, 답의 '검색과 연 곳' 절)에 실패·열지 않음이 적혀 있으면 실행 기록보다 그 글을 따르고, 둘이 다르면 어긋남을 적는다.
판정이 적혀 있지 않으면 지어내지 않는다(None).
"""

import re
from urllib.parse import urlsplit

from ..mask import urls_in

READ, FAILED, NO_TEXT, NOT_OPENED = "read", "open-failed", "no-text", "not-opened"     # 앞의 셋은 read 사건의 결과
UNSURE = "unsure"            # 성공했는지 모른다고 적힘(적히지 않은 None과 다름)
CONFLICT = "어긋남: "

_PARTIAL = re.compile(r"(?:끝|뒷|뒤|앞|일부|나머지)[^,;()]*(?:읽지 못|못 ?읽)")          # 일부만 못 읽음: 성공도 실패도 아님
_NO_PROBLEM = re.compile(r"(?i)(?:실패|오류|에러) ?(?:는|가)? ?(?:없|하지 ?않)[가-힣]*|(?:no|without) (?:errors?|failures?)")      # 실패가 없다는 말
# 성공했는지 모른다는 말: "읽음 여부 미확인", "열림 (미확인)", "성공?"
_UNSURE = re.compile(r"(?i)(?:성공|실패|읽음|읽었|읽힘|열림|열렸|열람|접속)[^,;.]{0,6}(?:여부|인지|는지|미확인|불확실|불명|모름|확인 ?(?:못|안|불가))|"
                     r"(?:성공|읽음|열림|\bok|\byes) ?\?|^\W*(?:미확인|불확실|모름|확인 ?(?:못|안|불가)|unknown|unclear)|"
                     r"\b(?:unverified|unconfirmed|not (?:verified|confirmed|sure))\b")
_NO_TEXT = re.compile(r"(?i)판독 불가|(?:추출|해석|판독) ?실패|추출 불가|렌더링 안 됨|(?:내용|본문) ?없음|제목만|읽지 ?못|못 ?읽|읽을 수 ?없|읽히지 ?않|안 읽[힘혔]|"
                      r"not (?:extractable|readable)|unreadable|no content|(?:shell|js) only|but empty|s[oó]lo devolvi[oó] el t[ií]tulo|"
                      r"empty content|returned empty")
_CANNOT_OPEN = (r"열리지 ?않|안 ?열[림렸려]|못 ?열|열지 ?못|열 수 ?없|(?:열기|열람|접속|접근|연결) ?(?:불가|안 ?됨|못)|"
                r"(?:could ?n[o'’]?t|can ?n[o'’]?t|unable to|failed to) (?:be )?(?:open|fetch|load|access)")
_FAILED = re.compile(r"(?i)실패|타임아웃|timeout|거절|거부|차단|오류|\bfail|\berror\b|blocked|econn|\b(?:40[0-9]|410|422|429|50[0-9])\b|"
                     r"성공하지|성공 ?(?:못|안|아님)|\bnot (?:ok|successful)\b|\bno success|unsuccessful|" + _CANNOT_OPEN)
_NOT_OPENED = re.compile(r"(?i)열지 ?않|안 ?열|열어 보지|미열람|읽지 ?않|안 ?읽|읽음 ?(?:아님|안)|실행 안 됨|검색 ?(?:결과|요약|스니펫)|"
                         r"\b(?:not|never) (?:been )?(?:opened|read)\b|\bun(?:opened|read)\b|^\s*no\b|"
                         r"스니펫만|search (?:snippet|result)|no abiert|sin abrir|s[oó]lo (?:(?:resultado|snippet) de )?b[uú]squeda")
_READ = re.compile(r"(?i)성공|열림|열렸|열었|읽음|\bok\b|\bsuccess|^\s*yes\b|\bopened\b")
# 결과 칸이 아니라 설명 글에서는 열기에 대한 말만(주제 이야기의 '오류'·숫자를 실패로 읽지 않게)
_FAILED_PROSE = re.compile(r"(?i)(?:열기|접속|연결|열람|불러오기) ?(?:실패|오류|거부)|econn|http (?:4|5)\d\d|" + _CANNOT_OPEN)
_READ_PROSE = re.compile(r"열어 ?읽음|열어 ?봄|전문 읽음")
# 성공 낱말 바로 앞뒤의 부정(위 표에 없는 꼴의 안전망)
_NEG_BEFORE = re.compile(r"(?i)(?:안|못|미|\bnot|\bno|\bnever|n['’]t) ?$")
_NEG_AFTER = re.compile(r"^[^,;.()—]{0,5}(?:않|못|아님|아니|없|안 ?됨)")


def verdict(text, prose=False):
    """글 하나의 판정(READ·FAILED·NO_TEXT·NOT_OPENED·UNSURE) 또는 None(적힌 것 없음). prose면 결과 칸이 아닌 설명 글.
    모른다는 말과 부정이 성공 낱말보다 먼저. 성공은 그 낱말에 부정이 붙지 않았을 때만."""
    text = _NO_PROBLEM.sub(" ", text or "")
    if _PARTIAL.search(text):
        return None
    if _UNSURE.search(text):
        return UNSURE
    for what, pat in ((NO_TEXT, _NO_TEXT), (FAILED, _FAILED_PROSE if prose else _FAILED), (NOT_OPENED, _NOT_OPENED)):
        if pat.search(text):
            return what
    hits = list((_READ_PROSE if prose else _READ).finditer(text))
    if any(_NEG_BEFORE.search(text[:m.start()]) or _NEG_AFTER.search(text[m.end():]) for m in hits):
        return UNSURE
    return READ if hits else None


class Said:
    """주소(열쇠)마다 원본이 적은 판정. 문서 하나 안에서는 한 번이라도 읽었으면 읽음, 문서끼리는 실패·열지 않음이 이김."""

    def __init__(self, key_of):
        self.key_of, self.of = key_of, {}
        self.docs = []           # 문서마다 {열쇠: [판정, …]}(적힌 차례, 판정이 없는 줄은 None)과 호출 기록인지

    def get(self, url):
        return self.of.get(self.key_of(url))

    def add_document(self, where, rows, calls=False):
        """rows: [(주소, 판정 또는 None, 원본 글)]. calls: 연 것을 한 번에 한 줄씩 차례로 적은 문서(검색 기록, 답의 '연 곳')."""
        doc, lines = {}, {}
        self.docs.append((calls, lines))
        for url, what, text in rows:
            k = self.key_of(url)
            lines.setdefault(k, []).append((what, " ".join(text.split()), where) if what else None)
            if what and (k not in doc or what == READ):
                doc[k] = (what, " ".join(text.split()), where)
        for k, v in doc.items():
            if k not in self.of or (self.of[k][0] == READ and v[0] != READ):
                self.of[k] = v


    def per_call(self, url, oks):
        """같은 주소를 여러 번 연 호출(oks: 실행 기록의 결과, 차례대로)마다 원본의 판정. 호출마다 따로 정하고 섞지 않음.
        - 호출 수와 줄 수가 같은 호출 기록이 있으면 차례대로 짝지음(여럿이면 실패·열지 않음이 이김)
        - 수가 다르면 주소 하나의 판정을 씀. 다만 실패도 성공도 적혀 있는데 실행 기록에 오류가 없으면 어느 번이 실패인지 모르므로
          마지막 것만 성공으로, 나머지는 미확인으로"""
        k, whole = self.key_of(url), self.get(url)
        if len(oks) == 1:
            return [whole]
        docs = [(calls, lines[k]) for calls, lines in self.docs if k in lines]
        paired = [rows for calls, rows in docs if calls and len(rows) == len(oks)]
        if paired:
            out = [next((v for v in at if v and v[0] != READ), None) or next((v for v in at if v), None) for at in zip(*paired)]
            # 다른 문서가 실패라고만 하는데 짝지은 기록에는 실패가 없으면 그 문서를 따름
            other = next((rows[0] for calls, rows in docs if rows not in paired and all(v and v[0] != READ for v in rows)), None)
            return [other] * len(oks) if other and all(v is None or v[0] == READ for v in out) else out
        if whole is None or whole[0] != READ:
            return [whole] * len(oks)
        failed = next((v for calls, rows in docs if calls for v in rows if v and v[0] != READ), None)
        if failed and False not in oks:
            return [(UNSURE, f"{failed[1]} (여러 번 연 것 가운데 어느 번인지 모름)", failed[2])] * (len(oks) - 1) + [whole]
        return [None if ok is False else whole for ok in oks]     # 다시 열어 성공한 주소의 앞선 실패는 어긋남이 아님


def answer_rows(answer_text, opened=()):
    """답의 '검색과 연 곳' 절에서 주소의 판정이 적힌 줄. 주소가 여럿이면 넘겨 열기(A → B)일 때만.
    opened: 실행 기록에서 연 주소들. "→ 사이트 이름"만 적힌 넘김은 그 사이트에서 연 주소가 하나일 때 그 주소로 봄."""
    part = re.split(r"^#+ .*검색과 연 곳.*$", answer_text or "", maxsplit=1, flags=re.M)
    out = []
    for line in (part[1].splitlines() if len(part) > 1 else []):
        urls = urls_in(line)
        rest = re.sub(r"https?://\S+", " ", line)
        if not urls or (len(urls) > 1 and "→" not in line):
            continue
        what = verdict(rest)
        if what is None and len(urls) == 1 and re.fullmatch(r"\W*(?:\d+[.)])?\s*(?:연 곳|열람) *:\W*", rest):
            what = READ                        # "연 곳: 주소"뿐인 줄
        hop = re.search(r"→ *([a-z0-9.-]+\.[a-z]{2,})\b(?!/)", line)
        same_site = {u for u in opened if hop and urlsplit(u).netloc.lower() == hop.group(1)}
        out += [(u, what, line.strip()) for u in urls + (list(same_site) if len(same_site) == 1 else [])]
    return out


def decide(ok, said):
    """읽기 사건의 (결과, 덧붙임). ok: 실행 기록에서 오류 없이 끝났나(None은 모름), said: 원본의 (판정, 글, 문서) 또는 None."""
    what, text, where = said or (None, "", "")
    quote = f"{where}에 적은 것: {text}" if said else None
    if ok is None:
        return (what if what in (READ, FAILED, NO_TEXT) else "open-unknown"), quote
    if ok and what in (FAILED, NO_TEXT, NOT_OPENED, UNSURE):
        return ("open-unknown" if what in (NOT_OPENED, UNSURE) else what), f"{CONFLICT}실행 기록은 오류 없이 끝남, {quote}"
    if not ok and what == READ:
        return FAILED, f"{CONFLICT}실행 기록은 오류로 끝남, {quote}"
    return (READ, None) if ok else (FAILED, quote or "도구가 오류로 끝남")
