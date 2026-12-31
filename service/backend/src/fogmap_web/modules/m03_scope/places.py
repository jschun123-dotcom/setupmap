"""볼 곳 목록을 확인된 것만으로 넓히기 (M03, FR-015·031, BR-SCH-06).

확인된 곳 = 그 사람의 앞 조사에서 실제로 열어 보았고, 거기서 나온 후보를 고른 곳. 처음 보는 분야도 한 번 조사하고 나면
다음 범위안이 이것에서 출발한다. 남의 조사는 섞지 않는다(FR-002).
앞 조사는 다른 일이었을 수 있다. 0.1.13 에서 늘 찾는 자료원의 첫 화면이 '분야 고유'로 올라 진짜 분야 볼 곳의 자리를 차지했다. 그래서
늘 찾는 곳은 빼고, 이번 목적과 낱말이 겹치는 것만, 자리마다 하나까지 낸다. 여럿이 함께 쓰는 공개 체험 계정은 아무것도 가져오지 않는다.
"""
import re
from urllib.parse import urlsplit

from ...db import Db
from ...integrations.sources import shut
from ..m01_accounts import guest
from . import field_places

ROWS = 400
# 조사가 언제나 찾는 자료원(integrations/sources). 여기에 어디에나 쓰는 곳(엔진 목록의 GENERAL)을 더해 뺀다
ALWAYS = frozenset({"github.com", "openalex.org", "huggingface.co", "arxiv.org", "doi.org"})
_WORD = re.compile(r"[a-z][a-z0-9+#-]{2,}|[가-힣]{2,}")
_TAIL = re.compile(r"(?<=[가-힣]{2})(?:에서|으로|까지|부터|하기|하는|에|을|를|이|가|은|는|의|와|과|로|도)$")
# 어느 일에나 나와 같은 일인지 말해 주지 않는 낱말
_COMMON = frozenset("""서비스 프로그램 자료 데이터 사진 이미지 영상 분석 탐지 감지 비교 자동 관리 기록 알림 알리 만들 찾기 보기 보여 새로 있는 위한 통해 대시보드
화면 그래프 지도 목록 예보 예측 분류 추천 계산 검색 정리 모으 웹사이트 사이트 도구 모델 방법 시간 날짜 종류 표시 미리 저절로 여러 우리 사람 매일 하루 확인 관찰
the and for with from using based open source free tool toolkit library package framework app web api data dataset image images model models learning
machine deep neural network detection prediction classification analysis system project software python search monitoring dashboard""".split())


def confirmed(db: Db, user_id: int, inputs: dict[str, str]) -> list[dict]:
    """자리마다 이번 목적에도 볼 만한 곳 하나. 고른 후보가 많이 나온 곳부터."""
    if guest.is_guest(db, user_id):
        return []
    rows = db.all(
        "SELECT c.slot_id, e.site, e.page_url, c.candidate_id, c.cand_name, e.title_line, i.value AS want FROM candidate c "
        "JOIN research_case r ON r.case_id = c.case_id JOIN source_path p ON p.candidate_id = c.candidate_id "
        "JOIN research_event e ON e.event_id = p.open_event_id AND e.candidate_id = c.candidate_id "
        "JOIN v_candidate_state v ON v.candidate_id = c.candidate_id "
        "LEFT JOIN case_input i ON i.case_id = c.case_id AND i.field = 'want' "
        "WHERE r.owner_user_id = %s AND e.site IS NOT NULL AND v.decision = 'select' "
        "ORDER BY c.candidate_id DESC LIMIT %s", user_id, ROWS)
    rows = [r for r in rows if not shut.shut(r["page_url"]) and not shut.shut(f"https://{r['site']}")]  # 평가에서 막은 곳은 앞 조사에서 골랐어도 새 범위안에 올리지 않는다
    return fitting(rows, inputs, ALWAYS | {host(p["link_url"]) for p in field_places.general()})


def fitting(rows: list[dict], inputs: dict[str, str], always: frozenset[str] | set[str]) -> list[dict]:
    """rows: 고른 후보마다 한 줄(slot_id·site·candidate_id 와 견줄 글 cand_name·title_line·want)."""
    now = words(" ".join(inputs.get(f) or "" for f in ("want", "situation", "outcome")))
    picked: dict[tuple[int, str], set[int]] = {}
    for r in rows:
        if host(r["site"]) not in always and near(now, words(f"{r['cand_name']} {r['title_line'] or ''} {r['want'] or ''}")):
            picked.setdefault((r["slot_id"], r["site"]), set()).add(r["candidate_id"])
    best: dict[int, dict] = {}
    for (slot, site), ids in sorted(picked.items(), key=lambda x: (-len(x[1]), x[0])):
        best.setdefault(slot, {"slot_id": slot, "site": site, "picked": len(ids)})
    return list(best.values())


def host(site: str) -> str:
    """주소나 사이트 이름에서 견줄 이름. 같은 곳의 다른 문(www, api, export)은 하나로 본다."""
    name = (urlsplit(site).hostname or "") if "://" in site else site.lower().partition("/")[0]
    return re.sub(r"^(?:www|api|export)\.", "", name)


def words(text: str) -> set[str]:
    """무엇에 관한 일인지 말해 주는 낱말."""
    found = {_TAIL.sub("", w) for w in _WORD.findall(text.lower())}
    return {w for w in found if len(w) > 1 and not any(w == c or "가" <= c[0] and w.startswith(c) for c in _COMMON)}


def near(a: set[str], b: set[str]) -> bool:
    """겹치는 낱말이 있나. 우리말은 붙여 쓰기도 해("태양폭발") 한쪽이 다른 쪽의 첫머리여도 같게 본다."""
    return bool(a & b) or any("가" <= x[0] and "가" <= y[0] and (x.startswith(y) or y.startswith(x)) for x in a for y in b)
