"""무중단의 증거 (M15, 이슈 #662): 교체마다 부른 수와 실패 수, 되돌린 시간, 교체를 넘어 이어진 조사, 이어서 잰 가용률."""
from datetime import datetime, timedelta, timezone

from ...db import Db, now
from ...db.connection import utc

SHOWN = 30
EVERY_S = 30             # 가용률을 재는 사이
LATE_S = 90              # 이보다 비었으면 그동안은 재지 못한 것. 마치지 못한 재기 뒤에는 EVERY_S
KEEP_DAYS = 30           # 화면에 모아 보이는 날
BEFORE, AFTER = timedelta(minutes=2), timedelta(minutes=10)  # 교체 바로 앞, 교체가 끝난 뒤


# ---------- 교체 ----------

def add(db: Db, got: dict) -> int:
    """교체 하나. 같은 작업이 다시 올리면 앞의 것을 그대로 둔다."""
    if number := db.scalar("SELECT roll_no FROM roll_record WHERE source_key = %s", got["source_key"]):
        return number
    number = db.next_id("roll_record")
    db.insert("roll_record", roll_no=number, **got)
    return number


def overview(db: Db) -> dict:
    """웹의 교체와 가용률. 판정 모델의 교체는 m18_training/models.py rolls 가 이력에서 만든다"""
    rows = db.all("SELECT roll_no, target, kind, before_label, after_label, result, began_at, ended_at, total, failed, over_1s, back_s "
                  "FROM roll_record ORDER BY began_at DESC, roll_no DESC LIMIT %s", SHOWN)
    crossed = _cases(db, [r for r in rows if r["target"] == "web"])
    return {"rolls": [{"key": f"web-{(number := r.pop('roll_no'))}", **r, "cases": crossed.get(number)} for r in rows], "uptime": uptime(db)}


def _cases(db: Db, rolls: list[dict]) -> dict[int, dict]:
    """교체가 시작될 때 실제로 돌고 있던 조사가 어떻게 됐나.

    돌고 있던 것: 바로 앞에 기록이 있고, 그 범위안을 고정한 뒤이고, 아직 묶음이 없던 조사. 조사 중에서 서가로 옮기는 것과 묶음을 남기는 것은 한 트랜잭션이라
    (worker/research_loop.py _finish) 묶음의 때가 조사를 마친 때다. 지금의 상태로 가르지 않으므로 나중에 상태가 바뀌어도 앞의 셈은 그대로다.
    went_on 끝난 뒤 10분 안에 그 조사의 기록이 이어짐 · finished 그 가운데 그 10분 안에 조사까지 마침(더 뒤에 마친 것은 went_on 까지만) · stuck 뒤에 기록이 없고 아직 마치지 않음. 기록은 단계마다 적히므로 이어졌으면 뒤의 단계가 있다.
    unsure 나머지: 교체하는 사이나 10분이 지난 뒤에 마쳤거나, 아직 10분이 지나지 않아 모르는 것. 셋(went_on, stuck, unsure)을 더하면 바로 앞에 돌던 조사의 수다."""
    if not rolls:
        return {}
    spans = [(r["roll_no"], utc(r["began_at"]), utc(r["ended_at"])) for r in rolls]
    where = " OR ".join("(e.occurred_at BETWEEN %s AND %s)" for _ in spans)
    seen = db.all("SELECT DISTINCT e.case_id, e.occurred_at FROM research_event e "
                  f"WHERE {where}", *(at for _, began, ended in spans for at in (began - BEFORE, ended + AFTER)))
    near = [(s["case_id"], utc(s["occurred_at"])) for s in seen]
    cases = sorted({case for case, _ in near})
    runs = [(r["case_id"], utc(r["fixed_at"]), utc(r["done_at"])) for r in db.all(
        "SELECT s.case_id, s.fixed_at, (SELECT MIN(b.created_at) FROM research_bundle b WHERE b.scope_id = s.scope_id) AS done_at FROM scope_plan s "
        f"WHERE s.fixed_at IS NOT NULL AND s.case_id IN ({', '.join(['%s'] * len(cases))}) ORDER BY s.fixed_at, s.version_no", *cases)] if cases else []
    out = {}
    for number, began, ended in spans:
        lately = {case for case, at in near if began - BEFORE <= at <= began}
        last = {case: done for case, fixed, done in runs if case in lately and fixed <= began}  # 조사마다 그때의 마지막 범위안
        going = {case: done for case, done in last.items() if done is None or done > began}
        after = {case for case, at in near if case in going and ended <= at <= min(ended + AFTER, going[case] or at)}  # 마친 뒤의 기록(고르기)은 조사가 이어진 것이 아니다
        stuck = sum(going[c] is None for c in going.keys() - after) if now() > ended + AFTER else 0
        out[number] = {"went_on": len(after), "finished": sum(going[c] is not None and going[c] <= ended + AFTER for c in after), "stuck": stuck, "unsure": len(going) - len(after) - stuck}
    return out


