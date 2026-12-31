"""운영자가 웹에서 올리고 고치는 학습 자료 (M18, 이슈 #582 단계 1).

    올리기 → 임시 자리(draft) → 점검표 → 고치기와 빼기 → 저장(새 판)

- 임시 자리는 한 번에 하나. 처음 올릴 때 마지막 판의 줄에서 이어 시작한다(판 하나에 웹에서 더한 줄이 모두 들어 있다)
- 저장한 판은 고치지 않는다. 고치려면 그 판에서 임시 자리를 열어 새 판으로 저장한다
- 한 번에 한 판. 앞의 판이 학습하는 중이면 저장하지 않는다. 올리고 고치는 것은 된다
- 저장은 판을 만들고, 이어서 다시 학습이 저절로 시작된다(결정 156. 부르는 쪽은 api/training.py). 떠 있는 판정 모델과 시험 묶음은 바뀌지 않는다. 배포는 사람이 누른다
- 앞 판에서 이어 연 줄의 번호는 그 판의 줄 차례와 같다. 그래서 줄마다의 상태(더함, 바꿈, 증강)와 앞 값은 따로 적지 않고 앞 판에서 읽는다
- 바꾸는 요청에는 화면이 보고 있던 임시 자리의 번호가 실린다. 그 사이 저장하거나 버려 바뀌었으면 받지 않는다
- 지워 달라는 요청은 출처 단위로 따로 적는다. 어느 판에서 이어 고쳐도, 다시 올려도 그 자료는 들지 않는다
- 고친 기록에는 누가 언제 몇 번째 줄의 어느 칸을 왜 고쳤는지만. 글은 옮기지 않는다(뺀 개인 정보가 기록에 남지 않게)
"""
import json
from collections import Counter
from datetime import timedelta

from ...api.errors import Conflict, Invalid, NotFound
from ...db import Db, now
from ..m15_release import service as release
from . import rules, table

MAX_ROWS = 20_000  # 임시 자리 하나에 드는 줄. 학습 쌍 5만쯤이 되고 학습은 87초(기준 2분). 개발 PC 의 값(이슈 #582 T2)
PAGE, CHUNK = 50, 200
STOPS = "stops"  # 줄을 거르는 말: 저장을 막는 점검 어느 것에든 걸린 줄
PIECE_LIFE = timedelta(hours=1)  # 올리다 만 조각을 받아 주는 시간. 지나면 worker 의 retention 이 지운다
FIELDS = tuple(rules.COLUMNS.values())


# ---------- 읽기 ----------

def overview(db: Db) -> dict:
    k, draft = rules.keys(), _open(db)
    return {
        "base": {"version": k.base, "exam_print": k.exam_sha[:8], "before": k.before, "exam_repos": len(k.repos)},
        "limits": {"request_bytes": rules.MAX_BYTES, "rows": MAX_ROWS},
        "draft": _draft(db, draft) if draft else None,
        "versions": [_shown(v) for v in db.all(_VERSIONS + " ORDER BY v.version_no DESC")],
        "erasures": db.all("SELECT e.erasure_no, e.source_key, e.reason, u.masked_name AS asked_by, e.asked_at FROM training_erasure e "
                           "JOIN v_user_masked u ON u.user_id = e.asked_by WHERE e.withdrawn_at IS NULL ORDER BY e.erasure_no DESC"),
    }


def rows(db: Db, line: str | None, removed: bool, page: int, changed: bool = False) -> dict:
    """임시 자리의 줄. line 을 주면 그 점검에 걸린 줄만. row_nos 는 고른 줄 전체의 번호(한 번에 빼기용)."""
    draft = _open(db)
    if draft is None:
        raise Conflict(NONE)
    every = _rows(db, draft["draft_id"])
    kept, first = [r for r in every if not r["removed"]], _first(db, draft["from_version"])
    problems, rivals = _problems(kept, _erased(db)), rules.rivals(kept)
    asked = {line} if line != STOPS else {name for name, _ in rules.LINES if name not in rules.WARN_ONLY}
    hit = {no for no, found in problems.items() if any(p["line"] in asked for p in found)}
    beside = set(rivals.values()) if "conflict" in asked else set()  # 부딪친 두 줄을 함께 보인다
    picked = [r for r in every if r["removed"] == removed and (line is None or r["row_no"] in hit | beside)]
    if changed:
        picked = [r for r in picked if _state(r, first)[0] != "same"]
    out = _page(picked, page, draft["draft_id"], lambda r: {"problems": problems.get(r["row_no"], []), "rival": rivals.get(r["row_no"]), **dict(zip(("state", "was"), _state(r, first), strict=True))})
    return out | {"hit_nos": [r["row_no"] for r in picked if r["row_no"] in hit]}


