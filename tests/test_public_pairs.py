"""공개 프로젝트 사실 짝 계약(이슈 #141): 막을 주소 빼기, 고르기 규칙, 의존성 이름 읽기, 요청 간격, 짝 만들기.
네트워크 없음. 주소·저장소는 모두 가짜."""

import json

import pytest

from fogmap import public_pairs as pp


# ---------- 주소·막을 주소 ----------

@pytest.mark.parametrize("url,key", [
    ("https://github.com/Acme/Star-Map", "acme/star-map"),
    ("http://www.github.com/acme/star-map.git", "acme/star-map"),
    ("https://github.com/acme/star-map/", "acme/star-map"),
    ("https://github.com/acme/star-map/tree/main/src", "acme/star-map"),
    ("  https://github.com/acme/star-map#readme ", "acme/star-map"),
    ("https://gitlab.com/acme/star-map", None),
    ("https://github.com/acme", None),
    ("", None),
    (None, None),
])
def test_repo_key(url, key):
    assert pp.repo_key(url) == key


def test_block_file_and_matching(tmp_path):
    f = tmp_path / "block.txt"
    f.write_text("# 주석\n\nhttps://github.com/Blocked/Repo  메모\nhttps://example.org/proj/\n", encoding="utf-8")
    block = pp.load_block(f)
    assert block == ({"blocked/repo"}, {"example.org/proj"})
    for u in ("https://github.com/blocked/repo", "https://github.com/BLOCKED/Repo.git/", "https://github.com/blocked/repo/tree/x",
              "https://www.example.org/proj", "http://example.org/proj/sub/page"):
        assert pp.is_blocked(u, block), u
    for u in ("https://github.com/blocked/repo2", "https://github.com/other/repo", "https://example.org/project",
              "https://example.org/"):
        assert not pp.is_blocked(u, block), u


def row(title, repo, paper="p"):
    return {"paper_title": title, "repo_url": repo, "paper_url": paper}


def test_select_blocks_filters_dedupes_and_rotates():
    block = ({"blocked/one"}, set())
    rows = {
        "galax": [row("Galaxy morphology classification with images", "https://github.com/b/gal1"),
                  row("Galaxy zoo", "https://github.com/a/gal0"),
                  row("Galaxy secret", "https://github.com/Blocked/One"),
                  row("Intergalactic? no", "https://github.com/c/miss"),      # \bgalax 아님
                  row("Galaxy on gitlab", "https://gitlab.com/x/y"),
                  row("Galaxy and Mars", "https://github.com/d/shared")],
        "mars": [row("Mars rover", "https://github.com/d/shared"),             # 은하 쪽에서 이미 고름
                 row("Marshmallow", "https://github.com/e/marsh"),             # \bmars\b 아님
                 row("Mars terrain", "https://github.com/f/mars1")],
    }
    out, st = pp.select(rows, block, max_repos=10)
    repos = [r["repo"] for r in out]
    assert repos == ["a/gal0", "d/shared", "b/gal1", "f/mars1"]               # 낱말 차례로 돌아가며, 안은 주소 순
    assert [r["keyword"] for r in out] == ["galax", "mars", "galax", "mars"]   # 겹친 저장소는 먼저 담긴 쪽 하나
    assert st.pop("drained") == ["galax", "mars"]
    assert st == {"rows": 9, "title_miss": 2, "not_github": 1, "blocked": 1, "skipped": 0, "selected": 4}
    assert "blocked" not in json.dumps(out).lower()
    gal1 = next(r for r in out if r["repo"] == "b/gal1")
    assert gal1["purpose"].startswith("은하 사진 분류 모양 관련 연구 코드를 만들고 싶다.")
    assert gal1["purpose"].endswith("(논문: Galaxy morphology classification with images)")
    assert gal1["keyword"] == "galax" and gal1["domain"] == "space"


