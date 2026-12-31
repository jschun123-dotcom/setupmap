"""웹 페이지에서 제목·한 줄·고리를 읽는다. 본문은 판정할 때만(content) 넘기고 어디에도 적지 않는다."""
import re
from html.parser import HTMLParser
from urllib.parse import urldefrag, urljoin, urlsplit

from . import Fetcher, Found, line, shut


SKIP = {"script", "style", "nav", "header", "footer", "noscript", "svg", "form", "template"}  # 본문이 아닌 곳


class _Reader(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.title, self.about, self.links, self._in, self._href, self._text = "", "", [], None, None, ""
        self.body, self._skip = [], 0

    def handle_starttag(self, tag, attrs):
        got = dict(attrs)
        self._skip += tag in SKIP
        if tag == "title" and not self.title:
            self._in = "title"
        elif tag == "meta" and (got.get("name") or got.get("property") or "").lower() in ("description", "og:description"):
            self.about = self.about or got.get("content") or ""
        elif tag == "a" and got.get("href"):
            self._href, self._text = got["href"], ""

    def handle_endtag(self, tag):
        if tag in SKIP and self._skip:
            self._skip -= 1
        if tag == "title":
            self._in = None
        elif tag == "a" and self._href:
            self.links.append((self._href, " ".join(self._text.split())))
            self._href = None

    def handle_data(self, data):
        if self._in == "title":
            self.title += data
            return
        if self._href:
            self._text += data
        if not self._skip:
            self.body.append(data)


def _parse(text: str) -> _Reader:
    reader = _Reader()
    reader.feed(text)
    return reader


def read(fetcher: Fetcher, url: str) -> str:
    """제목과 한 줄."""
    got = fetcher.get(url)
    page = _parse(got.text)
    return line(page.title or urlsplit(got.url).netloc, page.about)


def content(fetcher: Fetcher, url: str) -> tuple[str, str]:
    """화면의 본문. 글이 아닌 파일이면 빈 글."""
    text = fetcher.get(url, recent=True).text
    return "본문", "" if "\0" in text or text.startswith("%PDF") else " ".join(_parse(text).body)


def links(fetcher: Fetcher, url: str, query: str, limit: int) -> tuple[str, list[Found]]:
    """(그 화면의 제목과 한 줄, 찾는 낱말이 든 고리들)."""
    got = fetcher.get(url)
    page, words, found = _parse(got.text), _words(query), {}
    for href, text in page.links:
        try:
            full = urldefrag(urljoin(got.url, href)).url
            parts = urlsplit(full)
        except ValueError:
            continue
        if parts.scheme in ("http", "https") and parts.hostname and full != got.url and len(text) >= 3 \
                and len(full) <= 2000 and _touches(words, _words(text)) \
                and not (shut.shut(full) or shut.repo(full) and fetcher.leads_to_shut(full)):
            found.setdefault(full, Found(text[:300], full, line(text), parts.netloc.rpartition("@")[2][:300]))
    return line(page.title or urlsplit(got.url).netloc, page.about), list(found.values())[:limit]


def _words(text: str) -> set[str]:
    return {w for w in re.split(r"[\W_]+", text.lower()) if len(w) > 1}


def _touches(a: set[str], b: set[str]) -> bool:
    """한쪽 낱말이 다른 쪽 낱말로 시작하면 같은 말로 본다. 조사가 붙은 말("화분에"와 "화분")을 놓치지 않게."""
    return any(x.startswith(y) or y.startswith(x) for x in a for y in b)
