"""공개 짝 2판 계약(이슈 #159): arXiv 번호 붙이기, 보관본 과제·방법 거르기, OpenAlex 조회·크레딧 지킴, 종류 맞춘 짝·목적 세 줄.
네트워크 없음. 저장소·논문은 모두 가짜."""

import json

import pytest

from fogmap import public_extras as px


def test_fill_arxiv_matches_repo_and_paper():
    repos = [{"repo": "a/x", "paper_url": "p1"}, {"repo": "b/y", "paper_url": "p2", "arxiv_id": "keep"},
             {"repo": "c/z", "paper_url": "p3"}]
    rows = {"galax": [{"repo_url": "https://github.com/A/X", "paper_url": "p1", "paper_arxiv_id": "2101.1"},
                      {"repo_url": "https://github.com/c/z", "paper_url": "other", "paper_arxiv_id": "9999.9"}]}
    out, n = px.fill_arxiv(repos, rows)
    assert [r["arxiv_id"] for r in out] == ["2101.1", "keep", None] and n == 1
    assert "arxiv_id" not in repos[0]                                          # 받은 줄은 바꾸지 않음


def test_clean_methods_drops_components_and_spam():
    ms = [{"name": "Convolution", "main_collection": {"name": "Convolutions"}},
          {"name": "Diffusion", "main_collection": {"name": "Generative Models"}},
          {"name": "Solana Customer Service Number +1-833-534-1729", "main_collection": {"name": "Generative Models"}},
          {"name": "k-Means Clustering", "main_collection": None},
          {"name": "Diffusion", "main_collection": None}, {"name": "", "main_collection": None}, "bad"]
    assert px.clean_methods(ms) == ["Diffusion", "k-Means Clustering"]


def test_join_archive_by_paper_url():
    repos = [{"repo": "a/x", "paper_url": "p1"}, {"repo": "b/y", "paper_url": "p2"}, {"repo": "c/z", "paper_url": "p3"}]
    papers = [{"paper_url": "p1", "tasks": ["Image Generation", "Image Generation", "Call 800 555 1234 now"],
               "methods": [{"name": "ReLU", "main_collection": {"name": "Activation Functions"}}]},
              {"paper_url": "p2", "tasks": [], "methods": []}]
    assert px.join_archive(repos, papers) == [{"repo": "a/x", "tasks": ["Image Generation"], "methods": []}]


def test_archive_stats_counts_unique_repos():
    repos = [{"repo": "a/x", "paper_url": "p1"}, {"repo": "b/y", "paper_url": "p1"}, {"repo": "c/z", "paper_url": "p2"},
             {"repo": "a/x", "paper_url": "p1"}, {"repo": "d/w", "paper_url": "p9"}]
    papers = [{"paper_url": "p1", "tasks": ["Denoising"], "methods": []}, {"paper_url": "p2", "tasks": [], "methods": []}]
    joined = px.join_archive(repos, papers)
    st = px.archive_stats(repos, papers, joined)
    assert st == {"repos": 4, "paper_rows": 2, "linked_repos": 3, "linked_papers": 2, "repos_with_tasks_or_methods": 2,
                  "tasks": 2, "methods": 0}


def oa_get(table, remaining="900"):
    calls = []

    def get(url):
        calls.append(url)
        code, body = table.get(url, (404, ""))
        return code, body, {"x-ratelimit-remaining": remaining}
    get.calls = calls
    return get


def test_oa_lookup_refs_and_keywords():
    ids = [f"https://openalex.org/W{i}" for i in range(60)]
    work = json.dumps({"id": "https://openalex.org/W1", "referenced_works": ids, "keywords": [{"display_name": "galaxy"}]})
    l1 = json.dumps({"results": [{"id": "https://openalex.org/W0", "display_name": "U-Net", "doi": "https://doi.org/10.1/x"}]})
    l2 = json.dumps({"results": [{"id": "https://openalex.org/W59", "display_name": "VAE", "doi": None}]})
    table = {px.OA_WORK.format(arxiv="2111.01713"): (200, work),
             px.OA_LIST.format(ids="|".join(f"W{i}" for i in range(50))): (200, l1),
             px.OA_LIST.format(ids="|".join(f"W{i}" for i in range(50, 60))): (200, l2)}
    get = oa_get(table)
    res = px.oa_lookup("2111.01713", get, keep=100)
    assert res == {"work": "W1", "keywords": ["galaxy"], "refs": [{"id": "W0", "title": "U-Net", "doi": "https://doi.org/10.1/x"},
                                                                   {"id": "W59", "title": "VAE", "doi": None}]}
    assert len(get.calls) == 3                                                 # 단건 1 + 목록 2(50개씩)
    assert px.oa_lookup("0000.0000", oa_get({}), keep=100) is None