def rows_of(db: Db, version_no: int, page: int) -> dict:
    """저장한 판의 줄. 그 판이 이어 고친 앞 판의 값이 아니라 저장된 그대로다(앞 판의 옛 값을 볼 때도 이 길)"""
    if db.scalar("SELECT COUNT(*) FROM training_version WHERE version_no = %s", version_no) == 0:
        raise NotFound()
    return _page(_first(db, version_no), page, None, lambda r: {"problems": [], "rival": None, "state": "same", "was": None})


def _page(picked: list[dict], page: int, draft_id: int | None, more) -> dict:
    return {"draft_id": draft_id, "total": len(picked), "page": page, "size": PAGE, "row_nos": [r["row_no"] for r in picked],
            "rows": [{**r, "augmented": rules.variant(r["source"]) or None, **more(r)} for r in picked[(page - 1) * PAGE:page * PAGE]]}


def _first(db: Db, version_no: int | None) -> list[dict]:
    """그 판의 줄들. 이어 연 임시 자리의 줄 번호와 같은 차례(_start)"""
    body = db.scalar("SELECT body FROM training_version WHERE version_no = %s", version_no) if version_no else ""
    return [{"row_no": n, **json.loads(x), "removed": False} for n, x in enumerate(body.splitlines(), 1)]


def _state(r: dict, first: list[dict]) -> tuple[str, dict | None]:
    """앞 판과 견준 (same · added · edited, 바뀐 칸의 앞 값)"""
    if r["row_no"] > len(first):
        return "added", None
    was = {c: first[r["row_no"] - 1][c] for c in FIELDS if first[r["row_no"] - 1][c] != r[c]}
    return ("edited", was) if was else ("same", None)


def _changes(every: list[dict], first: list[dict]) -> dict:
    kept = [r for r in every if not r["removed"]]
    states = [_state(r, first)[0] for r in kept]
    return {"added": states.count("added"), "edited": states.count("edited"), "removed": sum(r["removed"] and r["row_no"] <= len(first) for r in every),
            "augmented": sum(s == "added" and bool(rules.variant(r["source"])) for s, r in zip(states, kept, strict=True))}


def version(db: Db, version_no: int) -> dict:
    """판 하나와 고친 기록."""
    found = db.one(_VERSIONS + " WHERE v.version_no = %s", version_no)
    if found is None:
        raise NotFound()
    edits = db.all("SELECT e.row_no, e.action, e.changed, e.reason, u.masked_name AS actor, e.acted_at FROM training_edit e "
                   "JOIN v_user_masked u ON u.user_id = e.actor_id WHERE e.draft_id = %s ORDER BY e.edit_no", found["draft_id"])
    return {**_shown(found), "edits": edits}


# ---------- 바꾸기 ----------

def shape(name: str, text: str, offset: int = 0) -> list[dict]:
    """파일의 꼴만 본다. 어긋나면 422."""
    try:
        return rules.parse(name, text, offset)
    except rules.FileError as e:
        raise Invalid({"body.text": "file"}, str(e)) from None


def upload(db: Db, name: str, text: str, user_id: int, offset: int = 0) -> dict:
    """파일의 줄을 임시 자리에 더한다. 꼴이 어긋나면 한 줄도 받지 않는다."""
    return _take(db, shape(name, text, offset), user_id)


