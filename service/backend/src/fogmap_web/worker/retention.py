"""보관 기간이 지난 구상 원문 익명화 (FR-009·028, data-model §5).

조직 서가와 환경 카드의 만료는 여기서 하지 않는다. 뷰가 읽는 순간에 가린다(v_retention_effective).
"""
import logging

from ..db import Db, tx
from ..modules.m01_accounts import audit
from ..modules.m02_cases import anonymize as cases
from ..modules.m03_scope import anonymize as scope
from ..modules.m04_collect import anonymize as collect
from ..modules.m04_collect import paper_cache
from ..modules.m06_ledger import anonymize as ledger
from ..modules.m07_proof import anonymize as proof
from ..modules.m08_shelf import anonymize as shelf
from ..modules.m09_concepts import anonymize as concepts
from ..modules.m10_setups import anonymize as setups
from ..modules.m13_overlay import shared_map
from ..modules.m17_gates import anonymize as gates
from ..modules.m18_training import service as training

IDLE_SECONDS = 600  # 기간의 단위가 하루라 자주 볼 까닭이 없다
OWNERS = (cases, scope, collect, ledger, proof, shelf, concepts, setups, gates)  # 표마다 지우는 함수는 주인 모듈의 것 하나

# 조사가 도는 중인 건은 끝난 뒤에 지운다. 지금 지우면 이어지는 사건이 원문을 다시 적는다
DUE = ("SELECT r.item_id AS case_id, r.retention_days FROM v_retention_effective r JOIN research_case c ON c.case_id = r.item_id "
       "WHERE r.data_kind = 'idea_text' AND r.expired = TRUE AND c.status NOT IN ('researching','extra_researching') "
       "AND NOT EXISTS (SELECT 1 FROM case_anonymized a WHERE a.case_id = r.item_id)")
log = logging.getLogger("fogmap_web.retention")


def run_once() -> bool:
    """만료된 조사 건 하나를 한 트랜잭션으로 지운다. 한 일이 있으면 참."""
    with tx() as db:
        shared_map.sweep(db)
        paper_cache.sweep(db)
        training.sweep(db)
        row = db.one(DUE + " ORDER BY r.item_id LIMIT 1")
        if row is None:
            return False
        db.one("SELECT case_id FROM research_case WHERE case_id = %s", row["case_id"], lock=True)
        if db.one(DUE + " AND r.item_id = %s", row["case_id"]) is None:
            return True  # 잠그는 사이 다른 작업 프로그램이 끝냈거나 조사가 다시 시작됨
        anonymize(db, row["case_id"], row["retention_days"])
    log.info("조사 건 %s 익명화", row["case_id"])
    return True


def anonymize(db: Db, case_id: int, rule_days: int) -> None:
    said = cases.originals(db, case_id)  # 지우기 전에 먼저 모은다
    for owner in OWNERS:
        owner.anonymize(db, case_id, said)
    cases.mark_done(db, case_id, rule_days)
    audit.record(db, None, "anonymize", "research_case", case_id, after=f"retention_days={rule_days}")
