"""조사가 끝난 뒤 뒤에서 읽은 후보의 사용 난이도를 잰다 (M08, 결정 078). 한 번에 하나만 하고, 언어 모델은 부르지 않는다.

서가는 이미 열려 있어 기다리는 사람이 없다. 수준을 정한 조사만 잰다. 옛 조사도 [수준 정하기]를 누르면 그때부터 잰다.
꾸러미는 PyPI 의 목록에서, 모델과 자료는 Hugging Face 에서, 저장소는 설명서에서 안다. 논문과 글은 모두 '모름'으로 적는다.
"""
import datetime
import json
import logging
import time
from urllib.parse import quote

from ..db import now, read, tx
from ..db.connection import utc
from ..integrations.sources import Blocked, Fetcher, Stopped, github, huggingface, shut
from ..layers import fit
from ..modules.m08_shelf import load, load_rules
from ..modules.m11_scan import service as scan
from . import research_loop

IDLE_SECONDS = 5  # 하나를 재고 이만큼 쉰다
AGAIN_SECONDS = 300  # 닿지 않은 뒤
TRIES = 2  # 이만큼 닿지 않으면 모름으로 적고 다음으로 간다
API_SPARE = 20  # GitHub 의 남은 횟수가 이보다 적으면 조사 몫으로 남긴다
log = logging.getLogger(__name__)
_state = {"not_before": 0.0}
_failed: dict[int, int] = {}


class NotReached(Exception):
    """지금은 알 수 없음. 나중에 다시 잰다."""


def run_once() -> bool:
    """언제나 거짓. 하나를 했어도 바로 다시 부르지 않게 한다."""
    if time.monotonic() < _state["not_before"]:
        return False
    with read() as db:
        one = load.next_one(db)
        if one:
            research_loop.use_interval(db)
    if one is None:
        return False
    n = one["candidate_id"]
    try:
        facts = measure(research_loop.fetcher, one["urls"])
    except NotReached as e:
        _failed[n] = _failed.get(n, 0) + 1
        if _failed[n] < TRIES:
            log.info("사용 난이도를 %d초 뒤 다시 잼(%s)", AGAIN_SECONDS, e)
            _state["not_before"] = time.monotonic() + AGAIN_SECONDS
            return False
        facts = {}
    _failed.pop(n, None)
    with tx() as db:
        load.save(db, n, facts)
    return False


def measure(fetcher: Fetcher, urls: list[str]) -> dict:
    """아는 것만 담는다. 깔리는 것은 꾸러미이므로 꾸러미가 먼저다."""
    try:
        for url in urls:
            if (package := scan.package_of(url)) and package[0] == "pypi":
                return _package(package[1])
        for url in urls:
            if huggingface.PAGE.fullmatch(url):
                return _hub(fetcher, url)
            if github.PAGE.fullmatch(url):
                return _repo(fetcher, url)
    except (Blocked, Stopped, OSError, ValueError) as e:
        if isinstance(e, Blocked) and e.gone:
            return {}
        raise NotReached(type(e).__name__) from None
    return {}


def _package(name: str) -> dict:
    if shut.shut(f"https://pypi.org/project/{name}"):  # 이 길은 받기(Fetcher)를 지나지 않는다
        raise Blocked("blocked_rate", shut.REFUSED, "pypi.org")
    info = json.loads(fit.fetch(f"https://pypi.org/pypi/{quote(name)}/json"))
    about, text = info["info"], info["info"].get("description") or ""
    fit.source.cache_clear()  # 오래 도는 일꾼이라 앞의 답과 앞의 실패를 다시 쓰지 않는다
    found = fit.walk([name], have=lambda *_: False)  # 이 서버에 든 것과 상관없이 빈 곳에서부터
    known = all(at for at, _ in found.values())  # 하나라도 못 찾았으면 더한 값이 실제보다 작다
    days = [f["upload_time_iso_8601"] for files in info["releases"].values() for f in files if f.get("upload_time_iso_8601")]
    inactive = any("7 - Inactive" in c for c in about.get("classifiers") or [])
    return {"size_mb": round(fit.total(found)) if known else None, "part_count": len(found) - 1 if known else None,
            "gpu": load_rules.gpu(text, set(found) if known else None), "access_need": load_rules.access(text),
            "upkeep": "stopped" if inactive else _upkeep(max(days, default=None)), "license_name": _or_none(lambda: scan.pypi_license(name))}


def _hub(fetcher: Fetcher, url: str) -> dict:
    kind, name = huggingface.PAGE.fullmatch(url).groups()
    got = huggingface.facts(fetcher, url)
    if kind:
        size = got.get("usedStorage")
        size_mb = max(1, round(size / 1e6)) if isinstance(size, int) and size else None
    else:
        size_mb = load_rules.model_mb([(str(f.get("rfilename")), f.get("size") or 0) for f in got.get("siblings") or []])
    text = _or_none(lambda: (huggingface.content(fetcher, url) or ("", ""))[1]) or ""
    gated = got.get("gated")
    return {"size_mb": size_mb, "gpu": None if kind else load_rules.gpu(text, None), "license_name": _or_none(lambda: (huggingface.license(fetcher, url) or (None,))[0]),
            "access_need": "needed" if gated else "none" if gated is False else None}


def _repo(fetcher: Fetcher, url: str) -> dict:
    text = (github.content(fetcher, url) or ("", ""))[1]
    return {"gpu": load_rules.gpu(text, None), "access_need": load_rules.access(text), "upkeep": _or_none(lambda: _repo_upkeep(fetcher, url)),
            "license_name": _or_none(lambda: (github.license(fetcher, url) or (None,))[0])}


def _repo_upkeep(fetcher: Fetcher, url: str) -> str | None:
    left = fetcher.left(f"{github.API}/repos")
    if left is not None and left < API_SPARE:
        return None
    archived, pushed = github.upkeep(fetcher, url)
    return "stopped" if archived else _upkeep(pushed)


def _upkeep(last: str | None) -> str | None:
    if not last:
        return None
    day = datetime.datetime.fromisoformat(last.replace("Z", "+00:00"))
    return "alive" if utc(now()) - utc(day) < datetime.timedelta(days=load_rules.OLD_DAYS) else "stopped"


def _or_none(ask):
    """덧붙는 것을 못 받아도 앞에서 잰 것은 쓴다."""
    try:
        return ask()
    except (Blocked, scan.NotRun):
        return None