def add(db: Db, draft_id: int | None, values: dict, user_id: int) -> dict:
    """[새로 만들기]. 저장을 막을 줄이면 담지 않고 까닭을 알린다. 까닭에는 적은 글을 옮기지 않는다. draft_id 가 없으면 마지막 판에서 이어 연다"""
    values = {c: values[c].strip() for c in FIELDS}
    for c, v in values.items():
        if why := rules.cell_problem(c, v):
            raise Invalid({f"body.{c}": "cell"}, why)
    draft = _need_open(db, draft_id) if draft_id is not None else None
    if draft is None and _open(db, lock=True):
        raise Conflict("이미 고치는 중인 자료가 있습니다. 화면을 다시 보고 해 주세요.")
    names = [n.strip() for n in values["item_name"].split(";") if n.strip()] or [""]
    _room(db, draft, len(names))
    draft = draft or _start(db, _latest(db), user_id)
    last = _size(db, draft["draft_id"])[0]
    fresh = [{**values, "item_name": n, "row_no": last + i, "removed": False} for i, n in enumerate(names, 1)]
    kept = [r for r in _rows(db, draft["draft_id"]) if not r["removed"]] + fresh
    if why := _told(kept, rules.check(kept, rules.keys(), _erased(db)), only={r["row_no"] for r in fresh}):
        raise Invalid({"body": "refused"}, f"담지 않았습니다. {why}")
    _put(db, draft["draft_id"], last, fresh)
    return _draft(db, draft)


def augment(db: Db, draft_id: int, row_nos: list[int], ways: list[str], user_id: int) -> dict:
    """고른 줄의 출처마다 뜻은 같고 조금 다른 목적 글을 만들어 더한다. 한 출처의 줄은 함께 간다: 하나만 가면 나머지가 '안 쓴 것'이 된다.

    할 수 없는 줄은 건너뛰고 나머지만 한다(이슈 #657). 임시 자리에 made(더한 줄 수)와 skipped(건너뛴 고른 줄의 까닭과 수)를 붙여 준다. 하나도 못 하면 409.
    한 줄이라도 점검에 걸린 출처는 통째로 건너뛴다. 만든 글이 점검에 걸리면(첫 줄이 다른 출처와 똑같음 등) 더하지 않는다: 저장이 막히지 않게"""
    draft, k = _need_open(db, draft_id), rules.keys()
    every = _rows(db, draft["draft_id"])
    by_no, wanted = {r["row_no"]: r for r in every}, sorted(set(row_nos))
    if any(n not in by_no for n in wanted):
        raise NotFound()
    picked = [by_no[n] for n in wanted]
    kept, erased = [r for r in every if not r["removed"]], _erased(db)
    bad = _stopping(rules.check(kept, k, erased))
    stuck = {rules.repo_of(r["source"]) for r in kept if r["row_no"] in bad and not rules.variant(r["source"])}
    why = {r["row_no"]: "뺀 줄" if r["removed"] else "시험 묶음과 이어진 줄" if rules.in_exam(r, k) else "이미 증강한 줄" if rules.variant(r["source"])
           else "점검에 걸린 출처의 줄" if rules.repo_of(r["source"]) in stuck else None for r in picked}
    homes = {rules.repo_of(r["source"]) for r in picked if why[r["row_no"]] is None}
    group = [r for r in kept if rules.repo_of(r["source"]) in homes and not rules.variant(r["source"])]
    done, made = {(rules.repo_of(r["source"]), rules.variant(r["source"])) for r in kept}, []
    for r in group:
        repo = rules.repo_of(r["source"])
        for way in ways:
            got = rules.augmented(r["purpose"], repo, way)
            if got and (repo, got[0]) not in done:
                made.append({**r, "purpose": got[1], "source": f"https://github.com/{repo}#augment-{got[0]}"})
    fresh = [{**r, "row_no": len(every) + n} for n, r in enumerate(made, 1)]
    hit = _stopping(rules.check(kept + fresh, k, erased))
    off = {r["source"] for r in fresh if r["row_no"] in hit}  # 한 출처에서 한 방법으로 만든 줄은 함께 남거나 함께 빠진다
    left = [r for r in made if r["source"] not in off]
    tried, went = ({rules.repo_of(r["source"]) for r in some} for some in (made, left))
    for r in picked:
        if why[r["row_no"]] is None and (repo := rules.repo_of(r["source"])) not in went:
            why[r["row_no"]] = "만든 글이 다른 줄과 겹치는 줄" if repo in tried else "더 만들 것이 없는 줄(이미 같은 방법으로 증강했거나 바꿀 글이 없음)"
    skipped = [{"why": w, "count": n} for w, n in Counter(w for w in why.values() if w).most_common()]
    if not left:
        raise Conflict(f"고른 줄 가운데 증강할 수 있는 줄이 없습니다. {', '.join(f'{s["why"]} {s["count"]:,}' for s in skipped)}.")
    _room(db, draft, len(left))
    _put(db, draft["draft_id"], _size(db, draft["draft_id"])[0], left)
    return _draft(db, draft) | {"made": len(left), "skipped": skipped}


