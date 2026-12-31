"""찾는 자리의 목록 (M03, 결정 096·132). 자리의 수와 차례는 DB 의 slot_set 한 곳에만 있다(db/migrations/0040_slot_sets.sql, 0045_infra_slots.sql).
어떤 종류의 프로젝트에서만 찾는 자리는 묶음 위에 따로 얹는다(결정 138, 0047_kind_slots.sql 의 slot_for_type).

조사마다 시작할 때의 묶음을 적어 두고 끝까지 그것을 쓴다. 자리가 바뀌어도 옛 조사는 옛 자리 그대로 보인다.
번호는 늘리기만 하고 다시 쓰지 않는다. 코드에서 자리를 가리킬 때는 여기 이름을 쓴다.
"""
from collections.abc import Collection

from ...db import Db

OLD_WAYS, ARCHITECTURE, WAYS, STANDARDS = 1, 13, 14, 15  # OLD_WAYS: 나누기 전의 '진행 방법론·표준'. 옛 조사에만 있다
INFRA, PLATFORM, OUTSIDE, SETTINGS, KEPT_AT = 8, 16, 17, 18, 19  # 뒤의 넷은 인프라의 아래 항목
UNDER_INFRA = frozenset({PLATFORM, OUTSIDE, SETTINGS, KEPT_AT})
HOSTS, JOINING, TALKING, COMMANDS = 20, 21, 22, 23  # 끼우는 부품과 명령줄 도구에서만 찾는다. 짝은 DB 의 slot_for_type
FOR_KINDS = frozenset({HOSTS, JOINING, TALKING, COMMANDS})
LATE = "범위 확인 때 종류를 고쳐 더해진 자리"  # 사람이 처음 본 범위안과 조사한 범위가 왜 다른지 남긴다(Q128)
PAPERS = frozenset({OLD_WAYS, 2, 3, 9, 12, WAYS})  # 논문 목록에서 찾는 자리
FIRST = 1  # 묶음을 적기 전의 조사가 쓴 묶음
# 이름만으로는 무엇을 찾을지 알기 어려운 자리의 뜻. 언어 모델에게 물을 때만 이름 뒤에 붙인다. 화면과 기록에는 이름만 쓴다
MEANS = {
    PLATFORM: "만든 것이 도는 운영체제와 그 판, 칩(CPU, GPU)의 종류. 소스 저장소와 공개 문서에 적힌 것",
    OUTSIDE: "만든 것이 돌면서 인터넷으로 닿는 남의 서비스와 API. 소스 저장소와 공개 문서에 적힌 것",
    SETTINGS: "켜기 전에 정할 환경 변수와 설정 열쇠의 이름. 이름과 쓰임만 적고 값은 예시 값이라도 적지 않음",
    KEPT_AT: "만든 것이 설정, 로그, 임시 파일을 두는 폴더",
    HOSTS: "만든 것을 끼우거나 불러서 쓰는 다른 프로그램과, 맞는 판",
    JOINING: "그 프로그램에 붙이려고 하는 일: 까는 차례, 고칠 설정 파일과 적을 열쇠의 이름. 값은 예시 값이라도 적지 않음",
    TALKING: "붙는 프로그램과 말을 주고받는 통로와 약속(예: 표준 입출력, HTTP)",
    COMMANDS: "사람이 치는 명령과 하위 명령, 줄 수 있는 선택지의 이름과 쓰임",
}


def told(slot_id: int, name: str) -> str:
    """언어 모델에게 알려 줄 자리의 이름."""
    return f"{name}({MEANS[slot_id]})" if slot_id in MEANS else name


def set_of(db: Db, case_id: int | None = None) -> int:
    """이 조사가 쓰는 묶음. 아직 범위안이 없거나 조사를 말하지 않으면 지금 묶음.

    적힌 묶음과 범위안이 다르면 범위안을 따른다. 배포하는 동안이나 되돌린 사이에 옛 판이 초안을 제 묶음으로 다시 만들고
    적힌 것은 고치지 않았을 수 있다(tests/contract/test_mixed_versions.py)."""
    latest = db.scalar("SELECT MAX(set_no) FROM slot_set")
    if case_id is None or not db.scalar("SELECT COUNT(*) FROM scope_plan WHERE case_id = %s", case_id):
        return latest
    said = db.scalar("SELECT set_no FROM case_slot_set WHERE case_id = %s", case_id)
    rows = db.all("SELECT s.slot_id, s.included FROM scope_slot s JOIN scope_plan p ON p.scope_id = s.scope_id WHERE p.case_id = %s "
                  "AND NOT EXISTS (SELECT 1 FROM scope_cancel x WHERE x.scope_id = p.scope_id)", case_id)
    rows = [r for r in rows if r["slot_id"] not in FOR_KINDS]  # 어느 묶음에도 없는 자리라 묶음을 가리는 데 쓰지 않는다
    there, used = {r["slot_id"] for r in rows}, {r["slot_id"] for r in rows if r["included"]}
    if said is None:  # 옛 판의 겹쳐 보기에서 새 자리를 맡기면 범위안에 아무 자리도 없다. 맡긴 자리로 안다
        there |= {r["slot_id"] for r in db.all("SELECT slot_id FROM org_gap_request WHERE case_id = %s", case_id)}
    kept, sets = said or FIRST, {}
    for r in db.all("SELECT set_no, slot_id FROM slot_set"):
        sets.setdefault(r["set_no"], set()).add(r["slot_id"])
    if outside := there - sets[kept]:
        return next((n for n in sorted(sets) if outside | used <= sets[n]), kept)  # 두 묶음이 섞였으면 적힌 것 그대로
    return kept