def test_select_skips_already_chosen_repos_and_keeps_arxiv():
    rows = {"galax": [{**row("Galaxy a", "https://github.com/o/old"), "paper_arxiv_id": "2101.00001"},
                      {**row("Galaxy b", "https://github.com/o/new"), "paper_arxiv_id": "2101.00002"}],
            "genom": [row("Genome assembly", "https://github.com/o/bio")]}
    out, st = pp.select(rows, (set(), set()), max_repos=10, skip={"o/old"})
    assert [r["repo"] for r in out] == ["o/new", "o/bio"] and st["skipped"] == 1
    assert out[0]["arxiv_id"] == "2101.00002" and out[1]["domain"] == "bio" and out[1]["arxiv_id"] is None


def test_select_needs_space_context_for_generic_words():
    rows = {"photometr": [row("Photometric stereo for shiny objects", "https://github.com/o/obj"),
                          row("Photometric redshifts of galaxies", "https://github.com/o/gal")],
            "spectroscop": [row("Raman spectroscopy of blood cells", "https://github.com/o/bio"),
                            row("Spectroscopic survey with the telescope", "https://github.com/o/tel")]}
    out, st = pp.select(rows, (set(), set()), max_repos=10)
    assert sorted(r["repo"] for r in out) == ["o/gal", "o/tel"] and st["title_miss"] == 2
    assert pp.title_ok("galax", "Galaxy zoo") and not pp.title_ok("nope", "Galaxy")


def fake_links(table):
    """보관본 필터 흉내: where 의 낱말과 offset·length 로 table[낱말] 을 잘라 줌"""
    import urllib.parse as up

    def get(url):
        q = dict(up.parse_qsl(url.split("?", 1)[1]))
        kw = q["where"].split("'%")[1].split("%'")[0]
        off, n = int(q["offset"]), int(q["length"])
        return {"rows": [{"row": r} for r in table.get(kw, [])[off:off + n]]}
    return get


def test_hf_rows_starts_at_offset():
    table = {"webgl": [row(f"WebGL {i}", f"https://github.com/o/r{i:03}") for i in range(250)]}
    got = pp.hf_rows("webgl", 120, fake_links(table), start=200)
    assert [r["repo_url"] for r in got] == [f"https://github.com/o/r{i:03}" for i in range(200, 250)]


def test_select_cli_state_continues_to_next_page(tmp_path, monkeypatch):
    real_check = pp.check_out
    monkeypatch.setattr(pp, "check_out", lambda path: real_check(path, tmp_path))
    monkeypatch.setattr(pp.time, "sleep", lambda s: None)
    table = {"webgl": [row(f"WebGL {i}", f"https://github.com/o/r{i:02}") for i in range(5)]}
    monkeypatch.setattr(pp, "_get_json", fake_links(table))
    (tmp_path / "b.txt").write_text("", encoding="utf-8")
    inc = tmp_path / "incoming"
    base = ["select", "--block", str(tmp_path / "b.txt"), "--domains", "webviz", "--rows", "2", "--state", str(inc / "st.json")]
    assert pp.main(base + ["--out", str(inc / "a.jsonl")]) == 0
    assert pp.main(base + ["--skip", str(inc / "a.jsonl"), "--out", str(inc / "b.jsonl")]) == 0
    assert pp.main(base + ["--skip", str(inc / "a.jsonl"), str(inc / "b.jsonl"), "--max", "1", "--out", str(inc / "c.jsonl")]) == 0
    assert pp.main(base + ["--skip", str(inc / "a.jsonl"), str(inc / "b.jsonl"), str(inc / "c.jsonl"),
                           "--out", str(inc / "d.jsonl")]) == 0
    got = [[r["repo"] for r in pp.read_jsonl(inc / f)] for f in ("a.jsonl", "b.jsonl", "c.jsonl", "d.jsonl")]
    assert got == [["o/r00", "o/r01"], ["o/r02", "o/r03"], ["o/r04"], []]
    st = json.loads((inc / "st.json").read_text(encoding="utf-8"))
    assert st["webgl"] == {"offset": 5, "end": True}