def test_oa_lookup_stops_on_budget():
    with pytest.raises(px.Budget):
        px.oa_lookup("1", oa_get({}, remaining="50"), keep=100)
    with pytest.raises(px.Budget):
        px.oa_lookup("1", lambda url: (429, "", {}), keep=0)


REPOS = [{"repo": "a/x", "domain": "space", "title": "Galaxy images", "purpose": "은하 사진 관련 연구 코드를 만들고 싶다. (논문: Galaxy images)"},
         {"repo": "b/y", "domain": "bio", "title": "Gene atlas", "purpose": "유전체 관련 연구 코드를 만들고 싶다. (논문: Gene atlas)"},
         {"repo": "c/z", "domain": "space", "title": "Moon", "purpose": "달 관련 연구 코드를 만들고 싶다. (논문: Moon)"}]
DEPS = [{"repo": "a/x", "status": "ok", "files": ["requirements.txt"], "deps": ["astropy", "pytest"], "imports": []},
        {"repo": "b/y", "status": "import", "files": [], "deps": [],
         "imports": [{"file": "run.R", "use": "run", "names": ["deseq2"]}, {"file": "test_a.py", "use": "ci", "names": ["nose2"]}]},
        {"repo": "c/z", "status": "ok", "files": ["package.json"], "deps": ["three"], "imports": []}]
ARCH = [{"repo": "a/x", "tasks": ["Image Generation"], "methods": ["Diffusion"]},
        {"repo": "c/z", "tasks": ["Denoising"], "methods": []}]
REFS = [{"repo": "a/x", "work": "W1", "keywords": ["galaxy photometry"], "refs": [{"id": "W9", "title": "U-Net", "doi": None}]}]


def test_three_line_purpose():
    p = px.three_line_purpose(REPOS[1])
    lines = p.split("\n")
    assert len(lines) == 3 and lines[0].startswith("어떤 상황인가: 생명과학·유전자 분야에서 유전체 연구")
    assert lines[1].startswith("무엇을 하고 싶은가:") and lines[2] == "어떻게 되면 좋은가: 논문 「Gene atlas」의 결과를 내 컴퓨터에서 다시 낼 수 있으면 좋겠다."


def test_make_pairs_v2_contract():
    pairs = px.make_pairs_v2(REPOS, DEPS, ARCH, REFS, seed=1)
    pos = {(p["repo"], p["candidate"], p["kind"], p["src"], p["sure"]) for p in pairs if p["label"] == 1}
    assert pos == {("a/x", "astropy https://pypi.org/project/astropy", "package", "dep-file", 1),
                   ("a/x", "Image Generation https://paperswithcode.com/task/image-generation", "task", "archive", 1),
                   ("a/x", "Diffusion https://paperswithcode.com/method/diffusion", "method", "archive", 1),
                   ("a/x", "U-Net https://openalex.org/W9", "paper", "openalex-ref", 0),
                   ("a/x", "galaxy photometry", "keyword", "openalex-keyword", 0),
                   ("b/y", "deseq2", "package", "import", 1),                       # 테스트 용도 import 는 뺌
                   ("c/z", "three https://www.npmjs.com/package/three", "package", "dep-file", 1),
                   ("c/z", "Denoising https://paperswithcode.com/task/denoising", "task", "archive", 1)}
    for repo in ("a/x", "b/y", "c/z"):
        mine = [p for p in pairs if p["repo"] == repo]
        posc = {p["candidate"].lower() for p in mine if p["label"] == 1}
        for p in mine:
            if p["label"] == 0:
                assert p["candidate"].lower() not in posc
                assert sum(1 for q in mine if q["label"] == 1 and q["kind"] == p["kind"]) >= 1   # 같은 종류에서만 음성
        assert all(p["purpose"].count("\n") == 2 and p["group"] == repo for p in mine)
    assert px.make_pairs_v2(REPOS, DEPS, ARCH, REFS, seed=1) == pairs
    title = px.make_pairs_v2(REPOS, DEPS, style="title")
    assert {p["purpose"] for p in title if p["repo"] == "a/x"} == {REPOS[0]["purpose"]}
    with pytest.raises(px.ExtrasError):
        px.make_pairs_v2(REPOS, DEPS, style="x")