def of(db: Db, case_id: int | None = None) -> list[dict]:
    """자리들(slot_id · slot_name), 보이는 차례. 고른 종류의 자리는 범위안에 들어 있을 때만 뒤에 붙는다(그 자리가 생기기 전의 조사는 그대로)."""
    base = _set(db, set_of(db, case_id))
    if case_id is None:
        return base
    mine = for_kinds(db, kinds_of(db, case_id))
    if mine and db.scalar("SELECT COUNT(*) FROM scope_plan WHERE case_id = %s", case_id):
        there = _in_scope(db, case_id)
        return base + [s for s in mine if s["slot_id"] in there]
    return base + (mine if takes_kinds(db, case_id) else [])


def to_draft(db: Db, case_id: int | None = None, kinds: Collection[str] = ()) -> list[dict]:
    """초안을 만들 때 물을 자리들. kinds: 아직 조사 건이 없을 때의 종류. 있으면 적힌 것을 쓴다."""
    if case_id is None:
        return _set(db, set_of(db)) + for_kinds(db, kinds)
    return _set(db, set_of(db, case_id)) + (for_kinds(db, kinds_of(db, case_id)) if takes_kinds(db, case_id) else [])


def _set(db: Db, set_no: int) -> list[dict]:
    return db.all("SELECT t.slot_id, t.slot_name FROM slot_set s JOIN taxonomy_slot t ON t.slot_id = s.slot_id "
                  "WHERE s.set_no = %s ORDER BY s.show_no", set_no)


def _in_scope(db: Db, case_id: int) -> set[int]:
    return {r["slot_id"] for r in db.all("SELECT s.slot_id FROM scope_slot s JOIN scope_plan p ON p.scope_id = s.scope_id WHERE p.case_id = %s "
                                         "AND NOT EXISTS (SELECT 1 FROM scope_cancel x WHERE x.scope_id = p.scope_id)", case_id)}


def kinds_of(db: Db, case_id: int) -> frozenset[str]:
    return frozenset(r["type_key"] for r in db.all("SELECT type_key FROM case_project_type WHERE case_id = %s", case_id))


def for_kinds(db: Db, kinds: Collection[str]) -> list[dict]:
    """그 종류들에서만 찾는 자리. 둘 이상이면 합친 것이고, 다른 종류나 빈칸이면 없다."""
    if not kinds:
        return []
    found = {r["slot_id"]: {"slot_id": r["slot_id"], "slot_name": r["slot_name"]} for r in db.all(
        "SELECT f.slot_id, f.type_key, t.slot_name FROM slot_for_type f JOIN taxonomy_slot t ON t.slot_id = f.slot_id ORDER BY f.show_no, f.slot_id")
        if r["type_key"] in kinds}
    return list(found.values())


def takes_kinds(db: Db, case_id: int) -> bool:
    """종류의 자리를 얹는 조사인가. 앞 묶음의 조사와, 자리 하나만 맡긴 조사에는 얹지 않는다."""
    return set_of(db, case_id) == set_of(db) and not db.scalar("SELECT COUNT(*) FROM org_gap_request WHERE case_id = %s", case_id)


def more_for_kinds(db: Db, case_id: int, chosen: Collection[str]) -> str | None:
    """범위를 확인하기 전에 미리 알릴 한 줄: 아직 고르지 않은 종류를 고르면 더 찾는 자리. 없으면 None."""
    if not takes_kinds(db, case_id):
        return None
    told_of = [f"{t['type_name']}({', '.join(s['slot_name'] for s in more)})" for t in db.all("SELECT type_key, type_name FROM project_type ORDER BY show_no")
               if t["type_key"] not in chosen and (more := for_kinds(db, {t["type_key"]}))]
    return f"고르면 더 찾는 자리가 있는 종류: {', '.join(told_of)}" if told_of else None


