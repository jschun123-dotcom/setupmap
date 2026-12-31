"""조사 엔진 새 판의 관문 (M14, data-model §4-2, FR-091·092·093).

순서는 판정 모델과 같다: 어긴 칸이 하나라도 있으면 탈락 → 못 잰 칸이 있으면 보류 → 통과.
견주는 값은 둘이다. baseline = 같은 비용의 일반 AI, base = 채점을 시작할 때의 현행 판.
"""
import json
import math
import statistics
from collections import Counter

from ...db import Db
from ..m01_accounts import settings

PASS, FAIL, NOT_MEASURED, SKIPPED = "pass", "fail", "not_measured", "not_applicable"
EPS = 1e-9
SCORE = ("general_acc", "domain_acc", "process_scores", "usage_cost")
EXTRA = ("asks_per_case", "missed_ask_rate", "redirects_per_case")
UNDERSTANDING_WARN_DROP = 0.05  # 이해 재료의 비율이 이보다 많이 내려가면 경고(결정 111). 판정은 그대로
# t 분포의 양쪽 95%, 자유도 1~30. 과제가 더 많으면 30의 값을 씀(구간이 아주 조금 넓어짐). 앞의 다섯은 eval/debt_metric/count.py 와 같음
T95 = (12.706, 4.303, 3.182, 2.776, 2.571, 2.447, 2.365, 2.306, 2.262, 2.228, 2.201, 2.179, 2.160, 2.145, 2.131,
       2.120, 2.110, 2.101, 2.093, 2.086, 2.080, 2.074, 2.069, 2.064, 2.060, 2.056, 2.052, 2.048, 2.045, 2.042)


def count_domains(expected: list[str], rows: list[dict]) -> tuple[int, int]:
    """(값이 다 있는 도메인 수, 고정 목록의 수). 이름이 목록과 하나라도 다르면(빠짐·더 있음·겹침) 다 잰 것이 될 수 없다."""
    names = Counter(r["domain"] for r in rows)
    full = {r["domain"] for r in rows if None not in (r["acc"], r["baseline_acc"], r["base_acc"])} & set(expected)
    total = len(expected)
    if names != Counter(expected):
        return max(min(len(full), total - 1), 0), total
    return len(full), total


def _ratio(value: object) -> bool:
    return type(value) in (int, float) and 0 <= value <= 1


def understanding(tasks: object) -> dict | None:
    """과제마다의 비율에서 {new, base, diff: {mean, lo, hi}}. 차이는 같은 과제끼리 뺀 것(새 판 - 앞 판), 구간은 t 분포의 95%.

    숫자가 빠지거나 범위를 벗어나거나, 과제가 겹치거나 둘보다 적으면(구간을 셀 수 없음) None = 못 잼.
    """
    if not isinstance(tasks, list) or len(tasks) < 2 or not all(isinstance(t, dict) and _ratio(t.get("new")) and _ratio(t.get("base")) for t in tasks):
        return None
    if len({t.get("task") for t in tasks}) < len(tasks):
        return None
    diffs = [t["new"] - t["base"] for t in tasks]
    mean = statistics.fmean(diffs)
    half = T95[min(len(diffs) - 1, len(T95)) - 1] * statistics.stdev(diffs) / math.sqrt(len(diffs))
    return {"new": statistics.fmean(t["new"] for t in tasks), "base": statistics.fmean(t["base"] for t in tasks),
            "diff": {"mean": mean, "lo": mean - half, "hi": mean + half}}


def understanding_cell(found: dict | None) -> str:
    """구간이 0 아래에만 있을 때만 탈락. 가릴 수 없으면 통과(결정 111)"""
    return NOT_MEASURED if found is None else FAIL if found["diff"]["hi"] < -EPS else PASS


def _warning(found: dict | None) -> str:
    """탈락은 아니지만 많이 내려간 것. 없으면 빈 글"""
    if understanding_cell(found) != PASS or found["diff"]["mean"] >= -UNDERSTANDING_WARN_DROP - EPS:
        return ""
    d = {k: f"{100 * v:+.1f}" for k, v in found["diff"].items()}
    return f"{LABEL['understanding']}: 경고, 앞 판보다 {d['mean']}%포인트(95% 구간 {d['lo']}~{d['hi']}, 가릴 수 없음)"


def cells(score: dict | None, extra: dict | None, min_gain: float | None, missed_max: float | None) -> dict[str, str]:
    """scorecard 와 scorecard_extra 의 칸마다의 판정. 이해 재료의 비율은 result 가 더한다. 화면의 채점표도 이것을 보인다."""
    s, x = score or {}, extra or {}

    def better(name: str) -> str:
        new, refs = s.get(name), [x.get(f"baseline_{name}"), x.get(f"base_{name}")]
        if new is None:
            return NOT_MEASURED
        if any(r is not None and (new <= r + EPS or (min_gain is not None and new - r < min_gain - EPS)) for r in refs):
            return FAIL
        return NOT_MEASURED if None in refs or min_gain is None or not s.get("baseline_compared") else PASS

    def at_most(new, limit) -> str:
        if new is None or limit is None:
            return NOT_MEASURED
        return PASS if new <= limit + EPS else FAIL

    domains = json.loads(x.get("domain_json") or "[]")
    lower = any(d["acc"] is not None and any(d[r] is not None and d["acc"] < d[r] - EPS for r in ("baseline_acc", "base_acc"))
                for d in domains)
    total = s.get("domains_total") or 0
    return {
        "general_acc": better("general_acc"), "domain_acc": better("domain_acc"),
        "domains": FAIL if lower else PASS if total and s["domains_measured"] == total else NOT_MEASURED,
        "process_scores": PASS if s.get("process_scores") else NOT_MEASURED,
        "usage_cost": at_most(s.get("usage_cost"), x.get("base_cost")),
        "asks_per_case": at_most(x.get("asks_per_case"), x.get("base_asks_per_case")),  # 같아도 통과(결정 090)
        "redirects_per_case": at_most(x.get("redirects_per_case"), x.get("base_redirects_per_case")),
        "missed_ask_rate": at_most(x.get("missed_ask_rate"), missed_max),
    }


