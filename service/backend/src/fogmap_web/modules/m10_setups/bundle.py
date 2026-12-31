"""내려받기 (M10, FR-064·066): 도커 컴포즈, 설계도, 안내 글을 만들어 판을 고정한다.

- 파일은 file_blob 에 두고 다시 받을 때는 그것을 묶기만 한다. 그래서 파드가 바뀌어도 같은 파일이다.
- 설계도에는 구상 원문과 고른 이유를 넣지 않고 조사 건 번호만 적는다. 이유는 안내 글에만 있고, 설계도가 그 글을 가리킨다.
"""
import hashlib
import io
import json
import secrets
import zipfile
from pathlib import Path

from ... import layers
from ...api.errors import Conflict
from ...db import Db
from ...integrations import engine_home
from ..m03_scope import field_places, known
from ..m06_ledger import usage
from ..m08_shelf import alike, gloss, needs
from ..m08_shelf import read as shelf
from ..m11_scan import fetchable
from ..m11_scan import service as scan
from ..m17_gates import service as gates
from . import agent_text, alike_text, blobs, compose, example, fits, guide, picks

# 꾸러미 저장소 → (이름, 체험이 까는 바탕 이미지, 이름과 판을 잇는 글자). 내려받는 셋업은 둘 다 한 이미지에 깐다(layers.dockerfile)
INSTALL = {"pypi": ("python", layers.BLANK, "=="), "npm": ("node", layers.NODE, "@")}
REASONS = "고른_이유.md"
PORT = 8899  # 내 컴퓨터에서 여는 자리. 8888 은 이미 켜 둔 주피터와 겹치기 쉽다


def check_scans(db: Db, setup: dict, user_id: int | None) -> None:
    """G5: 포함한 부품의 마지막 검사가 모두 통과여야 한다. 우회는 없다."""
    closed = scan.closed(db, setup["setup_id"])
    if closed:
        gates.stop(db, "G5", "setup_part", closed, case_id=setup["case_id"], screen="S5", requested_by=user_id,
                   reason="검사 전이거나 불통과한 부품")


def packages(db: Db, setup_id: int) -> list[dict]:
    """포함한 부품마다 검사 때 본 꾸러미(이름과 판). 꾸러미가 아니면 package 가 None."""
    scans = scan.latest(db, setup_id)
    fields = field_places.layers_for(db, db.scalar("SELECT case_id FROM setup_version WHERE setup_id = %s", setup_id))
    found = []
    for p in compose.parts(db, setup_id):
        if p["included"]:
            s = scans.get(p["candidate_id"])
            found.append({**p, "field_layers": fields, "scan": s, "package": blobs.fields(blobs.get(db, s and s["sbom_ref"])).get("main")})
    return found


def wanted(db: Db, setup_id: int) -> dict[str, list[tuple[str, str]]]:
    """깔아 볼 꾸러미 {저장소: [(이름, 판)]}. 검사 때 본 판 그대로."""
    found: dict[str, set[tuple[str, str]]] = {}
    for p in packages(db, setup_id):
        if p["package"] and p["package"]["registry"] in INSTALL:
            found.setdefault(p["package"]["registry"], set()).add((p["package"]["name"], p["package"]["version"]))
    return {registry: sorted(names) for registry, names in sorted(found.items())}


def plan(parts: list[dict]) -> list[dict]:
    """포함한 파이썬 부품으로 만든 층들(layers.plan). 체험도 쓴다."""
    fields = frozenset().union(*(p.get("field_layers", ()) for p in parts))
    return layers.plan([p["package"] for p in parts if p["package"] and p.get("included", True)], fields)


def built(parts: list[dict]) -> list[dict]:
    """내려받는 이미지의 층들. 노드 부품만 있어도 편집 화면을 띄울 범용 층은 든다."""
    return plan(parts) or ([layers.general()] if any(p["package"] for p in parts) else [])


def compose_text(setup: dict, address: str | None) -> str:
    """docker-compose.yml. address 는 편집 화면을 여는 주소, 저절로 깔 부품이 없으면 None. 필요한 설정이 없어 .env.example 도 없다."""
    head = f"# 안개지도 셋업 {setup['version_no']}판 (조사 건 {setup['case_id']})"
    if address is None:
        return f"{head}. 저절로 깔 부품이 없음. README.md 를 봄\nservices: {{}}\n"
    return f"""{head}
# 켜기: docker compose up / 끄기: Ctrl+C / 여는 주소는 켤 때와 README.md 첫머리에 나옴
name: fogmap-setup-{setup['setup_id']}
services:
  python:
    image: fogmap-setup-{setup['setup_id']}:{setup['version_no']}
    build: .
    init: true
    ports:
      - "127.0.0.1:{PORT}:8888"  # 이 컴퓨터에서만 열림
    volumes:
      - ./work:/setup/work  # 여기 둔 것은 상자를 지워도 남음
    environment:
      JUPYTER_TOKEN: "{address.partition('token=')[2]}"
      FOGMAP_OPEN: "{address}"
"""


