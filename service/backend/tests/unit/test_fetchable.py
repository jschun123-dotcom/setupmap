"""받을 수 있는지 가르는 규칙 (이슈 #399). 답의 모양은 2026-12-24 에 네 곳의 공개 API 가 준 실제 답에서 옮겼다."""
import httpx
import pytest

from fogmap_web.modules.m11_scan import fetchable, service

SHA = "31a6ed7584cd09b6e48e07546a4b5921e1cd5bb4"
REPO = {"full_name": "o/tool", "license": {"spdx_id": "MIT"}, "size": 900, "default_branch": "main", "private": False}
HF = {"id": "o/data", "sha": SHA, "gated": False, "private": False, "cardData": {"license": "cc0-1.0"}, "siblings": [
    {"rfilename": "a b.csv", "blobId": "1" * 40, "size": 5}, {"rfilename": "big.bin", "blobId": "2" * 40, "size": 7, "lfs": {"sha256": "3" * 64}}]}
ZENODO = {"id": 12, "metadata": {"access_right": "open", "license": {"id": "cc-by-4.0"}, "resource_type": {"type": "dataset"}},
          "files": [{"key": "a.zip", "size": 9, "checksum": "md5:" + "4" * 32}]}
OPEN = "http://creativecommons.org/licenses/by/4.0/"


def arxiv(license=OPEN):
    return f'<version version="v1"></version><version version="v2"></version><license>{license}</license>'


@pytest.fixture
def ask(monkeypatch):
    """ask({주소의 조각: 답}, 부품의 주소들). 답이 수면 그 상태 코드, 없는 주소는 404."""
    def go(answers, *urls):
        def reply(request):
            got = next((a for part, a in answers.items() if part in str(request.url)), 404)
            return httpx.Response(got) if isinstance(got, int) else httpx.Response(200, **({"text": got} if isinstance(got, str) else {"json": got}))
        monkeypatch.setattr(service, "transport", httpx.MockTransport(reply))
        return fetchable.look(list(urls))
    return go


def github_says(**more):
    return {"/branches/main": {"commit": {"sha": SHA, "commit": {"tree": {"sha": "5" * 40}}}}, "api.github.com/repos/o/tool": REPO | more}


def test_a_public_repository_is_pinned_to_a_commit(ask):
    got = ask(github_says(), "https://github.com/o/tool.git")
    assert (got["ok"], got["commit"], got["tree"], got["repo"], got["license"], got["size"], got["folder"]) == (True, SHA, "5" * 40, "o/tool", "MIT", 900_000, "github-o-tool")


def test_open_data_has_a_hash_for_every_file(ask):
    got = ask({"huggingface.co/api/datasets/o/data": HF}, "https://huggingface.co/datasets/o/data")
    assert got["ok"] and [f["hash"] for f in got["files"]] == ["git:" + "1" * 40, "sha256:" + "3" * 64] and got["size"] == 12
    assert got["files"][0]["url"] == f"https://huggingface.co/datasets/o/data/resolve/{SHA}/a%20b.csv"
    got = ask({"zenodo.org/api/records/12": ZENODO}, "https://doi.org/10.5281/zenodo.12")
    assert got["ok"] and got["files"] == [{"path": "a.zip", "url": "https://zenodo.org/api/records/12/files/a.zip/content", "size": 9, "hash": "md5:" + "4" * 32}]


@pytest.mark.parametrize("said", [["mit", "other"], ["other", "mit"], ["mit", "Unknown"], ["mit", "noassertion", "cc0-1.0"], ["other"], ["mit", None], ["mit", ""], []])
@pytest.mark.parametrize("url", ["https://huggingface.co/datasets/o/data", "https://huggingface.co/o/data"])
def test_one_unknown_license_in_the_list_is_enough_to_refuse(ask, url, said):
    got = ask({"huggingface.co/api/": HF | {"cardData": {"license": said}}}, url)
    assert (got["ok"], got["code"]) == (False, "license") and got["why"]


def test_a_list_of_known_licenses_is_kept_whole(ask):
    got = ask({"huggingface.co/api/": HF | {"cardData": {"license": ["mit", "cc0-1.0"]}}}, "https://huggingface.co/datasets/o/data")
    assert (got["ok"], got["license"]) == (True, "mit, cc0-1.0")


def test_an_open_paper_is_pinned_to_its_version(ask):
    got = ask({"oaipmh.arxiv.org": arxiv()}, "https://arxiv.org/abs/1802.04431")
    assert (got["ok"], got["license"], got["files"]) == (True, "CC-BY-4.0", [{"path": "1802.04431v2.pdf", "url": "https://arxiv.org/pdf/1802.04431v2", "size": None, "hash": None}])
    assert ask({"oaipmh.arxiv.org": arxiv()}, "https://arxiv.org/pdf/1802.04431v1")["folder"] == "arxiv-1802.04431v1"
    assert "나눠 주기는 안 됨" in ask({"oaipmh.arxiv.org": arxiv("http://arxiv.org/licenses/nonexclusive-distrib/1.0/")}, "https://arxiv.org/abs/1802.04431")["license"]


@pytest.mark.parametrize("url", ["https://arxiv.org/abs/1802.04431v9", "https://arxiv.org/pdf/1802.04431v3.pdf", "https://doi.org/10.48550/arXiv.1802.04431v9"])
def test_a_version_that_is_not_there_is_not_swapped_for_the_latest(ask, url):
    got = ask({"oaipmh.arxiv.org": arxiv()}, url)
    assert (got["ok"], got["code"]) == (False, "unchecked") and "확인하지 못함" in got["why"]


