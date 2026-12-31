"""MCP 조사 엔진이 부르는 유일한 fogmap 명령: 경로 인자를 작업 폴더 안으로 강제한 뒤 기록 명령을 부른다.

    python -m fogmap.jobcmd next|add|check|count|sample|directive|history 인자…

엔진(fogmap.mcp_jobs)은 작업마다의 격리 폴더에서 돌고 Bash는 이 명령만 허용된다. 허용 규칙은 명령 앞부분만 보므로
`python -m fogmap check ../../eval/…`처럼 경로 인자로 폴더 밖 파일(평가 기록 등)을 읽을 수 있었다(PR #210 검토 3/3 지적 1).
그래서 경로로 보이는 인자(절대 경로, 경로 구분자, 있는 파일·폴더, 기록 파일 확장자, ~로 시작, --옵션=값의 값)가
작업 폴더(환경 변수 FOGMAP_JOB_DIR) 밖으로 풀리면 아무것도 부르지 않고 끝 코드 2로 멈춘다.

끝 코드: 부른 명령의 끝 코드, 2 거부(작업 폴더 없음·모르는 명령·밖 경로).
"""

import os
import sys

COMMANDS = {"next": ("fogmap.steps", "next"), "add": ("fogmap.steps", "add"), "check": ("fogmap", "check"), "count": ("fogmap", "count"), "sample": ("fogmap", "sample"),
            "directive": ("fogmap.directive", None), "history": ("fogmap.history", None)}
PATH_EXT = (".jsonl", ".json", ".md", ".log", ".txt", ".csv", ".html")


class Refused(Exception):
    pass


def _looks_like_path(arg):
    return (os.path.isabs(arg) or "/" in arg or "\\" in arg or arg.startswith("~") or arg in (".", "..")
            or arg.lower().endswith(PATH_EXT) or os.path.exists(arg))


def _inside(root, arg):
    full = os.path.realpath(os.path.join(root, os.path.expanduser(arg)))
    return os.path.normcase(full) == os.path.normcase(root) or \
        os.path.normcase(full).startswith(os.path.normcase(root) + os.sep)


def check_args(root, args):
    """경로로 보이는 인자가 모두 root 안인지. 밖이면 Refused."""
    for arg in args:
        values = [arg.split("=", 1)[1]] if arg.startswith("-") and "=" in arg else ([] if arg.startswith("-") else [arg])
        for v in values:
            if v and _looks_like_path(v) and not _inside(root, v):
                raise Refused(f"작업 폴더 밖 경로는 쓸 수 없음: {v}")


def main(argv=None):
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8")
    argv = list(sys.argv[1:] if argv is None else argv)
    root = os.environ.get("FOGMAP_JOB_DIR")
    try:
        if not root or not os.path.isdir(root):
            raise Refused("작업 폴더(FOGMAP_JOB_DIR)가 없음")
        root = os.path.realpath(root)
        os.chdir(root)          # 상대 경로를 검사와 같은 곳에서 풀게
        if not argv or argv[0] not in COMMANDS:
            raise Refused(f"쓸 수 있는 명령: {', '.join(COMMANDS)}")
        check_args(root, argv[1:])
    except Refused as e:
        print(f"거부: {e}", file=sys.stderr)
        return 2
    module, sub = COMMANDS[argv[0]]
    rest = ([sub] if sub else []) + argv[1:]
    if module == "fogmap.steps":                     # 쓰던 AI의 도구(fogmap_next, fogmap_add)와 같은 순서와 검사
        from .steps import main as run
    elif module == "fogmap":
        from .__main__ import main as run
    elif module == "fogmap.directive":
        from .directive import main as run
    else:
        from .history import main as run
    return run(rest)


if __name__ == "__main__":
    sys.exit(main())
