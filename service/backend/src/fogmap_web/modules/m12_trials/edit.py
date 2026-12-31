"""체험 중에 부품을 빼고 더하기 (M12, FR-065). 부품을 고치는 것은 셋업 고치기(m10_setups/compose.edit)와 같은 길이다.

고친 부품이 모두 검사를 통과한 뒤에만 체험에 반영한다. 그 전에는 앞의 체험이 그대로 돈다. 무엇으로 띄웠는지는 Job 이름에 든
꾸러미 표시로 알고, 다르면 worker 가 지우고 같은 체험 번호로 다시 띄운다. 만료 시각은 늘어나지 않는다.
"""
from ...db import Db
from ..m10_setups import bundle, example
from ..m11_scan import service as scan


def changed(db: Db, trial: dict) -> bool:
    if scan.closed(db, trial["setup_id"]):
        return False
    wanted = bundle.wanted(db, trial["setup_id"])
    return bool(wanted) and example.mark(wanted) != mark_of(trial["job_name"])


def mark_of(job_name: str) -> str:
    """fogmap-trial-<번호>-<꾸러미 표시>-<난수>"""
    return job_name.split("-")[3]


def relaunch(db: Db, trial_id: int, old_job: str) -> None:
    """앞의 Job 이 다 지워진 뒤에 부른다."""
    db.run("UPDATE trial_run_detail SET job_name = NULL WHERE trial_id = %s AND job_name = %s", trial_id, old_job)
