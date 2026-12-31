import argparse
import os
import sys

from ..record import dump
from ..view import SameFileError, refuse_overwrite
from . import ConvertError, claude, codex, opened_in, scout, searches_in, skills

KINDS = {"codex": codex.convert, "claude": claude.convert, "scholar": skills.scholar, "deep-research": skills.deep_research,
         "recursive-research": skills.recursive_research, "scout": scout.convert}


def convert(kind, folder, run=None, tool=None, at=None):
    """실행 폴더 하나 → 사건 목록. 검사에 걸리면 ConvertError."""
    if not os.path.isdir(folder):
        raise ConvertError(f"폴더가 없음: {folder}")
    parts = os.path.abspath(folder).replace("\\", "/").split("/")
    return KINDS[kind](folder, run or "-".join(parts[-2:]), tool, at)


def main(argv=None):
    ap = argparse.ArgumentParser(prog="python -m fogmap.convert", description="다른 조사 도구의 실행 기록 → 조사 기록")
    ap.add_argument("kind", choices=KINDS)
    ap.add_argument("folder", help="실행 폴더(읽기만)")
    ap.add_argument("out", help="나갈 기록(.jsonl)")
    ap.add_argument("--run", help="조사 이름(없으면 과제-실행 폴더 이름)")
    ap.add_argument("--tool", help="도구 이름과 판(없으면 실행 정보에서)")
    ap.add_argument("--at", help="날짜(실행 정보에 없을 때)")
    a = ap.parse_args(argv)
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8")
    try:
        refuse_overwrite([a.out], [a.folder])
        events = convert(a.kind, a.folder, a.run, a.tool, a.at)
    except (ConvertError, SameFileError) as e:
        print(f"옮기지 못함: {e}", file=sys.stderr)
        return 1
    os.makedirs(os.path.dirname(os.path.abspath(a.out)), exist_ok=True)
    dump(events, a.out)
    print(f"{a.out}: 사건 {len(events)}개, 검색 {searches_in(events)}, 서로 다른 연 주소 {len(opened_in(events))} (원본에서 센 수와 같음)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
