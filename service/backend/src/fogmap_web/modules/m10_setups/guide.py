"""내려받는 파일의 안내 글 README.md (M10, 결정 010·014): 무엇부터 할지, 부품마다 왜 골랐는지.

판을 고정할 때 한 번 만들어 파일로 둔다. 고른 이유는 구상을 되풀이할 수 있어 보관 기한이 지나면 이 글째 지운다(anonymize.py).
"""
import json

from ... import layers
from ...integrations import engine_home
from .compose import repo_url
from .example import FILE, Example

GRADES = {"required": "꼭 필요", "recommended": "추천", "optional": "있으면 좋음"}
GLOSS_NOTE = "이름 밑의 우리말은 언어 모델이 저절로 만든 풀이라 틀릴 수 있습니다. 찾을 때는 원래 이름을 씁니다."
NO_REASON = "사람이 직접 고름. 조사가 남긴 이유 없음"
# 편집 화면이 생기기 전에 고정한 판의 안내 글에만 쓴다. 꾸러미 저장소 → 깔린 부품을 바로 써 보는 명령. 파이썬 부품은 이미지에, 노드 부품은 볼륨 parts(/work)에 있다
TRY = {
    "pypi": ("파이썬", 'docker compose run --rm -v "${PWD}:/setup" python python'),
    "npm": ("노드", 'docker compose run --rm -v "${PWD}:/setup" -w /work/node node node'),
}
RUN = {
    "pypi": f"{TRY['pypi'][1]} /setup/{FILE['pypi']}",
    "npm": f"{TRY['npm'][1].removesuffix(' node')} sh -c \"cp /setup/{FILE['npm']} . && node {FILE['npm']}\"",
}


# 딸려 오는 것까지는 여기서 알 수 없어(이미지를 지을 때 정해짐) "있으면"으로 적는다. 실제로 바꾼 것은 install.py show 가 보인다
SWAPS = """## 바꿔 까는 것

도커 안에는 화면도 그래픽카드도 없어서, 고른 부품이나 그것에 딸려 오는 것 가운데 아래가 있으면 바꿔 깝니다. 실제로 바꾼 것은 {seen}에 "바꿔 깐 것"으로 나옵니다.

- `opencv-python` 대신 같은 판의 `opencv-python-headless`: 원래 것은 화면이 없으면 불러오지 못합니다. `import cv2` 는 그대로 되고 창 띄우기(`cv2.imshow`)만 안 됩니다. 창이 필요하면 도커 대신 내 컴퓨터의 파이썬에 `pip install opencv-python` 으로 깝니다.
- `torch` 대신 PyTorch 가 나눠 주는 CPU 판: 그래픽카드 부품을 빼서 받을 것이 약 3GB 줄어듭니다. NVIDIA 그래픽카드로 돌리려면 `Dockerfile` 의 `ARG TORCH=cpu` 를 `ARG TORCH=gpu` 로 바꾸고, `docker-compose.yml` 의 `python:` 바로 아래에 `gpus: all` 을 다른 줄과 같은 깊이로 더한 뒤 {again} 다시 합니다. 컴퓨터에 그래픽카드 드라이버와 NVIDIA Container Toolkit 이 먼저 있어야 합니다(<https://docs.docker.com/engine/containers/gpu/>).
- 바꾼 파일은 취약점과 해시 검사를 거친 그 파일이 아닙니다.
"""


FETCHED = """## 명령 한 번으로 받는 부품과 고른 이유

압축을 푼 폴더에서 터미널을 열고 실행합니다. 아래 부품을 출처에서 이 컴퓨터로 받아 `work/downloads/` 에 넣습니다.

```
python fetch.py
```

- 파이썬이 없으면 도커로 합니다(PowerShell, 맥과 리눅스의 터미널): `docker run --rm -v "${PWD}:/setup" -w /setup python:3.12-slim python fetch.py`
- 끝나면 받은 것과 못 받은 것(까닭)이 `work/downloads/received.md` 에 남습니다. 다시 실행하면 못 받은 것만 다시 받습니다.
- 커밋이나 해시가 적힌 것과 다르면 두지 않고 실패로 적습니다. 받은 것을 실행하지는 않으니, 돌리기 전에 읽어 봅니다.
"""


