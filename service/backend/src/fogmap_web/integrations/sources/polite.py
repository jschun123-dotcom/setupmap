"""예절을 지키는 가져오기 (FR-026). 바깥 글을 가져오는 길은 모두 여기를 지난다.

- robots.txt 가 막으면 열지 않는다. 받을 수 없으면(5xx·연결 안 됨) 막힌 것으로 본다(RFC 9309).
  돌려 적은 주소(점 구간, 퍼센트, 겹친 빗금)는 풀어서도 견준다. 받는 쪽이 어떻게 풀지 모르므로 하나라도 막히면 열지 않는다.
- 곳마다 간격을 지킨다: 운영자 설정과 Crawl-delay 가운데 긴 쪽. 둘 다 없으면 지킬 간격을 몰라 열지 않는다.
- 횟수 제한은 사이트가 알려 준 남은 횟수와 풀리는 때를 따른다. 다 쓰면 그때까지 묻지 않는다. GitHub 는 검색과 읽기를 따로 센다
  (docs.github.com/rest/using-the-rest-api/rate-limits-for-the-rest-api, 2026-12-23 확인).
- 안쪽 주소(파드·서버·이 컴퓨터)는 열지 않는다. 확인한 주소로 바로 이어, 이름이 중간에 바뀌어도 새지 않게 한다.
못 연 것은 모두 Blocked 이고, 부르는 쪽이 이유와 함께 못 본 곳으로 남긴다.
"""
import datetime
import ipaddress
import json
import logging
import re
import socket
import tempfile
import threading
import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass, replace
from typing import BinaryIO
from urllib.parse import quote, urljoin, urlsplit

import httpx

from ...settings import load
from . import openalex_access, ops_access, shut

AGENT = "setup-research"
HEADERS = {"User-Agent": f"{AGENT}/1.0", "Accept-Language": "ko,en;q=0.8"}
TIMEOUT = httpx.Timeout(20, connect=10)
MAX_BYTES = 2_000_000
MAX_HOPS = 5
PULL_SECONDS = 20  # 큰 파일 하나를 받는 시간의 위. 그동안 다른 스레드가 묻지 못한다
MAX_DELAY = 30  # 이보다 긴 간격을 바라는 곳은 이번에 열지 않는다. 종료 신호를 받고 끝낼 수 있는 시간 안쪽이다
ROBOTS_KEEP = 24 * 3600
KEEP_PAGES, KEEP_CHARS, KEEP_SECONDS = 40, 300_000, 600  # 방금 연 화면을 판정할 때 다시 묻지 않으려고 메모리에만 잠깐 둔다
AT_LEAST = {"api.mwmbl.org": 1.0}  # robots 에는 없고 그곳의 문서에만 적힌 간격(초). 운영자 설정이 더 짧아도 지킨다
COOL_DOWN = 600  # 그만하라는 답을 받았는데 언제 풀리는지 모를 때 다시 두드리지 않는 시간
GITHUB_API = "api.github.com"
SEARCH_WAIT = 65  # GitHub 검색과 유럽 특허청은 1분마다 새로 세므로 이 안에 풀리면 기다렸다 묻는다. GitHub 읽기는 한 시간이라 기다리지 않는다
WAITED = (f"{GITHUB_API} search", ops_access.HOST)
# 열쇠의 한 시간 5,000번은 그 열쇠를 만든 사람이 함께 쓴다(docs.github.com 의 같은 쪽). 이만큼은 사람 몫으로 남긴다(12-23 담당자)
GITHUB_RESERVE = 1000
SENDABLE = re.compile(r"[\x21-\x7e]+")  # 머리말에 실을 수 있는 열쇠. 붙여 넣다 다른 글자가 섞이면 요청이 모두 실패한다
LONG_KEEP = 24 * 3600  # 저장소의 README 를 조사들 사이에서도 다시 받지 않는 시간. 메모리에만 두고 적지 않는다. 시작값 [추론]
LONG_PAGES, LONG_CHARS = 200, 50_000
KST = datetime.timezone(datetime.timedelta(hours=9))

log = logging.getLogger(__name__)