def upload_piece(db: Db, name: str, text: str, user_id: int, offset: int, upload_key: str, part: int, parts: int) -> dict | None:
    """나눠 보낸 파일의 조각. 마지막 조각에서 모두 한 번에 더하고, 그 앞은 None. 어디서든 어긋나면 받아 둔 조각까지 모두 버린다."""
    db.after_rollback(lambda fresh: fresh.run("DELETE FROM training_piece WHERE upload_key = %s AND user_id = %s", upload_key, user_id))
    got = shape(name, text, offset)
    if part == 1:  # 새로 올리기 시작했으면 이 사람이 하다 만 것과 오래된 것을 치운다
        db.run("DELETE FROM training_piece WHERE user_id = %s OR created_at < %s", user_id, now() - PIECE_LIFE)
    draft = _open(db, lock=True)
    at = draft["draft_id"] if draft else None
    before = db.all("SELECT part_no, part_count, draft_id, row_count, body FROM training_piece WHERE upload_key = %s AND user_id = %s AND created_at >= %s ORDER BY part_no",
                    upload_key, user_id, now() - PIECE_LIFE, lock=True)
    if part > parts or [b["part_no"] for b in before] != list(range(1, part)) or any((b["part_count"], b["draft_id"]) != (parts, at) for b in before):
        raise Conflict("나눠 올리던 조각이 이어지지 않습니다. 파일을 처음부터 다시 올려 주세요.")
    _room(db, draft, sum(b["row_count"] for b in before) + len(got))
    if part < parts:
        db.insert("training_piece", upload_key=upload_key, part_no=part, part_count=parts, draft_id=at, user_id=user_id, row_count=len(got), body=json.dumps(got, ensure_ascii=False), created_at=now())
        return None
    db.run("DELETE FROM training_piece WHERE upload_key = %s AND user_id = %s", upload_key, user_id)
    return _take(db, [r for b in before for r in json.loads(b["body"])] + got, user_id)


def sweep(db: Db) -> None:
    """때가 지난 조각을 지운다. 올리다 그만두고 아무도 다시 오지 않아도 원문이 남지 않게."""
    db.run("DELETE FROM training_piece WHERE created_at < %s", now() - PIECE_LIFE)


def open_from(db: Db, version_no: int, user_id: int) -> dict:
    """저장한 판에서 이어 고친다. 그 판은 그대로 있다."""
    if db.scalar("SELECT COUNT(*) FROM training_version WHERE version_no = %s", version_no) == 0:
        raise NotFound()
    if _open(db, lock=True):
        raise Conflict("이미 고치는 중인 자료가 있습니다. 저장하거나 버린 뒤에 열어 주세요.")
    return _draft(db, _start(db, version_no, user_id))


def edit(db: Db, draft_id: int, row_no: int, values: dict, reason: str, user_id: int) -> dict:
    draft = _need_open(db, draft_id)
    old = db.one("SELECT * FROM training_row WHERE draft_id = %s AND row_no = %s", draft["draft_id"], row_no, lock=True)
    if old is None:
        raise NotFound()
    if old["removed"]:
        raise Conflict("뺀 줄입니다. 되살린 뒤에 고쳐 주세요.")
    if rules.in_exam(old, rules.keys()):
        raise Conflict("시험 묶음과 이어진 줄은 잠겨 있어 고칠 수 없습니다. 빼 주세요.")
    new = {c: v.strip() for c, v in values.items()}
    for c, v in new.items():
        if why := rules.cell_problem(c, v):
            raise Invalid({f"body.{c}": "cell"}, why)
    changed = [c for c in FIELDS if c in new and new[c] != old[c]]
    if not changed:
        raise Conflict("바뀐 칸이 없습니다.")
    db.run(f"UPDATE training_row SET {', '.join(f'{c} = %s' for c in changed)} WHERE draft_id = %s AND row_no = %s",
           *(new[c] for c in changed), draft["draft_id"], row_no)
    _note(db, draft["draft_id"], [row_no], "edit", reason, user_id, ", ".join(k for k, c in rules.COLUMNS.items() if c in changed))
    return _draft(db, draft)