def test_select_cli_state_does_not_skip_rows_cut_by_max(tmp_path, monkeypatch):
    real_check = pp.check_out
    monkeypatch.setattr(pp, "check_out", lambda path: real_check(path, tmp_path))
    monkeypatch.setattr(pp.time, "sleep", lambda s: None)
    table = {"webgl": [row(f"WebGL {i}", f"https://github.com/o/r{i:02}") for i in range(4)]}
    monkeypatch.setattr(pp, "_get_json", fake_links(table))
    (tmp_path / "b.txt").write_text("", encoding="utf-8")
    inc = tmp_path / "incoming"
    base = ["select", "--block", str(tmp_path / "b.txt"), "--domains", "webviz", "--rows", "3", "--state", str(inc / "st.json")]
    assert pp.main(base + ["--max", "1", "--out", str(inc / "a.jsonl")]) == 0
    assert pp.main(base + ["--skip", str(inc / "a.jsonl"), "--out", str(inc / "b.jsonl")]) == 0
    assert [r["repo"] for r in pp.read_jsonl(inc / "b.jsonl")] == ["o/r01", "o/r02"]     # --max 로 못 고른 줄이 남음


def test_keywords_cover_domains():
    doms = {k[3] for k in pp.KEYWORDS}
    assert doms == set(pp.DOMAINS)
    assert len({k[0] for k in pp.KEYWORDS}) == len(pp.KEYWORDS)               # 필터 낱말 겹침 없음


def test_select_respects_max_and_empty():
    rows = {"galax": [row(f"Galaxy {i}", f"https://github.com/o/r{i}") for i in range(5)]}
    out, st = pp.select(rows, (set(), set()), max_repos=2)
    assert [r["repo"] for r in out] == ["o/r0", "o/r1"] and st["selected"] == 2
    assert pp.select({}, (set(), set()), 5)[0] == []


def test_select_cli_rejects_zero_max(tmp_path, capsys):
    (tmp_path / "b.txt").write_text("", encoding="utf-8")
    out = pp.ROOT / "incoming" / "runs" / "test-never-written.jsonl"
    assert pp.main(["select", "--block", str(tmp_path / "b.txt"), "--max", "0", "--out", str(out)]) == 1
    assert "--max" in capsys.readouterr().err and not out.exists()


# ---------- 출력 자리 ----------

def test_check_out_allows_only_incoming(tmp_path, monkeypatch):
    root = tmp_path / "repo"
    (root / "incoming").mkdir(parents=True)
    (root / "docs").mkdir()
    monkeypatch.chdir(root)
    inc = (root / "incoming").resolve()
    assert pp.check_out("incoming/runs/q26/a.jsonl", root) == inc / "runs" / "q26" / "a.jsonl"
    assert pp.check_out(root / "incoming" / "x.jsonl", root) == inc / "x.jsonl"
    assert pp.check_out("docs/../incoming/y.jsonl", root) == inc / "y.jsonl"
    for bad in ("docs/a.jsonl", "a.jsonl", "incoming", "incoming/../docs/a.jsonl", "incoming/runs/../../a.jsonl",
                "incoming2/a.jsonl", str(tmp_path / "elsewhere.jsonl")):
        with pytest.raises(pp.PairsError):
            pp.check_out(bad, root)


@pytest.mark.parametrize("cmd", [["select", "--block", "b.txt"], ["fetch", "r.jsonl"], ["pairs", "d.jsonl", "--repos", "r.jsonl"]])
def test_cli_refuses_out_outside_incoming(cmd, tmp_path, capsys):
    out = tmp_path / "out.jsonl"
    assert pp.main(cmd + ["--out", str(out)]) == 1
    assert "incoming" in capsys.readouterr().err and not out.exists()


# ---------- 의존성 이름 ----------

def test_requirements():
    text = """# 주석
numpy>=1.20
Scikit_Learn[extra]==1.0  # 끝 주석
astropy ; python_version>'3.8'
-r other.txt
--index-url https://x
git+https://github.com/a/b
torch @ https://download/torch.whl

numpy
"""
    assert pp.parse_deps("requirements.txt", text) == ["numpy", "scikit-learn", "astropy", "torch"]
    assert pp.parse_deps("sub/requirements-dev.txt", "pytest\n") == ["pytest"]


def test_pyproject():
    text = """
[project]
dependencies = ["healpy>=1.15", "matplotlib"]
[tool.poetry.dependencies]
python = "^3.9"
Astro_Query = "*"
"""
    assert pp.parse_deps("pyproject.toml", text) == ["healpy", "matplotlib", "astro-query"]
    assert pp.parse_deps("pyproject.toml", "[build-system]\nrequires=['x']\n") == []


