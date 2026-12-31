"""입구별 응답 시간과 판정 호출 실패율 (FR-085·096·022). 응답 시간은 이 프로세스가 뜬 뒤의 것만 센다."""
import threading
import time
from datetime import timedelta

from ...db import Db, now
from ..m05_judging import call_stat
from . import service

MCP_TARGET_S = 0.1  # 카카오 PlayMCP 의 평균 응답 기준(SC-019)
ENTRIES = {"/api/v1/mcp": "mcp", "/api/v1/agent/cases": "agent", "/api/v1": "web"}  # 앞에서부터 먼저 맞는 것


class Timing:
    """요청마다 걸린 시간을 입구별로 더한다. main.py 가 앱을 이것으로 감싼다."""

    _guard = threading.Lock()
    started_at = now()
    seen: dict[str, dict] = {}

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        entry = next((name for root, name in ENTRIES.items() if scope.get("path", "").startswith(root)), None)
        if scope["type"] != "http" or entry is None:
            return await self.app(scope, receive, send)
        status, start = 500, time.perf_counter()

        async def watch(message):
            nonlocal status
            if message["type"] == "http.response.start":
                status = message["status"]
            await send(message)

        try:
            await self.app(scope, receive, watch)
        finally:
            self.add(entry, time.perf_counter() - start, status >= 500)

    @classmethod
    def add(cls, entry: str, seconds: float, failed: bool) -> None:
        with cls._guard:
            row = cls.seen.setdefault(entry, {"count": 0, "failed": 0, "total_s": 0.0, "max_s": 0.0})
            row["count"] += 1
            row["failed"] += failed
            row["total_s"] += seconds
            row["max_s"] = max(row["max_s"], seconds)

    @classmethod
    def summary(cls) -> dict:
        with cls._guard:
            return {name: None if not (r := cls.seen.get(name)) else
                    {"count": r["count"], "failed": r["failed"], "avg_s": round(r["total_s"] / r["count"], 4), "max_s": round(r["max_s"], 4)}
                    for name in ENTRIES.values()}


def metrics(db: Db) -> dict:
    champion = service.champion_id(db, "judge_model")
    calls = db.one("SELECT COALESCE(SUM(attempts), 0) AS attempts, COALESCE(SUM(attempt_failures), 0) AS attempt_failures, "
                   "COALESCE(SUM(request_failures), 0) AS request_failures FROM judge_call_stat "
                   "WHERE engine_version_id = %s AND window_start > %s AND kind <> %s", champion, now() - timedelta(days=1), call_stat.PROBE)
    tally = db.all("SELECT ev.engine_version_id, ev.version_label, COUNT(*) AS cases, SUM(t.questions) AS questions, "
                   "SUM(t.sample_checks) AS sample_checks, SUM(t.confirms) AS confirms, SUM(t.skips) AS skips, "
                   "SUM(t.agent_skips) AS agent_skips, SUM(t.clarifies) AS clarifies FROM v_case_tally t "
                   "JOIN engine_version ev ON ev.engine_version_id = t.engine_version_id "
                   "GROUP BY ev.engine_version_id, ev.version_label ORDER BY ev.engine_version_id DESC")
    return {"response_time": {"since": Timing.started_at, "mcp_target_avg_s": MCP_TARGET_S, "entries": Timing.summary()},
            # 부른 적이 없으면 실패율은 0 이 아니라 자료 없음
            "judge": {"engine_version_id": champion, "hours": 24, **calls,
                      "attempt_failure_rate": round(calls["attempt_failures"] / calls["attempts"], 4) if calls["attempts"] else None},
            "human_tally": tally}
