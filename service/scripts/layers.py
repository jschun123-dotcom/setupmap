"""셋업 층 파일의 판과 해시를 고정한다 (결정 066). 층 파일은 backend/src/fogmap_web/layers/ 의 general.json 과 domains/*.json.

    uv run python scripts/layers.py lock general          packages 에 적은 이름에서 locked 를 다시 만든다
    uv run python scripts/layers.py lock domains/space    범용의 판을 지키면서, 범용에 없는 것만 적는다
    uv run python scripts/layers.py lock screen           내려받는 셋업의 편집 화면. 범용과 분야의 판을 지키면서, 쓰는 것을 모두 적는다
    uv run python scripts/layers.py check                 모든 층의 알려진 취약점을 다시 묻는다(OSV)

리눅스 파이썬 3.12 의 amd64 와 arm64 에서 함께 쓰는 휠만 적는다. 취약점이 나오거나 휠이 없으면 파일을 바꾸지 않고 멈춘다.
고쳐진 판이 아직 없는 취약점은 사람이 층 파일의 known_issues 에 번호와 까닭을 적어야만 지나간다. 다른 번호가 나오면 다시 멈춘다.
"""
import json
import re
import subprocess
import sys
from datetime import date
from pathlib import Path

import httpx

HOME = Path(__file__).resolve().parents[1] / "backend/src/fogmap_web/layers"
PLATFORMS = ("x86_64-manylinux_2_28", "aarch64-manylinux_2_28")
WHEEL = re.compile(r"-(py3|py2\.py3|cp312|cp3\d+-abi3)[^-]*(-abi3|-cp312|-none)?-(any|manylinux[\w.]*_(x86_64|aarch64)[\w.]*)\.whl$")


def plain(name: str) -> str:
    return re.sub(r"[-_.]+", "-", name).lower()


def read(name: str) -> dict:
    return json.loads((HOME / f"{name}.json").read_text(encoding="utf-8"))


def resolve(names: list[str], pins: dict[str, str]) -> dict[str, str]:
    """이름 → 판. 두 기계에서 같은 답이어야 한다."""
    limits = HOME / ".pins.tmp"
    limits.write_text("".join(f"{n}=={v}\n" for n, v in pins.items()), encoding="utf-8")
    try:
        found = []
        for platform in PLATFORMS:
            out = subprocess.run(["uv", "pip", "compile", "-", "-q", "--no-header", "--no-annotate", "--python-version", "3.12",
                                  "--python-platform", platform, "--only-binary", ":all:", "-c", str(limits)],
                                 input="\n".join(names), capture_output=True, text=True, check=False)
            if out.returncode:
                sys.exit(out.stderr)
            found.append(dict(line.split("==") for line in out.stdout.split() if "==" in line))
    finally:
        limits.unlink()
    if found[0] != found[1]:
        sys.exit(f"기계마다 다른 판이 나옴: {set(found[0].items()) ^ set(found[1].items())}")
    return found[0]


def usable(filename: str) -> bool:
    """파이썬 3.12 가 쓸 수 있는 리눅스 휠인가."""
    m = WHEEL.search(filename)
    if not m:
        return False
    abi3 = re.search(r"-cp3(\d+)-abi3-", filename)
    return int(abi3[1]) <= 12 if abi3 else True


def vulnerable(client: httpx.Client, locked: list[dict], known: list[dict]) -> dict[str, list[str]]:
    """부품 → 알려진 취약점 번호. known 에 적은 것은 뺀다."""
    passed = {(k["package"], k["id"]) for k in known}
    asked = [{"package": {"purl": f"pkg:pypi/{p['name']}@{p['version']}"}} for p in locked]
    got = client.post("https://api.osv.dev/v1/querybatch", json={"queries": asked}).raise_for_status().json()["results"]
    found = {f"{p['name']} {p['version']}": [v["id"] for v in r.get("vulns") or [] if (p["name"], v["id"]) not in passed]
             for p, r in zip(locked, got, strict=True)}
    return {name: ids for name, ids in found.items() if ids}


def lock(name: str) -> None:
    layer = read(name)
    under = {"general": [], "screen": ["general", *(f"domains/{p.stem}" for p in sorted((HOME / "domains").glob("*.json")))]}.get(name, ["general"])
    base = {p["name"]: p["version"] for u in under for p in read(u)["locked"]}
    versions = resolve([p["name"] for p in layer["packages"]], base)
    if name == "screen":
        # 화면은 제 자리(/opt/screen)에 따로 깔려 앞 층의 것을 못 쓴다. 그래서 모두 적고, 앞 층의 파이썬에 더할 것은 kernel 에 이름만 적는다
        general = {p["name"] for p in read("general")["locked"]}
        layer["kernel"] = sorted(plain(n) for n in resolve(["ipykernel"], base | versions) if plain(n) not in general)
        base = {}
    locked = []
    with httpx.Client(timeout=30) as client:
        for package, version in sorted(versions.items()):
            if package in base:
                continue
            files = client.get(f"https://pypi.org/pypi/{package}/{version}/json").raise_for_status().json()["urls"]
            hashes = sorted(f["digests"]["sha256"] for f in files if usable(f["filename"]) and not f["yanked"])
            if not hashes:
                sys.exit(f"{package} {version}: 쓸 수 있는 휠이 없음")
            locked.append({"name": plain(package), "version": version, "sha256": hashes})
        if bad := vulnerable(client, locked, layer.get("known_issues", [])):
            sys.exit(f"알려진 취약점: {bad}")
    layer |= {"locked": locked, "locked_on": date.today().isoformat()}
    (HOME / f"{name}.json").write_text(json.dumps(layer, ensure_ascii=False, indent=1) + "\n", encoding="utf-8", newline="\n")
    print(f"{name}: {len(locked)}개 고정, 새 취약점 0, 알고 둔 것 {len(layer.get('known_issues', []))}")


def check() -> int:
    code = 0
    with httpx.Client(timeout=30) as client:
        for path in [HOME / "general.json", HOME / "screen.json", *sorted((HOME / "domains").glob("*.json"))]:
            layer = json.loads(path.read_text(encoding="utf-8"))
            bad = vulnerable(client, layer["locked"], layer.get("known_issues", []))
            print(f"{path.stem}: {len(layer['locked'])}개, 새 취약점 {bad or 0}, 알고 둔 것 {len(layer.get('known_issues', []))}")
            code |= bool(bad)
    return code


if __name__ == "__main__":
    match sys.argv[1:]:
        case ["lock", name]:
            lock(name)
        case ["check"]:
            sys.exit(check())
        case _:
            sys.exit(__doc__)
