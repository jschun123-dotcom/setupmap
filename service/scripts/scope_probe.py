"""볼 곳 제안(m03_scope/draft.make)을 연습 과제로 시켜 재기 (결정 069의 7).

    FOGMAP_LLM_PROVIDER=ollama FOGMAP_LLM_BASE_URL=<주소> FOGMAP_OLLAMA_KEY=<키> uv run python scripts/scope_probe.py --ideas book_club

수업 서버는 여럿이 함께 쓴다. 한가한 새벽에만 돌리고(사람 12-22), 과제 하나로 먼저 본 뒤 늘린다.
- 작은 모델만 받는다. 10GB 넘는 모델은 거절한다.
- 하나씩 묻고 과제 사이에 쉰다. 끝나면(도중에 멈춰도) 우리가 올린 모델만 내리고, 다른 사람이 쓰면 그대로 둔다.

- 접속 키와 주소는 환경 변수로만 받는다(이름은 .env.example). 화면과 남기는 파일에 적지 않는다.
- 과제는 eval/probe/ideas.json 의 다섯. 이 표는 자리를 채우는지와 주소가 열리는지만 본다. 열리는 것과 맞는 것은 다르다(결정 072).
- 맞는지는 사람이 매긴다. --out 옆에 <이름>-맞음표.csv 를 함께 남기니 '판정' 칸에 맞음·애매·안 맞음을 적고
  --fit <그 파일> 로 세면 된다(모델도 서버도 부르지 않음). 빈칸은 안 매김으로 따로 세고, 모델이 스스로 매기게 하지 않는다.
  이미 있는 맞음표는 덮어쓰지 않는다. 다시 재려면 --out 을 바꾼다.
- 과제와 모델은 차례로 하나씩 돌린다. 함께 돌리면 걸린 시간이 서로 섞이고 여럿이 쓰는 서버에 부담이 된다.
- 한 과제가 끝날 때마다 --out 파일에 적으므로 도중에 멈춰도 앞의 것은 남는다.

표의 칸
    모델 자리     모델이 고르거나 더해서 채운 자리 / 전체 자리
    메운 자리     모델이 정하지 못해 확인해 둔 볼 곳을 그대로 넣은 자리(나눠 물을 때만). 모델의 몫으로 세지 않는다
    확인해 둔 곳  범위안의 볼 곳 가운데 엔진 목록에 있는 곳. 메운 것은 뺀다
    산 주소       모델이 스스로 낸 주소 가운데 실제로 열린 것 / 낸 주소
    모름          막혀 있거나 시간이 모자라 있는지 알 수 없던 주소
    지어낸 이름   모델이 스스로 낸 이름 가운데 주소가 없는 것으로 확인된 것
    검색에 맡김   확인해 둔 곳에 맞는 것이 없다고 모델이 고른 자리(번호로 고를 때만). 조사가 자료원에서 찾는다
    이름만        모델이 주소 없이 이름만 적은 것. 지어냈는지 알 수 없어 따로 센다
"""
import argparse
import csv
import json
import os
import sys
import time
from pathlib import Path

SERVICE = Path(__file__).resolve().parents[1]
IDEAS = SERVICE / "eval" / "probe" / "ideas.json"
MODEL = "exaone3.5:7.8b"
COLUMNS = ("모델", "길", "과제", "모델 자리", "메운 자리", "확인해 둔 곳", "산 주소", "모름", "지어낸 이름", "검색에 맡김", "이름만", "초", "토큰")
MARKS = ("맞음", "애매", "안 맞음")
WRITER = {"model": "모델이 고름", "filled": "우리가 메움", "search": "검색에 맡김"}
SHEET = ("줄", "모델", "길", "과제", "만들고 싶은 것", "자리", "이름", "주소", "볼 것", "까닭", "누가 넣음", "판정", "메모")