def test_a_paper_in_the_list_is_taken_from_the_open_place(ask):
    work = {"open_access": {"is_oa": True}, "locations": [{"landing_page_url": "https://doi.org/10.1/x", "pdf_url": None}, {"landing_page_url": "http://arxiv.org/abs/1802.04431"}]}
    assert ask({"api.openalex.org": work, "oaipmh.arxiv.org": arxiv()}, "https://openalex.org/W1")["folder"] == "arxiv-1802.04431v2"


CLOSED = ZENODO | {"metadata": ZENODO["metadata"] | {"access_right": "restricted"}}
AT_ZENODO, AT_ARXIV = {"landing_page_url": "https://zenodo.org/records/12"}, {"landing_page_url": "http://arxiv.org/abs/1802.04431"}


@pytest.mark.parametrize("places, zenodo, paper, folder", [
    ([AT_ZENODO, AT_ARXIV], CLOSED, arxiv(), "arxiv-1802.04431v2"),  # 비공개
    ([AT_ZENODO, AT_ARXIV], 404, arxiv(), "arxiv-1802.04431v2"),  # 없음
    ([AT_ZENODO, AT_ARXIV], 503, arxiv(), "arxiv-1802.04431v2"),  # 묻지 못함
    ([AT_ARXIV, AT_ZENODO], ZENODO, 503, "zenodo-12"),
    ([AT_ARXIV, AT_ZENODO], ZENODO, arxiv(""), "zenodo-12"),  # 라이선스를 모름
    ([AT_ZENODO | {"pdf_url": "https://arxiv.org/pdf/1802.04431"}], CLOSED, arxiv(), "arxiv-1802.04431v2")])  # 한 출처의 두 주소
def test_a_paper_is_taken_from_a_later_place_when_the_first_fails(ask, places, zenodo, paper, folder):
    work = {"open_access": {"is_oa": True}, "locations": places}
    got = ask({"api.openalex.org": work, "zenodo.org/api/records/12": zenodo, "oaipmh.arxiv.org": paper}, "https://openalex.org/W1")
    assert (got["ok"], got.get("folder")) == (True, folder)


@pytest.mark.parametrize("zenodo, paper, code", [(CLOSED, 503, "login"), (503, arxiv(""), "unchecked")])
def test_a_paper_that_no_place_gives_says_the_first_reason(ask, zenodo, paper, code):
    work = {"open_access": {"is_oa": True}, "locations": [AT_ZENODO, AT_ARXIV]}
    got = ask({"api.openalex.org": work, "zenodo.org/api/records/12": zenodo, "oaipmh.arxiv.org": paper}, "https://openalex.org/W1")
    assert (got["ok"], got["code"]) == (False, code)


@pytest.mark.parametrize("code, url, answers", [
    ("login", "https://huggingface.co/o/data", {"api/models/o/data": HF | {"gated": "manual"}}),
    ("login", "https://zenodo.org/records/12", {"records/12": ZENODO | {"metadata": ZENODO["metadata"] | {"access_right": "restricted"}}}),
    ("login", "https://www.kaggle.com/datasets/o/x", {}),
    ("login", "https://openalex.org/W1", {"openalex": {"open_access": {"is_oa": False}, "locations": [{"landing_page_url": "https://doi.org/10.1/x"}]}}),
    ("license", "https://openalex.org/W1", {"openalex": {"open_access": {"is_oa": True}, "locations": [{"pdf_url": "https://journal.example.org/a.pdf"}]}}),
    ("license", "https://github.com/o/tool", github_says(license=None)),
    ("license", "https://github.com/o/tool", github_says(license={"spdx_id": "NOASSERTION"})),
    ("license", "https://huggingface.co/datasets/o/data", {"api/datasets": HF | {"cardData": {}}}),
    ("license", "https://zenodo.org/records/12", {"records/12": ZENODO | {"metadata": {"access_right": "open"}}}),
    ("license", "https://arxiv.org/abs/1802.04431", {"oaipmh": arxiv("")}),
    ("size", "https://github.com/o/tool", github_says(size=500_001)),
    ("size", "https://zenodo.org/records/12", {"records/12": ZENODO | {"files": [{"key": "a", "size": 3_776_246_054, "checksum": "md5:" + "4" * 32}]}}),
    ("size", "https://huggingface.co/datasets/o/data", {"api/datasets": HF | {"siblings": HF["siblings"] * 101}}),
    ("page", "https://www.sqlite.org/whentouse.html", {}),
    ("page", "https://github.com/o/tool", {}),
    ("unchecked", "https://github.com/o/tool", {"api.github.com": 403}),
    ("unchecked", "https://github.com/o/tool", {"/branches/main": {"commit": {"sha": SHA}}, "api.github.com": REPO}),
    ("unchecked", "https://arxiv.org/abs/1802.04431", {"oaipmh": 503})])
def test_what_is_not_fetched_says_why(ask, code, url, answers):
    got = ask(answers, url)
    assert (got["ok"], got["code"]) == (False, code) and got["why"] and set(got) == {"ok", "code", "why"}


def test_the_limit_itself_is_allowed_and_the_next_address_is_tried(ask):
    assert ask(github_says(size=500_000), "https://github.com/o/tool")["ok"]
    assert ask(github_says(), "https://www.kaggle.com/x", "https://github.com/o/tool")["ok"]
    assert ask({}, "https://www.kaggle.com/x", "https://blog.example.org/")["code"] == "login"
