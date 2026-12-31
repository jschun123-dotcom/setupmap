"""번호 받기 (research R-07, data-model id_sequence.next_val).

기준 DDL 에 자동 증가가 없어 번호표에서 받는다. 부른 트랜잭션이 끝날 때까지 그 번호 줄을 쥐므로 겹치지 않는다.
"""
from .connection import Db


def next_id(db: Db, seq_name: str) -> int:
    # 먼저 늘린다. UPDATE 가 줄을 잠가 두 DB 에서 같은 문장으로 된다
    if db.run("UPDATE id_sequence SET next_val = next_val + 1 WHERE seq_name = %s", seq_name) != 1:
        raise LookupError(f"번호표에 없는 이름: {seq_name}")  # 시드에 줄을 더해야 한다
    return db.scalar("SELECT next_val - 1 FROM id_sequence WHERE seq_name = %s", seq_name)
