"""셋업 구성과 미리보기 (M10, FR-060·061·065). 셋업 판을 쓰는 유일한 자리다.

확정한 선택에서 부품을 고르고, 언어 모델이 세 등급과 부딪침을 정한다. "쓸 수 없는 것"에 걸린 부품은 빼 둔다.
"""
from typing import Literal

from pydantic import BaseModel

from ... import layers
from ...api.errors import Conflict, Invalid, NotFound
from ...db import Db, now, read, tx
from ...integrations import llm
from ...integrations.sources import github, huggingface
from ..m01_accounts import guest
from ..m02_cases import state
from ..m03_scope import field_places
from ..m06_ledger import usage
from ..m11_scan import fetchable
from ..m11_scan import service as scan
from ..m17_gates import service as gates
from . import blobs, env_card, fragments, scoring
from .scans import addresses as scans_of

NO_TOOL = "설치할 도구를 못 찾았습니다. 논문이나 설명만으로는 띄울 것이 없어 셋업을 만들지 않습니다."
ONLY_REPO = "저절로 깔리는 도구가 없습니다. 고른 저장소와 자료를 받는 법은 내려받는 묶음의 README.md 에 있습니다."
FETCH = "fetch.py"  # 내려받는 묶음에서 받는 일을 하는 파일(fetch_items.py)
LIBRARY_SLOT = 5  # 비었을 때 더 찾아보라고 권하는 자리
Grade = Literal["required", "recommended", "optional"]

INSTRUCTION = """너는 고른 것들로 바로 써 볼 셋업을 짜는 사람이다. candidates 는 사람이 고른 후보, card 는 그 사람의 환경, cannot 은 쓸 수 없는 것이다.
후보마다 하나씩 적는다.
- grade: 없으면 안 되는 것 required, 있으면 훨씬 나은 것 recommended, 있으면 좋은 것 optional.
- used_before 가 true 인 것은 전에 검사를 통과한 셋업에서 쓴 것이다. 이것을 출발점으로 삼는다.
- breaks_cannot: cannot 에 걸리면 true. 걸리는지 모르면 false.
- breaks_card: card 의 language 에서 쓸 수 없는 것이면 true. 모르면 false.
- conflict: 다른 부품이나 card 와 부딪치는 점 한 문장. 없으면 빈 글."""


class PartPlan(BaseModel):
    candidate_id: int
    grade: Grade
    breaks_cannot: bool
    breaks_card: bool
    conflict: str


class Reply(BaseModel):
    parts: list[PartPlan]


def create(user_id: int, case_id: int, base_setup_id: int | None = None) -> int:
    """셋업 초안. 같은 선택의 초안이 이미 있으면 그것(버튼을 두 번 눌러도 하나)."""
    with read() as db:
        chosen = _chosen(db, case_id)
        _check_base(db, case_id, base_setup_id)
        asked = _material(db, user_id, case_id, chosen["selection_id"])
        known = fragments.known(db, user_id)
        for c in asked["candidates"]:
            c["registry"] = registry_of(db, c["candidate_id"])
            c["used_before"] = (c["slot_id"], c["item_key"]) in known
    guest.take(user_id, "rework")
    with llm.meter() as used:
        plans = {p.candidate_id: p for p in llm.provider().ask("setup_plan", INSTRUCTION, asked, Reply).data.parts}
    with tx() as db:
        usage.add(db, case_id, used)
        case = state.lock(db, case_id)
        if case["owner_user_id"] != user_id:
            raise NotFound()
        if case["status"] not in ("selected", "setup") or _chosen(db, case_id) != chosen:
            raise Conflict("선택을 확정한 뒤에 셋업을 구성할 수 있습니다.")
        last = db.one("SELECT * FROM setup_version WHERE case_id = %s ORDER BY version_no DESC LIMIT 1", case_id, lock=True)
        card = env_card.ensure(db, user_id)
        if last and base_setup_id is None and last["env_card_id"] == card["env_card_id"] and last["status"] == "draft" and last["selection_id"] == chosen["selection_id"]:
            return last["setup_id"]
        setup_id = start(db, case_id, chosen["selection_id"], card["env_card_id"],
                         base_setup_id or (last and last["setup_id"]))
        for c in asked["candidates"]:
            plan = plans.get(c["candidate_id"])
            misfit = env_card.misfit(card["language"], c["registry"]) or (
                "내 도구와 맞지 않음." if plan and plan.breaks_card else "")
            broken = "쓸 수 없는 것에 걸림." if plan and plan.breaks_cannot else ""
            past = known.get((c["slot_id"], c["item_key"]))
            add_part(db, setup_id, c["candidate_id"], plan.grade if plan else past["grade"] if past else "optional",
                     not (broken or misfit), " ".join(filter(None, [broken, misfit, plan.conflict.strip() if plan else ""])))
        scoring.refresh(db, setup_id)
        if case["status"] == "selected":
            state.move(db, case_id, "setup", user_id)
    return setup_id


