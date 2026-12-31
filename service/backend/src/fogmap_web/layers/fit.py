"""프로젝트 층을 화면도 그래픽 카드도 없는 상자에 맞게 까는 글. 표준 라이브러리와 pip 에 든 것만 쓴다.

    python fit.py project.json     내려받는 셋업의 이미지. install.py 와 같은 폴더에 둔다. TORCH=gpu 면 torch 를 바꾸지 않는다
    install.py 뒤에 이어 붙여     체험 파드(worker/trial_runner.py). 큰 부품을 빼는 것은 체험만이다

바꾸거나 뺀 것은 적어 두고 결과(체험)나 처음 켤 때의 글(셋업)에 보인다.
- 화면이 있어야 불러와지는 것은 화면 없는 짝(HEADLESS)으로 바꾼다.
- torch 는 그래픽 카드용 부품까지 3GB 넘게 끌어온다. 상자에는 그래픽 카드가 없어 PyTorch 가 나눠 주는 CPU 판으로 바꾼다.
- 체험에서는 그래도 받을 것이 LIMIT_MB 를 넘으면 가장 큰 부품부터 뺀다.
이미 든 것(범용 이미지와 앞 층)은 세지도 받지도 않는다. 크기는 받기 전에 PyPI 의 목록으로 셈한다. pip 의 --dry-run 은 파일을 다 받아
버려 쓰지 않는다(2026-12-23 잼). 셈은 가장 새 판을 따라가는 어림이고, 실제로 까는 판은 pip 이 정한다.
잰 값과 까닭은 docs/research/셋업체험_켤준비_2026-12-23.md
"""
import json
import os
import re
import site
import sys
import sysconfig
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from functools import cache
from importlib import metadata
from pathlib import Path

try:
    from packaging import requirements, tags, utils, version
except ImportError:  # 빈 파이썬 이미지에는 pip 만 있다(범용 이미지가 서버에 없을 때의 체험)
    from pip._vendor.packaging import requirements, tags, utils, version

LIMIT_MB = 400  # 한 체험이 받는 크기. ultralytics 와 CPU 판 torch 가 범용 이미지 없이도 들어가는 값
HEADLESS = {"opencv-python": "opencv-python-headless", "opencv-contrib-python": "opencv-contrib-python-headless"}
TORCH = ("torch", "torchvision", "torchaudio")
CPU_INDEX = "https://download.pytorch.org/whl/cpu"
NOTE = "/work/fit.json"  # 체험의 것. 셋업은 install.py 의 CHANGED. {"skipped": {부품: 까닭}, "instead": {부품: 바꾼 것}}
LINK = re.compile(r'<a href="([^"#]+)[^>]*>([^<]+\.whl)</a>')


def fetch(url, method="GET"):
    with urllib.request.urlopen(urllib.request.Request(url, method=method), timeout=30) as got:
        return int(got.headers["Content-Length"]) if method == "HEAD" else got.read().decode()


@cache
def order():
    return {tag: n for n, tag in enumerate(tags.sys_tags())}


def rank(filename):
    """이 기계에 맞는 휠이면 앞선 차례, 아니면 None."""
    try:
        fits = utils.parse_wheel_filename(filename)[3]
    except utils.InvalidWheelFilename:
        return None
    return min((order()[tag] for tag in fits if tag in order()), default=None)


def on_pypi(name, wanted):
    """(판, MB, 더 필요한 것들)"""
    got = json.loads(fetch(f"https://pypi.org/pypi/{name}/json"))
    said, mb = None, 0.0
    for at in sorted((v for v in got["releases"] if wanted.contains(v, prereleases=bool(wanted.prereleases))), key=version.Version, reverse=True):
        files = got["releases"][at]
        sizes = sorted((n, f["size"]) for f in files if (n := rank(f["filename"])) is not None) or [(0, f["size"]) for f in files if f["packagetype"] == "sdist"]
        if sizes:
            said, mb = at, sizes[0][1] / 1e6
            break
    if said is None:
        raise ValueError(name)
    info = got["info"] if got["info"]["version"] == said else json.loads(fetch(f"https://pypi.org/pypi/{name}/{said}/json"))["info"]
    return said, mb, info["requires_dist"] or []


def on_cpu_index(name, wanted):
    fitting = {}
    for url, filename in LINK.findall(fetch(f"{CPU_INDEX}/{name}/")):
        if "+cpu" in filename and rank(filename) is not None and wanted.contains(at := utils.parse_wheel_filename(filename)[1]):
            fitting[at] = url
    at = max(fitting)
    needs = re.findall(r"^Requires-Dist: (.+)$", fetch(fitting[at] + ".metadata"), re.M)
    return str(at), fetch(fitting[at], "HEAD") / 1e6, needs


