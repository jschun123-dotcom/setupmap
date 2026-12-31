"""확인 건너뛰기의 조건 (M03, FR-016·022·080). 웹과 에이전트가 함께 쓴다.

셋이 모두 맞아야 한다: 까닭이 비어 있지 않음, 기준값(scope.skip_confidence)이 정해져 있음, 지금 초안의 숫자 확신도가 기준 이상.
"""
from ...db import Db


def allowed(db: Db, scope_id: int, reason: str | None) -> bool:
    limit = db.scalar("SELECT setting_value FROM service_setting WHERE setting_key = 'scope.skip_confidence'")
    sure = db.scalar("SELECT confidence FROM scope_revision WHERE scope_id = %s ORDER BY revision_no DESC LIMIT 1", scope_id)
    try:
        return bool((reason or "").strip()) and limit is not None and sure is not None and sure >= float(limit)
    except ValueError:
        return False