def arguments() -> argparse.Namespace:
    ask = argparse.ArgumentParser(description="볼 곳 제안을 연습 과제로 재기")
    ask.add_argument("--models", default="", help=f"쉼표로 이은 모델 이름. 비우면 {MODEL}")
    ask.add_argument("--route", choices=("split", "one", "both"), default="split", help="나눠 묻기, 한 번에 묻기, 둘 다")
    ask.add_argument("--ideas", default="", help="쉼표로 이은 과제 이름. 비우면 다섯 모두")
    ask.add_argument("--repeat", type=int, default=1)
    ask.add_argument("--seconds", type=int, help="새로 묻기를 멈추는 시간. 비우면 서비스와 같은 값")
    ask.add_argument("--parallel", type=int, default=1, help="함께 묻는 수(1)")
    ask.add_argument("--pause", type=float, default=5, help="과제 사이에 쉬는 초(5)")
    ask.add_argument("--fit", default="", help="사람이 채운 맞음표를 세기만 한다")
    ask.add_argument("--out", default="scope-probe.json", help="범위안까지 모두 적는 파일")
    return ask.parse_args()


def one(recipe, slots: list[dict], idea: dict, fetcher) -> dict:
    """과제 하나를 한 번. 서비스와 같은 함수를 부른다."""
    from fogmap_web.integrations import llm
    from fogmap_web.modules.m03_scope import draft, field_places

    numbers = {s["slot_id"] for s in slots}
    field = field_places.matching(idea["inputs"], numbers)
    start = time.monotonic()
    with llm.meter() as used:
        try:
            made, why = draft.make(recipe, idea["inputs"], [], slots, [], field, fetcher=fetcher), None
        except llm.LlmError as e:
            made, why = None, type(e).__name__
    row = {"seconds": round(time.monotonic() - start, 1), "tokens": sum(u.tokens for u in used), "asks": len(used), "failed": why}
    return row if made is None else {**row, **count(made, [*field, *field_places.general(numbers)])}


def count(made, listed: list[dict]) -> dict:
    from fogmap_web.modules.m03_scope.links import same

    ours = {same(p["link_url"]) for p in listed}
    # 메운 자리는 우리가 넣은 것이라 모델의 몫에서 뺀다
    mine = [i for i in made.items if i["included"] and i["slot_id"] not in (*made.filled, *made.searched)]
    checked = made.checked
    return {"slots": len({i["slot_id"] for i in mine}), "filled": len(made.filled), "searched": len(made.searched),
            "filled_slots": made.filled, "searched_slots": made.searched,
            "skipped": len({i["slot_id"] for i in made.items if not i["included"]}),
            "listed": sum(bool(i["link_url"]) and same(i["link_url"]) in ours for i in mine),
            "alive": len(checked.alive), "unsure": len(checked.unsure), "gone": len(checked.gone),
            "gone_urls": checked.gone, "name_only": sum(not i["link_url"] for i in mine) - len(checked.gone), "items": made.items}


def cells(r: dict, slots: int) -> list[str]:
    head = [r["model"], {"split": "나눠", "one": "한 번에"}[r["route"]], r["idea"]]
    if r["failed"]:
        return [*head, f"실패({r['failed']})", *["-"] * 7, f"{r['seconds']:g}", f"{r['tokens']:,}"]
    given = r["alive"] + r["unsure"] + r["gone"]
    return [*head, f"{r['slots']}/{slots}", str(r["filled"]), str(r["listed"]), f"{r['alive']}/{given}", str(r["unsure"]), str(r["gone"]),
            str(r["searched"]), str(r["name_only"]), f"{r['seconds']:g}", f"{r['tokens']:,}"]