@cache
def source(asked):
    """부품 하나를 어디서 얼마나 받나. 알 수 없으면 크기 0 으로 두고 까는 쪽에 맡긴다."""
    name, wanted = asked
    for ask in ([on_cpu_index] if name in TORCH and os.environ.get("TORCH") != "gpu" else []) + [on_pypi]:
        try:
            return ask(HEADLESS.get(name, name), wanted)
        except (OSError, ValueError, KeyError, TypeError):
            continue
    return None, 0.0, []


def there(name, wanted):
    try:
        return wanted.contains(metadata.version(name), prereleases=True)
    except metadata.PackageNotFoundError:
        return False


def need(said):
    """부품이 적은 필요한 것 하나. 줄 끝 글자가 붙은 채 올린 부품이 있다(gdown, 2026-12-23). 그래도 읽을 수 없으면 세지 않고 pip 에 맡긴다."""
    try:
        return requirements.Requirement(said.strip())
    except requirements.InvalidRequirement:
        return None


def walk(specs, have=None):
    """받을 것들 {이름: (판, MB)}. 딸려 오는 것까지. 이미 든 것(have)은 없다."""
    have = have or there  # 시험과 다른 쪽이 바꿔 끼우는 자리
    found, needs, seen = {}, {}, set()
    level = [requirements.Requirement(s) for s in specs]
    with ThreadPoolExecutor(8) as pool:
        while level:
            level = [(utils.canonicalize_name(r.name), r) for r in level]
            level = [(n, r) for n, r in level if (n, frozenset(r.extras)) not in seen and (n in found or not have(n, r.specifier))]
            seen |= {(n, frozenset(r.extras)) for n, r in level}
            new = {n: r.specifier for n, r in reversed(level) if n not in found}
            for n, (at, mb, more) in zip(new, pool.map(source, new.items())):
                found[n], needs[n] = (at, mb), [r for m in more if (r := need(m))]
            level = [m for n, r in level for m in needs[n] if m.marker is None or any(m.marker.evaluate({"extra": e}) for e in ("", *r.extras))]
    return found


def total(found):
    return sum(mb for _, mb in found.values())


def said_size(mb):
    return f"{mb / 1000:.1f}GB" if mb >= 1000 else f"{mb:.0f}MB"


def stand_in(name, at, user):
    """바꿔 깐 것이 제 몫을 한다고 pip 에 적어 둔다. 안 그러면 다른 부품이 부를 때 원래 것이 덮어쓴다."""
    folder = Path(site.getusersitepackages() if user else sysconfig.get_path("purelib"), f"{name.replace('-', '_')}-{at}.dist-info")
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "METADATA").write_text(f"Metadata-Version: 2.1\nName: {name}\nVersion: {at}\n", encoding="utf-8")


def put(layer, pip, install, user=True, limit=LIMIT_MB, note=None):
    """프로젝트 층을 바꿔 깐다. 0 이면 됨. limit 가 None 이면 크기 때문에 빼지 않는다."""
    left = {utils.canonicalize_name(p["name"]): p for p in layer["locked"]}
    skipped = {}

    def specs(names):
        return [f"{n}=={left[n]['version']}" for n in names]

    while total(found := walk(specs(left))) > (limit or float("inf")):
        alone = {n: total(walk(specs([n]))) for n in left}
        name = max(alone, key=alone.get)
        skipped[left.pop(name)["name"]] = f"받을 것이 {said_size(alone[name])}, 한 체험의 한도는 {limit}MB"
    light = {n: at for n, (at, _) in found.items() if n in TORCH and at and at.endswith("+cpu")}
    blind = {n: at for n, (at, _) in found.items() if n in HEADLESS and at}
    Path(note or NOTE).write_text(json.dumps({"skipped": skipped, "instead": {
        **{n: "CPU 판, 그래픽 카드 부품을 뺀 것" for n in light}, **{n: HEADLESS[n] for n in blind}}}), encoding="utf-8")
    if light and (code := pip(["--no-deps", "--index-url", CPU_INDEX, *(f"{n}=={at}" for n, at in light.items())], user)):
        return code
    if blind and (code := pip(["--no-deps", *(f"{HEADLESS[n]}=={at}" for n, at in blind.items())], user)):
        return code
    for n, at in blind.items():
        stand_in(n, at, user)
    # 바꾸지 않은 것은 검사한 해시 그대로. 그다음 딸려 오는 것을 pip 이 채운다. 바꾼 짝도 함께 적어야 그 짝이 쓰는 것(numpy)까지 온다
    exact = [p for n, p in left.items() if n not in light and n not in blind]
    return install({**layer, "layer": "picked", "locked": exact}, user) or (pip([*specs(left), *(f"{HEADLESS[n]}=={at}" for n, at in blind.items())], user) if left else 0)


if __name__ == "__main__" and "FOGMAP_LAYERS" not in os.environ:
    import install as base  # 같은 폴더의 install.py

    sys.exit(base.main(sys.argv[1:], lambda layer: put(layer, base.pip, base.install, user=False, limit=None, note=base.CHANGED)))