def test_environment_yml():
    text = """name: env
channels:
  - conda-forge
dependencies:
  - python=3.9
  - conda-forge::astropy=5.0
  - numpy
  - pip:
    - photutils==1.0
prefix: /x
  - notadep
"""
    assert pp.parse_deps("environment.yml", text) == ["python", "astropy", "numpy", "pip", "photutils"]


def test_setup_py_and_cfg():
    py = "setup(name='x', install_requires=['numpy>=1', \"Astropy\"], extras_require={'dev': ['pytest']})"
    assert pp.parse_deps("setup.py", py) == ["numpy", "astropy"]
    cfg = "[options]\ninstall_requires =\n    scipy>=1\n    pandas\n\n[metadata]\nname = x\n"
    assert pp.parse_deps("setup.cfg", cfg) == ["scipy", "pandas"]
    assert pp.parse_deps("setup.py", "setup(name='x')") == []


def test_package_json():
    text = json.dumps({"name": "v", "dependencies": {"three": "^0.150", "react": "18"}, "devDependencies": {"vite": "4"}})
    assert pp.parse_deps("package.json", text) == ["three", "react", "vite"]


@pytest.mark.parametrize("name,text", [("package.json", "{not json"), ("package.json", "[1,2]"),
                                       ("package.json", '{"dependencies": ["a"]}'),
                                       ("pyproject.toml", "[project\n"),
                                       ("pyproject.toml", 'project = "x"\n'),
                                       ("pyproject.toml", '[project]\ndependencies = "numpy"\n'),
                                       ("pyproject.toml", '[project]\ndependencies = [1, 2]\n'),
                                       ("pyproject.toml", '[project]\ndependencies = [{a = 1}]\n'),
                                       ("pyproject.toml", 'tool = 3\n'),
                                       ("pyproject.toml", '[tool]\npoetry = "x"\n'),
                                       ("pyproject.toml", '[tool.poetry]\ndependencies = ["numpy"]\n')])
def test_broken_files_raise_valueerror(name, text):
    with pytest.raises(ValueError):
        pp.parse_deps(name, text)


def test_unknown_file():
    with pytest.raises(pp.PairsError):
        pp.parse_deps("Cargo.toml", "")


# ---------- 요청 간격·읽기 ----------

class FakeClock:
    def __init__(self):
        self.t, self.slept = 0.0, []

    def __call__(self):
        return self.t

    def sleep(self, s):
        self.slept.append(s)
        self.t += s


def test_pacer_keeps_gap():
    c = FakeClock()
    p = pp.Pacer(60, clock=c, sleep=c.sleep)
    p.wait()
    c.t += 10
    p.wait()
    p.wait()
    assert c.slept == [50.0, 60.0] and p.count == 3


@pytest.mark.parametrize("n", [0, 61])
def test_pacer_limits(n):
    with pytest.raises(pp.PairsError):
        pp.Pacer(n)


def listing(*names):
    return json.dumps([{"name": n, "type": "file", "download_url": f"https://raw/{n}"} for n in names] +
                      [{"name": "requirements.txt", "type": "dir"}])


def fake_get(table):
    calls = []

    def get(url):
        calls.append(url)
        return table.get(url, (404, ""))
    get.calls = calls
    return get


def pacer():
    c = FakeClock()
    return pp.Pacer(60, clock=c, sleep=c.sleep)


def test_fetch_reads_first_two_dep_files_in_order():
    get = fake_get({pp.GH_API.format(repo="o/r"): (200, listing("README.md", "package.json", "setup.py", "requirements.txt")),
                    "https://raw/requirements.txt": (200, "numpy\nastropy\n"),
                    "https://raw/setup.py": (200, "install_requires=['numpy','scipy']")})
    p = pacer()
    d = pp.fetch_repo("o/r", get, p, max_files=2)
    assert d == {"repo": "o/r", "status": "ok", "files": ["requirements.txt", "setup.py"], "deps": ["numpy", "astropy", "scipy"],
                 "fails": [], "struct": [], "imports": []}
    assert p.count == 3 and "https://raw/package.json" not in get.calls


