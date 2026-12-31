"""판정을 마친 뒤 판정 모델에게 한 번 더 묻는 단계 (FR-037, 결정 067). research_loop 이 마치기 바로 앞에 부른다.

판정 모델이 없거나 닿지 않아도 조사는 멈추지 않는다. 그 사실을 적어 화면이 판정 하나로만 봤다고 알린다.
"""
import logging

from ..db import Db
from ..integrations import judge_client
from ..modules.m05_judging import purpose, second
from . import claim

BATCH = 200  # /rank 가 한 번에 받는 수
log = logging.getLogger(__name__)


def step(db: Db, case: dict, scope: dict, inputs: dict, kinds: dict[int, str]) -> claim.Step | None:
    """범위안마다 한 번. 물을 것이 없으면 None."""
    scope_id = scope["scope_id"]
    if second.asked(db, scope_id) or not (listed := second.candidates(db, scope_id)):
        return None
    version_id = db.scalar("SELECT engine_version_id FROM champion WHERE kind = 'judge_model'")
    asked = purpose.lines(inputs)

    def gather() -> tuple[second.State, dict[int, float]]:
        said: dict[int, float] = {}
        try:
            for at in range(0, len(listed), BATCH):
                part = listed[at:at + BATCH]
                order = judge_client.rank(asked, [{"name": c["cand_name"], "kind": kinds.get(c["slot_id"], "method")} for c in part])
                said |= {part[o["index"]]["candidate_id"]: float(o["confidence"]) for o in order}
        except judge_client.JudgeNone:
            return "no_model", {}
        except (judge_client.JudgeDown, RuntimeError, KeyError, TypeError, ValueError) as e:
            log.info("판정 모델 없이 판정 하나로만 봄(%s)", type(e).__name__)
            return "down", {}
        return "done", said

    def write(d: Db, got) -> None:
        second.save(d, case["case_id"], scope_id, got[0], version_id, len(listed), got[1])

    return gather, write