def layer_files(parts: list[dict], first: example.Example | None) -> dict[str, str]:
    """이미지를 짓는 파일들과 화면에서 처음 열리는 노트북. 받은 사람의 컴퓨터에는 우리 범용 이미지가 없어 같은 층 파일로 처음부터 짓는다."""
    made = built(parts)
    npm = sorted({f"{p['package']['name']}@{p['package']['version']}" for p in parts if p["package"] and p["package"]["registry"] == "npm"})
    return {"Dockerfile": layers.dockerfile(made, npm), "install.py": layers.installer(),
            **({"fit.py": layers.fitter()} if any(x["layer"] == "project" for x in made) else {}),
            **{f"{layer['layer']}.json": layers.text(layer) for layer in made}, **layers.screen_files(),
            "work/start.ipynb": guide.notebook(first)} if made else {}


def _same(fetch: dict) -> str:
    """같은 것을 받는가: 원본 주소와 고정한 판(커밋, 판이 든 주소, 파일들의 해시)."""
    return json.dumps([fetch["source"], fetch.get("commit"), [[f["url"], f["hash"]] for f in fetch.get("files", ())]])


def apart(parts: list[dict]) -> list[dict]:
    """다른 것인데 폴더 이름이 같으면(a-b/c 와 a/b-c, 같은 저장소의 다른 커밋) 뒤의 것에 꼬리를 붙인다. 지은 이름도 적어 두고 아무와도 부딪치지 않을 때까지 짓는다.
    윈도와 맥은 크고 작은 글자를 가리지 않는다."""
    owner: dict[str, str] = {}  # 폴더 이름 → 그것을 쓰는 것
    out = []
    for p in parts:
        if (fetch := p.get("fetch") or {}).get("ok"):
            same = _same(fetch)
            folder, tries = fetch["folder"], 0
            while owner.setdefault(folder.lower(), same) != same:
                folder = f"{fetch['folder']}-{hashlib.sha256(f'{same}{tries or str()}'.encode()).hexdigest()[:8]}"
                tries += 1
            p = {**p, "fetch": {**fetch, "folder": folder}}
        out.append(p)
    return out


def fetch_files(parts: list[dict]) -> dict[str, str]:
    """받을 수 있는 것이 하나라도 있으면 받는 스크립트와 받을 목록. 못 받는 것도 까닭과 함께 목록에 넣는다. 같은 것을 가리키는 부품은 한 번만."""
    items: dict[str, dict] = {}
    for p in parts:
        if (asked := p.get("fetch")) is not None:
            items.setdefault(_same(asked) if asked["ok"] else f"-{p['candidate_id']}", {"name": p["cand_name"], "source": p["source_url"], **asked})
    if not any(i["ok"] for i in items.values()):
        return {}
    listed = {"format": 1, "limit_mb": fetchable.LIMIT_MB, "items": list(items.values())}
    return {compose.FETCH: Path(__file__).with_name("fetch_items.py").read_text(encoding="utf-8"),
            "fetch.json": json.dumps(listed, ensure_ascii=False, indent=1) + "\n"}


