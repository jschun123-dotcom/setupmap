"""셋업 구성·검사·내려받기 (quickstart Q6, FR-060·061·062·065·066). 바깥 서비스는 가짜 서버로 흉내 낸다."""
import hashlib
import io
import json
import re
import shutil
import zipfile
from types import SimpleNamespace
from urllib.parse import unquote

import httpx
import pytest
import yaml

from fogmap_web import layers
from fogmap_web.auth.policy import Principal
from fogmap_web.integrations import engine_home
from fogmap_web.integrations.llm.fake import REPLIES
from fogmap_web.modules.m10_setups import agent_text, blobs, bundle, compose, fetch_items, fits, guide, scans
from fogmap_web.modules.m11_scan import fetchable
from fogmap_web.modules.m11_scan import service as scan

N = 900000000
ASK = fits._ask  # 시험마다 막아 두기 전의 진짜
IDEA = "태양 폭발 예보 대시보드"  # 시연 조사 건 4 의 구상


class Outside:
    """PyPI·npm·GitHub·Scorecard·OSV 흉내. down 에 넣은 곳은 500."""

    def __init__(self):
        self.vulnerable, self.down, self.asked = set(), set(), []

    def __call__(self, request):
        host, path = request.url.host, unquote(request.url.path)
        self.asked.append(host + path)
        if host in self.down:
            return httpx.Response(500)
        if host == "api.osv.dev":
            purls = [q["package"]["purl"] for q in json.loads(request.content)["queries"]]
            return httpx.Response(200, json={"results": [
                {"vulns": [{"id": "GHSA-demo"}]} if p in self.vulnerable else {} for p in purls]})
        if host == "pypi.org":
            asked = path.split("/")[3:-1]  # /pypi/이름/판/json 이면 그 판
            return httpx.Response(200, json={"info": {"version": asked[0] if asked else "1.2.3", "project_urls": {
                "Source": "https://github.com/demo/tool/"}}})
        if host == "registry.npmjs.org":
            return httpx.Response(200, json={"version": "4.5.6", "repository": {"url": "git+https://github.com/demo/web.git"}})
        if host == "api.scorecard.dev":
            return httpx.Response(200, json={"date": "2026-12-01", "score": 6.1, "checks": [{"name": "Maintained", "score": 9}]})
        if path.endswith("/dependency-graph/sbom"):
            return httpx.Response(200, json={"sbom": {"packages": [
                {"name": n, "externalRefs": [{"referenceType": "purl", "referenceLocator": u}]} for n, u in (
                    ("dep", "pkg:pypi/dep@2.0"), ("loose", "pkg:pypi/loose"), ("ci", "pkg:githubactions/actions/x@v4"),
                    ("self", "pkg:github/demo/repo@main"))]}})
        if host == "api.github.com":
            return httpx.Response(200, json={"pushed_at": "2026-12-01T00:00:00Z", "archived": False,
                                             "full_name": path.removeprefix("/repos/")})
        return httpx.Response(404)


@pytest.fixture
def outside(monkeypatch):
    fake = Outside()
    monkeypatch.setattr(scan, "transport", httpx.MockTransport(fake))
    monkeypatch.setattr(scans, "_later", {})
    monkeypatch.setattr(scans, "_checked", {})
    return fake


@pytest.fixture
def me(demo, call, outside):
    """조사 건 4(선택 확정)의 두 후보에 PyPI 와 GitHub 주소를 달아 둔다."""
    with demo.tx() as t:
        for cand, url in ((41, "https://github.com/demo/repo"), (42, "https://pypi.org/project/Color_Map/")):
            t.run("UPDATE research_event SET page_url = %s WHERE candidate_id = %s AND event_kind = 'open'", url, N + cand)
    return call(Principal("session", N + 1))


def make(me):
    r = me.post(f"/cases/{N + 4}/setups", {})
    assert r.status_code == 201
    return r.json()["setup_id"]


def scan_all():
    while scans.run_next():
        pass


def rows(db, sql, *args):
    with db.read() as r:
        return r.all(sql, *args)


def test_setup_starts_locked(me, demo):
    s = me.get(f"/setups/{make(me)}").json()
    assert (s["version_no"], s["status"]) == (1, "draft")
    assert {(p["candidate_id"] - N, p["grade"], p["included"], p["scan"]["state"]) for p in s["parts"]} == {
        (41, "required", True, "pending"), (42, "required", True, "pending")}
    assert all(p["badge_text"] == "열어 본 출처 1곳" and p["source_url"] and p["reason"] for p in s["parts"])
    assert s["gate_g5"]["gate_id"] == "G5" and sorted(s["gate_g5"]["targets"]) == [N + 41, N + 42]
    assert rows(demo, "SELECT status FROM research_case WHERE case_id = %s", N + 4) == [{"status": "setup"}]


def test_pressing_twice_makes_one(me):
    first = make(me)
    assert make(me) == first
    again = me.post(f"/cases/{N + 4}/setups", {"base_setup_id": first}).json()
    assert (again["version_no"], again["base_setup_id"]) == (2, first)