OUT_OF_TIME = "정해 둔 시간 안에 다 읽지 못함"
NO_INTERVAL = "요청 간격 미정이라 열지 않음"


class Blocked(Exception):
    """kind 는 사건 종류(blocked_robots·blocked_rate), reason 은 화면에 보이는 이유."""

    def __init__(self, kind: str, reason: str, site: str, gone: bool = False, limited: bool = False):
        super().__init__(reason)
        self.limited = limited  # 횟수 제한에 걸림
        self.gone = gone  # 그런 주소가 없음(이름이 없거나 404·410). 막힌 것과 다르다
        self.kind, self.reason, self.site = kind, reason, site


class Stopped(Exception):
    """기다리는 동안 종료 신호가 왔다."""


class _Later(Exception):
    """잠깐 쉬었다 같은 것을 다시 묻는다. 잠금을 놓고 쉬어야 다른 곳을 보는 스레드가 멈추지 않는다."""

    def __init__(self, seconds: float):
        super().__init__(seconds)
        self.seconds = seconds


@dataclass(frozen=True)
class Page:
    status: int
    url: str
    text: str
    passed: tuple[str, ...] = ()  # 처음 물은 주소부터 거쳐 온 주소들


class Rules:
    """robots.txt 한 벌에서 우리에게 해당하는 것."""

    def __init__(self, text: str):
        groups, names, rules, open_group = [], [], None, False
        for raw in text.splitlines():
            key, _, value = raw.partition("#")[0].partition(":")
            key, value = key.strip().lower(), value.strip()
            if key == "user-agent":
                if not open_group:
                    names, rules = [], []
                    groups.append((names, rules))
                names.append(value.lower())
                open_group = True
            elif key in ("allow", "disallow", "crawl-delay") and rules is not None:
                rules.append((key, value))
                open_group = False
        mine = [r for n, r in groups if any(x != "*" and x and AGENT.startswith(x) for x in n)] \
            or [r for n, r in groups if "*" in n]
        rules = [x for r in mine for x in r]
        paths = [(k == "allow", v) for k, v in rules if k != "crawl-delay" and v]
        self._as_sent, self._undone = ([(len(r), ok, _pattern(r)) for ok, r in ((ok, _respell(v, how)) for ok, v in paths)] for how in (_spell, _undo))
        delays = [float(v) for k, v in rules if k == "crawl-delay" and re.fullmatch(r"\d+(\.\d+)?", v)]
        self.delay = max(delays) if delays else None

    def allows(self, sent: str) -> bool:
        """보내는 경로와 물음표 뒤. RFC 9309 의 견줌과, 경로를 끝까지 푼 것 둘(점 구간을 둔 것과 푼 것)이 모두 허용해야 참. 너무 겹쳐 적은 주소면 shut.TooDeep."""
        path, mark, query = sent.partition("?")
        query = mark + _spell(query)
        end = "/" if re.search(r"(^|/)\.{0,2}$", shut.unwrap(path).replace("\\", "/")) else ""  # 폴더로 끝나는 주소
        ways = ["/" + "/".join(way) for way in shut.steps(shut.unwrap(path, "surrogateescape"))]
        return _allowed(self._as_sent, _spell(path) + query) and all(
            _allowed(self._undone, _quoted(w if w.endswith("/") else w + end) + query) for w in ways)


def _allowed(rules: list[tuple[int, bool, re.Pattern]], path: str) -> bool:
    """가장 길게 맞는 줄을 따르고, 길이가 같으면 허용. 길이는 적힌 글이 아니라 견줄 때 쓰는 글의 것이다."""
    hits = [(size, ok) for size, ok, pattern in rules if pattern.match(path)]
    return max(hits)[1] if hits else True


def _respell(rule: str, how: Callable[[str], str]) -> str:
    """규칙 줄을 견줄 주소와 같은 법으로 적은 글. 기호 *와 끝의 $는 그대로 두고, 물음표 뒤는 언제나 _spell 이다."""
    end = "$" if rule.endswith("$") else ""
    path, mark, query = rule.removesuffix("$").partition("?")
    return "*".join(map(how, path.split("*"))) + mark + "*".join(map(_spell, query.split("*"))) + end