def mark(db: Db, draft_id: int, row_nos: list[int], removed: bool, reason: str, user_id: int, erase: bool = False) -> dict:
    """여러 줄을 한 번에 빼거나 되살린다. 없는 번호가 하나라도 있으면 아무것도 바꾸지 않는다.

    erase: 지워 달라는 요청. 고른 줄과 출처나 목적 글이 같은 줄이 모두 빠지고, 뒤의 어느 판에도 다시 들 수 없다.
    되살리기는 그 요청을 적은 임시 자리를 닫기 전에만 되고, 요청을 거둔 것으로 적는다.
    """
    draft, wanted = _need_open(db, draft_id), sorted(set(row_nos))
    every = {r["row_no"]: r for r in _rows(db, draft["draft_id"], lock=True)}
    if any(n not in every for n in wanted):
        raise NotFound()
    picked = [every[n] for n in wanted]
    if erase:
        pairs = sorted({rules.marks(r) for r in picked})
        known = _erased(db)
        fresh = [p for p in pairs if p[0] not in known.sources or p[1] not in known.goals]
        for source, goal in fresh:
            db.insert("training_erasure", erasure_no=db.next_id("training_erasure"), draft_id=draft["draft_id"], source_key=source, goal_key=goal, reason=reason, asked_by=user_id, asked_at=now())
        now_erased = rules.Erased(pairs)
        table.forget(db, pairs)
        turn = [n for n, r in every.items() if not r["removed"] and now_erased.hits(r)]
        if not fresh and not turn:
            raise Conflict("이미 지워 달라는 요청으로 적힌 자료입니다.")
    else:
        if not removed:
            _withdraw(db, draft["draft_id"], picked)
        turn = [r["row_no"] for r in picked if r["removed"] != removed]
        if not turn:
            raise Conflict("이미 뺀 줄입니다." if removed else "이미 들어 있는 줄입니다.")
    _flip(db, draft["draft_id"], turn, removed)
    _note(db, draft["draft_id"], turn, "remove" if removed else "restore", f"지워 달라는 요청: {reason}"[:500] if erase else reason, user_id)
    return _draft(db, draft)


def drop(db: Db, draft_id: int) -> int:
    """임시 자리를 버린다. 저장한 판은 그대로."""
    draft = _need_open(db, draft_id)
    _close(db, draft["draft_id"], "dropped")
    return draft["draft_id"]


def save(db: Db, draft_id: int, note: str | None, user_id: int) -> dict:
    """점검을 지난 줄로 새 판을 만든다. 시험 묶음의 지문이 앞 판과 다르면 멈춘다."""
    release.hold_lock(db)  # [다시 학습]과 같은 줄을 먼저 잡는다. 저장하는 사이에 학습이 시작되지 않게
    draft, k = _need_open(db, draft_id), rules.keys()
    every = _rows(db, draft["draft_id"])
    kept = [r for r in every if not r["removed"]]
    if draft["exam_sha"] != k.exam_sha:
        raise Conflict("자료를 올린 뒤에 시험 묶음의 지문이 바뀌었습니다. 저장을 멈췄습니다. 버리고 다시 올려 주세요.")
    if draft["base_version"] != k.base:  # 중복과 이어진 것을 견준 바탕이 달라졌다
        raise Conflict("자료를 올린 뒤에 바탕 자료의 판이 바뀌었습니다. 저장을 멈췄습니다. 버리고 다시 올려 주세요.")
    if why := _why_not(db, draft, kept, rules.check(kept, k, _erased(db))):
        raise Conflict(why)
    before = db.one("SELECT exam_sha, body FROM training_version WHERE version_no = %s", draft["from_version"]) if draft["from_version"] else None
    if before and before["exam_sha"] != k.exam_sha:
        raise Conflict("시험 묶음의 지문이 앞 판과 다릅니다. 저장을 멈췄습니다.")
    body = rules.canonical(kept)
    if before and before["body"] == body:  # 더 앞의 판과 같아지는 것은 된다(더한 것을 지우면 그렇게 된다)
        raise Conflict("앞 판과 내용이 같습니다.")
    did = _changes(every, _first(db, draft["from_version"]))
    number = db.next_id("training_version")
    db.insert("training_version", version_no=number, draft_id=draft["draft_id"], from_version=draft["from_version"], base_version=k.base, exam_sha=k.exam_sha, data_hash=rules.data_hash(body, k),
              row_count=len(kept), added_count=did["added"], removed_count=did["removed"], edited_count=did["edited"], augmented_count=did["augmented"],
              note=note, body=body, saved_by=user_id, saved_at=now())
    _close(db, draft["draft_id"], "saved")
    return version(db, number)