def test_only_from_a_confirmed_choice(me):
    assert me.post(f"/cases/{N + 3}/setups", {}).status_code == 409  # 아직 초안 선택
    assert me.post(f"/cases/{N + 4}/setups", {"base_setup_id": N + 1}).status_code == 404  # 다른 조사 건의 셋업


def test_cannot_is_a_condition(me, demo):
    with demo.tx() as t:
        t.insert("case_input", case_id=N + 4, field="cannot", value="SunPy", source="human")
    parts = {p["candidate_id"] - N: p for p in me.get(f"/setups/{make(me)}").json()["parts"]}
    assert (parts[41]["included"], parts[42]["included"]) == (True, False)
    assert "쓸 수 없는 것" in parts[42]["conflict_warning"]


def test_unplanned_candidates_are_still_shown(me, monkeypatch):
    monkeypatch.setitem(REPLIES, "setup_plan", lambda _: {"parts": []})
    assert {p["grade"] for p in me.get(f"/setups/{make(me)}").json()["parts"]} == {"optional"}


def opens_the_screen(compose, readme):
    """docker compose up 한 줄이면 이 컴퓨터에서만 열리는 화면이 뜨고, README 첫머리에 그 주소가 있다."""
    [box] = compose["services"].values()
    assert box["build"] == "." and box["image"].startswith("fogmap-setup-") and compose["name"]
    [port] = box["ports"]
    here, outer, _ = port.split(":")
    token = box["environment"]["JUPYTER_TOKEN"]
    address = f"http://127.0.0.1:{outer}/?token={token}"
    assert here == "127.0.0.1" and re.fullmatch("[0-9a-f]{32}", token) and box["environment"]["FOGMAP_OPEN"] == address
    assert box["volumes"] == ["./work:/setup/work"]  # 이름 붙인 볼륨이 아니라 내 폴더라 상자를 지워도 남는다
    steps = readme.splitlines()[:3]
    assert [x[:2] for x in steps] == ["1.", "2.", "3."] and "압축" in steps[0] and "`docker compose up`" in steps[1] and f"<{address}>" in steps[2]
    return token


def test_scan_then_download_twice_is_the_same_file(me, demo):
    n = make(me)
    with demo.tx() as t:
        t.insert("item_need", candidate_id=N + 42, seq=1, needs_candidate_id=N + 41, what="NOAA GOES X선 세기", reason="그릴 값이 있어야 함")
    assert me.post(f"/setups/{n}/download").status_code == 409  # 검사 대기
    scan_all()
    s = me.get(f"/setups/{n}").json()
    assert s["gate_g5"] is None and {p["scan"]["state"] for p in s["parts"]} == {"passed"}
    assert {p["health"] for p in s["parts"]} == {9}
    first, second = me.post(f"/setups/{n}/download"), me.post(f"/setups/{n}/download")
    assert first.status_code == 200 and first.headers["content-type"] == "application/zip"
    assert hashlib.sha256(first.content).digest() == hashlib.sha256(second.content).digest()
    with zipfile.ZipFile(io.BytesIO(first.content)) as z:
        made, blueprint = yaml.safe_load(z.read("docker-compose.yml")), z.read("blueprint.json").decode()
        readme, code = z.read("README.md").decode(), z.read("work/example.py").decode()
        start = json.loads(z.read("work/start.ipynb"))
        assert ".env.example" not in z.namelist() and b".env" not in z.read("docker-compose.yml")  # 채울 설정이 없으면 파일도 말도 없다
        assert readme.count("셋업에는 실제로 열어 본 것만 들어갑니다") == 1
        project, general = json.loads(z.read("project.json")), json.loads(z.read("general.json"))
        built = z.read("Dockerfile").decode()
        assert "def put(" in z.read("fit.py").decode()  # 화면 없는 판과 CPU 판으로 바꾸는 글
    for said in ("opencv-python-headless", "pip install opencv-python`", "ARG TORCH=gpu", "gpus: all"):  # 무엇을 바꿨고 어떻게 되돌리나
        assert said in readme
    assert "ARG TORCH=cpu" in built
    assert "%run example.py" in [line for c in start["cells"] for line in c["source"].splitlines()]
    assert "Color_Map" in code and "- `found`: 1\n" in readme
    for said in ("층: 프로젝트", "먼저 있어야 하는 것(언어 모델의 추론): NOAA GOES X선 세기 (그릴 값이 있어야 함)", "고른 이유: 태양 활동과 폭발을 살피는 데 쓰는 값이 있음", "고른 이유: GOES X선 기록을 읽고 그리는 예가 있음", "<https://pypi.org/project/Color_Map/>"):
        assert said in readme
    assert readme.index("### SunPy") < readme.index("## 직접 받아야 하는 부품") < readme.index("### NOAA GOES X선 세기")
    assert IDEA not in readme and "살피는 데" not in blueprint  # 이유는 지울 수 있는 글에만
    opens_the_screen(made, readme)
    assert [(p["name"], p["version"]) for p in project["locked"]] == [("Color_Map", "1.2.3")]
    assert general["layer"] == "general" and "space.json" not in built
    assert built.index("general.json") < built.index("project.json") < built.index("start.py")
    assert json.loads(blueprint)["not_in_compose"] == ["NOAA GOES X선 세기"]
    assert IDEA not in blueprint and json.loads(blueprint)["case_id"] == N + 4
    [row] = rows(demo, "SELECT status, compose_ref, blueprint_ref FROM setup_version WHERE setup_id = %s", n)
    assert row["status"] == "fixed" and rows(demo, "SELECT body FROM file_blob WHERE ref = %s", row["blueprint_ref"])
    assert me.patch(f"/setups/{n}", {"ops": [{"op": "exclude", "candidate_id": N + 41}]}).status_code == 409