def late(db: Db, case_id: int) -> dict | None:
    """범위 확인 때 종류를 고쳐 더해진 자리들. 없으면 None."""
    names = [r["slot_name"] for r in db.all("SELECT t.slot_name FROM case_late_slot l JOIN taxonomy_slot t ON t.slot_id = l.slot_id "
                                            "WHERE l.case_id = %s ORDER BY l.slot_id", case_id)]
    return {"label": LATE, "slots": names} if names else None


def shown(db: Db, case_id: int) -> list[dict]:
    """이 조사에서 보일 자리들. 묶음에 없는 자리에 볼 곳이나 후보가 있으면(다른 판이 더한 것) 뒤에 붙여 숨지 않게 한다."""
    mine = of(db, case_id)
    more = db.all("SELECT slot_id, slot_name FROM taxonomy_slot t WHERE EXISTS (SELECT 1 FROM candidate c WHERE c.case_id = %s AND c.slot_id = t.slot_id) "
                  "OR EXISTS (SELECT 1 FROM scope_slot s JOIN scope_plan p ON p.scope_id = s.scope_id WHERE p.case_id = %s AND s.slot_id = t.slot_id "
                  "AND s.included = TRUE AND NOT EXISTS (SELECT 1 FROM scope_cancel x WHERE x.scope_id = p.scope_id)) ORDER BY slot_id", case_id, case_id)
    have = {s["slot_id"] for s in mine}
    return mine + [s for s in more if s["slot_id"] not in have]


def keep(db: Db, case_id: int) -> None:
    """첫 범위안을 넣기 바로 앞에 부른다."""
    set_no = set_of(db, case_id)
    if db.scalar("SELECT set_no FROM case_slot_set WHERE case_id = %s", case_id) is None:
        db.insert("case_slot_set", case_id=case_id, set_no=set_no)


def home(slot_id: int, wanted: Collection[int]) -> int:
    """다른 묶음의 자리 번호를 이 묶음의 것으로. 앞 조사의 것이나 다른 엔진 판의 볼 곳을 읽을 때. 맞는 자리가 없으면 그대로."""
    if slot_id in wanted:
        return slot_id
    if slot_id == OLD_WAYS and WAYS in wanted:
        return WAYS
    if slot_id in UNDER_INFRA and INFRA in wanted:  # 넷을 더하기 전의 조사에서는 인프라에 들던 것
        return INFRA
    return OLD_WAYS if slot_id in (WAYS, STANDARDS) and OLD_WAYS in wanted else slot_id


def noted(name: str, late_ones: dict | None) -> str:
    """에이전트에게 주는 자리의 이름. 칸을 늘리지 않고, 확인 때 더해진 자리면 이름 뒤에 그 말을 붙인다."""
    return f"{name} ({late_ones['label']})" if late_ones and name in late_ones["slots"] else name


def by_type(db: Db, case_id: int, pending: bool = False) -> dict:
    """범위안에 함께 보일 것: 고를 수 있는 종류와 지금의 종류, 보통 필요 없는 자리와 까닭. 권하기만 하고 아무 자리도 끄지 않는다.
    pending: 아직 확인하지 않은 첫 범위안인가. 그때만 다른 종류를 고르면 더 찾는 자리를 알린다.

    놓쳐도 되는 정도를 사람이 정하기 전에는(Q86) 표가 모두 '해당함'이라 advice 가 늘 비어 있다."""
    mine = {r["type_key"]: r["source"] for r in db.all("SELECT type_key, source FROM case_project_type WHERE case_id = %s", case_id)}
    types = [{"key": t["type_key"], "name": t["type_name"], "chosen": t["type_key"] in mine}
             for t in db.all("SELECT type_key, type_name FROM project_type ORDER BY show_no")]
    names = {t["key"]: t["name"] for t in types if t["chosen"]}
    fits: dict[int, dict[str, dict]] = {}
    for r in db.all("SELECT slot_id, type_key, fit, seen, total FROM slot_type_fit") if mine else ():
        if r["type_key"] in mine:
            fits.setdefault(r["slot_id"], {})[r["type_key"]] = r
    advice = []
    for s in of(db, case_id):
        said = fits.get(s["slot_id"], {})
        if mine and said.keys() == mine.keys() and all(r["fit"] == "rare" for r in said.values()):  # 고른 종류 모두에서 드물 때만
            advice.append({"slot": s["slot_name"], "why": ", ".join(f"공개된 {names[t]} {said[t]['total']}곳 가운데 {said[t]['seen']}곳에서만 보임" for t in names)})
    return {"project_types": {"source": next(iter(mine.values()), None), "types": types,
                              "more": more_for_kinds(db, case_id, mine.keys()) if pending else None}, "advice": advice}