# ---------- 안쪽 ----------

_VERSIONS = ("SELECT v.version_no, v.draft_id, v.from_version, v.base_version, v.exam_sha, v.data_hash, v.row_count, v.added_count, v.removed_count, v.edited_count, "
             "v.note, COALESCE(v.augmented_count, 0) AS augmented_count, "
             "u.masked_name AS saved_by, v.saved_at FROM training_version v JOIN v_user_masked u ON u.user_id = v.saved_by")


def _shown(v: dict) -> dict:
    return {k: x for k, x in v.items() if k not in ("draft_id", "exam_sha")} | {"exam_print": v["exam_sha"][:8]}


def _erased(db: Db) -> rules.Erased:
    return rules.Erased([(e["source_key"], e["goal_key"]) for e in db.all("SELECT source_key, goal_key FROM training_erasure WHERE withdrawn_at IS NULL")])


def has_erased(db: Db, v: dict) -> bool:
    """저장한 뒤에 온 삭제 요청에 걸리는 줄이 그 판에 있나. 앞서 온 요청은 저장할 때 걸렀다."""
    late = db.all("SELECT source_key, goal_key FROM training_erasure WHERE withdrawn_at IS NULL AND asked_at >= %s", v["saved_at"])
    erased = rules.Erased([(e["source_key"], e["goal_key"]) for e in late])
    if not late:
        return False
    body = db.scalar("SELECT body FROM training_version WHERE version_no = %s", v["version_no"])
    return any(erased.hits(json.loads(x)) for x in body.splitlines())


def _withdraw(db: Db, draft_id: int, picked: list[dict]) -> None:
    """되살리려는 줄에 걸린 삭제 요청을 거둔다. 닫힌 임시 자리에서 적은 요청은 거둘 수 없다."""
    asked = db.all("SELECT erasure_no, draft_id, source_key, goal_key FROM training_erasure WHERE withdrawn_at IS NULL", lock=True)
    hit = [e for e in asked if any(rules.Erased([(e["source_key"], e["goal_key"])]).hits(r) for r in picked)]
    if any(e["draft_id"] != draft_id for e in hit):
        raise Conflict("지워 달라는 요청으로 뺀 자료는 되살릴 수 없습니다.")
    for e in hit:
        db.run("UPDATE training_erasure SET withdrawn_at = %s WHERE erasure_no = %s", now(), e["erasure_no"])


def _room(db: Db, draft: dict | None, more: int) -> None:
    count = _size(db, draft["draft_id"])[1] if draft else _size_of_latest(db)
    if count + more > MAX_ROWS:
        raise Invalid({"body.text": "too_many"}, f"한 판에 {MAX_ROWS:,}줄까지 담을 수 있습니다. 지금 {count:,}줄이 있고 {more:,}줄을 더 올리려 했습니다.")


def _size_of_latest(db: Db) -> int:
    latest = _latest(db)
    return db.scalar("SELECT row_count FROM training_version WHERE version_no = %s", latest) if latest else 0


def _take(db: Db, got: list[dict], user_id: int) -> dict:
    draft = _open(db, lock=True)
    _room(db, draft, len(got))
    draft = draft or _start(db, _latest(db), user_id)
    _put(db, draft["draft_id"], _size(db, draft["draft_id"])[0], got)
    return _draft(db, draft)