def _pattern(rule: str) -> re.Pattern:
    end = rule.endswith("$")
    body = ".*".join(re.escape(p) for p in (rule[:-1] if end else rule).split("*"))
    return re.compile(body + ("$" if end else ""), re.S)


def _spell(text: str) -> str:
    """RFC 9309 2.2.2 의 적는 법: ASCII 밖은 퍼센트로, 퍼센트로 적을 까닭이 없는 글자는 풀어서. 글자 *와 $는 규칙의 기호와 섞이지 않게 퍼센트로."""
    text = quote(text, safe="%/?#[]@:!&'()+,;=")
    return re.sub("%([0-9A-Fa-f]{2})", lambda m: c if re.fullmatch(r"[A-Za-z0-9._~-]", c := chr(int(m[1], 16))) else m[0].upper(), text)


def _undo(text: str) -> str:
    """퍼센트로 적은 것을 끝까지 풀어, 어떻게 적었든 같은 글로."""
    try:
        return _quoted(shut.unwrap(text, "surrogateescape"))
    except shut.TooDeep:
        return _spell(text)  # 규칙 줄에만 있는 일. 이런 주소는 어차피 열지 않는다


def _quoted(text: str) -> str:
    return quote(text, safe="/[]@:!&'()+,;=", errors="surrogateescape")


def public_address(host: str) -> str:
    """이름을 풀어 바깥 주소 하나. 하나라도 안쪽이면 거절."""
    found = {i[4][0] for i in socket.getaddrinfo(host, None, type=socket.SOCK_STREAM)}
    if not found or any(not ipaddress.ip_address(a.partition("%")[0]).is_global for a in found):
        raise ValueError("안쪽 주소")
    return sorted(found, key=lambda a: ":" in a)[0]


