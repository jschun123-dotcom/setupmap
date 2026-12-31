"""범위안의 수정본과 고정 (M03, FR-016·017·018). 조사 건 상태는 바꾸지 않는다(m02_cases 의 일).

승인 전에는 같은 초안(scope_plan 한 줄)에 수정본만 쌓고, 승인하면 마지막 수정본으로 고정한다(data-model §2-1).
부르는 쪽이 조사 건 줄을 먼저 잠근다.
"""
from typing import Literal

from ...api.errors import Conflict, Invalid, NotFound
from ...db import Db, now
from ..m17_gates import service as gates
from . import field_places, skip, slots
from .draft import KIND, STAGE_OF, Draft, clean_link

ApprovedBy = Literal["user", "agent", "system_skip"]
SHOWN = ("slot_id", "flow_stage", "included", "site_name", "link_url", "look_for", "reason", "plain_note", "is_guess")
EDITABLE = ("included", "site_name", "link_url", "look_for")


def current(db: Db, case_id: int, lock: bool = False) -> dict | None:
    """지금 범위안(취소한 추가 초안은 뺌). 아직 초안이 없으면 None."""
    return db.one("SELECT s.* FROM scope_plan s WHERE s.case_id = %s "
                  "AND NOT EXISTS (SELECT 1 FROM scope_cancel x WHERE x.scope_id = s.scope_id) "
                  "ORDER BY s.version_no DESC LIMIT 1", case_id, lock=lock)


def aliases(scope: dict) -> list[str]:
    """이 목적을 다른 분야에서 부르는 이름들."""
    return [a for a in (scope["purpose_aliases"] or "").split("|") if a]


def last_revision(db: Db, scope_id: int) -> dict:
    return db.one("SELECT * FROM scope_revision WHERE scope_id = %s ORDER BY revision_no DESC LIMIT 1", scope_id)


def items(db: Db, scope_id: int, revision_no: int | None = None) -> list[dict]:
    if revision_no is None:
        revision_no = last_revision(db, scope_id)["revision_no"]
    rows = db.all("SELECT * FROM scope_item WHERE scope_id = %s AND revision_no = %s ORDER BY item_no",
                  scope_id, revision_no)
    return [{**r, "included": bool(r["included"]), "is_guess": bool(r["is_guess"])} for r in rows]


def start(db: Db, case_id: int, draft: Draft, base: dict | None = None, edited_by: int | None = None) -> int:
    """새 판의 초안. base 가 있으면 볼 곳 추가(판 번호는 취소한 판까지 세어 다음)."""
    if base is None:
        slots.keep(db, case_id)
    scope_id = db.next_id("scope_plan")
    last = db.scalar("SELECT MAX(version_no) FROM scope_plan WHERE case_id = %s", case_id) or 0
    db.insert("scope_plan", scope_id=scope_id, case_id=case_id, version_no=last + 1,
              base_scope_id=base and base["scope_id"], status="draft", stop_criterion=draft.stop_rule,
              purpose_aliases="|".join(draft.aliases)[:1000] or None, confidence_label="inferred")
    before = items(db, base["scope_id"]) if base else []
    _write(db, case_id, scope_id, 1, draft.items, before, draft.confidence, edited_by)
    return scope_id


def redraft(db: Db, scope: dict, draft: Draft) -> None:
    """입력이 바뀌어 다시 만든 초안을 새 수정본으로. 같은 곳은 항목 번호를 잇는다.

    초안이 아예 다루지 않은 종류의 자리는 끄지 않고 그대로 둔다. 초안을 만드는 동안 사람이 종류를 골라 더해진 것이다.
    물어본 자리는 답에 빠져도 초안에 줄이 있다(draft.untouched). 고르지 않은 종류의 것은 바로 뒤의 follow_kinds 가 뺀다."""
    last = last_revision(db, scope["scope_id"])
    before = items(db, scope["scope_id"], last["revision_no"])
    numbers = {(b["slot_id"], b["flow_stage"], b["site_name"]): b["item_no"] for b in before}
    fresh = [{**i, "item_no": numbers.pop((i["slot_id"], i["flow_stage"], i["site_name"]), None)} for i in draft.items]
    kept = {i["item_no"] for i in fresh}
    unasked = slots.FOR_KINDS - {i["slot_id"] for i in draft.items}
    fresh += [b if b["slot_id"] in unasked else {**b, "included": False} for b in before if b["item_no"] not in kept]
    db.run("UPDATE scope_plan SET stop_criterion = %s, purpose_aliases = %s WHERE scope_id = %s",
           draft.stop_rule, "|".join(draft.aliases)[:1000] or None, scope["scope_id"])
    _write(db, scope["case_id"], scope["scope_id"], last["revision_no"] + 1, fresh, before, draft.confidence, None)


