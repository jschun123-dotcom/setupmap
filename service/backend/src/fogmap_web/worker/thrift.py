"""논문 목록(OpenAlex)의 검색을 아껴 쓴다 (결정 077 끝의 ②·③).

값은 부르는 횟수로 매기고 받는 수로는 매기지 않는다([추론] help.openalex.org/access/example-costs 의 표가 1,000번 단위).
그래서 한 번에 WIDE 개를 받아 저장해 두고 조금씩 나눠 쓴다. 새로 묻지 않는 물음도 앞의 결과에서 다음 것을 받으므로 후보가 줄지 않는다.
    1. 이 조사에서 거의 같은 것을 물었으면 그 결과의 다음 것
    2. 다른 조사가 같은 것을 물어 저장해 두었으면 그것
    3. 이 자리의 몫(SLOT_MOST)을 다 썼으면 앞의 물음 가운데 가장 가까운 것의 다음 것(비슷하면 같은 자리 먼저)
    4. 아니면 새로 묻는다
"""
import datetime
from collections.abc import Callable
from dataclasses import dataclass, field

from ..integrations.sources import Blocked, Fetcher, Found, openalex, shut
from . import wording

WIDE = 25  # 한 번에 받는 수
SLOT_MOST = 3  # 범위안 하나에서 자리마다 새로 묻는 수. 논문을 찾는 자리가 다섯이라 15번까지
CASE_MOST = 15  # 조사 한 건의 수. 이름으로 찾기(name_check, recheck)는 자리들이 쓰고 남은 만큼만
KEPT = "저장해 둔 결과를 씀, 받은 날 "  # 이유 칸에 적는 말. 이 말이 있으면 새로 묻지 않은 것
NOT_ASKED = "새로 묻지 않음"
NO_NAMES = f"논문 목록은 한 조사에 {CASE_MOST}번까지만 물어, 비교 목록에서 놓친 것을 이름으로 더 찾지 않음"
NO_NAME = f"논문 목록은 한 조사에 {CASE_MOST}번까지만 물어 이 이름으로는 {NOT_ASKED}"  # 모델이 아는 것(name_check). NOT_ASKED 로 끝나야 물은 수에 들지 않는다
NEAR, FULL = "앞에서 거의 같은 것을 물어 ", "이 자리의 검색 몫을 다 써서 "
KST = datetime.timezone(datetime.timedelta(hours=9))


@dataclass
class Answer:
    query: str  # 결과를 준 검색어
    found: list[Found]
    note: str = ""  # 새로 묻지 않았으면 그 까닭