PINNED = {"ok": True, "code": "ok", "why": "", "kind": "repo", "folder": "github-demo-repo", "source": "https://github.com/demo/repo", "license": "MIT",
          "size": 900_000, "commit": "a" * 40, "tree": "b" * 40, "repo": "demo/repo"}


def _setup_with(me, monkeypatch, found):
    """꾸러미가 아닌 부품(41)을 물은 답이 found 인 셋업. (화면의 층, 묶음의 파일들)"""
    monkeypatch.setattr(fetchable, "look", lambda urls: found)
    n = make(me)
    scan_all()
    shown = {p["candidate_id"] - N: p["layer"] for p in me.get(f"/setups/{n}").json()["parts"]}
    with zipfile.ZipFile(io.BytesIO(me.post(f"/setups/{n}/download").content)) as z:
        return n, shown, {name: z.read(name).decode() for name in z.namelist()}


def test_what_one_command_can_get_is_in_the_bundle(me, monkeypatch):
    n, shown, files = _setup_with(me, monkeypatch, PINNED)
    assert (shown[41]["layer"], shown[41]["title"]) == ("none", "명령 한 번으로 받음") and "MIT" in shown[41]["why"] and shown[42]["layer"] == "project"
    listed, readme = json.loads(files["fetch.json"]), files["README.md"]
    assert listed["items"] == [{"name": "NOAA GOES X선 세기", **PINNED}] and listed["limit_mb"] == fetchable.LIMIT_MB
    assert "def get_repo(" in files["fetch.py"] and json.loads(files["blueprint.json"])["fetches"] == ["NOAA GOES X선 세기"]
    assert readme.index("## 명령 한 번으로 받는 부품") < readme.index("python fetch.py") < readme.index("### NOAA GOES X선 세기") < readme.index("### SunPy")
    assert "a" * 40 in readme and "## 직접 받아야 하는 부품" not in readme
    assert me.get(f"/setups/{n}").json()["parts"][0]["layer"]["title"] == "명령 한 번으로 받음"  # 고정한 뒤에도


def _repo(name, commit="a" * 40, folder=None):
    return {**PINNED, "source": f"https://github.com/{name}", "repo": name, "commit": commit, "folder": folder or "github-" + name.replace("/", "-")}


def test_different_things_with_one_folder_name_are_all_got(me, demo, monkeypatch):
    """a-b/c 와 a/b-c 는 폴더 이름이 같아 하나가 말없이 빠지던 일(PR #401 검토 1). 안내 글과 받을 목록의 폴더도 같아야 한다."""
    with demo.tx() as t:
        t.run("UPDATE research_event SET page_url = 'https://github.com/a/b-c' WHERE candidate_id = %s AND event_kind = 'open'", N + 42)
    monkeypatch.setattr(fetchable, "look", lambda urls: _repo("a/b-c" if "b-c" in urls[0] else "a-b/c"))
    n = make(me)
    scan_all()
    with zipfile.ZipFile(io.BytesIO(me.post(f"/setups/{n}/download").content)) as z:
        items, readme = json.loads(z.read("fetch.json"))["items"], z.read("README.md").decode()
    assert {i["source"] for i in items} == {"https://github.com/a/b-c", "https://github.com/a-b/c"} and len({i["folder"] for i in items}) == 2
    assert all(f"`work/downloads/{fetch_items.checked_folder(i['folder'])}`" in readme for i in items)


@pytest.mark.parametrize("one, other, count", [
    (_repo("o/x"), _repo("o/x"), 1), (_repo("o/x"), _repo("o/x", "b" * 40), 2), (_repo("a-b/c"), _repo("a/b-c"), 2),
    (_repo("o/X"), _repo("o-/x", folder="github-o-x"), 2)])
def test_the_same_thing_is_the_same_address_and_version(one, other, count):
    parts = bundle.apart([{"candidate_id": k, "cand_name": str(k), "source_url": None, "fetch": f} for k, f in enumerate((one, other))])
    items = json.loads(bundle.fetch_files(parts)["fetch.json"])["items"]
    assert len(items) == len({i["folder"].lower() for i in items}) == count
    assert items[0]["folder"] == one["folder"]  # 먼저 온 것의 이름은 그대로


def _folders(*fetches):
    parts = bundle.apart([{"candidate_id": k, "cand_name": str(k), "source_url": None, "fetch": f} for k, f in enumerate(fetches)])
    items = json.loads(bundle.fetch_files(parts)["fetch.json"])["items"]
    assert len({i["folder"].lower() for i in items}) == len(items) and all(fetch_items.checked_folder(i["folder"]) for i in items)
    return [p["fetch"]["folder"] for p in parts]


