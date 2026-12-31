"""셋업 층을 까는 도구 (결정 066). 표준 라이브러리만 쓴다. 범용 이미지, 내려받는 셋업, 체험 파드가 모두 이 파일로 깐다.

    python install.py general.json [space.json project.json ...]   적힌 차례로 깔고, 깐 층을 적어 둔다
    python install.py show                                          무엇이 어느 층에서 왔는지 보인다

범용과 분야 층은 적힌 해시의 파일만 받고 다른 것을 끌어오지 않는다(locked 에 모두 있음). 프로젝트 층은 부품마다 해시를 보고,
그것이 더 필요로 하는 것은 앞 층에 없을 때만 받는다.
"""
import json
import os
import re
import subprocess
import sys
import tempfile
from importlib import metadata
from pathlib import Path

RECORD = Path("/opt/fogmap/layers")
CHANGED = Path("/opt/fogmap/changed.json")  # fit.py 가 바꿔 깐 것


def pip(args, user):
    where = ["--user"] if user else []
    return subprocess.call([sys.executable, "-m", "pip", "install", "-q", "--no-cache-dir", "--disable-pip-version-check",
                            "--root-user-action=ignore", *where, *args])


def install(layer, user=False):
    """0 이면 됨. user 면 앞 층을 그대로 두고 사용자 자리(PYTHONUSERBASE)에 얹는다."""
    checked = [p for p in layer["locked"] if p.get("sha256")]
    code = 0
    if checked:
        with tempfile.TemporaryDirectory() as folder:
            wanted = Path(folder, "requirements.txt")
            wanted.write_text("".join(f"{p['name']}=={p['version']}" + "".join(f" --hash=sha256:{h}" for h in p["sha256"]) + "\n"
                                      for p in checked), encoding="utf-8")
            code = pip(["--no-deps", "--require-hashes", "-r", str(wanted)], user)
    if code == 0 and layer["layer"] == "project" and layer["locked"]:
        code = pip([f"{p['name']}=={p['version']}" for p in layer["locked"]], user)
    return code


def plain(name):
    return re.sub(r"[-_.]+", "-", name).lower()


def show():
    changed = json.loads(CHANGED.read_text(encoding="utf-8"))["instead"] if CHANGED.exists() else {}
    have = {plain(d.metadata["Name"]): d.version for d in metadata.distributions()}
    for path in sorted(RECORD.glob("*.json")):
        layer = json.loads(path.read_text(encoding="utf-8"))
        print(f"{layer['title']}: {layer['explain']}")
        for p in layer.get("packages") or layer["locked"]:
            print(f"  {p['name']} {have.get(plain(p['name']), '없음')}" + (f"  {p['does']}" if p.get("does") else ""))
    for name, other in changed.items():
        print(f"바꿔 깐 것: {name} -> {other}. 까닭과 되돌리는 법은 README.md")


def main(args, put=install):
    if args == ["show"]:
        show()
        return 0
    if not args:
        print(__doc__)
        return 2
    RECORD.mkdir(parents=True, exist_ok=True)
    for name in args:
        layer = json.loads(Path(name).read_text(encoding="utf-8"))
        if put(layer):
            print(f"{layer['title']} 층을 깔지 못함", file=sys.stderr)
            return 1
        kept = {**layer, "locked": [{"name": p["name"], "version": p["version"]} for p in layer["locked"]]}
        order = len(list(RECORD.glob("*.json")))
        (RECORD / f"{order}-{layer['layer']}.json").write_text(json.dumps(kept, ensure_ascii=False), encoding="utf-8")
    return 0


# 체험은 이 글 뒤에 확인하는 글을 이어 붙여 돌린다(worker/trial_runner.py). 그때는 여기서 시작하지 않는다
if __name__ == "__main__" and "FOGMAP_LAYERS" not in os.environ:
    sys.exit(main(sys.argv[1:]))