def text(setup: dict, parts: list[dict], first: Example | None = None,
         needs: dict[int, list[dict]] | None = None, told: str = "", fits: str = "", address: str | None = None,
         glosses: dict[int, str] | None = None, reasons: str | None = None, alike: list[str] | None = None, agents: list[str] | None = None) -> str:
    """parts: bundle.packages 의 줄, needs: 후보마다 먼저 있어야 하는 것(m08_shelf/needs), told: 조사를 한 모델과 한계 한 줄(m06_ledger/usage), fits: 판이 함께 풀리는지 본 한 줄(fits.py), glosses: 후보마다 영어 이름의 우리말 한 줄(m08_shelf/gloss), reasons: 고른 이유 문서의 파일 이름(있으면), alike: 이미 있는 비슷한 프로젝트와 다른 점의 줄들(alike_text). 옛 판에는 없다, agents: 쓰던 AI가 저절로 읽는 파일의 절(agent_text), address: 편집 화면을 여는 주소. 없으면 화면이 생기기 전에 고정한 판의 글을 그대로 낸다. 같은 셋업이면 언제나 같은 글."""
    md = engine_home.module("bundle")._md
    glosses = {p["candidate_id"]: said for p in parts if (said := (glosses or {}).get(p["candidate_id"]))}
    inside = [p for p in parts if p["package"]]
    fetched = [p for p in parts if not p["package"] and (p.get("fetch") or {}).get("ok")]
    outside = [p for p in parts if not p["package"] and p not in fetched]
    out = _open(address) if address else []
    out += [f"# 안개지도 셋업 {setup['version_no']}판", "", *(alike or []), f"조사 {setup['case_id']}번에서 고른 부품 {len(parts)}개입니다.", "", *([md(told), ""] if told else []), *([GLOSS_NOTE, ""] if glosses else []), "## 켜고 나면" if address else "## 먼저 할 것", ""]
    if address:
        out += _screen(first, md)
    elif inside:
        out += ["도커가 켜진 컴퓨터에서, 압축을 푼 폴더를 열고 아래를 차례로 실행합니다.", "", "1. 부품 깔기. 처음에는 몇 분 걸리고, 다 깔리면 무엇이 들었는지 보인 뒤 저절로 끝납니다.", "",
                "   ```", "   docker compose up --build", "   ```", ""]
        if first:
            out += [f"2. 첫 작업 예제 돌리기: {md(first.title)}", "", f"   {md(' '.join(first.explain.split()))}", "",
                    "   ```", f"   {RUN[first.registry]}", "   ```", "", "   마지막 줄의 결과가 아래와 맞으면 된 것입니다. 자료는 예제가 스스로 만든 작은 연습 자료입니다.", ""]
            out += [f"   - `{e.key}`: {_range(e.min, e.max)}" for e in first.expect] + [""]
        out += [f"{2 + bool(first)}. 깔린 부품으로 내 코드 써 보기. 지금 폴더가 `/setup` 으로 보입니다.", ""]
        for registry in TRY:
            if any(p["package"]["registry"] == registry for p in inside):
                out += [f"   {TRY[registry][0]}:", "", "   ```", f"   {TRY[registry][1]}", "   ```", ""]
        out += [f"{3 + bool(first)}. 지우기.", "", "   ```", "   docker compose down -v --rmi local", "   ```", ""]
    elif fetched:
        out += [f"저절로 깔 꾸러미는 없습니다. 아래 명령 한 번으로 {len(fetched)}개를 받습니다.", ""]
    else:
        out += ["저절로 깔 수 있는 부품이 없습니다. 아래 부품을 출처에서 직접 받습니다.", ""]
    made = layers.plan([p["package"] for p in inside], frozenset().union(*(p.get("field_layers", ()) for p in inside))) or ([layers.general()] if address else [])
    if made:
        out += ["## 셋업의 층", "", "아래층부터 차례로 쌓습니다. 프로젝트 부품만 바꾸면 맨 위층만 다시 만들어 빠릅니다.", ""]
        for layer in made:
            held = ", ".join(p["name"] for p in layer.get("packages") or layer["locked"])
            out.append(f"- {layer['title']} (`{layer['layer']}.json`): {md(layer['explain'])}. {md(held)}")
        out.append("")
        if made[-1]["layer"] == layers.PROJECT["layer"]:
            out.append(SWAPS.format(**({"seen": "`start.ipynb` 의 첫 칸을 돌리면 나오는 글", "again": "`docker compose up --build` 를"} if address
                                       else {"seen": "1번의 마지막 글", "again": "1번을"})))
    if fetched:
        out += [FETCHED] + [line for p in fetched for line in _part(p, md, (needs or {}).get(p["candidate_id"], []), glosses.get(p["candidate_id"]))]
    if inside:
        out += ["## 저절로 깔리는 부품과 고른 이유", "", *([md(fits), ""] if fits else [])] + [line for p in inside for line in _part(p, md, (needs or {}).get(p["candidate_id"], []), glosses.get(p["candidate_id"]))]
    if outside:
        out += ["## 직접 받아야 하는 부품과 고른 이유", "", "자료, 논문, 저장소처럼 꾸러미가 아니라서 `docker-compose.yml` 에 들어 있지 않습니다.", ""]
        out += [line for p in outside for line in _part(p, md, (needs or {}).get(p["candidate_id"], []), glosses.get(p["candidate_id"]))]
    at = "work/" if address else ""
    out += agents or []
    out += ["## 들어 있는 파일", "", "- `README.md`: 이 글", *([f"- `{reasons}`: 고른 이유, 출처, 버린 것과 까닭"] if reasons else []), *([f"- `{at}{FILE[first.registry]}`: 첫 작업 예제. 언어 모델이 쓴 코드라 내 자료에 쓰기 전에 읽어 보세요"] if first else []),
            *(["- `work/`: 내 작업 폴더. `start.ipynb` 가 처음 열리는 노트북"] if address else []),
            f"- `docker-compose.yml`: {'편집 화면을 켜는' if address else '부품을 까는'} 실행 파일. 판 번호까지 고정",
            *(["- `Dockerfile`, `install.py`, `fit.py`(있으면), 층마다의 `.json`: 층을 쌓는 파일. 부품의 판과 해시가 적혀 있음"] if made else []),
            *(["- `screen.txt`, `kernel.txt`, `start.py`: 편집 화면(JupyterLab, BSD-3-Clause)을 깔고 켜는 파일"] if address else []),
            *(["- `fetch.py`, `fetch.json`: 저장소, 자료, 논문을 받는 파일과 받을 목록. 커밋과 해시가 적혀 있음"] if fetched else []),
            "- `blueprint.json`: 부품, 출처, 검사 결과를 프로그램이 읽는 모양으로 적은 설계도", ""]
    return "\n".join(out)