def test_fetch_failures_are_recorded():
    api = pp.GH_API.format(repo="o/r")
    assert pp.fetch_repo("o/r", fake_get({}), pacer())["status"] == "list-404"
    assert pp.fetch_repo("o/r", fake_get({api: (200, "{bad")}), pacer())["status"] == "list-bad"
    assert pp.fetch_repo("o/r", fake_get({api: (200, "{}")}), pacer())["status"] == "list-bad"
    assert pp.fetch_repo("o/r", fake_get({api: (200, listing("README.md"))}), pacer())["status"] == "no-dep-file"
    bad = fake_get({api: (200, listing("package.json")), "https://raw/package.json": (200, "{oops")})
    d = pp.fetch_repo("o/r", bad, pacer())
    assert (d["status"], d["files"], d["deps"]) == ("parse-fail", [], [])
    assert [f["file"] for f in d["fails"]] == ["package.json"] and d["fails"][0]["why"].startswith("parse: ")
    gone = fake_get({api: (200, listing("requirements.txt"))})
    d = pp.fetch_repo("o/r", gone, pacer())
    assert d["status"] == "parse-fail" and d["fails"] == [{"file": "requirements.txt", "why": "http-404"}]
    nourl = fake_get({api: (200, json.dumps([{"name": "setup.py", "type": "file"}]))})
    assert pp.fetch_repo("o/r", nourl, pacer())["fails"] == [{"file": "setup.py", "why": "no-url"}]
    assert pp.fetch_repo("o/r", fake_get({}), pacer())["fails"] == []
    empty = fake_get({api: (200, listing("requirements.txt")), "https://raw/requirements.txt": (200, "# 없음\n")})
    assert pp.fetch_repo("o/r", empty, pacer())["status"] == "empty"


def test_fetch_bad_pyproject_structure_is_recorded_not_raised():
    api = pp.GH_API.format(repo="o/r")
    get = fake_get({api: (200, listing("pyproject.toml")), "https://raw/pyproject.toml": (200, '[project]\ndependencies = "numpy"\n')})
    d = pp.fetch_repo("o/r", get, pacer())
    assert d["status"] == "parse-fail" and d["fails"][0]["file"] == "pyproject.toml"
    assert "문자열 목록" in d["fails"][0]["why"]


def test_fetch_partial_success_keeps_failures():
    api = pp.GH_API.format(repo="o/r")
    get = fake_get({api: (200, listing("requirements.txt", "pyproject.toml")),
                    "https://raw/requirements.txt": (200, "numpy\n"),
                    "https://raw/pyproject.toml": (200, "[project]\ndependencies = [1]\n")})
    d = pp.fetch_repo("o/r", get, pacer())
    assert (d["status"], d["files"], d["deps"]) == ("ok", ["requirements.txt"], ["numpy"])
    assert [f["file"] for f in d["fails"]] == ["pyproject.toml"] and d["fails"][0]["why"].startswith("parse: ")


def test_fetch_cli_continues_past_bad_repo_and_counts_partial(tmp_path, monkeypatch, capsys):
    real_check = pp.check_out
    monkeypatch.setattr(pp, "check_out", lambda path: real_check(path, tmp_path))
    fake_pacer = pacer()
    monkeypatch.setattr(pp, "Pacer", lambda per_hour: fake_pacer)
    table = {pp.GH_API.format(repo="a/bad"): (200, listing("pyproject.toml")),
             "https://raw/pyproject.toml": (200, "[project]\ndependencies = {x = 1}\n"),
             pp.GH_API.format(repo="b/part"): (200, listing("requirements.txt", "setup.cfg")),
             "https://raw/requirements.txt": (200, "astropy\n"),
             pp.GH_API.format(repo="c/good"): (200, json.dumps([{"name": "package.json", "type": "file",
                                                                 "download_url": "https://raw/c/package.json"}])),
             "https://raw/c/package.json": (200, '{"dependencies": {"three": "1"}}')}
    monkeypatch.setattr(pp, "_http_get", fake_get(table))
    repos = tmp_path / "incoming" / "repos.jsonl"
    pp.write_jsonl(repos, [{"repo": r} for r in ("a/bad", "b/part", "c/good")])
    out = tmp_path / "incoming" / "deps.jsonl"
    assert pp.main(["fetch", str(repos), "--out", str(out)]) == 0
    rows = pp.read_jsonl(out)
    assert [(r["repo"], r["status"], len(r["fails"])) for r in rows] == [("a/bad", "parse-fail", 1), ("b/part", "ok", 1),
                                                                        ("c/good", "ok", 0)]
    assert "못 읽은 의존성 파일 2, 그중 다른 파일은 읽은(부분 성공) 저장소 1" in capsys.readouterr().out