def test_a_made_up_folder_name_is_also_taken():
    """부딪쳐 새로 지은 이름이 다른 항목의 원래 이름과 다시 부딪치던 일(PR #401 검토 2). 어느 쪽이 먼저 와도 셋 다 따로여야 한다."""
    one, two = _repo("a-b/c"), _repo("a/b-c")
    made = _folders(one, two)[1]
    third = _repo("o/third", folder=made.upper().replace("GITHUB", "github"))  # 크고 작은 글자만 달라도 같은 폴더다
    after, before = _folders(one, two, third), _folders(one, third, two)
    assert len(set(map(str.lower, after))) == len(set(map(str.lower, before))) == 3
    assert after[:2] == [one["folder"], made] and before[:2] == [one["folder"], third["folder"]]
    assert _folders(one, two, third, two)[3] == made  # 같은 것이 다시 나오면 같은 폴더
    again = _repo("o/fourth", folder=before[2])
    assert len(set(map(str.lower, _folders(one, third, again, two)))) == 4  # 두 번째로 지은 이름도 이미 쓰임


def test_what_cannot_be_got_says_why(me, monkeypatch):
    _, shown, files = _setup_with(me, monkeypatch, {"ok": False, "code": "size", "why": "크기가 상한을 넘음"})
    assert (shown[41]["title"], shown[41]["why"]) == ("직접 받아야 함", "크기가 상한을 넘음")
    assert "fetch.py" not in files and "fetch.py" not in files["README.md"]  # 받을 것이 없으면 파일도 말도 없다
    assert "- 직접 받아야 하는 까닭: 크기가 상한을 넘음" in files["README.md"] and "git clone https://github.com/demo/repo" in files["README.md"]


def test_a_setup_fixed_before_the_script_does_not_promise_it(me, demo, monkeypatch):
    n, _, _ = _setup_with(me, monkeypatch, PINNED)
    with demo.tx() as t:
        ref = t.scalar("SELECT blueprint_ref FROM setup_version WHERE setup_id = %s", n)
        old = json.loads(blobs.get(t, ref))
        del old["fetches"]
        t.run("UPDATE setup_version SET blueprint_ref = %s WHERE setup_id = %s", blobs.put(t, "application/json", json.dumps(old)), n)
    assert {p["layer"]["title"] for p in me.get(f"/setups/{n}").json()["parts"]} == {"직접 받음", "프로젝트"}


def test_not_knowing_does_not_hold_the_scan(me, outside, monkeypatch):
    """받을 수 있는지 묻지 못해도 검사는 끝나고, 확인하지 못했다고 적는다."""
    asked = scan._json
    monkeypatch.setattr(scan, "_json", lambda client, method, url, **kw: (_ for _ in ()).throw(scan.NotRun("x")) if url.endswith("/repos/demo/repo") else asked(client, method, url, **kw))
    n = make(me)
    scan_all()
    s = me.get(f"/setups/{n}").json()
    assert s["gate_g5"] is None and next(p for p in s["parts"] if p["candidate_id"] == N + 41)["layer"]["why"] == fetchable.UNCHECKED["why"]


def test_versions_that_clash_make_no_file(me, demo, monkeypatch):
    """안 풀리는 것이 분명하면 막고 무엇을 바꿀지 말한다. 셋업은 초안으로 남아 고칠 수 있다."""
    asked = []
    clash = SimpleNamespace(state="clash", told="판이 서로 부딪침: Color_Map 1.2.3, b 2.0. 낮추면 풀리는 판: Color_Map 1.1")
    monkeypatch.setattr(fits, "_ask", lambda packages: asked.append(packages) or clash)
    n = make(me)
    scan_all()
    refused = me.post(f"/setups/{n}/download")
    assert refused.status_code == 409 and "Color_Map 1.1" in refused.json()["message"]
    assert rows(demo, "SELECT status, compose_ref FROM setup_version WHERE setup_id = %s", n) == [{"status": "draft", "compose_ref": None}]
    assert asked == [(("Color_Map", "1.2.3"),)]  # 표를 잠그기 전에 물은 답을 다시 쓴다


def test_a_setup_fixed_before_the_check_still_opens(me, monkeypatch):
    """이 검사가 생기기 전에 고정한 셋업은 지금 보면 안 풀려도 막지 않고, 다시 묻지도 않고, 같은 파일을 준다."""
    n = make(me)
    scan_all()
    first = me.post(f"/setups/{n}/download")
    monkeypatch.setattr(fits, "_seen", {})
    monkeypatch.setattr(fits, "_ask", lambda packages: pytest.fail("고정한 셋업을 다시 물음"))
    again = me.post(f"/setups/{n}/download")
    assert first.status_code == again.status_code == 200 and first.content == again.content
    assert me.get(f"/setups/{n}").status_code == 200


