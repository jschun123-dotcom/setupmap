"""조사마다 쓴 언어 모델 토큰과 값 (M06, 결정 064)."""
from ...db import Db, now
from ...integrations.llm import Used

PRACTICE = "fake"  # 가짜 응답이 적는 모델 이름(integrations/llm/fake.py)


def add(db: Db, case_id: int, used: list[Used]) -> None:
    for u in used:
        cost = u.cost
        numbers = (1, u.input, u.cache_read, u.cache_write, u.output)
        names = ("calls", "input_tokens", "cache_read_tokens", "cache_write_tokens", "output_tokens")
        done = db.run(f"UPDATE llm_usage SET {', '.join(f'{n} = {n} + %s' for n in names)}, cost_usd = cost_usd + %s, updated_at = %s "
                      "WHERE case_id = %s AND task = %s AND model = %s", *numbers, cost, now(), case_id, u.task, u.model)
        if not done:
            db.insert("llm_usage", case_id=case_id, task=u.task, model=u.model, cost_usd=cost, updated_at=now(),
                      **dict(zip(names, numbers)))


def told(models: list[str]) -> str:
    """이 조사를 한 언어 모델과 그 한계. 화면(components/ModelNote.tsx)과 같은 뜻이고, 내려받는 안내 글에 넣는다."""
    real, practice = ", ".join(m for m in models if m != PRACTICE), PRACTICE in models
    if real:
        who = f"이 조사는 {real} 모델이 했습니다. " + ("일부는 준비 중인 답입니다. " if practice else "")
    else:
        who = "준비 중인 답입니다. 언어 모델이 아직 붙지 않아 AI가 적은 글은 연습용입니다. " if practice else ""
    return f"{who}AI가 아는 것으로 적은 글은 틀리거나 없는 것을 말할 수 있어 확인 안 함으로 표시합니다. 셋업에는 실제로 열어 본 것만 들어갑니다."


def of_case(db: Db, case_id: int) -> dict:
    """합계와 일마다의 내역. 값을 모르는 모델이 섞이면 합계의 값도 None."""
    rows = db.all("SELECT task, model, calls, input_tokens, cache_read_tokens, cache_write_tokens, output_tokens, cost_usd "
                  "FROM llm_usage WHERE case_id = %s ORDER BY task, model", case_id)
    kinds = ("input_tokens", "cache_read_tokens", "cache_write_tokens", "output_tokens")
    costs = [r["cost_usd"] for r in rows]
    return {"tokens": sum(r[k] for r in rows for k in kinds), "calls": sum(r["calls"] for r in rows),
            "cost_usd": None if None in costs else round(sum(costs), 6), "models": sorted({r["model"] for r in rows}),
            "by_task": rows}