LIMIT_BODY = '{"message": "API rate limit exceeded for 1.2.3.4."}'


@pytest.mark.parametrize("code,body", [(403, LIMIT_BODY), (429, "")])
def test_fetch_stops_on_rate_limit(code, body):
    api = pp.GH_API.format(repo="o/r")
    with pytest.raises(pp.RateLimited):
        pp.fetch_repo("o/r", fake_get({api: (code, body)}), pacer())
    with pytest.raises(pp.RateLimited):
        pp.fetch_repo("o/r", fake_get({api: (200, listing("requirements.txt")), "https://raw/requirements.txt": (code, body)}),
                      pacer())


def test_access_denied_403_is_recorded_not_rate_limit():
    api = pp.GH_API.format(repo="o/r")
    denied = '{"message": "Repository access blocked"}'
    assert pp.fetch_repo("o/r", fake_get({api: (403, denied)}), pacer())["status"] == "list-403"
    d = pp.fetch_repo("o/r", fake_get({api: (200, listing("requirements.txt")), "https://raw/requirements.txt": (403, "")}),
                      pacer())
    assert d["status"] == "parse-fail" and d["fails"] == [{"file": "requirements.txt", "why": "http-403"}]


def test_fetch_cli_wait_skips_repo_after_repeated_limits(tmp_path, monkeypatch, capsys):
    real_check = pp.check_out
    monkeypatch.setattr(pp, "check_out", lambda path: real_check(path, tmp_path))
    fake_pacer = pacer()
    monkeypatch.setattr(pp, "Pacer", lambda per_hour: fake_pacer)
    slept = []
    monkeypatch.setattr(pp, "SLEEP", slept.append)
    stuck, ok = pp.GH_API.format(repo="a/stuck"), pp.GH_API.format(repo="b/ok")
    monkeypatch.setattr(pp, "_http_get", lambda url: (403, LIMIT_BODY) if url == stuck else
                        ((200, listing("requirements.txt")) if url == ok else (200, "numpy\n")))
    repos = tmp_path / "incoming" / "repos.jsonl"
    pp.write_jsonl(repos, [{"repo": "a/stuck"}, {"repo": "b/ok"}])
    out = tmp_path / "incoming" / "deps.jsonl"
    assert pp.main(["fetch", str(repos), "--out", str(out), "--wait"]) == 0
    rows = pp.read_jsonl(out)
    assert [(r["repo"], r["status"]) for r in rows] == [("a/stuck", "rate-limit-repeat"), ("b/ok", "ok")]
    assert slept == [3600] * (pp.LIMIT_TRIES - 1)


def test_r_description():
    text = "Package: x\nDepends: R (>= 4.0), DESeq2\nImports:\n    edgeR (>= 3),\n    limma\nSuggests: testthat\n"
    assert pp.parse_deps("DESCRIPTION", text) == ["deseq2", "edger", "limma"]


def test_parse_imports_python_notebook_r():
    py = ("import numpy as np, os\nfrom astropy.io import fits\nfrom . import util\nfrom mypkg.sub import x\n"
          "import sklearn.metrics\nimport cv2  # 그림\n  from PIL import Image\nx = 'import torch'\n")
    assert pp.parse_imports("train.py", py, local={"mypkg"}) == ["numpy", "astropy", "scikit-learn", "opencv-python", "pillow"]
    nb = json.dumps({"cells": [{"cell_type": "markdown", "source": ["import fake\n"]},
                               {"cell_type": "code", "source": ["import torch\n", "from Bio import SeqIO"]}]})
    assert pp.parse_imports("a.ipynb", nb) == ["torch", "biopython"]
    assert pp.parse_imports("run.R", "library(DESeq2)\nrequire('ggplot2')\nstats::lm(y~x)\nedgeR::glmFit(f)\n") == \
        ["deseq2", "ggplot2", "edger"]
    with pytest.raises(ValueError):
        pp.parse_imports("a.ipynb", "[1, 2]")