def _open(db: Db, lock: bool = False) -> dict | None:
    return db.one("SELECT * FROM training_draft WHERE open_mark = 'open'", lock=lock)


TRAINING = "앞의 판이 학습하는 중입니다. 학습이 끝난 뒤 저장할 수 있습니다."
DEPLOYING = "앞의 모델을 배포하는 중입니다. 배포가 끝난 뒤 저장할 수 있습니다."
SAID = 5  # 걸린 줄을 글로 알릴 때 적는 번호의 수
NONE = "고치는 중인 자료가 없습니다. 파일을 먼저 올려 주세요."


def _need_open(db: Db, draft_id: int) -> dict:
    """열린 임시 자리를 잠그고, 요청한 화면이 보던 것과 같은지 본다. 줄 번호는 임시 자리마다 1부터라 다른 자료의 줄이 바뀔 수 있다."""
    draft = _open(db, lock=True)
    if draft is None:
        raise Conflict(NONE)
    if draft["draft_id"] != draft_id:
        raise Conflict("다른 화면에서 저장하거나 버려 고치던 자료가 바뀌었습니다. 새로 연 자료를 확인하고 다시 해 주세요.")
    return draft


def _latest(db: Db) -> int | None:
    return db.scalar("SELECT MAX(version_no) FROM training_version")


def _start(db: Db, from_version: int | None, user_id: int) -> dict:
    k = rules.keys()
    if from_version and db.scalar("SELECT base_version FROM training_version WHERE version_no = %s", from_version) != k.base:
        raise Conflict(f"바탕 자료의 판이 바뀌어({k.base}) {rules.d_name(from_version)}에서 이어 고칠 수 없습니다.")
    number = db.next_id("training_draft")
    db.insert("training_draft", draft_id=number, open_mark="open", from_version=from_version, base_version=k.base, exam_sha=k.exam_sha, status="open", created_by=user_id, created_at=now())
    if from_version:
        body = db.scalar("SELECT body FROM training_version WHERE version_no = %s", from_version)
        rows, erased = [json.loads(x) for x in body.splitlines()], _erased(db)
        _put(db, number, 0, rows)
        gone = [n for n, r in enumerate(rows, 1) if erased.hits(r)]
        if gone:  # 앞 판에 남아 있는 지운 자료. 뺀 채로 시작하고 되살릴 수 없다
            _flip(db, number, gone, True)
            _note(db, number, gone, "remove", "지워 달라는 요청이 있던 자료", user_id)
    return db.one("SELECT * FROM training_draft WHERE draft_id = %s", number)


def _parts(items: list):
    return (items[i:i + CHUNK] for i in range(0, len(items), CHUNK))


def _put(db: Db, draft_id: int, last: int, got: list[dict]) -> None:
    numbered = [(draft_id, last + i, *(r[c] for c in FIELDS), 0) for i, r in enumerate(got, 1)]
    for part in _parts(numbered):
        marks = ", ".join([f"({', '.join(['%s'] * (len(FIELDS) + 3))})"] * len(part))
        db.run(f"INSERT INTO training_row (draft_id, row_no, {', '.join(FIELDS)}, removed) VALUES {marks}", *(v for r in part for v in r))


def _flip(db: Db, draft_id: int, row_nos: list[int], removed: bool) -> None:
    for part in _parts(row_nos):
        db.run(f"UPDATE training_row SET removed = %s WHERE draft_id = %s AND row_no IN ({', '.join(['%s'] * len(part))})", int(removed), draft_id, *part)


def _note(db: Db, draft_id: int, row_nos: list[int], action: str, reason: str, user_id: int, changed: str | None = None) -> None:
    last, at = db.scalar("SELECT COALESCE(MAX(edit_no), 0) FROM training_edit WHERE draft_id = %s", draft_id), now()
    noted = [(draft_id, last + i, n, action, changed, reason, user_id, at) for i, n in enumerate(row_nos, 1)]
    for part in _parts(noted):
        marks = ", ".join(["(%s, %s, %s, %s, %s, %s, %s, %s)"] * len(part))
        db.run(f"INSERT INTO training_edit (draft_id, edit_no, row_no, action, changed, reason, actor_id, acted_at) VALUES {marks}", *(v for r in part for v in r))