def _open(address: str) -> list[str]:
    return ["1. 압축을 풀고, 푼 폴더에서 터미널 열기", "2. `docker compose up` (도커가 켜져 있어야 함. 처음에는 몇 분 걸림)", f"3. <{address}> 열기", ""]


def _screen(first: Example | None, md) -> list[str]:
    out = ["브라우저에 코드를 쓰는 화면(JupyterLab)이 열리고 `start.ipynb` 가 보입니다. 칸을 누르고 Shift+Enter 를 치면 돌아갑니다. 첫 칸은 무엇이 깔렸는지 보여 줍니다.", ""]
    if first:
        out += [f"둘째 칸은 첫 작업 예제입니다: {md(first.title)}", "", md(" ".join(first.explain.split())), "",
                "마지막 줄의 결과가 아래와 맞으면 된 것입니다. 자료는 예제가 스스로 만든 작은 연습 자료입니다.", "",
                *(f"- `{e.key}`: {_range(e.min, e.max)}" for e in first.expect), ""]
    return [*out, "- 내 파일: 이 폴더의 `work/` 가 화면의 파일 목록과 같은 폴더입니다. 자료를 넣으면 화면에 보이고, 화면에서 만든 것은 내 컴퓨터에 남습니다. 상자를 지워도 남습니다.",
            "- 더 깔기: 노트북에서 `%pip install 이름`. 상자를 지우면 사라집니다.",
            "- 끄기: 터미널에서 Ctrl+C. 다시 켜기: `docker compose up`",
            "- 지우기: `docker compose down --rmi local`. `work/` 는 그대로 둡니다.",
            "- 주소: 이 컴퓨터에서만 열립니다. 주소 끝의 토큰은 비밀번호와 같으니 이 폴더를 남에게 줄 때는 `docker-compose.yml` 의 토큰을 바꿉니다(두 곳). 주소는 켤 때 터미널에도 나옵니다.",
            "- 다른 프로그램이 이미 그 자리를 쓴다고 나오면 `docker-compose.yml` 의 `8899` 를 모두 다른 수로 바꿉니다.", ""]


