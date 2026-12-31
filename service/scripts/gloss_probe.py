"""영어 이름의 우리말 풀이(m08_shelf/gloss)를 진짜 모델로 재기: 묶음마다 걸린 초, 버린 까닭, 나온 풀이.

    FOGMAP_LLM_PROVIDER=ollama FOGMAP_LLM_MODEL=exaone3.5:7.8b FOGMAP_LLM_BASE_URL=<주소> FOGMAP_OLLAMA_KEY=<키> \\
        uv run python scripts/gloss_probe.py --out <파일>

수업 서버는 여럿이 함께 쓴다. 한가할 때만 돌린다. 스무 이름을 두 묶음으로 두 번만 묻고, 끝나면 우리가 올린 모델을 내린다.
이름은 eval/probe/gloss.json 의 스물(제목 10, 도구와 자료 10). 서비스와 같은 지시문과 규칙을 그대로 쓴다. DB 에는 적지 않는다.
뜻이 맞는지는 사람이 표에서 '맞는 뜻' 칸과 견준다. 접속 키와 주소는 적지 않는다.
"""
import argparse
import json
import sys
import time
from pathlib import Path

TABLE = Path(__file__).resolve().parents[1] / "eval" / "probe" / "gloss.json"
COUNTS = (60, 300)  # 어림할 이름 수: 고르거나 읽은 것, 모두


def main() -> int:
    ask = argparse.ArgumentParser(description="우리말 풀이를 진짜 모델로 재기")
    ask.add_argument("--out", default="gloss-probe.json")
    out = Path(ask.parse_args().out)
    if out.exists():
        print(f"멈춤: {out} 이 이미 있음. --out 을 바꿔야 함", file=sys.stderr)
        return 2
    from fogmap_web import settings
    from fogmap_web.integrations import llm
    from fogmap_web.integrations.llm.ollama import too_big
    from fogmap_web.modules.m08_shelf import gloss, gloss_rules

    now = settings.load()
    if now.llm_provider == "ollama" and (not now.llm_model or too_big(now.llm_model)):
        print("멈춤: FOGMAP_LLM_MODEL 에 작은 모델을 적어야 함(함께 쓰는 서버)", file=sys.stderr)
        return 2
    asks = [{**r, "how": gloss_rules.way(r["name"], r["line"], r["url"]), "hash": r["name"], "tries": 0} for r in json.loads(TABLE.read_text(encoding="utf-8"))]
    kept: dict[str, str] = {}
    gloss._put = lambda rows: bool(kept.update({name: said for name, said, _ in rows})) or True  # 적지 않고 받아만 둔다
    heard: dict[str, str] = {}  # 버린 답도 보려고 규칙에 들어온 그대로 받아 둔다
    real = gloss_rules.fault

    def listen(how, name, line, said):
        why = real(how, name, line, said)
        heard[name] = f"{said} (버림: {why})" if why else said
        return why
    gloss_rules.fault = listen

    seconds, done = [], []
    print(f"제공자 {now.llm_provider}, 모델 {now.llm_model or '-'}, 이름 {len(asks)}개\n\n| 이름 | 나온 풀이 | 맞는 뜻 |\n|---|---|---|")
    try:
        for batch in gloss.batches(asks):
            start = time.monotonic()
            try:
                gloss.make(batch)
            except llm.LlmError as e:
                print(f"멈춤: {type(e).__name__}", file=sys.stderr)
                break
            seconds.append(round(time.monotonic() - start, 1))
            for a in batch:
                done.append({**{k: a[k] for k in ("name", "how", "mean")}, "said": heard.get(a["name"], "답 없음"), "kept": bool(kept.get(a["name"]))})
                print(f"| {a['name']} | {done[-1]['said'].replace('|', '/')} | {a['mean']} |", flush=True)
            out.write_text(json.dumps({"model": now.llm_model, "seconds": seconds, "items": done}, ensure_ascii=False, indent=1), encoding="utf-8")
    finally:
        if now.llm_provider == "ollama":
            try:
                print(f"\n{llm.provider().release()}")
            except Exception as e:  # noqa: BLE001  내리지 못해도 잰 것은 남는다
                print(f"\n내리지 못함({type(e).__name__}). 5분 뒤 저절로 내려감")
    if not seconds:
        return 1
    each = sum(seconds) / len(seconds)
    print(f"\n묶음마다 {', '.join(f'{s:g}' for s in seconds)}초(첫 묶음에는 모델 올리는 시간이 들 수 있음). 쓴 것 {sum(d['kept'] for d in done)}/{len(done)}")
    print("어림: " + ", ".join(f"이름 {n}개에 {each * n / gloss.BATCH:.0f}초" for n in COUNTS))
    return 0


if __name__ == "__main__":
    sys.exit(main())
