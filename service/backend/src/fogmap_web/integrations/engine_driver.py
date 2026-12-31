"""조사 엔진을 따로 띄워 부르는 쪽. engine_runner 가 하위 프로세스로 돌린다. 직접 import 하지 않는다.

표준 입력으로 {"op": ..., ...} 하나를 받고 표준 출력으로 답 하나를 낸다. 엔진 코드를 불러오기 전에 문을 잠근다:
허용한 폴더 밖의 파일 열기, 인터넷, 다른 프로그램 띄우기가 모두 막힌다. 한 번 잠그면 풀 수 없다(PEP 578).
"""
import json
import os
import sys


def lock_down(roots: list[str]) -> None:
    allowed = [os.path.realpath(r) for r in roots]

    def inside(path) -> bool:
        if isinstance(path, int):
            return True
        real = os.path.realpath(os.fsdecode(path))
        return any(real == r or real.startswith(r + os.sep) for r in allowed)

    def hook(event: str, args: tuple) -> None:
        if event in ("open", "os.listdir", "os.scandir") and args[0] is not None and not inside(args[0]):
            raise PermissionError("엔진이 열 수 없는 파일")
        if event.startswith(("socket.", "subprocess.", "os.system", "os.exec", "os.posix_spawn", "os.spawn", "os.fork",
                             "os.startfile", "ctypes.")):
            raise PermissionError("엔진이 할 수 없는 일")

    sys.addaudithook(hook)


def answer(asked: dict):
    op = asked["op"]
    if op == "check":
        from fogmap.check import check_events
        rows = [(n, e, None) for n, e in enumerate(asked["events"], 1)]
        return [[p.code, p.where, p.message] for p in check_events(rows)]
    if op == "estimate":
        from fogmap.count import estimate_missed
        return estimate_missed(asked["route_a"], asked["route_b"], asked["common"])
    if op == "draw":
        from fogmap.view import render
        return render(asked["events"])
    if op == "missing":
        import importlib.util
        if importlib.util.find_spec("fogmap.steps") is None:
            return []  # 조사 순서를 엔진으로 옮기기 전의 판(결정 069)
        from fogmap.steps import missing
        return missing(asked["events"], core=True)
    if op == "open":  # 시험용: 잠긴 문을 두드려 본다
        with open(asked["path"], encoding="utf-8") as f:
            return f.read()
    raise ValueError("모르는 일")


if __name__ == "__main__":
    engine = sys.argv[1]
    asked = json.loads(sys.stdin.buffer.read())
    lock_down([engine, sys.prefix, sys.base_prefix, os.getcwd()])
    sys.path.insert(0, engine)
    sys.stdout.buffer.write(json.dumps(answer(asked), ensure_ascii=False).encode())