def _close(db: Db, draft_id: int, status: str) -> None:
    db.run("DELETE FROM training_row WHERE draft_id = %s", draft_id)
    db.run("DELETE FROM training_piece")  # 임시 자리는 하나라, 올리던 조각은 모두 이 자리로 갈 것이었다. 남은 조각을 뒤에 보내도 이어지지 않는다
    db.run("UPDATE training_draft SET status = %s, open_mark = NULL, closed_at = %s WHERE draft_id = %s", status, now(), draft_id)


def _size(db: Db, draft_id: int) -> tuple[int, int]:
    got = db.one("SELECT COALESCE(MAX(row_no), 0) AS last_no, COUNT(*) AS n FROM training_row WHERE draft_id = %s", draft_id)
    return got["last_no"], got["n"]


def _rows(db: Db, draft_id: int, lock: bool = False) -> list[dict]:
    got = db.all(f"SELECT row_no, {', '.join(FIELDS)}, removed FROM training_row WHERE draft_id = %s ORDER BY row_no", draft_id, lock=lock)
    return [{**r, "removed": bool(r["removed"])} for r in got]


def _problems(kept: list[dict], erased: rules.Erased) -> dict[int, list[dict]]:
    out: dict[int, list[dict]] = {}
    for line, hits in rules.check(kept, rules.keys(), erased).items():
        for no, why in hits:
            out.setdefault(no, []).append({"line": line, "why": why})
    return out


def _stopping(found: dict) -> set[int]:
    """저장을 막는 점검에 걸린 줄의 번호"""
    return {no for line, hits in found.items() if line not in rules.WARN_ONLY for no, _ in hits}


def _why_not(db: Db, draft: dict, kept: list[dict], found: dict) -> str | None:
    if not kept and not draft["from_version"]:  # 앞 판에서 더한 것을 모두 뺀 판은 저장된다. 바탕 자료는 그대로라 빈 자료가 아니다
        return "저장할 줄이 없습니다."
    if stopped := _stopping(found):
        return f"점검에 걸린 줄이 {len(stopped):,}개 있습니다. 고치거나 뺀 뒤에 저장해 주세요. {_told(kept, found)}"
    if db.scalar("SELECT COUNT(*) FROM training_run WHERE open_mark = 'open'"):
        return TRAINING
    return DEPLOYING if db.scalar("SELECT COUNT(*) FROM training_run WHERE deploy_state IN ('asked','called','running')") else None


def _numbers(row_nos: list[int]) -> str:
    return ", ".join(map(str, row_nos[:SAID])) + (" …" if len(row_nos) > SAID else "") + "번"


def _told(kept: list[dict], found: dict, only: set[int] | None = None) -> str:
    """무엇이 몇 번 줄에서 걸렸나. 라벨 충돌은 부딪친 두 줄을 함께. 줄의 글은 옮기지 않는다"""
    out, rivals = [], rules.rivals(kept)
    for line, name in rules.LINES:
        hits = [(no, why) for no, why in found[line] if line not in rules.WARN_ONLY and (only is None or no in only)]
        if not hits:
            continue
        if line == "conflict":
            where = ", ".join(f"{rivals[no]}번과 {no}번" for no, _ in hits[:SAID])
        else:
            where = _numbers([no for no, _ in hits])
        out.append(f"{name}: {hits[0][1]}" + ("" if only is not None and line != "conflict" else f"({where})"))
    return ". ".join(out) + "." if out else ""


def _draft(db: Db, draft: dict) -> dict:
    every = _rows(db, draft["draft_id"])
    kept = [r for r in every if not r["removed"]]
    found = rules.check(kept, rules.keys(), _erased(db))
    return {
        "draft_id": draft["draft_id"], "from_version": draft["from_version"], "created_at": draft["created_at"],
        "kept": len(kept), "removed": len(every) - len(kept), "changes": _changes(every, _first(db, draft["from_version"])),
        "stopped": len(_stopping(found)),
        "lines": [{"key": line, "name": name, "stops": line not in rules.WARN_ONLY, "count": len(found[line]),
                   "reasons": [{"why": w, "count": n} for w, n in Counter(w for _, w in found[line]).most_common(5)]} for line, name in rules.LINES],
        "why_not_save": _why_not(db, draft, kept, found),
    }