@pytest.fixture
def raise_base(tmp_path, monkeypatch):
    """범용 셋업의 판과 pillow 의 판을 올린 것처럼 만든다."""
    def go():
        shutil.copytree(layers.HOME, tmp_path / "layers")
        general = json.loads((layers.HOME / "general.json").read_text(encoding="utf-8")) | {"version": "9.9.9"}
        next(p for p in general["locked"] if p["name"] == "pillow").update(version="99.0", sha256=["f" * 64])
        (tmp_path / "layers/general.json").write_text(json.dumps(general), encoding="utf-8")
        monkeypatch.setattr(layers, "HOME", tmp_path / "layers")
    return go


def _pillow_in(content: bytes) -> str:
    with zipfile.ZipFile(io.BytesIO(content)) as z:
        return next(p["version"] for p in json.loads(z.read("general.json"))["locked"] if p["name"] == "pillow")


@pytest.mark.parametrize("picked", ["Color_Map", "pillow"])
def test_a_fixed_setup_is_the_same_file_after_the_base_moves(me, demo, raise_base, picked):
    """범용의 판을 올려도 이미 고정한 셋업은 그대로 열리고 같은 파일이다. 범용에 든 부품을 고른 셋업도 같다. 새로 만든 셋업만 새 판을 쓴다."""
    with demo.tx() as t:
        t.run("UPDATE research_event SET page_url = %s WHERE candidate_id = %s AND event_kind = 'open'", f"https://pypi.org/project/{picked}/", N + 42)
    n, old = make(me), layers.pinned("pillow")
    scan_all()
    before = me.post(f"/setups/{n}/download")
    assert before.status_code == 200 and _pillow_in(before.content) == old

    raise_base()
    assert me.get(f"/setups/{n}").status_code == 200
    after = me.post(f"/setups/{n}/download")
    assert after.status_code == 200 and after.content == before.content

    fresh = me.post(f"/cases/{N + 4}/setups", {"base_setup_id": n}).json()["setup_id"]
    scan_all()
    got = me.post(f"/setups/{fresh}/download")
    assert got.status_code == 200 and _pillow_in(got.content) == "99.0"


def test_a_setup_fixed_before_the_screen_is_the_same_file(me, demo):
    """편집 화면이 생기기 전에 고정한 셋업은 그때 파일 그대로다: 예제는 맨 위 폴더에, 화면의 파일은 없이."""
    n = make(me)
    scan_all()
    old = {"README.md": "옛 안내 글", "example.py": "print(1)", "Dockerfile": "FROM old\n", "docker-compose.yml": "services: {}\n"}
    with demo.tx() as t:
        ref = {name: blobs.put(t, "text/plain", body) for name, body in old.items() if name != "example.py"}
        first = blobs.put(t, "application/json", json.dumps({"setup_id": n, "registry": "pypi", "title": "t", "explain": "e", "code": "print(1)", "expect": []}))
        old["blueprint.json"] = json.dumps({"readme_ref": ref["README.md"], "file_refs": {"Dockerfile": ref["Dockerfile"]}, "example_ref": first})
        compose.fix(t, n, ref["docker-compose.yml"], blobs.put(t, "application/json", old["blueprint.json"]))
    got = me.post(f"/setups/{n}/download")
    with zipfile.ZipFile(io.BytesIO(got.content)) as z:
        assert {name: z.read(name).decode() for name in z.namelist()} == old


def test_the_oldest_setup_is_byte_for_byte_the_same(demo, call):
    """안내 글을 받을 때마다 만드는 옛 판. 편집 화면을 넣기 전(0.1.17)에 받은 파일의 sha256 과 같아야 한다."""
    got = call(Principal("session", N + 1)).post(f"/setups/{N + 1}/download")
    assert hashlib.sha256(got.content).hexdigest() == "b72bef53ce220d31d0616949dc3f8c1c2fdcd9a85f66e67f94cd825ede717dd7"


def test_the_old_guide_does_not_speak_of_the_screen():
    part = {"candidate_id": 1, "slot_name": "s", "cand_name": "c", "grade": "required", "reason": "r", "source_url": None, "conflict_warning": None,
            "scan": None, "package": {"registry": "pypi", "name": "tool", "version": "1.0"}}
    said = guide.text({"version_no": 1, "case_id": 1}, [part])
    assert said.startswith("# 안개지도 셋업 1판\n") and "docker compose up --build" in said and '-v "${PWD}:/setup"' in said
    assert "1번의 마지막 글에" in said and not {"JupyterLab", "work/", "127.0.0.1"} & set(re.findall(r"JupyterLab|work/|127\.0\.0\.1", said))


def test_each_setup_has_its_own_token(me):
    tokens = set()
    n = make(me)
    for base in (None, n):
        n = n if base is None else me.post(f"/cases/{N + 4}/setups", {"base_setup_id": base}).json()["setup_id"]
        scan_all()
        with zipfile.ZipFile(io.BytesIO(me.post(f"/setups/{n}/download").content)) as z:
            assert "token=" not in z.read("blueprint.json").decode()
            tokens.add(opens_the_screen(yaml.safe_load(z.read("docker-compose.yml")), z.read("README.md").decode()))
    assert len(tokens) == 2


