"""모델이 아는 것의 이름 견주기 (M03, 결정 063). 비슷한 것은 보여 주기만 하고 같은 것으로 치지 않는다.

    near("SPICE", "NASA SPICE Toolkit")   참. 어디에나 붙는 말과 기관 이름을 빼면 같다
    near("SPICE", "spice")                거짓. 같은 이름은 비슷한 것이 아니라 같은 이름이다(item_key 로 견줌)
"""
import re

from ...db import Db
from ..m04_collect.record import item_key
from . import field_places

MARK = "모델이 아는 것을 이름으로 찾음: "  # 검색 사건의 이유 칸. 뒤에 이름의 열쇠가 온다. worker/name_check.py 가 적는다
FAILED = " - 못 찾음: "  # 그 뒤에 사이트가 막은 까닭이 온다
KEPT = " - 다시 씀: "  # 새로 묻지 않고 받아 둔 결과에서 찾았을 때. 그 뒤에 받은 날이 온다
NEAR_MOST = 3  # 화면에 보일 비슷한 이름의 수
EXTRA_MOST = 2  # 한쪽에만 있는 낱말이 이보다 많으면 비슷하다고 보지 않는다 [추론]
# 이름에 흔히 붙지만 무엇인지는 말해 주지 않는 말
_WEAK = frozenset("""a an and for in of on the to with tool tools toolkit toolbox software program library package framework platform system api sdk
python data dataset database service project app official nasa esa jaxa noaa google microsoft meta facebook openai ibm amazon apple nvidia
도구 도구모음 툴킷 라이브러리 프로그램 소프트웨어 자료 데이터 서비스 공식""".split())


def _core(key: str) -> frozenset[str]:
    return frozenset(w for w in key.split() if w not in _WEAK and len(w) > 1)


def near(key: str, other: str) -> bool:
    """두 열쇠(item_key)가 비슷한 이름인가. 뚜렷한 낱말이 한쪽에 모두 들어 있을 때만."""
    a, b = _core(key), _core(other)
    return key != other and bool(a and b) and (a <= b or b <= a) and len(a ^ b) <= EXTRA_MOST


def official(db: Db, case_id: int) -> list[dict]:
    """미리 확인해 둔 볼 곳(fogmap/places.py). 분야의 것은 그 분야의 조사에서만. 이름이 같아도 다른 분야의 것일 수 있어서다."""
    said = {r["field"]: r["value"] for r in db.all("SELECT field, value FROM case_input WHERE case_id = %s", case_id)}
    return [{"key": item_key(p["site_name"]), "name": p["site_name"], "url": p["link_url"]}
            for p in (*field_places.matching(said), *field_places.general())]


def looked(db: Db, case_id: int) -> dict[tuple[int, str], dict]:
    """(범위안, 이름의 열쇠) → {why: 사이트가 막은 까닭 또는 None, near: 그때 나온 비슷한 것}."""
    out: dict[tuple[int, str], dict] = {}
    for r in db.all("SELECT scope_id, reason, title_line, page_url FROM research_event WHERE case_id = %s AND event_kind = 'search' "
                    "AND reason LIKE %s ORDER BY event_id", case_id, MARK + "%"):
        key, _, why = r["reason"][len(MARK):].partition(FAILED)
        key = key.partition(KEPT)[0]
        one = out.setdefault((r["scope_id"], key), {"why": None, "near": []})
        one["why"] = one["why"] or why or None
        if r["page_url"]:
            one["near"].append({"name": r["title_line"] or r["page_url"], "url": r["page_url"]})
    return out


def has_latin(name: str) -> bool:
    return bool(re.search(r"[A-Za-z]{2,}", name))