# ---------- 가용률 ----------

def take_turn(db: Db) -> datetime | None:
    """재기의 시작. 이번 차례면 그 때를 주고, 끝은 그 때와 함께 count 가 적는다. 교체하는 동안 옛 작업자와 새 작업자가 함께 있어도 한 번만 잰다.
    앞의 재기가 끝나지 않았으면(재는 도중 작업자가 죽음) 그때부터 지금까지는 재지 못한 시간이다. 한 번은 제한 시간이 있어 EVERY_S 안에 끝난다."""
    at = now()
    day = at.date().isoformat()
    last = db.one("SELECT day_on, last_at, asking FROM uptime_day ORDER BY day_on DESC LIMIT 1")
    since = (at - utc(last["last_at"])).total_seconds() if last else 0
    if last and since < EVERY_S:
        return None
    gap = int(since) if last and (last["asking"] or since > LATE_S) else 0
    if last and last["day_on"] == day:
        mine = db.run("UPDATE uptime_day SET last_at = %s, asking = TRUE, gap_s = gap_s + %s WHERE day_on = %s AND last_at = %s", at, gap, day, last["last_at"]) == 1
        return at if mine else None
    db.insert("uptime_day", day_on=day, total=0, failed=0, over_1s=0, gap_s=gap, first_at=at, last_at=at, last_failed_at=None, asking=True)
    return at


def count(db: Db, turn: datetime, ok: bool, slow: bool) -> None:
    """재기의 끝. turn: take_turn 이 준 때. 결과는 재기를 시작한 날의 줄에 적는다: 자정을 넘겨 끝나면 새 날의 줄이 이미 있을 수 있다.
    그 사이 다음 재기가 시작했으면 그것의 '재는 중'은 건드리지 않는다"""
    at, day = now(), turn.date().isoformat()
    db.run("UPDATE uptime_day SET total = total + 1, failed = failed + %s, over_1s = over_1s + %s WHERE day_on = %s", int(not ok), int(slow), day)
    if not ok:
        db.run("UPDATE uptime_day SET last_failed_at = %s WHERE day_on = %s", at, day)
    db.run("UPDATE uptime_day SET asking = FALSE WHERE day_on = %s AND last_at = %s", day, turn)


def uptime(db: Db) -> dict | None:
    """모아 본 가용률. 재는 작업자가 지금 멈춰 있으면 마지막으로 잰 때부터 지금까지도 재지 못한 시간이다. 마지막 재기가 끝나지 않은 채 다음 차례를 넘겼어도 같다. rolls 는 웹의 교체만(판정 모델의 것은 api/ops.py 가 더함)"""
    days = db.all("SELECT * FROM uptime_day WHERE day_on >= %s ORDER BY day_on", (datetime.now(timezone.utc).date() - timedelta(days=KEEP_DAYS)).isoformat())
    if not sum(d["total"] for d in days):
        return None
    since, silent = days[0]["first_at"], int((now() - utc(days[-1]["last_at"])).total_seconds())
    return {"since": since, "last_at": days[-1]["last_at"], **{k: sum(d[k] for d in days) for k in ("total", "failed", "over_1s")},
            "gap_s": sum(d["gap_s"] for d in days) + (silent if silent > (EVERY_S if days[-1]["asking"] else LATE_S) else 0),
            "last_failed_at": max((d["last_failed_at"] for d in days if d["last_failed_at"]), default=None),
            "rolls": db.scalar("SELECT COUNT(*) FROM roll_record WHERE began_at >= %s", since)}