def test_the_saved_example_is_the_same_file_after_the_base_moves(demo, call, raise_base):
    """저장된 예시 셋업(1판). 안내 글을 받을 때마다 만드는 옛 판이라 층이 바뀌면 달라질 수 있는 자리다."""
    visitor = call(Principal("session", N + 1))
    before = visitor.post(f"/setups/{N + 1}/download")
    raise_base()
    after = visitor.post(f"/setups/{N + 1}/download")
    assert visitor.get(f"/setups/{N + 1}").status_code == 200
    assert before.status_code == after.status_code == 200 and before.content == after.content


@pytest.mark.parametrize("answer, said", [(SimpleNamespace(state="ok", told="함께 풀리는 것을 확인함"), "함께 풀리는 것을 확인함"),
                                          (SimpleNamespace(state="unseen", told="못 봄: uv 가 없음"), "못 봄: uv 가 없음"), (None, "그 검사가 없음")])
def test_the_guide_says_whether_versions_fit(me, monkeypatch, answer, said):
    monkeypatch.setattr(fits, "_ask", lambda packages: answer)
    n = make(me)
    scan_all()
    with zipfile.ZipFile(io.BytesIO(me.post(f"/setups/{n}/download").content)) as z:
        assert said in z.read("README.md").decode()


def test_the_engine_check_is_the_one_used():
    """웹과 쓰던 AI 안의 셋업이 같은 함수를 쓰고, 푸는 파이썬이 셋업 이미지의 파이썬과 같다."""
    assert ASK((("--bad", "1"),)).state == "unseen" and engine_home.newest("resolve").together([], fits.PYTHON).state == "ok"
    assert layers.BLANK.startswith(f"python:{fits.PYTHON}")


def test_reasons_go_away_with_the_idea(me, demo):
    """보관 기한이 지나면 고른 이유가 든 안내 글과 문서만 사라지고 실행 파일은 남는다."""
    from fogmap_web.modules.m10_setups.anonymize import anonymize
    from fogmap_web.redact import Originals

    n = make(me)
    scan_all()
    before = me.post(f"/setups/{n}/download")
    with demo.tx() as t:
        anonymize(t, N + 4, Originals([IDEA]))
    assert not rows(demo, "SELECT 1 AS x FROM file_blob WHERE body LIKE %s", "%살피는 데 쓰는 값%")
    with zipfile.ZipFile(io.BytesIO(before.content)) as old, zipfile.ZipFile(io.BytesIO(me.post(f"/setups/{n}/download").content)) as new:
        assert "README.md" in old.namelist() and set(old.namelist()) - set(new.namelist()) == {"README.md", "고른_이유.md", "work/example.py"}
        assert old.read("docker-compose.yml") == new.read("docker-compose.yml")


def _files(me):
    n = make(me)
    scan_all()
    with zipfile.ZipFile(io.BytesIO(me.post(f"/setups/{n}/download").content)) as z:
        return {name: z.read(name).decode() for name in z.namelist()}


def test_the_folder_tells_the_users_ai_the_tools_and_versions(me):
    files = _files(me)
    said = files["AGENTS.md"]
    assert files["CLAUDE.md"] == "@AGENTS.md\n" and ".mcp.json" not in files
    for word in ("이 셋업에는 적지 않음", "`SunPy`, 판 `Color_Map==1.2.3`", "`NOAA GOES X선 세기`, 꾸러미가 아님", "docker compose up", "docker compose run --rm python python example.py", "`고른_이유.md`", "`README.md`"):
        assert word in said, word
    assert "@fogmap-setup/AGENTS.md" in files["README.md"].splitlines() and IDEA not in str(files)


def test_a_library_named_mcp_is_not_taken_for_a_server():
    """스킬·MCP 자리(7)에 든 것이라도 서버인지 확인된 적이 없으면 연결 설정을 만들지 않는다."""
    part = {"slot_id": 7, "slot_name": "스킬·MCP", "cand_name": "MCP Python SDK", "package": {"registry": "pypi", "name": "mcp", "version": "1.0"}}
    made = agent_text.files({"version_no": 1}, [part], None, True, "고른_이유.md")
    assert set(made) == {"AGENTS.md", "CLAUDE.md"} and "`mcp==1.0`" in made["AGENTS.md"] and "MCP 서버" not in made["AGENTS.md"] + "".join(agent_text.lines(made))


def test_an_image_with_only_older_engines_leaves_the_files_out(me, monkeypatch):
    real = engine_home.newest
    monkeypatch.setattr(engine_home, "newest", lambda name: None if name == "agent_files" else real(name))
    files = _files(me)
    assert not {"AGENTS.md", "CLAUDE.md", ".mcp.json"} & set(files) and "저절로 읽는" not in files["README.md"]


def test_old_fixed_setup_still_gets_a_guide(demo, call):
    """안내 글이 생기기 전에 고정한 판(시연 셋업 1, 설계도가 JSON 이 아님)."""
    got = call(Principal("session", N + 1)).post(f"/setups/{N + 1}/download")
    with zipfile.ZipFile(io.BytesIO(got.content)) as z:
        assert "고른 이유: 궤도 자료로 위성이 어디 있는지 셈함" in z.read("README.md").decode()