def start(db: Db, case_id: int, selection_id: int, env_card_id: int, base_setup_id: int | None) -> int:
    """빈 셋업 초안 한 줄. 부품은 add_part 로 넣는다."""
    version_no = 1 + (db.scalar("SELECT MAX(version_no) FROM setup_version WHERE case_id = %s", case_id) or 0)
    setup_id = db.next_id("setup_version")
    db.insert("setup_version", setup_id=setup_id, case_id=case_id, selection_id=selection_id, env_card_id=env_card_id,
              version_no=version_no, base_setup_id=base_setup_id, status="draft")
    return setup_id


def add_part(db: Db, setup_id: int, candidate_id: int, grade: str, included: bool, warning: str | None = None) -> None:
    db.insert("setup_part", setup_id=setup_id, candidate_id=candidate_id, grade=grade, included=included,
              conflict_warning=(warning or "").strip()[:500] or None)


def _chosen(db: Db, case_id: int) -> dict:
    """마지막 묶음 판의 확정한 선택. 옛 판을 가리키는 선택으로는 구성하지 않는다(FR-053)."""
    row = db.one("SELECT s.selection_id FROM selection s WHERE s.case_id = %s AND s.status = 'confirmed' AND s.bundle_id = "
                 "(SELECT b.bundle_id FROM research_bundle b WHERE b.case_id = s.case_id ORDER BY b.version_no DESC LIMIT 1) "
                 "ORDER BY s.selection_id DESC LIMIT 1", case_id)
    if row is None:
        raise Conflict("지금 서가에서 선택을 확정한 뒤에 셋업을 구성할 수 있습니다.")
    return row


def _check_base(db: Db, case_id: int, base_setup_id: int | None) -> None:
    if base_setup_id is not None and db.scalar("SELECT case_id FROM setup_version WHERE setup_id = %s",
                                               base_setup_id) != case_id:
        raise NotFound()


def _material(db: Db, user_id: int, case_id: int, selection_id: int) -> dict:
    card = env_card.latest(db, user_id)
    return {
        "candidates": db.all("SELECT c.candidate_id, c.cand_name AS name, c.slot_id, t.slot_name AS slot, c.generality, c.item_key "
                             "FROM selection_item i JOIN candidate c ON c.candidate_id = i.candidate_id "
                             "JOIN taxonomy_slot t ON t.slot_id = c.slot_id WHERE i.selection_id = %s "
                             "ORDER BY c.candidate_id", selection_id),
        "card": {f: card[f] for f in env_card.FIELDS} if card else {"language": env_card.UNSET},
        "cannot": db.scalar("SELECT value FROM case_input WHERE case_id = %s AND field = 'cannot'", case_id) or "",
    }


def registry_of(db: Db, candidate_id: int) -> str | None:
    """그 후보가 PyPI·npm 꾸러미면 저장소 이름."""
    found = next(filter(None, map(scan.package_of, scans_of(db, candidate_id))), None)
    return found and found[0]


def repo_url(url: str | None) -> str | None:
    """git 으로 받을 수 있는 주소. GitHub 저장소와 Hugging Face 의 자료·모델. 명령에 그대로 적으므로 정한 모양만 받는다."""
    if m := github.PAGE.fullmatch(url or ""):
        return f"https://github.com/{m[1]}"
    return url.rstrip("/") if huggingface.PAGE.fullmatch(url or "") else None


def fetching(db: Db, scanned: dict | None) -> dict:
    """꾸러미가 아닌 부품을 명령 한 번으로 받을 수 있는지. 검사 때 물어 둔 것(m11_scan/fetchable)."""
    found = blobs.fields(blobs.get(db, scanned and scanned["sbom_ref"])).get("fetch")
    return found if isinstance(found, dict) else fetchable.UNCHECKED


def _place(package: dict | None, fetch: dict | None) -> dict:
    """놓이는 층. 층에 놓이지 않는 부품은 받는 법과 까닭을 적는다."""
    at = layers.place(package)
    if package or fetch is None:
        return at
    return {**at, "title": "명령 한 번으로 받음", "why": f"내려받은 묶음의 {FETCH} 가 받음. 라이선스 {fetch['license']}"} if fetch["ok"] else \
        {**at, "title": "직접 받아야 함", "why": fetch["why"]}


