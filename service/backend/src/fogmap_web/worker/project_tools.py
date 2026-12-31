"""이번에 본 공개 저장소의 도구 목록을 읽고, 여럿이 함께 쓰는 꾸러미를 후보로 올리는 단계 (결정 074의 6). 언어 모델은 부르지 않는다.

research_loop 이 마치기 바로 앞에 부른다. 한 번에 저장소 하나, 그다음 꾸러미 하나씩이라 끊겨도 이어진다.
"""
import logging
from collections.abc import Callable

from ..db import Db
from ..integrations.sources import Fetcher, depfiles, shut
from ..modules.m06_ledger import ingest
from ..modules.m08_shelf import common_tools, project_use
from ..modules.m11_scan import service as scan
from . import claim

LIBRARY_SLOT = 5
log = logging.getLogger(__name__)


def step(db: Db, case: dict, scope: dict, fetcher: Fetcher, close: Callable[[str], int], purpose: str = "") -> claim.Step | None:
    """할 일이 없으면 None. close: 저장소의 이름과 한 줄이 목적과 겹치는 정도(0 이면 읽지 않음). purpose: 사람이 적은 구상."""
    case_id = case["case_id"]
    if found := project_use.next_repo(db, case_id, close, _label(db, scope) is not None):
        candidate_id, url = found
        if before := project_use.read_before(db, url):
            return lambda: before, lambda d, got: project_use.save(d, candidate_id, *got)
        return lambda: depfiles.declared(fetcher, url), lambda d, tools: project_use.save(d, candidate_id, tools)
    return propose(db, case, scope, close, purpose)


def propose(db: Db, case: dict, scope: dict, close: Callable[[str], int], purpose: str) -> claim.Step | None:
    """여럿이 함께 쓰는 꾸러미 하나를 후보로. 첫 단계(similar)와 마치기 앞에서 함께 쓴다."""
    label = _label(db, scope)
    tool = common_tools.waiting(db, case["case_id"], close, purpose) if label else None
    return tool and (lambda: [_shared(tool, label)], lambda d, events: ingest.take(d, case, scope["scope_id"], events))


def _label(db: Db, scope: dict) -> str | None:
    """라이브러리 자리의 이름. 이번에 보지 않기로 했으면 None."""
    return db.scalar("SELECT t.slot_name FROM scope_slot s JOIN taxonomy_slot t ON t.slot_id = s.slot_id "
                     "WHERE s.scope_id = %s AND s.slot_id = %s AND s.included = TRUE", scope["scope_id"], LIBRARY_SLOT)


def _shared(tool: dict, label: str) -> dict:
    name = tool["name"]
    try:
        about = scan.pypi_about(name)
    except scan.NotRun as e:
        log.warning("PyPI 에 있는지 확인하지 못함: %s", e)
        about = None
    if about is None:
        return {"kind": "blocked", "label": label, "blocked_kind": "blocked_rate", "site": "pypi.org", "reason": common_tools.NOT_FOUND + name}
    said, repo = about
    if shut.shut(repo):
        return {"kind": "blocked", "label": label, "blocked_kind": "blocked_rate", "site": "pypi.org", "reason": common_tools.unnamed(name)}
    return {"kind": "shared", "slot_id": LIBRARY_SLOT, "name": name, "url": common_tools.page(name), "line": f"{name} - {said}".rstrip(" -"), "repo": repo,
            "site": "pypi.org", "generality": "general", "pages": tool["pages"],
            "reason": f"이번에 본 공개 프로젝트 {tool['seen']}곳 가운데 {tool['used']}곳이 씀"}
