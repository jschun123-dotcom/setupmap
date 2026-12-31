"""드리프트 관제의 시험용 요청을 고른다 (M18, 이슈 #675). 수업 5일차의 '평소 손님'과 '값이 1.5배인 손님'에 맞는 것.

학습 데이터의 표에서 그때그때 무작위로 고르고, 답은 진짜 판정 모델이 한다. 결과를 보고 고르지 않는다.
    calm     목적 하나에, 그 연구가 실제로 쓴 것 하나와 다른 연구의 것 열아홉. 연구의 것을 통째로 물으면 모델이 자기 기록을 보고
             '쓸모 있음'을 많이 말해 평소인데도 PSI 가 0.3 이 된다(12-29, 0.1.7 로 잼). 이 꼴은 200건씩 스무 번 모두 0.05 아래
    leaning  한 분야의 연구들이 실제로 쓴 것만. 이미 잘 맞는 것만 묻는 사용자가 몰린 모습. 100건씩 다섯 분야 모두 2.0 위
"""
import random
from collections import defaultdict

from ...api.errors import Conflict
from ...db import Db

EACH, CALM, LEANING = 20, 200, 100  # 한 요청의 후보, 한 번에 받을 답(평소, 쏠림). 답이 적으면 평소인데도 우연히 0.1 에 가까워진다
Ask = tuple[str, list[dict]]


def pick(db: Db, kind: str, rnd: random.Random | None = None) -> list[Ask]:
    rnd = rnd or random.SystemRandom()
    table = db.scalar("SELECT MAX(table_no) FROM training_table WHERE state = 'ready'")
    used = defaultdict(list)
    for r in db.all("SELECT study_no, item_name, kind FROM training_table_row WHERE table_no = %s AND label = 1 AND role = 'taught' ORDER BY row_no", table) if table else []:
        used[r["study_no"]].append({"name": r["item_name"], "kind": r["kind"]})
    studies = {s["study_no"]: s for s in db.all("SELECT study_no, purpose, domain FROM training_table_study WHERE table_no = %s AND erased = 0", table)} if table else {}
    order = sorted(used.keys() & studies.keys())
    rnd.shuffle(order)
    asks = (_calm if kind == "calm" else _leaning)(db, table, studies, used, order, rnd) if order else []
    got, need = sum(len(c) for _, c in asks), CALM if kind == "calm" else LEANING
    if not order:
        raise Conflict("학습 데이터의 표가 없어 시험용 요청을 만들 수 없습니다. 데이터 변화 화면에 표가 보이는지 확인해 주세요.")
    if got < need:  # 적게 보내고 된 것처럼 하지 않는다. 답이 적으면 평소인데도 우연히 기준에 가까워진다
        raise Conflict(f"학습 데이터의 표가 모자라 시험용 요청을 보내지 않았습니다. {need}건이 있어야 하는데 {got}건만 만들 수 있습니다. 데이터 변화 화면의 표를 확인해 주세요.")
    return asks


def _calm(db: Db, table: int, studies: dict, used: dict, order: list[int], rnd: random.Random) -> list[Ask]:
    last = db.scalar("SELECT MAX(row_no) FROM training_table_row WHERE table_no = %s", table)
    some = rnd.sample(range(last + 1), min(last + 1, CALM * 4))
    others = [r for r in db.all(f"SELECT study_no, item_name, kind FROM training_table_row WHERE table_no = %s AND role = 'taught' AND row_no IN ({', '.join(['%s'] * len(some))})", table, *some)
              if r["study_no"] in studies]
    out = []
    for study in order[:CALM // EACH]:
        strange = [{"name": r["item_name"], "kind": r["kind"]} for r in others if r["study_no"] != study]
        out.append((studies[study]["purpose"], [rnd.choice(used[study]), *rnd.sample(strange, min(EACH - 1, len(strange)))]))
    return out


def _leaning(db: Db, table: int, studies: dict, used: dict, order: list[int], rnd: random.Random) -> list[Ask]:
    fields = [studies[n]["domain"] for n in order]
    field, out, total = max(sorted(set(fields)), key=fields.count), [], 0
    for study in order:
        if studies[study]["domain"] == field and total < LEANING:
            out.append((studies[study]["purpose"], used[study][:EACH]))
            total += len(out[-1][1])
    return out
