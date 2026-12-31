"""부품의 두 점수 (M10, FR-068): 관리 점검을 넣은 것과 뺀 것. 0~1.

뺀 점수 = 등급(꼭 필요 1 · 추천 2/3 · 있으면 좋음 1/3)과 마지막 판정의 확신을 고르게 평균. 넣은 점수 = 거기에 관리 점검(0~10)을 더한 평균.
무게를 정한 근거가 아직 없어 모두 같게 둔다. 없는 값은 지어내지 않고 빼며, 관리 점검이 없으면 넣은 점수는 비운다.
"""
from ...db import Db
from ..m11_scan import service as scan

GRADE = {"required": 1.0, "recommended": 2 / 3, "optional": 1 / 3}


def pair(grade: str, confidence: float | None, health: float | None) -> tuple[float | None, float]:
    """(넣은 점수, 뺀 점수)"""
    base = [GRADE[grade], *([] if confidence is None else [confidence])]
    without = sum(base) / len(base)
    return None if health is None else round((sum(base) + health / 10) / (len(base) + 1), 4), round(without, 4)


def refresh(db: Db, setup_id: int) -> None:
    """부품과 검사가 바뀔 때마다 다시 적는다."""
    scans = scan.latest(db, setup_id)
    rows = db.all("SELECT p.candidate_id, p.grade, (SELECT j.confidence FROM judgement j WHERE j.candidate_id = p.candidate_id "
                  "AND j.label = 'use' AND j.judge_kind <> 'judge_model' ORDER BY j.judgement_id DESC LIMIT 1) AS confidence "
                  "FROM setup_part p WHERE p.setup_id = %s", setup_id)
    for r in rows:
        seen = scans.get(r["candidate_id"])
        both = pair(r["grade"], r["confidence"], seen and seen["maint_score"])
        if not db.run("UPDATE part_score SET score_with_health = %s, score_without_health = %s "
                      "WHERE setup_id = %s AND candidate_id = %s", *both, setup_id, r["candidate_id"]):
            db.insert("part_score", setup_id=setup_id, candidate_id=r["candidate_id"], score_with_health=both[0],
                      score_without_health=both[1])


def of_setup(db: Db, setup_id: int) -> dict[int, dict]:
    return {r["candidate_id"]: {"score_with_health": r["score_with_health"], "score_without_health": r["score_without_health"]}
            for r in db.all("SELECT * FROM part_score WHERE setup_id = %s", setup_id)}