def total(rows: list[dict], slots: int) -> list[str]:
    """모델과 길마다의 평균. 실패한 것은 자리 0개로 세고 주소는 합으로 낸다. 빼고 세면 자주 실패하는 모델이 좋아 보인다."""
    def mean(key: str) -> str:
        return f"{sum(r.get(key, 0) for r in rows) / len(rows):.1f}"

    def whole(key: str) -> int:
        return sum(r.get(key, 0) for r in rows)

    given = whole("alive") + whole("unsure") + whole("gone")
    failed = sum(bool(r["failed"]) for r in rows)
    return [f"**{rows[0]['model']}**", {"split": "나눠", "one": "한 번에"}[rows[0]["route"]],
            f"평균({len(rows)}번{f', 실패 {failed}' if failed else ''})", f"{mean('slots')}/{slots}", mean("filled"), mean("listed"),
            f"{whole('alive')}/{given}", str(whole("unsure")), str(whole("gone")), mean("searched"), str(whole("name_only")), mean("seconds"), mean("tokens")]


def sheet_path(out: str) -> Path:
    return Path(out).with_name(Path(out).stem + "-맞음표.csv")


def write_sheet(path: Path, runs: list[dict], ideas: list[dict], names: dict[int, str]) -> None:
    """볼 곳 하나에 한 줄. 판정 칸은 비워 둔다. 열렸는지는 여기 적지 않는다(열림을 맞음으로 읽지 않게)."""
    wants = {i["id"]: i["inputs"]["want"] for i in ideas}
    lines = []
    for r in runs:
        for i in r.get("items", []):
            if i["included"]:
                who = "filled" if i["slot_id"] in r["filled_slots"] else "search" if i["slot_id"] in r["searched_slots"] else "model"
                lines.append((len(lines) + 1, r["model"], r["route"], r["idea"], wants[r["idea"]], names[i["slot_id"]], i["site_name"] or "",
                              i["link_url"] or "", i["look_for"] or "", i["reason"], WRITER[who], "", ""))
    with path.open("w", encoding="utf-8-sig", newline="") as f:  # 엑셀이 한글을 알아보게
        # 모델이 쓴 글이 = + - @ 로 시작하면 엑셀이 식으로 읽는다
        csv.writer(f).writerows([SHEET, *([f"'{c}" if isinstance(c, str) and c[:1] in ("=", "+", "-", "@") else c for c in x] for x in lines)])


def fit(path: Path) -> list[list[str]]:
    """사람이 매긴 것을 모델·길·누가 넣음마다 센다. 아는 세 낱말과 빈칸이 아니면 멈춘다."""
    with path.open(encoding="utf-8-sig", newline="") as f:
        rows = list(csv.DictReader(f))
    if missing := {"모델", "길", "누가 넣음", "판정", "줄"} - set(rows[0] if rows else ()):
        raise ValueError(f"맞음표에 없는 칸: {', '.join(sorted(missing))}")
    if wrong := [r["줄"] for r in rows if r["판정"].strip() not in (*MARKS, "")]:
        raise ValueError(f"판정은 {'·'.join(MARKS)} 이나 빈칸이어야 함. 고칠 줄: {', '.join(wrong[:10])}")
    made = []
    for key in dict.fromkeys((r["모델"], r["길"], r["누가 넣음"]) for r in rows):
        marks = [r["판정"].strip() for r in rows if (r["모델"], r["길"], r["누가 넣음"]) == key]
        marked = sum(bool(m) for m in marks)
        made.append([*key, *(str(marks.count(m)) for m in MARKS), str(len(marks) - marked),
                     f"{marks.count(MARKS[0])}/{marked}" if marked else "아직 안 매김"])
    return made


def let_go(model) -> str:
    """우리가 올린 모델 내리기. 여기서 실패해도 잰 것은 남는다."""
    try:
        return model.release()
    except Exception as e:  # noqa: BLE001
        return f"내리지 못함({type(e).__name__}). 5분 뒤 저절로 내려감"