def test_vulnerable_part_blocks_until_removed(me, outside, demo):
    outside.vulnerable = {"pkg:pypi/color-map@1.2.3"}
    n = make(me)
    scan_all()
    part = next(p for p in me.get(f"/setups/{n}").json()["parts"] if p["candidate_id"] == N + 42)
    assert part["scan"]["state"] == "failed" and "GHSA-demo" in part["scan"]["reason"]
    blocked = me.post(f"/setups/{n}/download")
    assert (blocked.status_code, blocked.json()["gate_id"], blocked.json()["targets"]) == (409, "G5", [N + 42])
    assert {a["kind"] for a in blocked.json()["next_actions"]} == {"self"}  # 우회 버튼 없음
    assert rows(demo, "SELECT status FROM setup_version WHERE setup_id = %s", n) == [{"status": "draft"}]
    me.patch(f"/setups/{n}", {"ops": [{"op": "exclude", "candidate_id": N + 42}]})
    assert me.post(f"/setups/{n}/download").status_code == 200


@pytest.mark.parametrize("down", ["api.osv.dev", "api.github.com", "api.scorecard.dev", "pypi.org"])
def test_half_done_scan_is_not_a_pass(me, outside, demo, down):
    """취약점 조회만 되고 관리 점검이 안 된 때도, 그 반대도 '검사 전'이다."""
    outside.down = {down}
    n = make(me)
    scan_all()
    assert any(p["scan"]["state"] == "pending" for p in me.get(f"/setups/{n}").json()["parts"])
    assert not rows(demo, "SELECT 1 AS x FROM scan_result WHERE setup_id = %s AND candidate_id = %s", n, N + 42)
    assert me.post(f"/setups/{n}/download").status_code == 409
    outside.down = set()
    scans._later.clear()
    scan_all()
    assert me.post(f"/setups/{n}/download").status_code == 200


def test_same_second_pass_and_fail_counts_as_fail(me, demo):
    """Q6: 같은 시각의 검사 둘이면 번호가 큰 쪽(불통과)을 본다."""
    n = make(me)
    scan_all()
    with demo.tx() as t:
        at = t.scalar("SELECT MAX(scanned_at) AS at FROM scan_result WHERE setup_id = %s AND candidate_id = %s", n, N + 42)
        t.insert("scan_result", scan_id=t.next_id("scan_result"), setup_id=n, candidate_id=N + 42, vuln_found=True,
                 passed=False, fail_reason="뒤늦게 찾음", scanned_at=at)
    part = next(p for p in me.get(f"/setups/{n}").json()["parts"] if p["candidate_id"] == N + 42)
    assert part["scan"] == {"state": "failed", "reason": "뒤늦게 찾음"}
    assert me.post(f"/setups/{n}/download").status_code == 409


def test_fixed_setup_with_a_later_failure_is_not_given(me, demo):
    n = make(me)
    scan_all()
    assert me.post(f"/setups/{n}/download").status_code == 200
    with demo.tx() as t:
        t.insert("scan_result", scan_id=t.next_id("scan_result"), setup_id=n, candidate_id=N + 42, vuln_found=True,
                 passed=False, fail_reason="뒤늦게 찾음", scanned_at=demo.now())
    assert me.post(f"/setups/{n}/download").status_code == 409


def test_edit_parts(me, demo):
    n = N + 2  # 시연 셋업 2: 부품 51~54, 54 가 불통과
    ok = me.patch(f"/setups/{n}", {"ops": [{"op": "exclude", "candidate_id": N + 54}]}).json()
    assert ok["gate_g5"] is None
    bad = [{"op": "add", "candidate_id": N + 51}, {"op": "replace", "candidate_id": N + 51},
           {"op": "include", "candidate_id": N + 51, "replace_with": N + 52}]
    for op in bad:
        assert me.patch(f"/setups/{n}", {"ops": [op]}).status_code == 422
    everything = [{"op": "exclude", "candidate_id": N + c} for c in (51, 52, 53)]
    assert me.patch(f"/setups/{n}", {"ops": everything}).status_code == 422
    for op in ({"op": "add", "candidate_id": N + 41}, {"op": "replace", "candidate_id": N + 51, "replace_with": N + 41}):
        assert me.patch(f"/setups/{n}", {"ops": [op]}).status_code == 404  # 다른 조사 건의 후보