def follow_kinds(db: Db, scope: dict, late: bool = False) -> None:
    """확인하기 전의 범위안을 지금 고른 종류에 맞춘다: 그 종류의 자리를 더하고, 고르지 않은 종류의 자리는 뺀다. 다른 줄은 그대로다.

    언어 모델에 묻지 않고 미리 확인해 둔 볼 곳을 넣는다. 사람이 고친 것으로 적지 않아, 뒤에 구상을 고치면 초안을 다시 만들 수 있다.
    late: 에이전트가 확인과 함께 종류를 고친 것이다. 사람이 처음 본 범위안에 없던 자리라 따로 적어 둔다(Q128)."""
    if not slots.takes_kinds(db, scope["case_id"]):
        return
    last = last_revision(db, scope["scope_id"])
    before = items(db, scope["scope_id"], last["revision_no"])
    wanted = [s["slot_id"] for s in slots.for_kinds(db, slots.kinds_of(db, scope["case_id"]))]
    kept = [b for b in before if b["slot_id"] not in slots.FOR_KINDS or b["slot_id"] in wanted]
    new = [n for n in wanted if n not in {b["slot_id"] for b in before}]
    if not new and len(kept) == len(before):
        return
    if not new and not any(i["included"] for i in kept):
        raise Invalid({"body.types": "nothing_included"}, "볼 곳을 하나 이상 남겨 주세요.")
    why = slots.LATE if late else "고른 종류에서 찾는 자리라 미리 확인해 둔 볼 곳을 넣음"
    _write(db, scope["case_id"], scope["scope_id"], last["revision_no"] + 1, kept + [row for n in new for row in _ready(n, why)],
           before, last["confidence"], None)
    for n in new if late else ():
        db.insert("case_late_slot", case_id=scope["case_id"], slot_id=n)


def _ready(slot_id: int, why: str) -> list[dict]:
    return [{"slot_id": slot_id, "flow_stage": STAGE_OF[slot_id], "included": True, "site_name": p["site_name"], "link_url": p["link_url"],
             "look_for": f"[{KIND['general']}] {p['look_for']}", "reason": why, "plain_note": p["look_for"], "is_guess": False}
            for p in field_places.for_kind_slot(slot_id)]


def edited(db: Db, scope_id: int) -> bool:
    """사람이 고친 적이 있나. 있으면 다시 만든 초안으로 덮지 않는다."""
    return db.scalar("SELECT COUNT(*) FROM scope_revision WHERE scope_id = %s AND edited_by IS NOT NULL", scope_id) > 0


def edit(db: Db, scope: dict, changes: list[dict], edited_by: int) -> None:
    """고치기: 보낸 항목의 보낸 칸만 바꾼 새 수정본."""
    if scope["status"] != "draft":
        raise Conflict("고정된 범위안은 고칠 수 없습니다. 볼 곳 추가를 써 주세요.")
    last = last_revision(db, scope["scope_id"])
    before = items(db, scope["scope_id"], last["revision_no"])
    wanted, problems = {}, {}
    for n, c in enumerate(changes):
        if c["item_no"] in wanted:
            problems[f"body.items.{n}.item_no"] = "duplicate"
        wanted[c["item_no"]] = {k: v for k, v in c.items() if k in EDITABLE}
        if (c.get("link_url") or "").strip() and clean_link(c["link_url"]) is None:
            problems[f"body.items.{n}.link_url"] = "not_http_url"
    if problems:
        raise Invalid(problems)
    if set(wanted) - {b["item_no"] for b in before}:
        raise NotFound()
    after = []
    for b in before:
        change = {k: (v.strip() or None) if isinstance(v, str) else v for k, v in wanted.get(b["item_no"], {}).items()}
        touched = any(b[k] != v for k, v in change.items())
        after.append({**b, **change, "is_guess": b["is_guess"] and not touched})
    if not any(i["included"] for i in after):
        raise Invalid({"body.items": "nothing_included"}, "볼 곳을 하나 이상 남겨 주세요.")
    _write(db, scope["case_id"], scope["scope_id"], last["revision_no"] + 1, after, before, last["confidence"], edited_by)