def main() -> int:
    a = arguments()
    if a.fit:
        try:
            counted = fit(Path(a.fit))
        except (OSError, ValueError) as e:
            print(f"멈춤: {e}", file=sys.stderr)
            return 2
        head = ("모델", "길", "누가 넣음", *MARKS, "안 매김", "맞음/매긴 것")
        print("\n".join("| " + " | ".join(line) + " |" for line in (head, ["---"] * len(head), *counted)))
        return 0
    if sheet_path(a.out).exists():  # 사람이 채운 표를 지우지 않는다
        print(f"멈춤: {sheet_path(a.out)} 이 이미 있음. --out 을 바꿔야 함", file=sys.stderr)
        return 2
    for name, value in (("FOGMAP_LLM_SCOPE_SECONDS", a.seconds), ("FOGMAP_LLM_PARALLEL", a.parallel)):
        if value is not None:
            os.environ[name] = str(value)

    from fogmap_web import settings
    from fogmap_web.integrations import engine_home, engine_recipe, llm
    from fogmap_web.integrations.llm.ollama import too_big
    from fogmap_web.integrations.sources import Fetcher

    now = settings.load()
    real = now.llm_provider != "fake"
    models = [m.strip() for m in a.models.split(",") if m.strip()] or [MODEL if now.llm_provider == "ollama" else now.llm_model or now.llm_provider]
    if refused := [m for m in models if now.llm_provider == "ollama" and too_big(m)]:
        print(f"큰 모델은 부르지 않음(함께 쓰는 서버): {', '.join(refused)}", file=sys.stderr)
        return 2
    ideas = json.loads(IDEAS.read_text(encoding="utf-8"))
    if wanted := {n.strip() for n in a.ideas.split(",") if n.strip()}:
        if missing := wanted - {i["id"] for i in ideas}:
            print(f"없는 과제: {', '.join(sorted(missing))}", file=sys.stderr)
            return 2
        ideas = [i for i in ideas if i["id"] in wanted]
    # 모델은 여기서 정한다. 판이나 단계마다의 설정이 끼어들면 무엇을 쟀는지 알 수 없다
    recipe = engine_recipe.of_label("sd@repo").model_copy(update={"models": {}})
    os.environ["FOGMAP_LLM_TASKS"] = ""
    slots = [{"slot_id": n, "slot_name": name} for n, name in engine_home.newest("places").SLOT.items()]
    fetcher = None
    if real:
        fetcher = Fetcher()
        fetcher.min_interval = 1.0

    print(f"제공자 {now.llm_provider}, 함께 묻는 수 {settings.load().llm_parallel}, 새로 묻기를 멈추는 시간 {settings.load().llm_scope_seconds}초\n")
    print("| " + " | ".join(COLUMNS) + " |\n" + "|---" * len(COLUMNS) + "|", flush=True)
    done, summary = [], []

    def run(model: str) -> None:
        for route in ("one", "split") if a.route == "both" else (a.route,):
            os.environ |= {"FOGMAP_LLM_MODEL": model, "FOGMAP_LLM_SPLIT": "on" if route == "split" else "off"}
            rows = []
            for idea in ideas * max(1, a.repeat):
                if real and (done or rows):
                    time.sleep(a.pause)
                rows.append({"model": model, "route": route, "idea": idea["id"], **one(recipe, slots, idea, fetcher)})
                print("| " + " | ".join(cells(rows[-1], len(slots))) + " |", flush=True)
                Path(a.out).write_text(json.dumps(done + rows, ensure_ascii=False, indent=1), encoding="utf-8")
            done.extend(rows)
            summary.append(total(rows, len(slots)))

    for model in models:
        try:
            run(model)
        finally:
            os.environ["FOGMAP_LLM_MODEL"] = model
            if now.llm_provider == "ollama":
                print(f"\n{model}: {let_go(llm.provider())}\n", flush=True)
    for line in summary:
        print("| " + " | ".join(line) + " |")
    write_sheet(sheet_path(a.out), done, ideas, {s["slot_id"]: s["slot_name"] for s in slots})
    print(f"\n맞는지는 사람이 매김: {sheet_path(a.out)} 의 '판정' 칸을 채운 뒤 --fit 으로 셈")
    return 0


if __name__ == "__main__":
    sys.exit(main())