@dataclass
class Papers:
    """볼 곳 하나를 찾는 동안의 셈."""
    asked: list[tuple[str, str]] = field(default_factory=list)  # 이 조사에서 물은 (검색어, 자리)
    shown: set[str] = field(default_factory=set)  # 이미 후보가 된 논문의 주소
    left: int | None = None  # 이 볼 곳이 새로 물을 수 있는 수. None 이면 세지 않음
    get: Callable = staticmethod(lambda query, count: None)
    put: Callable = staticmethod(lambda query, count, works: None)
    other_first: bool = False  # 이 자리에서 보통 검색어로만 물었나
    told: bool = False  # 몫을 다 써서 이름으로 찾지 않는다고 이미 적었나

    def reuse(self, query: str, label: str, per: int) -> Answer | None:
        """새로 묻지 않고 되면 그 답. None 이면 물어야 한다."""
        for before, _ in self.asked:
            if near(before, query) and (got := self._next(before, per, NEAR)):
                return got
        if kept := self._get(query, self._wide(per)):
            self.asked.append((query, label))
            return Answer(query, self._show(kept[0][:per]), _said("", kept[1]))
        if self.left == 0:
            close = sorted(self.asked, key=lambda a: (-len(_words(a[0]) & _words(query)), a[1] != label))
            return next((got for q in dict.fromkeys(q for q, _ in close) if (got := self._next(q, per, FULL)) and got.found), None) or Answer(query, [], FULL + NOT_ASKED)
        return None

    def ask(self, fetcher: Fetcher, query: str, label: str, per: int) -> list[Found]:
        self.asked.append((query, label))
        if self.left:
            self.left -= 1
        works = openalex.works(fetcher, query, self._wide(per))
        self.put(query, self._wide(per), works)  # 모든 조사가 나눠 쓰므로 막은 것까지 그대로 저장하고, 꺼낼 때만 뺀다
        return self._show(_open(works)[:per])

    def named(self, name: str, same: Callable[[Found], bool]) -> tuple[str, Found | None, str] | None:
        """받아 둔 결과에 그 이름이 있나. (그 결과를 준 검색어, 논문, 까닭). 그 이름으로 이미 물어 없던 것이면 논문이 None, 물어야 하면 None."""
        for query in dict.fromkeys(q for q, _ in self.asked):
            works, at = self._get(query, WIDE) or ([], None)
            if hit := next((f for f in map(openalex.found, works) if same(f)), None):
                return query, hit, _said("", at)
        if kept := self._get(name, WIDE):
            return name, next((f for f in map(openalex.found, kept[0]) if same(f)), None), _said("", kept[1])
        return None

    def by_name(self, fetcher: Fetcher, name: str, label: str, same: Callable[[Found], bool]) -> Answer:
        """그 이름으로 찾은 것. 받아 둔 것에 있으면 묻지 않고, 남은 몫이 없으면 막힌 것으로 알린다."""
        if got := self.named(name, same):
            query, hit, note = got
            return Answer(query, [hit] if hit else [openalex.found(w) for w in (self._get(name, WIDE) or ([],))[0]], note)
        if self.left == 0:
            raise Blocked("blocked_rate", NO_NAME, openalex.SITE)
        return Answer(name, self.ask(fetcher, name, label, WIDE))

    def _next(self, query: str, per: int, why: str) -> Answer | None:
        """앞의 결과에서 아직 후보가 아닌 것. 저장해 둔 것이 없으면(그때 막혔거나 기한이 지남) None."""
        if (kept := self._get(query, self._wide(per))) is None:
            return None
        return Answer(query, self._show([w for w in kept[0] if w[0] not in self.shown][:per]), _said(why, kept[1]))

    def _get(self, query: str, count: int) -> tuple[list[list], datetime.datetime] | None:
        kept = self.get(query, count)
        return kept and (_open(kept[0]), kept[1])

    def _show(self, works: list[list]) -> list[Found]:
        self.shown |= {w[0] for w in works}
        return [openalex.found(w) for w in works]

    @staticmethod
    def _wide(per: int) -> int:
        return max(WIDE, per)


def _open(works: list[list]) -> list[list]:
    """평가에서 막지 않은 논문만."""
    return [w for w in works if not shut.shut(w[0])]


def _said(why: str, at: datetime.datetime) -> str:
    at = at if at.tzinfo else at.replace(tzinfo=datetime.timezone.utc)
    return f"{why}{KEPT}{at.astimezone(KST):%Y-%m-%d}"


def near(one: str, other: str) -> bool:
    """거의 같은 물음인가. 차례와 대소문자, 어디에나 붙는 말, 하는 일의 다른 표현(탐지·식별)만 다를 때다.
    지표나 개념처럼 자리마다 다른 것을 찾게 하는 말이 다르면 다른 물음이다."""
    if set(one.lower().split()) == set(other.lower().split()):
        return True
    gist = wording.gist(one)
    return gist == wording.gist(other) and any(w not in wording.MILD and not w.startswith("=") for w in gist) \
        and wording.HANGUL.search(one) is wording.HANGUL.search(other) is None


def share(used: int, others: int, most: int) -> int:
    """이 볼 곳이 새로 물을 수 있는 수. 같은 자리에서 아직 찾지 않은 볼 곳(others)마다 하나는 남긴다."""
    rest = max(0, SLOT_MOST - used)
    return min(most, max(1, rest - others)) if rest else 0


def best_first(queries: list[tuple[list[str], str]], other: str, had: bool) -> list[tuple[list[str], str]]:
    """하나만 물을 수 있을 때의 차례. 뚜렷한 낱말이 많은 것부터. 이 자리에서 보통 검색어로는 이미 물었고 다른 이름으로는
    아직이면(had) 다른 이름을 맨 앞에, 아니면 맨 뒤에 둔다."""
    return sorted(queries, key=lambda q: ((other in q[1]) is not had, -sum(w not in wording.MILD and w[0] != "=" for w in _words(q[0][0]))))


def _words(query: str) -> set[str]:
    return wording.gist(query) | set(wording.KOREAN.findall(query))