def test_parse_imports_ignores_strings_and_comments():
    py = ('"""\nimport fakedoc\n"""\n# import fakecomment\nx = """\nfrom fakestr import y\n"""\n'
          "import numpy\nif True:\n    from scipy import stats\n")
    assert pp.parse_imports("train.py", py) == ["numpy", "scipy"]
    py2 = 'print "hi"\n"""\nimport fakedoc\n"""\n# import fakecomment\nimport astropy\nimport os.path , sklearn . metrics\n'
    assert pp.parse_imports("train.py", py2) == ["astropy", "scikit-learn"]                # 파이썬 2(구문 분석 안 됨)
    tq = "'" * 3
    nb = json.dumps({"cells": [{"cell_type": "code", "source": ["%matplotlib inline\n", f"s = {tq}import fake{tq}\n",
                                                                 "import pandas\n"]}]})
    assert pp.parse_imports("a.ipynb", nb) == ["pandas"]
    r = ("# library(fakecomment)\nx <- \"library(fakestr)\"\nlibrary(limma)  # library(fake2)\n"
         "require('edgeR')\ncat('DESeq2::run')\nmsg <- \"say # not a comment\"; library(sva)\n")
    assert pp.parse_imports("run.R", r) == ["limma", "edger", "sva"]


def test_parse_imports_keeps_dotted_r_package_names():
    r = "library(data.table)\nrequire(R.utils)\nBiocManager::install('x')\nstats::lm(y ~ x)\nimport.me <- 1\n"
    assert pp.parse_imports("analysis.R", r) == ["data.table", "r.utils", "biocmanager"]
    assert pp.parse_imports("a.py", "import data.table\n") == ["data"]                 # 파이썬은 맨 앞 모듈


@pytest.mark.parametrize("name,use", [("train.py", "run"), ("setup.py", "build"), ("conf.py", "docs"), ("test_x.py", "ci"),
                                      ("x_test.py", "ci"), ("analysis.R", "run"), ("__init__.py", "build")])
def test_code_use(name, use):
    assert pp.code_use(name) == use


def test_fetch_reads_imports_only_when_no_dep_names():
    api = pp.GH_API.format(repo="o/r")
    lst = json.dumps([{"name": n, "type": "file", "download_url": f"https://raw/{n}"}
                      for n in ("setup.py", "zeta.py", "train_model.py", "Dockerfile", "CITATION.cff")] +
                     [{"name": ".github", "type": "dir"}, {"name": "docs", "type": "dir"}, {"name": "helpers", "type": "dir"}])
    get = fake_get({api: (200, lst), "https://raw/setup.py": (200, "install_requires=[]"),
                    "https://raw/train_model.py": (200, "import torch\nfrom helpers import a\nimport json\n")})
    p = pacer()
    d = pp.fetch_repo("o/r", get, p)
    assert d["status"] == "import" and d["deps"] == [] and d["files"] == ["setup.py"]
    assert d["imports"] == [{"file": "train_model.py", "use": "run", "names": ["torch"]}]    # train 이름이 먼저, 저장소 안 모듈 뺌
    assert d["struct"] == [".github", "citation.cff", "dockerfile", "docs"]
    assert p.count == 3 and "https://raw/zeta.py" not in get.calls
    ok = fake_get({api: (200, lst.replace("setup.py", "requirements.txt")), "https://raw/requirements.txt": (200, "numpy\n")})
    d = pp.fetch_repo("o/r", ok, pacer())
    assert d["status"] == "ok" and d["imports"] == [] and "https://raw/train_model.py" not in ok.calls
    bad = fake_get({api: (200, json.dumps([{"name": "a.ipynb", "type": "file", "download_url": "https://raw/a.ipynb"}])),
                    "https://raw/a.ipynb": (200, "{oops")})
    d = pp.fetch_repo("o/r", bad, pacer())
    assert d["status"] == "no-dep-file" and d["fails"][0]["file"] == "a.ipynb" and d["imports"] == []


