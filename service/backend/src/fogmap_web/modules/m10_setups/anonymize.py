"""갱신 제안, 조각, 안내 글의 까닭과 첫 작업 예제 지우기 (M10, data-model §5). 만료 작업만 부른다.

조각(setup_fragment)의 까닭은 고름 사건의 까닭을 옮긴 것이라 함께 본다. 다음 셋업이 다시 쓰므로 원문이 있을 때만 지운다.
"""
from ...db import Db
from ...redact import MARK, Originals
from . import blobs, example


def anonymize(db: Db, case_id: int, said: Originals) -> None:
    db.run("UPDATE update_proposal SET reason = %s WHERE setup_id IN (SELECT setup_id FROM setup_version WHERE case_id = %s)",
           MARK, case_id)
    for f in db.all("SELECT f.fragment_id, f.reason FROM setup_fragment f JOIN candidate c ON c.candidate_id = f.candidate_id "
                    "WHERE c.case_id = %s", case_id):
        db.run("UPDATE setup_fragment SET reason = %s WHERE fragment_id = %s", said.name(f["reason"]), f["fragment_id"])
    for v in db.all("SELECT blueprint_ref FROM setup_version WHERE case_id = %s AND blueprint_ref IS NOT NULL", case_id):
        # 안내 글과 고른 이유 문서에는 조사 건 번호와 판이 있어 다른 셋업과 나눠 쓰지 않는다
        seen = blobs.fields(blobs.get(db, v["blueprint_ref"]))
        for name in ("readme_ref", "reasons_ref"):
            blobs.drop(db, seen.get(name))
    example.drop(db, case_id)
