"""판정할 때만 잠깐 읽는 실제 내용 (점검 1번, FR-025). README·초록·본문의 앞부분을 돌려주고 어디에도 적지 않는다.

부르는 쪽은 언어 모델에 넘긴 뒤 버린다. 기록에는 무엇을 읽었는지(README·초록·본문)만 남긴다.
"""
import re

from . import Blocked, Fetcher, epo, github, huggingface, openalex, page, patents

LINE_ONLY = "제목과 한 줄"
COPIED = 60  # 이만큼 이어서 옮겨 적은 글은 지운다. 원문은 저장하지 않는다(FR-025)
SHORT = 40  # 이보다 짧으면 읽은 것으로 치지 않는다(빈 README, 화면을 스크립트로 그리는 곳)


def read(fetcher: Fetcher, url: str | None, tokens: int) -> tuple[str, str]:
    """(무엇을 읽었나, 그 앞부분). 읽지 못해도 판정은 한 줄로 이어 가므로 예외를 내지 않는다."""
    if not url or tokens <= 0:
        return LINE_ONLY, ""
    try:
        what, text = (openalex.content(fetcher, url) or github.content(fetcher, url) or huggingface.content(fetcher, url)
                      or patents.content(fetcher, url) or epo.content(fetcher, url) or page.content(fetcher, url))
    except Blocked:
        return LINE_ONLY, ""
    text = cut(plain(text), tokens)
    return (what, text) if len(text) >= SHORT else (LINE_ONLY, "")


# 표시(배지·그림·주석·코드)는 고르는 데 쓰이지 않으면서 토큰만 쓴다
_NOISE = [(re.compile(p, f), to) for p, f, to in (
    (r"\A---\n.*?\n---\n", re.S, ""), (r"<!--.*?-->", re.S, " "), (r"^(```|~~~).*?^\1[^\n]*$", re.S | re.M, " "),
    (r"^\.\. [^\n]*(\n[ \t]+[^\n]*)*", re.M, " "), (r"!\[[^\]]*\]\([^)]*\)", 0, " "), (r"\[([^\]]*)\]\([^)]*\)", 0, r"\1"),
    (r"</?[a-zA-Z][^<>]*>", 0, " "), (r"https?://\S+", 0, " "), (r"[-=~*_#|`]{2,}", 0, " "))]


def plain(text: str) -> str:
    text = text.replace("\r\n", "\n")
    for pattern, to in _NOISE:
        text = pattern.sub(to, text)
    return " ".join(text.split())


def cost(text: str) -> float:
    """토큰 어림: 영어는 네 글자에 하나, 한글 같은 글자는 하나에 하나."""
    return sum(0.25 if c.isascii() else 1 for c in text)


def cut(text: str, tokens: int) -> str:
    spent = 0.0
    for n, c in enumerate(text):
        spent += 0.25 if c.isascii() else 1
        if spent > tokens:
            return text[:n].rpartition(" ")[0] or text[:n]
    return text


def own_words(reason: str, text: str) -> str:
    """읽은 글에서 길게 옮겨 적은 곳을 지운다. 지시문만으로는 막히지 않을 수 있다."""
    said, text, out, n = " ".join(reason.split()), " ".join(text.split()), "", 0
    while n < len(said):
        end = n + COPIED
        if end <= len(said) and said[n:end] in text:
            while end < len(said) and said[n:end + 1] in text:
                end += 1
            out, n = out + "(옮긴 글 지움)", end
        else:
            out, n = out + said[n], n + 1
    return out