def test_fetch_cli_wait_retries_same_repo(tmp_path, monkeypatch, capsys):
    real_check = pp.check_out
    monkeypatch.setattr(pp, "check_out", lambda path: real_check(path, tmp_path))
    fake_pacer = pacer()
    monkeypatch.setattr(pp, "Pacer", lambda per_hour: fake_pacer)
    slept = []
    monkeypatch.setattr(pp, "SLEEP", slept.append)
    api = pp.GH_API.format(repo="a/x")
    answers = [(403, LIMIT_BODY), (200, listing("requirements.txt"))]
    monkeypatch.setattr(pp, "_http_get", lambda url: answers.pop(0) if url == api else (200, "numpy\n"))
    repos = tmp_path / "incoming" / "repos.jsonl"
    pp.write_jsonl(repos, [{"repo": "a/x"}])
    out = tmp_path / "incoming" / "deps.jsonl"
    assert pp.main(["fetch", str(repos), "--out", str(out), "--wait"]) == 0
    assert slept == [3600] and [r["deps"] for r in pp.read_jsonl(out)] == [["numpy"]]


def test_get_json_retries_then_gives_up(monkeypatch):
    slept = []
    monkeypatch.setattr(pp, "SLEEP", slept.append)
    answers = [(0, ""), (503, ""), (200, '{"rows": []}')]
    monkeypatch.setattr(pp, "_http_get", lambda url, timeout: answers.pop(0))
    assert pp._get_json("u") == {"rows": []} and slept == [10, 30]
    monkeypatch.setattr(pp, "_http_get", lambda url, timeout: (0, ""))
    with pytest.raises(pp.PairsError, match="3번"):
        pp._get_json("u")


# ---------- 짝 ----------

REPOS = [{"repo": "a/x", "purpose": "은하 목적"}, {"repo": "b/y", "purpose": "달 목적"}, {"repo": "c/z", "purpose": "화성 목적"}]
DEPS = [{"repo": "a/x", "status": "ok", "deps": ["astropy", "numpy", "pytest"]},
        {"repo": "b/y", "status": "ok", "deps": ["obspy", "numpy"]},
        {"repo": "c/z", "status": "no-dep-file", "deps": []},
        {"repo": "zz/unknown", "status": "ok", "deps": ["torch"]}]


def test_make_pairs_contract():
    pairs = pp.make_pairs(REPOS, DEPS, seed=1)
    assert {p["repo"] for p in pairs} == {"a/x", "b/y"}
    for repo, deps in (("a/x", {"astropy", "numpy"}), ("b/y", {"obspy", "numpy"})):
        mine = [p for p in pairs if p["repo"] == repo]
        assert {p["candidate"] for p in mine if p["label"] == 1} == deps
        neg = [p for p in mine if p["label"] == 0]
        assert all(p["candidate"] not in deps for p in neg)
        assert len(neg) == min(len(deps), 3 - len(deps))
        assert all(p["group"] == repo and p["purpose"] == REPOS[0 if repo == "a/x" else 1]["purpose"] for p in mine)
    assert all(p["candidate"] != "pytest" for p in pairs)                     # 흔한 이름은 뺌
    assert pp.make_pairs(REPOS, DEPS, seed=1) == pairs
    assert pp.make_pairs(REPOS, [], seed=1) == []


def test_file_names_with_spaces_do_not_break_the_address():
    from fogmap import public_pairs as pp
    assert pp.safe_url("https://raw.example/a/b/main/My Run + 1.ipynb") == "https://raw.example/a/b/main/My%20Run%20+%201.ipynb"
    assert pp.safe_url("https://raw.example/a/My%20Run.ipynb?x=1&y=2") == "https://raw.example/a/My%20Run.ipynb?x=1&y=2"
    assert pp.safe_url("https://raw.example/학습.py").isascii()