def files(db: Db, setup: dict) -> tuple[str, str]:
    """(컴포즈, 설계도). 여는 주소의 토큰만 부를 때마다 다르다. 판을 고정할 때 한 번 부르고 그 글을 둔다. 안내 글은 여기서 넣어 둔다."""
    parts = apart([p if p["package"] else {**p, "fetch": compose.fetching(db, p["scan"])} for p in packages(db, setup["setup_id"])])
    every = shelf.shelf(db, db.one("SELECT * FROM research_case WHERE case_id = %s", setup["case_id"]))["items"]
    said = picks.said(every)
    told = [{**p, "reason": said[p["candidate_id"]]} for p in parts]  # 안내 글과 고른 이유 문서가 같은 말을 하게
    similar = alike_text.lines(alike.of_case(db, setup["case_id"], {p["candidate_id"] for p in parts}), engine_home.module("bundle")._md)
    first = example.get(db, setup["setup_id"], example.mark(wanted(db, setup["setup_id"])))
    address = f"http://127.0.0.1:{PORT}/?token={secrets.token_hex(16)}" if built(parts) else None
    agents = agent_text.files(setup, parts, first, address is not None, REASONS)
    blueprint = {
        "case_id": setup["case_id"], "setup_version": setup["version_no"],
        "parts": [{"candidate_id": p["candidate_id"], "slot": p["slot_name"], "name": p["cand_name"], "grade": p["grade"],
                   "source_url": p["source_url"], "layer": layers.place(p["package"])["layer"],
                   "package": p["package"] and {k: v for k, v in p["package"].items() if k != "sha256"},
                   "scan": {"scan_id": p["scan"]["scan_id"], "maint_score": p["scan"]["maint_score"],
                            "note": p["scan"]["fail_reason"], "scanned_at": p["scan"]["scanned_at"].isoformat()}}
                  for p in parts],
        "not_in_compose": [p["cand_name"] for p in parts if not p["package"]],
        "fetches": [p["cand_name"] for p in parts if (p.get("fetch") or {}).get("ok")],
        # 부품이 아니다. 설명은 구상 원문이 섞일 수 있어 이름만 적는다
        "model_known": {"label": known.LABEL, "items": known.unchecked(db, setup["case_id"])},
        "readme_ref": blobs.put(db, "text/markdown", guide.text(setup, told, first, needs.of_case(db, setup["case_id"]), _told(db, setup), fits.told(wanted(db, setup["setup_id"])), address, gloss.of_case(db, setup["case_id"])[0], REASONS, similar, agent_text.lines(agents))),
        "reasons_ref": blobs.put(db, "text/markdown", picks.of_setup(db, setup, every, parts, compose.parts(db, setup["setup_id"]))),
        "file_refs": {name: blobs.put(db, "text/plain", body) for name, body in (layer_files(parts, first) | fetch_files(parts) | agents).items()},
        "example_ref": first and blobs.put(db, "application/json", first.model_dump_json()),
        "example_file": first and f"work/{example.FILE[first.registry]}",
    }
    return compose_text(setup, address), json.dumps(blueprint, ensure_ascii=False, indent=1) + "\n"


def _told(db: Db, setup: dict) -> str:
    return usage.told(usage.of_case(db, setup["case_id"])["models"])


def freeze(db: Db, setup_id: int, user_id: int) -> dict:
    """검사를 다시 보고, 초안이면 파일을 만들어 판을 고정한다."""
    setup = compose.get(db, setup_id, lock=True)
    check_scans(db, setup, user_id)
    if setup["status"] == "draft":
        # 깔 꾸러미도 받을 저장소도 없는 셋업은 고정하지 않는다. 이미 고정한 판은 그대로 준다
        if not wanted(db, setup_id) and not any(compose.repo_url(p["source_url"]) for p in packages(db, setup_id)):
            raise Conflict(compose.NO_TOOL)
        fits.stop(wanted(db, setup_id))
        made, blueprint = files(db, setup)
        compose.fix(db, setup_id, blobs.put(db, "application/yaml", made),
                    blobs.put(db, "application/json", blueprint))
    return compose.get(db, setup_id)


def download(db: Db, setup_id: int, user_id: int) -> bytes:
    """검사를 다시 보고, 처음이면 판을 고정한 뒤 파일을 묶는다. 고정된 판도 그 뒤에 불통과가 나왔으면 주지 않는다."""
    setup = freeze(db, setup_id, user_id)
    blueprint = blobs.get(db, setup["blueprint_ref"])
    seen = blobs.fields(blueprint)
    # 안내 글이 생기기 전에 고정한 판은 지금 만든다. 보관 기한이 지나 지운 글은 다시 만들지 않는다
    readme = blobs.get(db, seen["readme_ref"]) if "readme_ref" in seen else guide.text(setup, packages(db, setup_id), None, needs.of_case(db, setup["case_id"]), _told(db, setup))
    first = blobs.fields(blobs.get(db, seen.get("example_ref")))
    # 편집 화면이 생기기 전에 고정한 판은 예제가 맨 위 폴더에 있다
    more = {seen.get("example_file") or example.FILE[first["registry"]]: first["code"]} if first else {}
    more |= {name: blobs.get(db, ref) for name, ref in seen.get("file_refs", {}).items()}
    # 이 문서가 생기기 전에 고정한 판에는 없다. 그 판의 파일은 그대로 둔다
    return pack({"README.md": readme, REASONS: blobs.get(db, seen.get("reasons_ref")), **more, "docker-compose.yml": blobs.get(db, setup["compose_ref"]), "blueprint.json": blueprint})


def pack(named: dict[str, str | None]) -> bytes:
    """없는 파일은 뺀다. 시각을 고정해 묶어, 두 번 받아도 sha256 이 같다."""
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_STORED) as z:
        for name, body in named.items():
            if body is not None:
                info = zipfile.ZipInfo(name, (2026, 1, 1, 0, 0, 0))
                info.create_system = 3  # 만든 운영체제 칸. 비우면 윈도에서 만든 것만 바이트가 달라진다
                z.writestr(info, body.encode())
    return out.getvalue()
