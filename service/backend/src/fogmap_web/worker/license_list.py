"""조사가 고른 저장소, 꾸러미, 자료, 모델의 라이선스를 모으는 단계. research_loop 이 마치기 바로 앞에 부른다. 언어 모델은 부르지 않는다."""
import logging

from ..db import Db
from ..integrations.sources import Blocked, Fetcher, github, huggingface
from ..modules.m06_ledger import ingest
from ..modules.m08_shelf import licenses
from ..modules.m11_scan import service as scan
from . import claim, placing

log = logging.getLogger(__name__)
NO_FILE, UNKNOWN = "적힌 라이선스 없음", "확인 못 함"


def step(db: Db, case: dict, scope: dict, fetcher: Fetcher) -> claim.Step | None:
    """라이선스 자리를 보기로 한 조사에서 한 번. 확인할 것을 하나도 고르지 않았으면 None."""
    case_id = case["case_id"]
    label = db.scalar("SELECT t.slot_name FROM scope_slot s JOIN taxonomy_slot t ON t.slot_id = s.slot_id "
                      "WHERE s.scope_id = %s AND s.slot_id = %s AND s.included = TRUE", scope["scope_id"], placing.LICENSE)
    if label is None or licenses.done(db, case_id, scope):
        return None
    things = [(c["name"], url) for c in licenses.chosen(db, case_id) if (url := _address(c["urls"]))]
    if not things:
        return None
    name = licenses.name_for(scope)
    return lambda: [_gather(fetcher, things, name, label)], lambda d, events: ingest.take(d, case, scope["scope_id"], events)


def _address(urls: list[str]) -> str | None:
    """라이선스를 물을 주소. 깔리는 것은 꾸러미이므로 꾸러미가 먼저다. 논문과 글은 없음."""
    return next((u for u in urls if (p := scan.package_of(u)) and p[0] == "pypi"), None) or next(
        (u for u in urls if github.PAGE.fullmatch(u) or huggingface.PAGE.fullmatch(u)), None)


def _of(fetcher: Fetcher, url: str) -> tuple[str, str] | None:
    if package := scan.package_of(url):
        said = scan.pypi_license(package[1])
        return said and (said, url)
    return github.license(fetcher, url) or huggingface.license(fetcher, url)


def _gather(fetcher: Fetcher, things: list[tuple[str, str]], name: str, label: str) -> dict:
    said, pages, sure = [], [], 0
    for thing, url in things[:licenses.MOST]:
        try:
            found = _of(fetcher, url)
        except (Blocked, scan.NotRun) as e:
            log.info("라이선스를 확인하지 못함: %s", type(e).__name__)
            said.append((UNKNOWN, thing))
            continue
        said.append((found[0] if found else NO_FILE, thing))
        if found:
            pages.append(found[1])
            sure += found[0] != github.OWN_TERMS
    said += [(UNKNOWN, thing) for thing, _ in things[licenses.MOST:]]
    if not pages:
        return {"kind": "blocked", "label": label, "blocked_kind": "blocked_rate", "site": things[0][1].split("/")[2],
                "reason": f"{licenses.NOTHING}{', '.join(t for _, t in said)}"[:1000]}
    groups: dict[str, list[str]] = {}
    for terms, thing in said:
        groups.setdefault(terms, []).append(thing[:60])
    # 확인이 더 필요한 것을 앞에 적는다
    order = sorted(groups, key=lambda g: (g not in (NO_FILE, UNKNOWN, github.OWN_TERMS), g))
    told = "; ".join(f"{g}: {', '.join(groups[g])}" for g in order)
    return {"kind": "shared", "slot_id": placing.LICENSE, "name": name, "key": name, "url": pages[0], "pages": list(dict.fromkeys(pages[1:])),
            "line": f"{name} - {told}"[:500], "site": pages[0].split("/")[2], "generality": "general", "page_line": "라이선스를 적은 곳",
            "basis": "고른 것들이 적어 둔 라이선스",
            "reason": f"고른 것 {len(said)}개 가운데 {sure}개의 라이선스 이름을 확인함. 쓰기 전에 원문을 봐야 함. {told}"[:1000]}
