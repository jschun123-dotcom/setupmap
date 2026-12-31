"""관제의 세 신호와 경보 기록 (M15, 이슈 #675, 수업 5일차의 관제실).

기준에 닿으면 경보를 켜고 내려가면 끄며, 둘 다 때와 값을 남긴다. 잴 수 없을 때는 켜지도 끄지도 않는다.
경보는 알리기만 한다. 학습도 배포도 되돌리기도 시작하지 않는다(저절로 되돌리는 것은 worker/judge_watch.py 의 일이고 이 기록을 보지 않는다).
"""
from datetime import timedelta

from ...db import Db, now
from ..m01_accounts import settings
from ..m05_judging import call_stat, drift
from . import service

PRACTICE = "drift-practice"  # open_mark. 시험용 요청으로 켜진 드리프트 경보
ERROR_SPAN = timedelta(hours=1)  # 이만큼의 부름으로 에러율을 센다
SHOWN = 20
LIMIT = drift.DANGER  # 드리프트의 경보는 '위험'에서. '주의'는 화면에만 보인다(0.25부터 알림)


def measure(db: Db) -> dict[str, dict]:
    """{신호: {value, limit, why_not}}. value 가 비면 지금은 잴 수 없는 것"""
    champion = service.champion_id(db, "judge_model")
    return {"error_rate": _error_rate(db, champion),
            # 응답 시간은 서비스 상태(이슈 #674)가 재는 값을 읽는다. 여기서 따로 재지 않는다
            "latency": {"value": None, "limit": None, "why_not": "not_yet"},
            "drift": _drift(db)}


def _error_rate(db: Db, champion: int | None) -> dict:
    limit, least = settings.number(db, "judge.error_rate_max"), settings.number(db, "judge.min_calls") or 0
    if champion is None or limit is None:
        return {"value": None, "limit": limit, "why_not": "no_model" if champion is None else "no_limit"}
    got = db.one("SELECT COALESCE(SUM(attempts), 0) AS tried, COALESCE(SUM(attempt_failures), 0) AS failed FROM judge_call_stat "
                 "WHERE engine_version_id = %s AND kind <> %s AND window_start >= %s", champion, call_stat.PROBE, now() - ERROR_SPAN)
    enough = got["tried"] > least  # 저절로 되돌리는 감시와 같은 선
    return {"value": round(int(got["failed"]) / int(got["tried"]), 4) if enough else None, "limit": float(limit), "why_not": None if enough else "few"}


def _drift(db: Db) -> dict:
    got = drift.look(db)
    return {"value": got["psi"], "limit": LIMIT, "why_not": got["why_unknown"]}


def step(db: Db) -> list[tuple[str, str]]:
    """켜고 끈 것 [(표시, on·off)]. worker 가 1분마다, 시험용 요청을 보낸 직후에도 부른다. 시험용 요청의 경보는 따로 켜고 끈다.
    둘이 같은 때에 돌면 둘 다 '켜진 것이 없음'으로 읽어 두 번 켜므로, 재기 전에 번호표의 줄을 잠가 차례로 한다.
    켜진 경보도 잠그며 읽는다: 접속의 격리 수준이 무엇이든, 기다리는 동안 남이 켠 것을 본다."""
    db.one("SELECT next_val FROM id_sequence WHERE seq_name = 'watch_alarm'", lock=True)
    champion, done, tried = service.champion_id(db, "judge_model"), [], drift.practice(db)
    opened = {r["open_mark"]: r for r in db.all("SELECT * FROM watch_alarm WHERE open_mark IS NOT NULL", lock=True)}
    now_ = {key: (key, False, got) for key, got in measure(db).items()} | {PRACTICE: ("drift", True, {"value": tried and tried["psi"], "limit": LIMIT})}
    for mark, (key, practice, got) in now_.items():
        alarm, value = opened.get(mark), got["value"]
        if alarm and (alarm["engine_version_id"] != champion or (practice and tried is None)):  # 모델이 바뀌거나 시험을 마치면 끝. 새 모델은 새로 센다
            _off(db, alarm, None)
            done.append((mark, "off"))
            alarm = None
        if value is None or champion is None:
            continue
        if alarm is None and value >= got["limit"]:
            db.insert("watch_alarm", alarm_no=db.next_id("watch_alarm"), signal_key=key, engine_version_id=champion, on_at=now(), on_value=value,
                      limit_value=got["limit"], off_at=None, off_value=None, practice=practice, open_mark=mark)
            done.append((mark, "on"))
        elif alarm and value < got["limit"]:
            _off(db, alarm, value)
            done.append((mark, "off"))
    return done


def _off(db: Db, alarm: dict, value: float | None) -> None:
    db.run("UPDATE watch_alarm SET off_at = %s, off_value = %s, open_mark = NULL WHERE alarm_no = %s", now(), value, alarm["alarm_no"])


def look(db: Db) -> dict:
    rows = db.all("SELECT w.*, ev.version_label FROM watch_alarm w JOIN engine_version ev ON ev.engine_version_id = w.engine_version_id ORDER BY w.alarm_no DESC LIMIT %s", SHOWN)
    on = {r["open_mark"] for r in db.all("SELECT open_mark FROM watch_alarm WHERE open_mark IS NOT NULL")}
    return {"signals": [{"signal": key, **got, "on": key in on} for key, got in measure(db).items()],
            "alarms": [{"signal": r["signal_key"], "practice": bool(r["practice"]), "version_label": r["version_label"], "limit": r["limit_value"],
                        **{k: r[k] for k in ("on_at", "on_value", "off_at", "off_value")}} for r in rows]}
