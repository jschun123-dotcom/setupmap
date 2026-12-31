"""세 방식(조사 없이 · 확인 필요한 것만 · 전부)의 결과 견주기 (결정 063, #271). DB 는 읽기만 한다.

    uv run python scripts/compare_modes.py dump 11 12 13 > 채점지.json     같은 구상을 방식만 바꿔 돌린 조사 건들
    (사람이 채점지의 verdict 칸을 맞음·틀림·지어냄 가운데 하나로 채움)
    uv run python scripts/compare_modes.py score 채점지.json              견준 표

채점지에는 방식을 항목마다 적지 않는다. 맞은 수와 지어낸 수는 사람이 채운 칸만 세고, 빈 칸은 '아직 안 봄'으로 따로 센다.
시간은 첫 범위안을 고정한 때부터 첫 묶음까지, 토큰은 그 건에서 쓴 전부다. [이것도 확인]이나 볼 곳 추가를 하기 전에 뽑는다.
"""
import json
import sys
from pathlib import Path

VERDICTS = ("맞음", "틀림", "지어냄")
NAMES = {"none": "조사 없이", "needed": "확인 필요한 것만", "all": "전부"}


def case(db, case_id: int) -> dict:
    from fogmap_web.modules.m03_scope import known
    from fogmap_web.modules.m06_ledger import usage

    if db.scalar("SELECT COUNT(*) FROM research_bundle WHERE case_id = %s", case_id) != 1:
        raise SystemExit(f"조사 건 {case_id}: 첫 조사가 끝나고 추가 조사는 하지 않은 건만 견줄 수 있음")
    began = db.scalar("SELECT fixed_at FROM scope_plan WHERE case_id = %s AND version_no = 1", case_id)
    ended = db.scalar("SELECT created_at FROM research_bundle WHERE case_id = %s", case_id)
    picked = db.all("SELECT cand_name, slot_id FROM v_candidate_state WHERE case_id = %s AND decision = 'select' ORDER BY candidate_id", case_id)
    names = {s["slot_id"]: s["slot_name"] for s in db.all("SELECT slot_id, slot_name FROM taxonomy_slot")}
    items = [{"slot": names[p["slot_id"]], "name": p["cand_name"], "note": "", "verdict": ""} for p in picked]
    items += [{"slot": i["slot"], "name": i["name"], "note": i["note"], "verdict": ""}
              for i in known.items(db, case_id) if i["state"] != "opened"]
    spent = usage.of_case(db, case_id)
    return {"case_id": case_id, "mode": known.mode_of(db, case_id), "seconds": round((ended - began).total_seconds()),
            "tokens": spent["tokens"], "cost_usd": None if spent["cost_usd"] is None else float(spent["cost_usd"]), "items": items}


def score(cases: list[dict]) -> str:
    lines = ["| 조사 건 | 방식 | 항목 | 맞음 | 틀림 | 지어냄 | 아직 안 봄 | 시간(초) | 토큰 | 값(달러) |", "|---|---|---|---|---|---|---|---|---|---|"]
    for c in cases:
        said = [i["verdict"].strip() for i in c["items"]]
        if odd := {v for v in said if v and v not in VERDICTS}:
            raise SystemExit(f"조사 건 {c['case_id']}: 모르는 채점 {sorted(odd)}")
        cost = "모름" if c["cost_usd"] is None else c["cost_usd"]
        cells = [c["case_id"], NAMES[c["mode"]], len(said), *(said.count(v) for v in VERDICTS), said.count(""), c["seconds"], c["tokens"], cost]
        lines.append("| " + " | ".join(map(str, cells)) + " |")
    return "\n".join(lines)


def main(argv: list[str]) -> int:
    if len(argv) > 2 and argv[1] == "dump" and all(a.isdigit() for a in argv[2:]):
        from fogmap_web.db import read
        with read() as db:
            print(json.dumps([case(db, int(a)) for a in argv[2:]], ensure_ascii=False, indent=1))
        return 0
    if len(argv) == 3 and argv[1] == "score":
        print(score(json.loads(Path(argv[2]).read_text(encoding="utf-8-sig"))))
        return 0
    print(__doc__, file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    sys.exit(main(sys.argv))