def fix(db: Db, scope: dict, by: ApprovedBy, *, screen: str = "S1", user_id: int | None = None,
        skip_reason: str | None = None) -> None:
    """마지막 수정본으로 고정한다. 확인을 건너뛰려면 기준값·확신·이유가 모두 있어야 한다(FR-016·080)."""
    if scope["status"] != "draft":
        raise Conflict("이미 고정된 범위안입니다.")
    reason = (skip_reason or "").strip()
    if by == "system_skip" and not skip.allowed(db, scope["scope_id"], reason):
        gates.stop(db, "G1", "scope_plan", [scope["scope_id"]], case_id=scope["case_id"], screen=screen,
                   reason="확인을 건너뛸 조건이 안 됨", requested_by=user_id)
    db.run("UPDATE scope_plan SET status = 'fixed', approved_by_kind = %s, skip_reason = %s, fixed_at = %s "
           "WHERE scope_id = %s", by, reason[:1000] if by == "system_skip" else None, now(), scope["scope_id"])
    if scope["base_scope_id"]:
        db.run("UPDATE scope_plan SET status = 'superseded' WHERE scope_id = %s", scope["base_scope_id"])
    gates.release(db, "G1", "scope_plan", [scope["scope_id"]], case_id=scope["case_id"],
                  kind="system" if by == "system_skip" else "self", released_by=user_id,
                  reason=reason or "범위안 확인")


def view(db: Db, scope: dict) -> dict:
    """화면에 줄 모양(openapi ScopePlan)."""
    last = last_revision(db, scope["scope_id"])
    rows = items(db, scope["scope_id"], last["revision_no"])
    history = db.all("SELECT s.version_no, r.revision_no, s.status, x.scope_id AS cancelled FROM scope_plan s "
                     "JOIN scope_revision r ON r.scope_id = s.scope_id LEFT JOIN scope_cancel x ON x.scope_id = s.scope_id "
                     "WHERE s.case_id = %s ORDER BY s.version_no, r.revision_no", scope["case_id"])
    texts = ("site_name", "link_url", "look_for", "plain_note")
    names = {s["slot_id"]: s["slot_name"] for s in db.all("SELECT slot_id, slot_name FROM taxonomy_slot")}
    return {
        "scope_id": scope["scope_id"], "version_no": scope["version_no"], "revision_no": last["revision_no"],
        "status": scope["status"], "approved_by_kind": scope["approved_by_kind"], "skip_reason": scope["skip_reason"],
        "confidence": last["confidence"], "stop_rule": scope["stop_criterion"],
        "aliases": aliases(scope), **slots.by_type(db, scope["case_id"], scope["status"] == "draft" and scope["version_no"] == 1),
        "items": [{"item_no": r["item_no"], "slot": names[r["slot_id"]],
                   **{k: r[k] or "" if k in texts else r[k] for k in SHOWN if k != "slot_id"}}
                  for r in rows],
        "diff": [{"item_no": r["item_no"], "change": r["change_kind"]} for r in rows],
        "history": [{**h, "cancelled": h["cancelled"] is not None} for h in history],
    }


def _write(db: Db, case_id: int, scope_id: int, revision_no: int, rows: list[dict], before: list[dict],
           confidence: float, edited_by: int | None) -> None:
    """수정본 한 벌과 앞 수정본과의 차이. 항목 번호는 조사 건 안에서 다시 쓰지 않는다."""
    next_no = 1 + (db.scalar("SELECT MAX(i.item_no) FROM scope_item i JOIN scope_plan s ON s.scope_id = i.scope_id "
                             "WHERE s.case_id = %s", case_id) or 0)
    old = {b["item_no"]: b for b in before}
    db.insert("scope_revision", scope_id=scope_id, revision_no=revision_no, confidence=confidence,
              edited_by=edited_by, created_at=now())
    for r in rows:
        item_no = r.get("item_no")
        if item_no is None:
            item_no, next_no = next_no, next_no + 1
        values = {k: r[k] for k in SHOWN}
        db.insert("scope_item", scope_id=scope_id, revision_no=revision_no, item_no=item_no,
                  change_kind=_change(old.get(item_no), values), **values)
    _sync_slots(db, scope_id, rows)


def _change(before: dict | None, after: dict) -> str:
    if before is None:
        return "added"
    if before["included"] and not after["included"]:
        return "removed"
    if after["included"] and not before["included"]:
        return "added"
    return "kept" if all(before[k] == after[k] for k in SHOWN if k != "is_guess") else "changed"


def _sync_slots(db: Db, scope_id: int, rows: list[dict]) -> None:
    """scope_slot 은 지금 수정본에 맞춘다. 자리에 볼 항목이 하나라도 있으면 포함."""
    db.run("DELETE FROM scope_slot WHERE scope_id = %s", scope_id)
    for slot_id in sorted({r["slot_id"] for r in rows}):
        mine = [r for r in rows if r["slot_id"] == slot_id]
        shown = next((r for r in mine if r["included"]), mine[0])
        db.insert("scope_slot", scope_id=scope_id, slot_id=slot_id, included=shown["included"], reason=shown["reason"])
