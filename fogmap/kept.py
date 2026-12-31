"""과제 여럿의 견줌 파일을 묶어 "도구별 남긴 것" 표 하나(마크다운)로(이슈 #101).

    python -m fogmap.kept 견줌.json [견줌2.json ...] [--base 폴더 ...]

- 줄은 도구(견줌 파일의 group, 없으면 name), 칸은 있음·일부·없음과 과제마다의 수(견줌 파일을 준 차례), 과제가 둘 이상이면 합
- 수는 fogmap.compare가 조사 기록에서 센 것 그대로. 여기서 따로 세지 않음
- "-": 그 과제에 그 도구의 견줌이 없음. "?": 실행 기록이 없거나(폴더 없음) 기록에 수가 없음. 합에 들지 않음
"""

import argparse
import json
import sys

from .compare import CompareError, load_tool
from .convert import ConvertError

# 표의 칸: (머리, 있음을 정하는 수, 보이는 수들)
COLUMNS = (("검색어", "queries", ("queries",)), ("모은 후보", "candidates", ("candidates",)), ("버린 것과 이유", "drop_reasons", ("drop_reasons",)),
           ("연 곳(시도 / 성공)", "opened_ok", ("opened", "opened_ok")), ("고른 것과 이유", "pick_reasons", ("pick_reasons",)),
           ("고르지 않은 것과 이유", "not_picked", ("not_picked",)), ("이유 없이 남은 후보", None, ("undecided",)))


def collect(specs, bases):
    """{도구: [과제마다 수(dict), 없음(None), 실행 기록 없음({})]}"""
    out = {}
    for n, spec in enumerate(specs):
        for t in spec.get("tools") or []:
            node, _ = load_tool(t, bases)
            row = out.setdefault(node["group"], [None] * len(specs))
            if row[n] is not None:
                raise CompareError(f"{spec.get('title')}: 같은 줄({node['group']})에 들 도구가 둘")
            row[n] = {} if node["missing"] else node["numbers"]
    return out


def _numbers(row, key):
    shown = ["-" if r is None else "?" if r.get(key) is None else str(r[key]) for r in row]
    known = [r[key] for r in row if r and r.get(key) is not None]
    return " · ".join(shown) + (f" = {sum(known)}" if len(row) > 1 and known else "")


def _word(row, key):
    has = [bool(r[key]) for r in row if r]
    if key == "opened_ok" and not any(has) and any(r["opened"] for r in row if r):
        return "시도만 있음"
    return "실행 기록 없음" if not has else "있음" if all(has) else "일부" if any(has) else "없음"


def process(numbers):
    """도구 하나의 과정 여섯 칸: {"words": {칸: 있음·시도만 있음·없음}, "have": "있음"인 칸 수, "of": 칸 수}. 이 표와 채점표가 같은 판정을 쓰게 여기서만 셈."""
    words = {head: _word([numbers], has) for head, has, _ in COLUMNS if has}
    return {"words": words, "have": sum(w == "있음" for w in words.values()), "of": len(words)}


def table(rows):
    out = ["| 도구 | " + " | ".join(h for h, _, _ in COLUMNS) + " |", "|---" * (len(COLUMNS) + 1) + "|"]
    for name, row in rows.items():
        cells = []
        for _, has, keys in COLUMNS:
            text = "<br>/ ".join(_numbers(row, k) for k in keys)
            cells.append(f"{_word(row, has)}<br>{text}" if has else text)
        out.append(f"| {name} | " + " | ".join(cells) + " |")
    return "\n".join(out)


def main(argv=None):
    ap = argparse.ArgumentParser(prog="python -m fogmap.kept", description="과제 여럿을 묶은 도구별 남긴 것 표(마크다운)")
    ap.add_argument("specs", nargs="+", help="견줌 파일(JSON). 준 차례대로 수를 적음")
    ap.add_argument("--base", action="append", help="경로를 찾을 폴더(여러 번, 먼저 준 곳부터)")
    a = ap.parse_args(argv)
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8")
    try:
        specs = []
        for p in a.specs:
            with open(p, encoding="utf-8") as f:
                specs.append(json.load(f))
        print(table(collect(specs, a.base or ["."])))
    except (CompareError, ConvertError, OSError, json.JSONDecodeError) as e:
        print(e, file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
