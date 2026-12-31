"""두 판정 견주기 (M05, FR-037, 결정 043·067): 언어 모델이 판정한 후보를 판정 모델에게도 묻고, 엇갈린 것을 따로 보인다.

판정 모델은 이름만 보고 0~1 의 확신을 준다. 뚜렷할 때만 판정으로 남기고, 어중간하면 의견이 없는 것으로 둔다.
"""
from typing import Literal

from ...db import Db, now
from ..m08_shelf import read as shelf
from . import record

State = Literal["done", "no_model", "down"]
SURE = 0.8  # 이 이상이면 쓸모 있음, 1 - SURE 이하면 무관. 근거 자료 없는 시작값 [추론]


def verdict(confidence: float) -> tuple[record.Label, float] | None:
    """(라벨, 그 라벨의 확신)."""
    if confidence >= SURE:
        return "use", confidence
    if confidence <= round(1 - SURE, 4):
        return "irrelevant", 1 - confidence
    return None


def asked(db: Db, scope_id: int) -> bool:
    return db.scalar("SELECT COUNT(*) FROM second_opinion WHERE scope_id = %s", scope_id) > 0


def candidates(db: Db, scope_id: int) -> list[dict]:
    """이 범위안에서 언어 모델이 판정한 후보."""
    return db.all("SELECT c.candidate_id, c.slot_id, c.cand_name FROM candidate c WHERE c.first_scope_id = %s AND EXISTS "
                  "(SELECT 1 FROM judgement j WHERE j.candidate_id = c.candidate_id AND j.judge_kind = 'llm') "
                  "ORDER BY c.candidate_id", scope_id)


def save(db: Db, case_id: int, scope_id: int, state: State, version_id: int | None, count: int,
         said: dict[int, float]) -> None:
    """said: 후보 → 판정 모델의 확신. 물은 사실은 답이 없어도 남긴다."""
    clear = {n: v for n, c in said.items() if (v := verdict(c))}
    for n, (label, confidence) in clear.items():
        record.add(db, n, "judge_model", label, confidence, version_id)
    db.insert("second_opinion", scope_id=scope_id, case_id=case_id, state=state, engine_version_id=version_id,
              asked_count=count, said_count=len(clear), asked_at=now())


def answer_rates(db: Db) -> list[dict]:
    """판정 모델의 판마다 뚜렷한 답과 '쓸모 있음'의 비율 (결정 121). 사람이 보기만 하고, 저절로 하는 일은 없다.

    답을 받은 조사(done)만 센다. 닿지 않은 조사도 물은 수가 적혀 있어, 함께 세면 장애가 답의 변화로 보인다.
    """
    asked_of = {r["n"]: r for r in db.all(
        "SELECT engine_version_id AS n, COUNT(*) AS scopes, SUM(asked_count) AS asked, SUM(said_count) AS said "
        "FROM second_opinion WHERE state = 'done' GROUP BY engine_version_id")}
    use_of = {r["n"]: r["used"] for r in db.all(
        "SELECT o.engine_version_id AS n, COUNT(*) AS used FROM second_opinion o "
        "JOIN candidate c ON c.first_scope_id = o.scope_id "
        "JOIN judgement j ON j.candidate_id = c.candidate_id AND j.engine_version_id = o.engine_version_id "
        "WHERE o.state = 'done' AND j.judge_kind = 'judge_model' AND j.label = 'use' GROUP BY o.engine_version_id")}
    rows = []
    for v in db.all("SELECT engine_version_id, version_label FROM engine_version WHERE kind = 'judge_model' "
                    "ORDER BY created_at DESC, engine_version_id DESC"):
        n = v["engine_version_id"]
        got = asked_of.get(n) or {"scopes": 0, "asked": 0, "said": 0}
        asked, said, use = int(got["asked"]), int(got["said"]), int(use_of.get(n, 0))
        rows.append({**v, "scopes": int(got["scopes"]), "asked": asked, "said": said, "use": use,
                     # 물은 것이 없으면 비율은 0 이 아니라 값 없음
                     "said_rate": round(said / asked, 4) if asked else None,
                     "use_rate": round(use / asked, 4) if asked else None})
    return rows


def split(db: Db, case_id: int) -> dict:
    """엇갈린 후보들과, 마지막으로 판정 모델에게 물은 결과."""
    last = db.one("SELECT state, asked_count, said_count FROM second_opinion WHERE case_id = %s ORDER BY scope_id DESC LIMIT 1", case_id)
    answers = {r["candidate_id"]: r["label"] for r in db.all(
        "SELECT j.candidate_id, j.label FROM judgement j JOIN candidate c ON c.candidate_id = j.candidate_id "
        "WHERE c.case_id = %s AND j.judge_kind = 'human' ORDER BY j.judgement_id", case_id)}
    return {"state": last["state"] if last else "not_asked", "asked": last["asked_count"] if last else 0,
            "said": last["said_count"] if last else 0,
            "items": [{"candidate_id": i["candidate_id"], "name": i["name"], "slot": i["slot"], "conflict": i["conflict"],
                       "reason": i.get("reason"), "answer": answers.get(i["candidate_id"])}
                      for i in shelf.items(db, case_id) if i["conflict"]]}
