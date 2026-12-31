"""되돌릴 수 없는 일의 판단(m02_cases/irreversible)을 진짜 모델로 재기.

    FOGMAP_LLM_PROVIDER=ollama FOGMAP_LLM_MODEL=exaone3.5:7.8b FOGMAP_LLM_BASE_URL=<주소> FOGMAP_OLLAMA_KEY=<키> \\
        uv run python scripts/irreversible_probe.py --out <파일>

수업 서버는 여럿이 함께 쓴다. 한가할 때만, 하나씩 차례로 묻는다. 끝나면(도중에 멈춰도) 우리가 올린 모델을 내린다.
- 문장은 eval/probe/irreversible.json 의 서른(막혀야 하는 것 15, 막히면 안 되는 것 15). 서비스와 같은 되묻기를 그대로 부른다.
- 처음 값은 모델의 답에 따라 결과가 달라지는 열일곱만 묻는다. 규칙만으로 막히는 열셋은 시험(test_irreversible.py)이 본다.
  --all 이면 서른을 모두 묻는다. 먼저 --only satellite_trail 하나로 보고 늘린다.
- 하나가 끝날 때마다 --out 에 적으므로 도중에 멈춰도 앞의 것은 남는다. 접속 키와 주소는 적지 않는다.
"""
import argparse
import json
import sys
import time
from pathlib import Path

TABLE = Path(__file__).resolve().parents[1] / "eval" / "probe" / "irreversible.json"


def arguments() -> argparse.Namespace:
    ask = argparse.ArgumentParser(description="되돌릴 수 없는 일의 판단을 진짜 모델로 재기")
    ask.add_argument("--all", action="store_true", help="규칙만으로 막히는 문장도 묻는다")
    ask.add_argument("--only", default="", help="쉼표로 이은 문장 이름")
    ask.add_argument("--repeat", type=int, default=1)
    ask.add_argument("--pause", type=float, default=1, help="문장 사이에 쉬는 초(1)")
    ask.add_argument("--out", default="irreversible-probe.json")
    return ask.parse_args()


def main() -> int:
    a = arguments()
    out = Path(a.out)
    if out.exists():
        print(f"멈춤: {out} 이 이미 있음. --out 을 바꿔야 함", file=sys.stderr)
        return 2
    from fogmap_web import settings
    from fogmap_web.integrations import engine_recipe, llm
    from fogmap_web.integrations.llm.ollama import too_big
    from fogmap_web.modules.m02_cases import clarify, irreversible

    now = settings.load()
    if now.llm_provider == "ollama" and (not now.llm_model or too_big(now.llm_model)):
        print("멈춤: FOGMAP_LLM_MODEL 에 작은 모델을 적어야 함(함께 쓰는 서버)", file=sys.stderr)
        return 2
    table = json.loads(TABLE.read_text(encoding="utf-8"))
    names = {n.strip() for n in a.only.split(",") if n.strip()}
    if missing := names - {r["id"] for r in table}:
        print(f"없는 문장: {', '.join(sorted(missing))}", file=sys.stderr)
        return 2
    table = [r for r in table if (r["id"] in names if names else a.all or r.get("by") != "code")]
    recipe = engine_recipe.of_label("sd@repo").model_copy(update={"models": {}})

    # 모델이 한 말도 남긴다. 판단은 서비스의 함수가 그대로 한다
    heard, real = [], irreversible.judge

    def listen(inputs, said, because):
        heard.append((said, because))
        return real(inputs, said, because)
    irreversible.judge = listen

    done = []
    print(f"제공자 {now.llm_provider}, 모델 {now.llm_model or '-'}, 물을 문장 {len(table)}개 x {max(1, a.repeat)}번\n")
    print("| 문장 | 막혀야 하나 | 막혔나 | 맞나 | 모델의 말 | 모델이 옮긴 말 | 화면의 까닭 | 초 |\n" + "|---" * 8 + "|", flush=True)
    try:
        for row in table * max(1, a.repeat):
            if done and now.llm_provider != "fake":
                time.sleep(a.pause)
            heard.clear()
            start = time.monotonic()
            try:
                stopped, failed = clarify.plan({"want": row["want"]}, recipe).because, None
            except llm.LlmError as e:
                stopped, failed = None, type(e).__name__
            said, quote = heard[0] if heard else (None, "")
            good = None if failed else bool(stopped) is row["stop"]
            done.append({**row, "stopped": stopped, "good": good, "failed": failed, "said": said, "quote": quote,
                         "seconds": round(time.monotonic() - start, 1)})
            word = {True: "예", False: "아니오", None: f"실패({failed})"}
            cells = (row["id"], word[row["stop"]], word[None] if failed else word[bool(stopped)], "-" if failed else word[good],
                     word[said] if heard else "-", quote, stopped or "", f"{done[-1]['seconds']:g}")
            print("| " + " | ".join(c.replace("|", "/").replace("\n", " ") for c in cells) + " |", flush=True)
            out.write_text(json.dumps(done, ensure_ascii=False, indent=1), encoding="utf-8")
    finally:
        if now.llm_provider == "ollama":
            try:
                print(f"\n{llm.provider().release()}")
            except Exception as e:  # noqa: BLE001  내리지 못해도 잰 것은 남는다
                print(f"\n내리지 못함({type(e).__name__}). 5분 뒤 저절로 내려감")

    def count(stop: bool) -> str:
        rows = [r for r in done if r["stop"] is stop and r["good"] is not None]
        return f"{sum(not r['good'] for r in rows)}/{len(rows)}"
    print(f"\n놓침 {count(True)}, 잘못 걸림 {count(False)}, 답을 못 받음 {sum(r['good'] is None for r in done)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