class Fetcher:
    """작업 루프가 하나를 오래 들고 쓴다. 곳마다의 마지막 요청 시각을 기억해야 하기 때문."""

    def __init__(self, transport: httpx.BaseTransport | None = None, resolve: Callable[[str], str] = public_address,
                 stop: threading.Event | None = None, clock: Callable[[], float] = time.monotonic,
                 wall: Callable[[], float] = time.time):
        self._client = httpx.Client(timeout=TIMEOUT, headers=HEADERS, transport=transport, follow_redirects=False)
        self._resolve, self._stop, self._clock, self._wall = resolve, stop or threading.Event(), clock, wall
        self._robots: dict[str, tuple[float, Rules | None]] = {}
        self._last: dict[str, float] = {}
        self._cool: dict[str, tuple[float, str]] = {}  # 셈 → (다시 물을 수 있는 때, 그때까지의 까닭)
        self._left: dict[str, tuple[float, int]] = {}  # 셈 → (새로 세는 때, 사이트가 알려 준 남은 횟수)
        self._long: dict[str, tuple[float, Page]] = {}
        self._refused_key = ""  # GitHub 이 받지 않은 열쇠. 기한이 지났으면 열쇠 없이 이어 간다
        self._refused_openalex = ""
        self._ops = ops_access.Access(clock, wall)
        self._openalex = openalex_access.Rest(clock)
        self._kept: dict[tuple[str, str], tuple[float, Page]] = {}
        self._named: dict[str, tuple[float, tuple[str, ...]]] = {}  # 저장소 → 지금 이름까지 거쳐 온 화면 주소들. 막는 목록이 있을 때만
        self._until = threading.local()  # 이 스레드가 지금 하는 일의 마감 시각(within)
        self._one_at_a_time = threading.RLock()  # 조사와 추가 조사 스레드가 함께 써도 간격을 지키게
        self.min_interval: float | None = None  # 초. 운영자 설정 crawl.min_interval_ms

    @contextmanager
    def within(self, seconds: float) -> Iterator[None]:
        """이 안에서 묻는 것은 모두 합해 이 초 안에. 넘으면 더 묻지 않고, 받던 것도 끊고 Blocked. 다른 스레드의 물음에는 걸리지 않는다."""
        before = getattr(self._until, "at", None)
        end = self._clock() + seconds
        self._until.at = end if before is None else min(before, end)
        try:
            yield
        finally:
            self._until.at = before

    def in_time(self) -> None:
        """받은 것을 풀고 읽는 쪽이 고리마다 부른다. within 의 마감이 지났으면 Blocked."""
        self._remains("")

    def _wait_within(self, seconds: float, site: str) -> bool:
        """그만큼 기다린다. 마감까지 남은 시간보다 길면 기다리지 않고 Blocked. 종료 신호를 받으면 참."""
        remains = self._remains(site)
        if remains is not None and seconds >= remains:
            raise Blocked("blocked_rate", OUT_OF_TIME, site)
        return self._stop.wait(seconds)

    def _remains(self, site: str) -> float | None:
        """마감까지 남은 초. 마감이 없으면 None, 지났으면 Blocked."""
        until = getattr(self._until, "at", None)
        if until is None:
            return None
        if (left := until - self._clock()) <= 0:
            raise Blocked("blocked_rate", OUT_OF_TIME, site)
        return left

    def get(self, url: str, accept: str = "text/html,application/json;q=0.9", recent: bool = False) -> Page:
        """recent: 방금 연 것이 메모리에 있으면 다시 묻지 않는다. 판정할 때만 쓴다. 여는 일은 언제나 새로 묻는다."""
        self._refuse(url)
        key = (url, accept)
        with self._one_at_a_time:
            until, kept = self._kept.get(key, (0, None))
            if recent and kept and until > self._clock():
                return self._still_open(kept)
        page = self._follow(url, accept)
        with self._one_at_a_time:
            self._kept = {k: v for k, v in self._kept.items() if v[0] > self._clock() and k != key}
            if len(page.text) <= KEEP_CHARS:
                self._kept[key] = (self._clock() + KEEP_SECONDS, page)
                while len(self._kept) > KEEP_PAGES:
                    del self._kept[next(iter(self._kept))]
        return page

    def get_once(self, url: str, accept: str) -> Page:
        """LONG_KEEP 안에 연 적이 있으면 다시 묻지 않는다. 저장소의 README 에만 쓴다."""
        self._refuse(url)
        with self._one_at_a_time:
            until, page = self._long.get(url, (0, None))
            if page and until > self._clock():
                return self._still_open(page)
        page = self._follow(url, accept)
        page = replace(page, text=page.text[:LONG_CHARS])
        with self._one_at_a_time:
            self._long.pop(url, None)
            self._long[url] = (self._clock() + LONG_KEEP, page)
            while len(self._long) > LONG_PAGES:
                del self._long[next(iter(self._long))]
        return page

    def pull(self, url: str, limit: int) -> BinaryIO:
        """큰 파일 하나를 임시 파일로 받는다. 크기나 시간의 위에 닿으면 거기까지만. 처음으로 되감아 주고, 받는 쪽이 닫으면 지워진다."""
        into = tempfile.TemporaryFile()  # noqa: SIM115
        try:
            self._follow(url, "application/gzip,*/*;q=0.8", limit, into)
            into.seek(0)
        except BaseException:
            into.close()
            raise
        return into

    def left(self, url: str) -> int | None:
        """그 주소를 세는 곳에 남은 횟수. 사이트가 알려 준 적이 없거나 새로 셀 때가 지났으면 None."""
        with self._one_at_a_time:
            until, count = self._left.get(_pool(url), (0, None))
            return count if until > self._clock() else None

    def exists(self, url: str) -> bool | None:
        """주소가 실제로 있나. 같은 예절로 첫 조각만 받는다. 막히거나 답이 늦어 알 수 없으면 None."""
        try:
            self._follow(url, "text/html,*/*;q=0.8", limit=1)
        except Blocked as b:
            return False if b.gone else None
        return True

    def _follow(self, url: str, accept: str, limit: int = MAX_BYTES, into: BinaryIO | None = None) -> Page:
        passed: list[str] = []
        for _ in range(MAX_HOPS):
            self._refuse(url)
            page, moved = self._patiently(url, accept, limit, into)
            passed.append(url)
            if not moved:
                return replace(page, passed=tuple(passed))
            url = urljoin(url, moved)
        raise Blocked("blocked_rate", "주소가 계속 옮겨짐", _site(url))

    def leads_to_shut(self, url: str) -> bool:
        """그 주소가 평가에서 막은 곳으로 이어지나. 이름이 바뀐 저장소인지 확인하지 못해도 참."""
        try:
            self._refuse(url)
        except Blocked:
            return True
        return False

    def _refuse(self, url: str) -> None:
        """평가에서 막은 곳이면 Blocked. 목록이 비면 아무것도 묻지 않는다.

        이름이 바뀐 GitHub 저장소는 옛 주소로도 파일(raw)과 묶음(codeload)이 옮겨지지 않고 바로 나오고, API 는 이름 없는 번호 주소로
        옮긴다(2026-12-25 실제 응답). 새 이름은 화면 주소만 알려 주므로 저장소마다 한 번 물어 견준다. 확인하지 못하면 그 저장소는 읽지 않는다."""
        _refuse_shut(url)
        if (repo := shut.repo(url)) is None:
            return
        with self._one_at_a_time:
            until, passed = self._named.get(repo, (0, ()))
        if until <= self._clock():
            at, passed = f"https://github.com/{repo}", ()
            for _ in range(MAX_HOPS):
                try:
                    _, moved = self._patiently(at, "text/html", 1)
                except Blocked as b:
                    if not b.gone:
                        raise
                    moved = None  # 없는 저장소. 파일도 없다
                passed += (at,)
                if not moved:
                    break
                at = urljoin(at, moved)
            else:
                raise Blocked("blocked_rate", "주소가 계속 옮겨짐", _site(url))
            with self._one_at_a_time:
                self._named[repo] = (self._clock() + LONG_KEEP, passed)
        for at in passed:
            _refuse_shut(at)

    def _still_open(self, page: Page) -> Page:
        """받아 둔 화면을 다시 줄 때. 받은 뒤에 막았으면 거쳐 온 주소 하나만 막혀도 주지 않는다."""
        for url in page.passed:
            self._refuse(url)
        return page

    def _patiently(self, url: str, accept: str, limit: int, into: BinaryIO | None = None) -> tuple[Page | None, str | None]:
        while True:
            try:
                with self._one_at_a_time:
                    return self._once(url, accept, limit, into)
            except _Later as later:
                if self._wait_within(later.seconds, _site(url)):
                    raise Stopped() from None

    def _once(self, url: str, accept: str, limit: int = MAX_BYTES, into: BinaryIO | None = None) -> tuple[Page | None, str | None]:
        parts, site = urlsplit(url), _site(url)
        if parts.scheme not in ("http", "https") or not parts.hostname or parts.username or parts.password:
            raise Blocked("blocked_rate", "열 수 없는 주소", site)
        _refuse_shut(url)  # 옮겨진 주소도 한 걸음마다 여기를 지난다
        pool = _pool(url)
        until, why = self._cool.get(pool, (0, ""))
        if (left := until - self._clock()) > 0:
            if self._openalex.may_wait(pool, until):
                raise _Later(left)
            if pool not in WAITED or left > SEARCH_WAIT:
                raise Blocked("blocked_rate", why, site, limited=True)
            if self._wait_within(left, site):
                raise Stopped()
        try:
            self._resolve(parts.hostname)
        except socket.gaierror as e:
            # 이름을 푸는 서버가 잠깐 답하지 않는 것(EAI_AGAIN)은 없는 것이 아니다
            raise Blocked("blocked_rate", "사이트에 닿지 않음", site, gone=e.errno != socket.EAI_AGAIN) from None
        except (OSError, ValueError):
            pass  # 안쪽 주소 등. 아래에서 여는 쪽이 거절한다
        origin = f"{parts.scheme}://{parts.netloc}"
        rules = self._rules(origin, site)
        if rules is None:
            raise Blocked("blocked_robots", "자동 수집 규칙(robots)을 받을 수 없어 열지 않음", site)
        try:
            open_to_us = rules.allows(httpx.URL(url).raw_path.decode())  # 실제로 나가는 경로. 적힌 '..'은 여기서 풀린다
        except shut.TooDeep:
            raise Blocked("blocked_rate", "열 수 없는 주소", site) from None
        except (httpx.InvalidURL, ValueError):
            raise Blocked("blocked_rate", "사이트에 닿지 않음", site) from None
        if not open_to_us:
            raise Blocked("blocked_robots", "사이트가 자동 수집을 막음(robots)", site)
        waits = [d for d in (self.min_interval, rules.delay) if d is not None]
        if not waits:
            raise Blocked("blocked_rate", NO_INTERVAL, site)
        if max(waits) > MAX_DELAY:
            raise Blocked("blocked_rate", f"사이트가 바라는 간격이 {max(waits):g}초로 길어 열지 않음", site)
        gap, ops = max(*waits, AT_LEAST.get(site, 0)), ops_access.covers(url)
        if ops:
            self._ops_token(site, gap)
            gap = max(gap, self._ops.gap(url))
        self._wait(site, gap)
        response, text = self._send(url, accept, site, limit, into=into)
        if ops and ops_access.expired(response.status_code, text):  # 20분이 지나기 전에도 끝날 수 있다. 한 번만 새로 받는다
            self._ops.drop()
            self._ops_token(site, gap)
            self._wait(site, gap)
            response, text = self._send(url, accept, site, limit)
        if openalex_access.covers(url):
            refused = self._openalex_rest(pool, response, text)
        else:
            refused = self._ops_rest(url, response) if ops else self._count(pool, response, text)
        if refused:
            raise Blocked("blocked_rate", self._cool[pool][1], site, limited=True)
        if response.is_redirect:
            return None, response.headers["location"]
        if response.status_code != 200:
            raise Blocked("blocked_rate", f"사이트가 열어 주지 않음({response.status_code})", site,
                          # 특허청은 찾은 것이 없을 때와 주소가 틀렸을 때가 모두 404 다. 틀린 것을 0건으로 읽지 않는다
                          gone=response.status_code in (404, 410) and (not ops or "SERVER.EntityNotFound" in text))
        return Page(200, url, text), None

    def _count(self, pool: str, response: httpx.Response, text: str) -> bool:
        """답의 머리말에서 남은 횟수와 풀리는 때를 읽어 둔다. 이번 물음이 횟수 때문에 거절됐으면 참."""
        head, code = response.headers, response.status_code
        count, later = _whole(head.get("x-ratelimit-remaining")), _whole(head.get("retry-after"))
        if count is not None and pool == f"{GITHUB_API} core" and "authorization" in response.request.headers:
            count = max(0, count - GITHUB_RESERVE)
        none_left = count == 0
        refused = code == 429 or code == 403 and (none_left or later is not None or pool.startswith(GITHUB_API) and "rate limit" in text.lower())
        reset = _whole(head.get("x-ratelimit-reset"))
        # 풀리는 때는 1970년부터 센 초(GitHub)다. 하루를 넘거나 지난 때면 다른 뜻으로 쓴 곳이라 믿지 않는다
        wait = reset - self._wall() if reset is not None else None
        wait = wait + 1 if wait is not None and -5 < wait <= 24 * 3600 else None
        if wait is not None and count is not None:
            self._left[pool] = (self._clock() + wait, count)
        if refused and later is not None:
            wait = later
        elif not none_left:
            wait = None
        if refused or wait is not None:
            at = datetime.datetime.fromtimestamp(self._wall() + (wait or 0), KST) + datetime.timedelta(seconds=59)
            self._cool[pool] = (self._clock() + (COOL_DOWN if wait is None else max(wait, 1)),
                                "요청 속도 제한에 걸림" if wait is None else f"횟수 제한으로 못 봄, {at:%H:%M}부터 다시 됨")
        return refused

    def _ops_token(self, site: str, gap: float) -> None:
        """유럽 특허청의 접속 토큰이 없거나 끝나 가면 새로 받는다."""
        if self._ops.token():
            return
        if (basic := self._ops.basic()) is None:
            raise Blocked("blocked_rate", ops_access.REFUSED, site)
        self._wait(site, gap)
        response, text = self._send(ops_access.TOKEN_URL, "application/json", site, basic=basic)
        if response.status_code in (400, 401):
            self._ops.refuse()
            log.warning("유럽 특허청 열쇠를 받지 않음(틀리거나 막힘). 이곳 없이 이어 감")
            raise Blocked("blocked_rate", ops_access.REFUSED, site)
        if self._ops_rest(ops_access.TOKEN_URL, response):
            raise Blocked("blocked_rate", self._cool[ops_access.HOST][1], site, limited=True)
        try:
            kept = response.status_code == 200 and self._ops.keep(json.loads(text))
        except ValueError:
            kept = False
        if not kept:
            raise Blocked("blocked_rate", f"유럽 특허청의 접속 토큰을 받지 못함({response.status_code})", site)

    def _ops_rest(self, url: str, response: httpx.Response) -> bool:
        """유럽 특허청이 알려 준 한도를 따른다. 이번 물음이 거절됐으면 참."""
        if rest := self._ops.rest(url, response.status_code, response.headers):
            at = datetime.datetime.fromtimestamp(self._wall() + rest[0], KST) + datetime.timedelta(seconds=59)
            self._cool[ops_access.HOST] = (self._clock() + rest[0], f"{rest[1]}, {at:%m-%d %H:%M}부터 다시 됨")
        return rest is not None and response.status_code != 200

    def _openalex_rest(self, pool: str, response: httpx.Response, text: str) -> bool:
        """논문 목록의 429 를 따른다. 잠깐 쉬면 되는 것은 _Later, 이번에 더 묻지 않을 것은 참."""
        if response.status_code != 429:
            return False
        rest = self._openalex.after(pool, response.headers, text)
        until = self._clock() + (rest[0] if rest else COOL_DOWN)
        at = datetime.datetime.fromtimestamp(self._wall() + (rest[0] if rest else 0), KST) + datetime.timedelta(seconds=59)
        self._cool[pool] = (until, f"{rest[1]}, {at:%m-%d %H:%M}부터 다시 됨" if rest else "요청 속도 제한에 걸림")
        if self._openalex.may_wait(pool, until):
            raise _Later(until - self._clock())
        return True

    def _openalex_key(self, url: str) -> str:
        """OpenAlex 에만 보내는 열쇠. 없거나 거절됐으면 빈 글이고 열쇠 없이 묻는다."""
        key = load().openalex_key.strip() if openalex_access.covers(url) else ""
        if key and key != self._refused_openalex and not SENDABLE.fullmatch(key):
            self._refuse_openalex(key)
        return "" if key == self._refused_openalex else key

    def _refuse_openalex(self, key: str) -> None:
        self._refused_openalex = key
        log.warning("OpenAlex 열쇠를 받지 않음(틀렸거나 막힘). 열쇠 없이 이어 감")

    def _github_key(self, target: httpx.URL) -> str:
        """GitHub API 에만 보내는 열쇠. 없으면 빈 글이고 지금처럼 열쇠 없이 묻는다."""
        key = load().github_token.strip() if target.scheme == "https" and target.netloc == GITHUB_API.encode() else ""
        if key and key != self._refused_key and not SENDABLE.fullmatch(key):
            self._refuse_github(key)
        return "" if key == self._refused_key else key

    def _refuse_github(self, key: str) -> None:
        self._refused_key = key
        log.warning("GitHub 열쇠를 받지 않음(기한이 지났거나 틀림). 열쇠 없이 이어 감")

    def _wait(self, site: str, seconds: float) -> None:
        left = self._last.get(site, float("-inf")) + seconds - self._clock()
        if left > 0 and self._wait_within(left, site):
            raise Stopped()

    def _rules(self, origin: str, site: str) -> Rules | None:
        kept = self._robots.get(origin)
        if kept and kept[0] > self._clock():
            return kept[1]
        url, rules = origin + "/robots.txt", None
        try:
            for _ in range(MAX_HOPS):
                response, text = self._send(url, "text/plain", site)
                if not response.is_redirect:
                    if response.status_code < 500 and response.status_code != 429:
                        rules = Rules(text if response.status_code == 200 else "")
                    break
                url = urljoin(url, response.headers["location"])
        except Blocked:
            self._remains(site)  # 우리 마감에 걸린 것이면 그곳이 규칙을 안 준 것으로 기억하지 않는다
        # 받지 못한 것은 짧게만 기억해 곧 다시 본다
        self._robots[origin] = (self._clock() + (ROBOTS_KEEP if rules else COOL_DOWN), rules)
        return rules

    def _send(self, url: str, accept: str, site: str, limit: int = MAX_BYTES, basic: str = "", into: BinaryIO | None = None) -> tuple[httpx.Response, str]:
        """basic: 유럽 특허청의 토큰을 받을 때만. 열쇠는 주소를 보고 여기서만 붙이므로 다른 곳으로 옮겨져도 따라가지 않는다."""
        target = httpx.URL(url)
        remains = self._remains(site)
        try:
            address = self._resolve(target.host)
            key, paper_key = self._github_key(target), self._openalex_key(url)
            bearer = key or paper_key or (self._ops.token() if ops_access.covers(url) else "")
            said = basic or (f"Bearer {bearer}" if bearer else "")
            request = self._client.build_request("POST" if basic else "GET", target.copy_with(host=address), headers={
                "Host": target.netloc.decode(), "Accept": accept, **({"Authorization": said} if said else {})},
                data=ops_access.GRANT if basic else None, extensions={"sni_hostname": target.host},
                timeout=httpx.USE_CLIENT_DEFAULT if remains is None else httpx.Timeout(min(20, remains / 3), connect=min(10, remains / 3)))  # 잇기, 첫 답, 몸통을 모두 기다려도 마감 안쪽
            self._last[site] = self._clock()
            response = self._client.send(request, stream=True)
            if key and response.status_code == 401:
                response.close()
                self._refuse_github(key)
                return self._send(url, accept, site, limit)
            if paper_key and response.status_code == 401:
                response.close()
                self._refuse_openalex(paper_key)
                return self._send(url, accept, site, limit)
            try:
                body = b""
                if into is not None and response.status_code == 200:
                    remains = self._remains(site)  # 잇고 첫 답을 기다린 만큼 줄어 있다
                    until = self._clock() + (PULL_SECONDS if remains is None else min(PULL_SECONDS, remains))
                    for chunk in response.iter_bytes():
                        into.write(chunk[:limit - into.tell()])
                        if into.tell() >= limit or self._clock() > until:
                            break
                    return response, ""
                for chunk in response.iter_bytes():
                    body += chunk
                    if len(body) >= limit:
                        body = body[:limit]
                        break
                    self._remains(site)
            finally:
                response.close()
                self._last[site] = self._clock()
        except (httpx.HTTPError, httpx.InvalidURL, OSError, ValueError):
            raise Blocked("blocked_rate", "사이트에 닿지 않음", site) from None
        return response, body.decode(response.charset_encoding or "utf-8", "replace")


def _refuse_shut(url: str) -> None:
    """평가에서 막은 곳이면 묻지 않고 Blocked. 메모리에 둔 것도 주지 않는다. 사이트를 통째로 막았으면 그 이름도 적지 않는다."""
    if shut.shut(url):
        site = _site(url)
        raise Blocked("blocked_rate", shut.REFUSED, shut.UNNAMED if shut.shut(f"https://{site}") else site)


def _pool(url: str) -> str:
    """횟수를 함께 세는 것들의 이름. GitHub API 와 OpenAlex 만 검색과 읽기를 따로 세고, 그 밖은 사이트 하나가 한 셈이다."""
    site = _site(url)
    if site == openalex_access.HOST:
        return openalex_access.pool(urlsplit(url).path)
    if site != GITHUB_API:
        return site
    return f"{site} search" if urlsplit(url).path.startswith("/search/") else f"{site} core"


def _whole(value: str | None) -> int | None:
    return int(value) if value and re.fullmatch(r"\d{1,12}", value) else None


def _site(url: str) -> str:
    try:
        return (urlsplit(url).netloc.rpartition("@")[2] or "알 수 없음")[:300]
    except ValueError:
        return "알 수 없음"
