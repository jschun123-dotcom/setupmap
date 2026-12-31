"""python -m fogmap check|count|sample 기록.jsonl

끝 코드: 0 문제 없음, 1 기록에 문제 있음(count는 세지 않음), 2 파일을 열 수 없음(한 줄 안내)"""

import argparse
import json
import os
import random
import sys
from collections import Counter

from .check import check_file
from .count import RecordError, count_file, dropped_now, report
from .record import load


def sample_dropped(path, n=10, seed=None, stage=None):
    """지금 버림 상태인 항목(되살린 뒤 다시 버린 것 포함)에서 무작위 n개."""
    events = [ev for _, ev, _ in load(path) if ev]
    names = {ev["item"]: ev.get("name") for ev in events if ev.get("step") in ("collect", "rescue") and ev.get("name")}
    pool = dropped_now(events, stage)
    pick = random.Random(seed).sample(pool, min(n, len(pool)))
    return [{"item": i, "name": names.get(i), "stage": st, "reason": why} for i, st, why in sorted(pick)]


def main(argv=None):
    ap = argparse.ArgumentParser(prog="python -m fogmap", description="조사 기록 검사와 세기")
    sub = ap.add_subparsers(dest="cmd", required=True)
    for name, h in (("check", "기록 검사"), ("count", "흐름과 세 숫자"), ("sample", "버린 쪽 무작위 표본")):
        p = sub.add_parser(name, help=h)
        p.add_argument("path")
        if name == "count":
            p.add_argument("--json", action="store_true", help="JSON으로 출력")
        if name == "sample":
            p.add_argument("--n", type=int, default=10)
            p.add_argument("--seed", type=int)
            p.add_argument("--stage", type=int)
    a = ap.parse_args(argv)
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8")
    if not os.path.isfile(a.path):
        what = "파일이 아니라 폴더" if os.path.isdir(a.path) else "없는 파일"
        print(f"기록 파일을 열 수 없음: {a.path} ({what}). 경로를 확인하세요", file=sys.stderr)
        return 2
    try:
        return _run(a)
    except OSError as e:
        print(f"기록 파일을 열 수 없음: {a.path} ({e.strerror}). 경로를 확인하세요", file=sys.stderr)
        return 2


def _run(a):
    if a.cmd == "check":
        relaxed, warnings = [], []
        problems = check_file(a.path, relaxed, warnings)
        for p in problems[:50]:
            print(p)
        if len(problems) > 50:
            print(f"… 그 밖 {len(problems) - 50}개")
        for code, n in sorted(Counter(p.code for p in relaxed).items()):
            print(f"다른 도구 기록이라 봐준 것: {code} {n}개")
        for code, n in sorted(Counter(p.code for p in warnings).items()):
            print(f"경고(규칙이 생기기 전 기록이라 문제로 세지 않음): {code} {n}개")
        print(f"검사 끝: 문제 {len(problems)}개")
        return 1 if problems else 0
    if a.cmd == "count":
        try:
            c = count_file(a.path)
        except RecordError as e:
            print(e)
            return 1
        print(json.dumps(c, ensure_ascii=False, indent=1) if a.json else report(c))
        return 0
    for row in sample_dropped(a.path, a.n, a.seed, a.stage):
        print(json.dumps(row, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