def result(db: Db, version_id: int) -> dict | None:
    """저장한 채점표를 읽어 칸마다 판정을 붙인다. 채점표가 없으면 None."""
    score = db.one("SELECT * FROM scorecard WHERE engine_version_id = %s", version_id)
    if score is None:
        return None
    extra = db.one("SELECT * FROM scorecard_extra WHERE engine_version_id = %s", version_id)
    found = cells(score, extra, settings.number(db, "gate.engine.min_gain"), settings.number(db, "gate.engine.missed_ask_max"))
    # 건너뛰는 것은 0042 가 처음 돌 때 표시해 둔 옛 기록(NULL)뿐이다. 줄이 없으면 그 뒤에 옛 코드가 비율 없이 채점한 것이라 못 잰 것이다
    kept = db.one("SELECT tasks_json FROM scorecard_understanding WHERE engine_version_id = %s", version_id)
    before = kept is not None and kept["tasks_json"] is None
    ratio = understanding(json.loads(kept["tasks_json"])) if kept and not before else None
    found["understanding"] = SKIPPED if before else understanding_cell(ratio)
    warning = _warning(ratio)
    names = {FAIL: "기준에 못 미침", NOT_MEASURED: "못 잼"}
    return {"cells": found, "reasons": [f"{LABEL[c]}: {names[r]}" for c, r in found.items() if r in names] + ([warning] if warning else []),
            "warning": warning,
            "scorecard": {**{k: score[k] for k in (*SCORE, "domains_measured", "domains_total", "scored_at")},
                          "baseline_compared": bool(score["baseline_compared"]), **{k: (extra or {}).get(k) for k in EXTRA},
                          "domains": json.loads((extra or {}).get("domain_json") or "[]"), "understanding": ratio}}


def ratio_missing(db: Db, version_id: int) -> bool:
    """이해 재료의 비율을 못 쟀는가. 섞여 도는 동안 옛 코드가 통과로 적은 판을 승격 직전에 거른다. 나머지 칸은 뷰가 본다."""
    found = result(db, version_id)
    return found is not None and found["cells"]["understanding"] == NOT_MEASURED


LABEL = {"general_acc": "범용 정답률", "domain_acc": "고유 정답률", "domains": "도메인마다 낮지 않음", "process_scores": "과정 여섯 칸",
         "usage_cost": "쓴 양", "asks_per_case": "조사당 사람에게 물은 횟수", "redirects_per_case": "사람이 다시 시킨 횟수",
         "missed_ask_rate": "물어야 했는데 묻지 않은 실수", "understanding": "이해 재료의 비율"}


def save(db: Db, version_id: int, body: dict, expected_domains: list[str], scored_at) -> str:
    """채점표를 남기고 판정(passed·failed·held)을 돌려준다."""
    measured, total = count_domains(expected_domains, body["domains"])
    for table in ("scorecard_understanding", "scorecard_extra", "scorecard"):  # 보류한 판을 다시 잰 때
        db.run(f"DELETE FROM {table} WHERE engine_version_id = %s", version_id)
    baseline, base = body["baseline"], body["base"]
    db.insert("scorecard", engine_version_id=version_id, **{k: body.get(k) for k in SCORE}, domains_measured=measured,
              domains_total=total, baseline_compared=body["baseline_compared"], scored_at=scored_at)
    db.insert("scorecard_extra", engine_version_id=version_id, **{k: body.get(k) for k in EXTRA},
              baseline_general_acc=baseline["general_acc"], baseline_domain_acc=baseline["domain_acc"], baseline_cost=baseline["usage_cost"],
              base_general_acc=base["general_acc"], base_domain_acc=base["domain_acc"], base_cost=base["usage_cost"],
              base_asks_per_case=base["asks_per_case"], base_redirects_per_case=base["redirects_per_case"],
              domain_json=json.dumps(body["domains"], ensure_ascii=False))
    # 보고에 비율이 없으면 빈 목록(못 잼). NULL 은 옛 기록의 표시라 여기서 쓰지 않는다
    db.insert("scorecard_understanding", engine_version_id=version_id, tasks_json=json.dumps(body.get("understanding") or [], ensure_ascii=False))
    found = set(result(db, version_id)["cells"].values())
    if FAIL in found:
        return "failed"
    # 뷰도 함께 본다. 화면과 승격 직전 재판정이 읽는 자리가 뷰이기 때문이다
    held = db.scalar("SELECT hold_reason FROM v_gate_g8_live WHERE engine_version_id = %s", version_id)
    return "held" if NOT_MEASURED in found or held else "passed"
