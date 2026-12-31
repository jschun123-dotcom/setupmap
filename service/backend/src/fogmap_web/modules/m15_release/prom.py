"""기계가 읽는 /metrics (M15, 이슈 #675). 수업 5일차와 같은 두 층: 빠르고 안 죽는가, 답이 평소와 비슷한가.

Prometheus 의 글자 꼴(https://prometheus.io/docs/instrumenting/exposition_formats/). 새로 재는 것은 없고 metrics.py, drift.py, watch.py 의 값을 옮긴다.
사람 이름, 글, 주소, 조사 번호는 넣지 않는다. 값을 모르면 0 을 적지 않고 줄을 뺀다.
"""
from ...db import Db
from ..m05_judging import drift
from . import service, watch
from .metrics import Timing, metrics

TYPE = "text/plain; version=0.0.4; charset=utf-8"


def text(db: Db | None) -> str:
    """db 가 없으면(닿지 않음) 이 프로세스가 아는 첫 층만"""
    out: list[str] = []

    def put(name: str, kind: str, about: str, rows: list[tuple[dict, float | None]]) -> None:
        known = [(tags, value) for tags, value in rows if value is not None]
        if known:
            out.extend([f"# HELP {name} {about}", f"# TYPE {name} {kind}"])
            out.extend(f"{name}{_tags(tags)} {value}" for tags, value in known)

    entries = {k: v for k, v in Timing.summary().items() if v}
    put("fogmap_requests_total", "counter", "1층 시스템: 뜬 뒤 받은 요청", [({"entry": k}, v["count"]) for k, v in entries.items()])
    put("fogmap_request_errors_total", "counter", "1층 시스템: 그 가운데 서버의 오류", [({"entry": k}, v["failed"]) for k, v in entries.items()])
    put("fogmap_response_seconds_avg", "gauge", "1층 시스템: 뜬 뒤 평균 응답 시간", [({"entry": k}, v["avg_s"]) for k, v in entries.items()])
    put("fogmap_database_up", "gauge", "1층 시스템: DB 에 닿나", [({}, int(db is not None))])
    if db is None:
        return "\n".join(out) + "\n"
    judge, got = metrics(db)["judge"], drift.look(db)
    model = {"model": got["version_label"]} if got["version_label"] else None
    if model:
        put("fogmap_judge_attempts_24h", "gauge", "1층 시스템: 판정 모델을 부른 수(24시간)", [(model, judge["attempts"])])
        put("fogmap_judge_attempt_failures_24h", "gauge", "1층 시스템: 그 가운데 실패(24시간)", [(model, judge["attempt_failures"])])
        put("fogmap_judge_answers_7d", "gauge", "2층 모델: 답의 수(7일)",
            [({**model, "answer": a}, n) for a, n in drift.recent_counts(db, service.champion_id(db, "judge_model")).items() if got["answers"]])
        put("fogmap_judge_drift_psi", "gauge", "2층 모델: 학습 때와 요즘 답의 차이(PSI). 답이 모자라면 줄이 없음", [(model, got["psi"])])
    put("fogmap_alarm", "gauge", "켜진 경보 1, 꺼짐 0. 잴 수 없는 신호는 줄이 없음",
        [({"signal": s["signal"]}, int(s["on"]) if s["on"] or s["value"] is not None else None) for s in watch.look(db)["signals"]])
    return "\n".join(out) + "\n"


def _tags(tags: dict) -> str:
    said = ",".join('{}="{}"'.format(k, str(v).replace("\\", r"\\").replace('"', r'\"').replace("\n", r"\n")) for k, v in tags.items())
    return f"{{{said}}}" if said else ""