def get(db: Db, setup_id: int, lock: bool = False) -> dict:
    row = db.one("SELECT * FROM setup_version WHERE setup_id = %s", setup_id, lock=lock)
    if row is None:
        raise NotFound()
    return row


def parts(db: Db, setup_id: int) -> list[dict]:
    """부품과 근거. 이유는 마지막 고름 사건의 것."""
    rows = db.all(
        "SELECT p.candidate_id, p.grade, p.included, p.conflict_warning, c.cand_name, c.slot_id, t.slot_name, "
        "(SELECT COUNT(DISTINCT e.site) FROM source_path s JOIN research_event e ON e.event_id = s.open_event_id "
        " WHERE s.candidate_id = p.candidate_id) AS sites, "
        "(SELECT e.reason FROM research_event e WHERE e.candidate_id = p.candidate_id AND e.event_kind = 'select' "
        " ORDER BY e.event_id DESC LIMIT 1) AS reason, "
        "(SELECT e.page_url FROM source_path s JOIN research_event e ON e.event_id = s.open_event_id "
        " WHERE s.candidate_id = p.candidate_id ORDER BY e.event_id LIMIT 1) AS source_url "
        "FROM setup_part p JOIN candidate c ON c.candidate_id = p.candidate_id "
        "JOIN taxonomy_slot t ON t.slot_id = c.slot_id WHERE p.setup_id = %s ORDER BY c.slot_id, p.candidate_id", setup_id)
    order = {"required": 0, "recommended": 1, "optional": 2}
    return sorted(rows, key=lambda r: order[r["grade"]])


def view(db: Db, setup_id: int) -> dict:
    setup = get(db, setup_id)
    scans = scan.latest(db, setup_id)
    closed = scan.closed(db, setup_id)
    seen = _packages(db, setup_id, scans)
    shown, scores = [], scoring.of_setup(db, setup_id)
    rows = parts(db, setup_id)
    empty = setup["status"] == "draft" and not any(p["included"] and seen[p["candidate_id"]] for p in rows)
    blocks = not any(p["included"] and repo_url(p["source_url"]) for p in rows)
    # 받는 스크립트가 생기기 전에 고정한 판의 묶음에는 그 파일이 없다
    fetches = setup["status"] == "draft" or "fetches" in blobs.fields(blobs.get(db, setup["blueprint_ref"]))
    for p in rows:
        s = scans.get(p["candidate_id"])
        shown.append({
            "candidate_id": p["candidate_id"], "name": p["cand_name"], "slot": p["slot_name"], "grade": p["grade"],
            "installable": seen[p["candidate_id"]] is not None,
            "included": bool(p["included"]), "badge_text": f"열어 본 출처 {p['sites']}곳", "reason": p["reason"],
            "source_url": p["source_url"], "health": s and s["maint_score"], "conflict_warning": p["conflict_warning"],
            "layer": _place(seen[p["candidate_id"]], fetching(db, s) if s and fetches else None), "package": seen[p["candidate_id"]], **scores.get(p["candidate_id"], {}),
            "scan": {"state": "pending", "reason": "검사 전"} if s is None else
                    {"state": "passed" if s["passed"] else "failed", "reason": s["fail_reason"] or ""}})
    return {"setup_id": setup_id, "case_id": setup["case_id"], "version_no": setup["version_no"],
            "status": setup["status"], "base_setup_id": setup["base_setup_id"], "parts": shown, "layers": _layers(shown, field_places.layers_for(db, setup["case_id"])),
            "no_tool": {"message": NO_TOOL if blocks else ONLY_REPO, "blocks": blocks, "slot": db.scalar("SELECT slot_name FROM taxonomy_slot WHERE slot_id = %s", LIBRARY_SLOT)} if empty else None,
            "gate_g5": gates.block(db, "G5", "S5", targets=closed).model_dump(exclude_none=True) if closed else None}


def _packages(db: Db, setup_id: int, scans: dict[int, dict]) -> dict[int, dict | None]:
    """부품마다 꾸러미. 검사 전이면 판을 몰라 이름까지만."""
    found = {}
    for p in db.all("SELECT candidate_id FROM setup_part WHERE setup_id = %s", setup_id):
        n = p["candidate_id"]
        if n in scans:
            found[n] = blobs.fields(blobs.get(db, scans[n]["sbom_ref"])).get("main")
        else:
            known = next(filter(None, map(scan.package_of, scans_of(db, n))), None)
            found[n] = known and {"registry": known[0], "name": known[1]}
    return found