def test_make_pairs_v2_max_refs():
    refs = [{"repo": "a/x", "work": "W1", "keywords": [], "refs": [{"id": f"W{i}", "title": f"T{i}", "doi": None} for i in range(9)]}]
    pairs = px.make_pairs_v2(REPOS, DEPS, refs=refs, seed=2, max_refs=3)
    papers = [p for p in pairs if p["kind"] == "paper" and p["label"] == 1]
    assert len(papers) == 3 and px.make_pairs_v2(REPOS, DEPS, refs=refs, seed=2, max_refs=3) == pairs
    assert len([p for p in px.make_pairs_v2(REPOS, DEPS, refs=refs, seed=2) if p["kind"] == "paper" and p["label"]]) == 9
    assert len(refs[0]["refs"]) == 9                                           # 받은 줄은 바꾸지 않음
    with pytest.raises(px.ExtrasError):
        px.make_pairs_v2(REPOS, DEPS, max_refs=-1)


def test_max_refs_never_uses_dropped_refs_as_negatives():
    shared = [{"id": f"W{i}", "title": f"T{i}", "doi": None} for i in range(6)]
    refs = [{"repo": "a/x", "work": "W1", "keywords": [], "refs": shared},
            {"repo": "c/z", "work": "W2", "keywords": [], "refs": shared + [{"id": "W99", "title": "Other", "doi": None}]}]
    real = {f"t{i} https://openalex.org/w{i}" for i in range(6)}
    for seed in range(8):
        pairs = px.make_pairs_v2(REPOS, DEPS, refs=refs, seed=seed, max_refs=1)
        neg_a = {p["candidate"].lower() for p in pairs if p["repo"] == "a/x" and p["label"] == 0 and p["kind"] == "paper"}
        assert not (neg_a & real), seed                                       # a/x 의 실제 참고문헌은 음성이 아님


def test_make_pairs_v2_drops_rows_without_space_context():
    repos = REPOS + [{"repo": "d/w", "keyword": "photometr", "domain": "space", "title": "Photometric stereo of cups",
                      "purpose": "측광 관련 연구 코드를 만들고 싶다."}]
    deps = DEPS + [{"repo": "d/w", "status": "ok", "files": ["requirements.txt"], "deps": ["opencv-python"], "imports": []}]
    assert "d/w" not in {p["repo"] for p in px.make_pairs_v2(repos, deps)}
    repos[-1] = {**repos[-1], "title": "Photometric survey of galaxies"}
    assert "d/w" in {p["repo"] for p in px.make_pairs_v2(repos, deps)}


def test_exclude_pairs_drops_eval_repos_and_their_urls(tmp_path):
    f = tmp_path / "eval_repos.txt"
    f.write_text("# 평가 과제\nhttps://github.com/Eval/Task1\nhttps://example.org/tool\n", encoding="utf-8")
    block = px.pp.load_block(f)
    pairs = [{"repo": "eval/task1", "candidate": "numpy", "label": 1},
             {"repo": "a/x", "candidate": "task1 https://github.com/eval/task1)", "label": 0},
             {"repo": "a/x", "candidate": "tool https://www.example.org/tool/docs", "label": 1},
             {"group": "public:EVAL/TASK1", "candidate": "x", "label": 0},
             {"repo": "a/x", "candidate": "astropy https://pypi.org/project/astropy", "label": 1}]
    keep, n, n_repos = px.exclude_pairs(pairs, block)
    assert keep == [pairs[4]] and n == 4 and n_repos == 1


def test_pairs_cli_excludes_eval_repos(tmp_path, monkeypatch, capsys):
    real = px.pp.check_out
    monkeypatch.setattr(px.pp, "check_out", lambda path: real(path, tmp_path))
    d = tmp_path / "incoming"
    px.pp.write_jsonl(d / "r.jsonl", REPOS)
    px.pp.write_jsonl(d / "d.jsonl", DEPS)
    (tmp_path / "ev.txt").write_text("https://github.com/c/z\n", encoding="utf-8")
    assert px.main(["pairs", "--repos", str(d / "r.jsonl"), "--deps", str(d / "d.jsonl"), "--exclude-repos",
                    str(tmp_path / "ev.txt"), "--out", str(d / "p.jsonl")]) == 0
    assert "c/z" not in {p["repo"] for p in px.pp.read_jsonl(d / "p.jsonl")}
    out = capsys.readouterr().out
    assert "평가 과제 목록으로 뺀 짝" in out and "github.com/c/z" not in out


def test_pairs_cli_refuses_out_outside_incoming(tmp_path, capsys):
    assert px.main(["pairs", "--repos", "r", "--deps", "d", "--out", str(tmp_path / "x.jsonl")]) == 1
    assert "incoming" in capsys.readouterr().err