def test_replaced_part_waits_for_its_own_scan(me, demo):
    with demo.tx() as t:
        for number, name in ((61, "새 알림 부품"), (62, "안 열어 본 부품")):
            t.insert("candidate", candidate_id=N + number, case_id=N + 5, slot_id=5, first_scope_id=N + 5, cand_name=name,
                     origin="search", generality="general", item_key=f"demo-{number}", created_at=demo.now())
        t.insert("research_event", event_id=N + 611, case_id=N + 5, scope_id=N + 5, candidate_id=N + 61, event_kind="open",
                 page_url="https://www.npmjs.com/package/@demo/notify", site="www.npmjs.com", occurred_at=demo.now())
        t.insert("source_path", candidate_id=N + 61, open_event_id=N + 611)
    n = N + 2
    no = me.patch(f"/setups/{n}", {"ops": [{"op": "replace", "candidate_id": N + 54, "replace_with": N + 62}]})
    assert (no.status_code, no.json()["gate_id"]) == (409, "G2")
    s = me.patch(f"/setups/{n}", {"ops": [{"op": "replace", "candidate_id": N + 54, "replace_with": N + 61}]}).json()
    parts = {p["candidate_id"] - N: p for p in s["parts"]}
    assert (parts[54]["included"], parts[61]["included"], parts[61]["scan"]["state"]) == (False, True, "pending")
    assert parts[61]["grade"] == parts[54]["grade"] and s["gate_g5"]["targets"] == [N + 61]
    scan_all()
    with zipfile.ZipFile(io.BytesIO(me.post(f"/setups/{n}/download").content)) as z:
        built, compose_file, readme = (z.read(x).decode() for x in ("Dockerfile", "docker-compose.yml", "README.md"))
    # 노드 부품도 같은 화면에서 쓴다. work 폴더의 코드가 위로 올라가며 /setup/node_modules 를 찾는다
    assert '"--prefix", "/setup", "@demo/notify@4.5.6"' in built and "COPY --from=node /setup/node_modules /setup/node_modules" in built
    opens_the_screen(yaml.safe_load(compose_file), readme)


def test_what_a_repository_scan_keeps(outside):
    got = scan.examine("https://github.com/demo/repo")
    assert got.passed and "판을 알 수 없는 부품 1개" in got.note
    assert [p["purl"] for p in got.sbom["packages"]] == ["pkg:pypi/dep@2.0", "pkg:pypi/loose"]


def test_not_a_repository_is_unknown_with_a_reason(outside):
    got = scan.examine("https://data.example.org/set")
    assert (got.passed, got.maintained) == (True, None) and "저장소 아님" in got.note
    assert outside.asked == []


@pytest.mark.parametrize("url, want", [
    ("https://pypi.org/project/click/8.1.7/", ("pypi", "click")), ("https://www.npmjs.com/package/@a/b", ("npm", "@a/b")),
    ("https://pypi.org.evil.example/project/click", None), ("https://pypi.org/project/a%2F..%2Fb", None),
    ("https://example.org", None), (None, None), ("http://[", None)])
def test_package_address(url, want):
    assert scan.package_of(url) == want


def test_tokens_of_the_plan_are_kept(me, demo):
    make(me)
    assert [u["task"] for u in rows(demo, "SELECT task FROM llm_usage WHERE case_id = %s", N + 4)] == ["setup_plan"]


def test_only_a_repository_is_told_and_only_nothing_at_all_is_stopped(me, demo):
    """꾸러미가 없어도 저장소가 있으면 받는 법을 적어 주고, 둘 다 없을 때만 만들지 않는다."""
    n = make(me)
    got = me.get(f"/setups/{n}").json()
    assert got["no_tool"] is None and {p["candidate_id"] - N: p["installable"] for p in got["parts"]} == {41: False, 42: True}
    scan_all()
    got = me.patch(f"/setups/{n}", {"ops": [{"op": "exclude", "candidate_id": N + 42}]}).json()
    assert got["no_tool"]["blocks"] is False and "README.md" in got["no_tool"]["message"] and got["no_tool"]["slot"]

    with demo.tx() as t:  # 논문만 남음
        t.run("UPDATE research_event SET page_url = 'https://openalex.org/W1' WHERE candidate_id = %s AND event_kind = 'open'", N + 41)
    assert me.get(f"/setups/{n}").json()["no_tool"]["blocks"] is True
    refused = me.post(f"/setups/{n}/download")
    assert refused.status_code == 409 and "설치할 도구를 못 찾았습니다" in refused.text and me.get(f"/setups/{n}").json()["status"] == "draft"

    with demo.tx() as t:
        t.run("UPDATE research_event SET page_url = 'https://github.com/demo/repo' WHERE candidate_id = %s AND event_kind = 'open'", N + 41)
    first = me.post(f"/setups/{n}/download")
    assert first.status_code == 200
    with zipfile.ZipFile(io.BytesIO(first.content)) as z:
        readme = z.read("README.md").decode()
    assert "git clone https://github.com/demo/repo\n" in readme and "pip install git+https://github.com/demo/repo`" in readme
    with demo.tx() as t:  # 이미 고정한 판은 나중에 무엇이 바뀌어도 그대로 준다
        t.run("UPDATE setup_part SET included = FALSE WHERE setup_id = %s", n)
    assert me.get(f"/setups/{n}").json()["no_tool"] is None and me.post(f"/setups/{n}/download").status_code == 200


@pytest.mark.parametrize("url, want", [
    ("https://github.com/a/b.git", "https://github.com/a/b"), ("https://huggingface.co/datasets/a/b/", "https://huggingface.co/datasets/a/b"),
    ("https://huggingface.co/a/b", "https://huggingface.co/a/b"), ("https://github.com/a/b/issues", None), ("https://github.com/a/b;rm", None),
    ("https://openalex.org/W1", None), (None, None)])
def test_only_plain_repository_addresses_reach_the_command(url, want):
    from fogmap_web.modules.m10_setups.compose import repo_url
    assert repo_url(url) == want