def _layers(shown: list[dict], fields: frozenset[str]) -> list[dict]:
    """파이썬 부품이 있는 셋업의 층들, 아래부터. fields: 이 조사의 분야 층. also 는 고르지 않았지만 그 층에 함께 든 것."""
    chosen = [p for p in shown if p["included"] and p["layer"]["layer"] != "none"]
    if not any(p["package"] and p["package"]["registry"] == "pypi" for p in chosen):
        for p in shown:
            p.pop("package")
        return []
    names = {layers.plain(p["package"]["name"]) for p in chosen}
    used = {p["layer"]["layer"] for p in chosen} | fields
    for p in shown:
        p.pop("package")
    made = [layers.general(), *(d for d in layers.domains() if d["layer"] in used)]
    return [{"layer": m["layer"], "title": m["title"], "explain": m["explain"],
             "also": [{"name": p["name"], "does": p["does"], "why": p["why"]} for p in m["packages"] if p["name"] not in names]}
            for m in made] + ([{**layers.PROJECT, "also": []}] if "project" in used else [])


def edit(db: Db, setup_id: int, ops: list[dict], user_id: int) -> None:
    """부품 빼기·넣기·더하기·바꾸기. 더하거나 바꾼 부품은 검사 전이라 G5 로 잠긴다."""
    setup = get(db, setup_id, lock=True)
    if setup["status"] != "draft":
        raise Conflict("고정된 셋업은 고칠 수 없습니다. 새 판을 만들어 주세요.")
    have = {p["candidate_id"]: p for p in db.all("SELECT * FROM setup_part WHERE setup_id = %s", setup_id)}
    language = db.scalar("SELECT language FROM env_card WHERE env_card_id = %s", setup["env_card_id"])
    for n, op in enumerate(ops):
        kind, target, fresh = op["op"], op["candidate_id"], op.get("replace_with")
        for number in filter(None, (target, fresh)):
            if db.scalar("SELECT case_id FROM candidate WHERE candidate_id = %s", number) != setup["case_id"]:
                raise NotFound()
        if (kind == "replace") != (fresh is not None) or fresh == target:
            raise Invalid({f"body.ops.{n}.replace_with": "replace_only"})
        if (kind == "add") == (target in have):
            raise Invalid({f"body.ops.{n}.candidate_id": "already_there" if kind == "add" else "not_in_setup"})
        added = target if kind == "add" else fresh
        if added:
            need_evidence(db, setup["case_id"], added, user_id)
        if kind in ("include", "exclude", "replace"):
            have[target]["included"] = kind == "include"
            _include(db, setup_id, target, kind == "include")
        if added in have:  # 뺐던 부품으로 되돌아감
            have[added]["included"] = True
            _include(db, setup_id, added, True)
        elif added:
            grade = have[target]["grade"] if kind == "replace" else "optional"
            add_part(db, setup_id, added, grade, True, env_card.misfit(language, registry_of(db, added)))
            have[added] = {"grade": grade, "included": True}
    if not any(p["included"] for p in have.values()):
        raise Invalid({"body.ops": "nothing_included"}, "부품을 하나 이상 남겨 주세요.")
    scoring.refresh(db, setup_id)


def _include(db: Db, setup_id: int, candidate_id: int, included: bool) -> None:
    db.run("UPDATE setup_part SET included = %s WHERE setup_id = %s AND candidate_id = %s", included, setup_id, candidate_id)


def need_evidence(db: Db, case_id: int, candidate_id: int, user_id: int) -> None:
    """열어 본 적 없는 후보는 부품이 될 수 없다(G2, FR-027)."""
    found = db.scalar("SELECT COUNT(*) FROM source_path p JOIN research_event e ON e.event_id = p.open_event_id "
                      "WHERE p.candidate_id = %s AND e.candidate_id = p.candidate_id AND e.event_kind = 'open' "
                      "AND e.case_id = %s", candidate_id, case_id)
    if not found:
        gates.stop(db, "G2", "candidate", [candidate_id], case_id=case_id, requested_by=user_id,
                   reason="근거 없는 후보를 부품으로 넣으려 함")


def fix(db: Db, setup_id: int, compose_ref: str, blueprint_ref: str) -> None:
    db.run("UPDATE setup_version SET status = 'fixed', compose_ref = %s, blueprint_ref = %s, fixed_at = %s "
           "WHERE setup_id = %s AND status = 'draft'", compose_ref, blueprint_ref, now(), setup_id)
    fragments.keep(db, setup_id)


def supersede(db: Db, setup_id: int) -> None:
    """더 새 판이 고정됨. 부품과 파일은 그대로 둔다."""
    db.run("UPDATE setup_version SET status = 'superseded' WHERE setup_id = %s AND status = 'fixed'", setup_id)