def notebook(first: Example | None) -> str:
    """화면에서 처음 열리는 work/start.ipynb. 구상에서 온 말은 넣지 않는다(보관 기한이 지나도 남는 파일이다)."""
    def cell(kind: str, *lines: str) -> dict:
        return {"cell_type": kind, "metadata": {}, "source": "\n".join(lines), **({"execution_count": None, "outputs": []} if kind == "code" else {})}

    run = {"pypi": "%run example.py", "npm": "!node example.mjs"}
    cells = [cell("markdown", "# 여기서 시작", "", "칸을 누르고 Shift+Enter 를 치면 돌아갑니다. 이 폴더는 내 컴퓨터의 `work/` 입니다."),
             cell("code", "# 무엇이 깔렸나", "!python /opt/fogmap/install.py show")]
    if first:
        cells.append(cell("code", f"# 첫 작업 예제. 코드는 왼쪽 목록의 {FILE[first.registry]}, 맞는 결과는 README.md 에 있음", run[first.registry]))
    cells.append(cell("code", "# 내 코드"))
    return json.dumps({"cells": cells, "metadata": {"kernelspec": {"display_name": "Python 3", "language": "python", "name": "python3"}},
                       "nbformat": 4, "nbformat_minor": 4}, ensure_ascii=False, indent=1) + "\n"


def _fetched(fetch: dict, md) -> list[str]:
    """명령 한 번으로 받는 것: 무엇을 어디로 받고 무엇으로 견주는지."""
    size = f"{max(fetch['size'] / 1_000_000, 0.1):,.1f}MB" if fetch["size"] else "모름"
    if fetch.get("repo"):
        same = f"커밋 `{fetch['commit']}` 의 파일마다의 해시. 이력, 하위 모듈, 큰 파일(LFS)은 받지 않음. 필요하면 `git clone` 으로 받음"
        size += "(GitHub 이 적어 둔 압축된 크기. 풀면 두 배를 넘기도 함)" if fetch["size"] else ""
    elif all(f["hash"] for f in fetch["files"]):
        same = f"파일 {len(fetch['files'])}개의 해시"
    else:
        same = "없음. 출처가 해시를 주지 않아 판 번호만 고정함"
    return [f"- 받는 곳: <{fetch['source']}>", f"- 받은 뒤의 폴더: `work/downloads/{fetch['folder']}`", f"- 견주는 기록: {same}",
            f"- 라이선스: {md(fetch['license'])}. 쓰기 전에 원문을 봄", f"- 크기: {size}"]


def _by_git(repo: str) -> list[str]:
    """꾸러미가 아닌 저장소를 받는 법. 검사를 거쳐 고정한 판이 아니므로 그 점을 적는다."""
    out = ["- 받는 법: git 이 있는 컴퓨터에서 아래를 실행", "", "  ```", f"  git clone {repo}", "  ```", ""]
    if repo.startswith("https://huggingface.co/"):
        return [*out, "  큰 파일까지 받으려면 먼저 `git lfs install` 을 한 번 실행합니다."]
    return [*out, f"  받은 폴더에 `pyproject.toml` 이나 `setup.py` 가 있으면 `pip install git+{repo}` 로 바로 깔 수도 있습니다.",
            "  받을 때마다 최신 상태라 판이 고정되지 않습니다. 쓰는 법과 라이선스는 그 저장소의 README 를 먼저 봅니다."]


def _range(low: float, high: float) -> str:
    return f"{low:g}" if low == high else f"{low:g} ~ {high:g}"


def _part(p: dict, md, needs: list[dict], gloss: str | None = None) -> list[str]:
    package, scan = p["package"], p["scan"]
    out = [f"### {md(p['cand_name'])}", "", *([md(gloss), ""] if gloss else []), f"- 자리: {md(p['slot_name'])}, {GRADES[p['grade']]}",
           f"- 고른 이유: {md(' '.join((p['reason'] or NO_REASON).split()))}"]
    if package:
        at = layers.place(package)
        out += [f"- 까는 것: {md(package['name'])} {md(package['version'])}", f"- 층: {at['title']}. {md(at['why'])}"]
    elif (fetch := p.get("fetch")) and fetch["ok"]:
        out += _fetched(fetch, md)
    else:
        out += [f"- 직접 받아야 하는 까닭: {md(fetch['why'])}"] if fetch else []
        if repo := repo_url(p["source_url"]):
            out += _by_git(repo)
    if p["source_url"]:
        out.append(f"- 출처: <{p['source_url']}>")
    if needs:
        out.append("- 먼저 있어야 하는 것(언어 모델의 추론): " + "; ".join(f"{md(n['name'])} ({md(' '.join(n['why'].split()))})" for n in needs))
    if p["conflict_warning"]:
        out.append(f"- 주의: {md(p['conflict_warning'])}")
    if scan and scan["fail_reason"]:
        out.append(f"- 검사할 때 알게 된 것: {md(scan['fail_reason'])}")
    return [*out, ""]
