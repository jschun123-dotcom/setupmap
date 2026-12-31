"""환경 카드를 저장소에서 읽어 채우기 (점검 26번)."""
import pytest
from research_kit import rows

REPO = "https://github.com/demo/plants"


def test_reads_only_what_is_there(me, web, db):
    web.files = {"requirements.txt": "fastapi\nnumpy==2.0 # 비밀 메모", "package.json": '{"dependencies": {"react": "19"}}'}
    got = me.post("/env-card/suggest", {"url": REPO + "?tab=readme"}).json()
    assert got == {"language": "Python, JavaScript", "framework": "FastAPI, React", "dependencies": "fastapi, numpy, react",
                   "read": ["requirements.txt", "package.json"], "broken": []}
    assert web.urls() == ["https://api.github.com/repos/demo/plants/contents/", "https://raw.githubusercontent.com/demo/plants/HEAD/requirements.txt",
                          "https://raw.githubusercontent.com/demo/plants/HEAD/package.json"]
    at = [t for u, t in web.asked if "raw." in u and not u.endswith("robots.txt")]
    assert at[1] - at[0] >= 1  # 요청 간격
    assert rows(db, "SELECT * FROM env_card") == []  # 저장은 사람이 한다
    assert me.put("/env-card", {k: got[k] for k in ("language", "framework", "dependencies")}).status_code == 200


def test_files_from_my_computer_need_no_internet(me, web):
    got = me.post("/env-card/suggest", {"files": [{"name": "a\\b/requirements.txt", "text": "\n".join(f"part-{n:04}" for n in range(400))}]}).json()
    assert web.asked == [] and len(got["dependencies"]) <= 2000 and got["dependencies"].endswith(tuple("0123456789")) and got["framework"] is None
    assert me.post("/env-card/suggest", {"files": [{"name": "메모.txt", "text": "가"}]}).json()["language"] is None


def test_a_folder_with_several_lists(me):
    """폴더째 고르면 이름이 같은 파일이 여럿 온다. 하나가 다른 것을 덮지 않는다."""
    files = [("requirements.txt", "numpy"), ("requirements.txt", "astropy\nnumpy"), ("requirements-dev.txt", "pytest"), ("environment.yaml", "dependencies: [python=3.12, gdal]"),
             ("pyproject.toml", "[project"), ("uv.lock", "requires-python = '>=3.11'")]
    got = me.post("/env-card/suggest", {"files": [{"name": n, "text": t} for n, t in files]}).json()
    assert got == {"language": "Python 3.12", "framework": None, "dependencies": "numpy, astropy, pytest, gdal",
                   "read": ["requirements.txt", "requirements-dev.txt", "environment.yaml"], "broken": ["pyproject.toml"]}


def test_lock_file_alone_gives_only_what_the_project_asked_for(me):
    lock = """requires-python = ">=3.12"
[[package]]
name = "mine"
source = { virtual = "." }
dependencies = [{ name = "fastapi" }, { name = "lightkurve" }]
[[package]]
name = "fastapi"
source = { registry = "https://pypi.org/simple" }
dependencies = [{ name = "starlette" }]
"""
    got = me.post("/env-card/suggest", {"files": [{"name": "uv.lock", "text": lock}]}).json()
    assert (got["language"], got["framework"], got["dependencies"]) == ("Python 3.12", "FastAPI", "fastapi, lightkurve")


def test_what_it_will_not_open(me, web, db):
    for url in ("https://gitlab.com/a/b", "http://127.0.0.1/a", "https://github.com/a/b/blob/main/x.py", "가"):
        assert me.post("/env-card/suggest", {"url": url}).status_code == 422
    assert web.asked == []
    web.robots["api.github.com"] = "User-agent: *\nDisallow: /"
    r = me.post("/env-card/suggest", {"url": REPO})
    assert r.status_code == 409 and "robots" in r.json()["message"]


def test_no_interval_no_request(me, web, db):
    with db.tx() as t:
        t.run("UPDATE service_setting SET setting_value = NULL WHERE setting_key = 'crawl.min_interval_ms'")
    assert me.post("/env-card/suggest", {"url": REPO}).status_code == 409 and web.urls() == []


@pytest.mark.parametrize("body", [{}, {"url": REPO, "files": [{"name": "a", "text": ""}]}, {"files": []}, {"files": [{"name": "a", "text": "a" * 200_001}]}])
def test_one_of_the_two(me, body):
    assert me.post("/env-card/suggest", body).status_code == 422
