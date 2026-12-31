"""구상 입력 화면을 연 시각 (M02, SC-001 을 재는 데만 쓴다). 브라우저의 시계라 틀릴 수 있어, 말이 되는 값만 적는다."""
from datetime import datetime, timedelta

from ...db import Db, now
from ...db.connection import utc

LONGEST = timedelta(days=1)  # 이보다 오래 열어 둔 화면은 적는 데 걸린 시간이 아니다 [추론]


def opened(db: Db, case_id: int, at: datetime | None) -> None:
    """없거나 이상한 값이면 적지 않는다. 의뢰는 그대로 된다."""
    if at is not None and now() - LONGEST <= utc(at) <= now() + timedelta(seconds=1):
        db.insert("case_timing", case_id=case_id, form_opened_at=min(utc(at), now()))
