"""평가 때만 넣는 막는 주소 목록을 견주는 법 (이슈 #467). 주소는 모두 지어낸 것이다."""
import pytest

from fogmap_web.integrations.sources import Found, shut
from fogmap_web.modules.m04_collect.record import is_shut
from fogmap_web.settings import load

LISTED = """https://www.github.com/Demo/Moon-Pot.git, pypi.org/project/moon_pot/
moonpot.example.org  https://doi.org/10.48550/arXiv.2401.00001,zenodo.org/record/123 https://forum.example.net/post?id=77
huggingface.co/datasets/demo/moon-data openalex.org/W42 npmjs.com/package/@demo/moon"""


@pytest.fixture
def listed(monkeypatch):
    monkeypatch.setenv("FOGMAP_BLOCK_URLS", LISTED)


@pytest.mark.parametrize("url", [
    "https://github.com/demo/moon-pot", "http://github.com/DEMO/moon-pot/issues/3?x=1", "https://github.com/demo/moon-pot.git",
    "https://api.github.com/repos/demo/moon-pot/git/trees/HEAD?recursive=1", "https://raw.githubusercontent.com/demo/moon-pot/HEAD/README.md",
    "https://codeload.github.com/demo/moon-pot/tar.gz/HEAD", "https://web.archive.example/2026/https://www.github.com/demo/moon-pot",
    "https://github.com/demo%2Fmoon-pot", "https://github.com/x/../demo/moon-pot", "https://github.com/x/%2e%2E/demo/./moon-pot",
    "https://github.com/x/%252e%252e/demo/moon-pot", "https://github.com/%2525252564emo/moon-pot", "https://github.com/%" + "25" * 10 + "64emo/moon-pot", "https://github.com/x%2F..%2Fdemo/moon-pot", "https://github.com//demo///moon-pot//", "https://github.com/x/..\\demo\\moon-pot",
    "https://GITHUB.com./demo/moon-pot", "https://github.com:443/demo/moon-pot#read", "https://github.com/demo/moon%2Dpot?tab=x#y",
    "https://raw.githubusercontent.com/x/../demo/moon-pot/HEAD/a", "https://github.com/demo/moon-pot/%2e%2e/other", "https://forum.example.net/post?page=2&id=%37%37#z", "https://pypi.org/pypi/Moon.Pot/json", "https://pypi.org/project/moon-pot/1.0/",
    "https://moonpot.example.org", "https://docs.moonpot.example.org/start", "https://arxiv.org/abs/2401.00001v2", "https://export.arxiv.org/pdf/2401.00001v1.pdf",
    "https://huggingface.co/papers/2401.00001", "https://dx.doi.org/10.5281/zenodo.123", "https://zenodo.org/records/123/files/a.zip",
    "https://forum.example.net/post?id=77", "https://forum.example.net/post?id=77&page=2", "https://huggingface.co/api/datasets/demo/moon-data?expand[]=gated",
    "https://huggingface.co/datasets/demo/moon-data/raw/main/README.md", "https://api.openalex.org/works/W42?select=id", "https://registry.npmjs.org/@demo%2Fmoon/latest"])
def test_every_address_of_a_listed_place_is_shut(listed, url):
    assert shut.shut(url)


@pytest.mark.parametrize("url", [
    None, "", "https://github.com/demo/moon-pot/../other", "https://example.org/#github.com/demo/moon-pot", "https://forum.example.net/post#id=77", "https://[이상한", "https://github.com/demo", "https://github.com/demo/moon-pot-2", "https://github.com/other/moon-pot",
    "https://api.github.com/search/repositories?q=github.com/demo/moon-pot", "https://pypi.org/project/moon/", "https://notmoonpot.example.org/",
    "https://example.org/", "https://arxiv.org/abs/2401.000012", "https://zenodo.org/records/1234", "https://forum.example.net/post?id=771",
    "https://forum.example.net/post", "https://huggingface.co/demo/moon-data", "https://openalex.org/W421"])
def test_other_places_stay_open(listed, url):
    assert not shut.shut(url)


@pytest.mark.parametrize("text", ["", "  ", " , \n"])
def test_an_empty_list_shuts_nothing(monkeypatch, text):
    monkeypatch.setenv("FOGMAP_BLOCK_URLS", text)
    found = [Found("a", "https://github.com/demo/moon-pot", "a", "github.com")]
    assert shut.entries() == () and shut.keep(found) == found and not is_shut("moon-pot")


def test_a_name_without_an_address_is_matched_by_the_name_of_the_repository(listed):
    assert is_shut("Moon Pot") and is_shut("moon_pot", "") and is_shut("x", "https://github.com/demo/moon-pot")
    assert not is_shut("moon") and not is_shut("Moon Pot", "https://github.com/other/moon-pot")


@pytest.mark.parametrize("bad", ["moonpot", "github.com/demo/a, https://", "a.example.org http://[secretpot"])
def test_a_line_that_cannot_be_read_stops_without_telling_it(monkeypatch, bad):
    monkeypatch.setenv("FOGMAP_BLOCK_URLS", bad)
    with pytest.raises(RuntimeError) as e:
        shut.shut("https://example.org/")
    assert "번째를 읽을 수 없음" in str(e.value) and not any(w in str(e.value) for w in ("pot", "demo", "example"))


def test_the_list_is_not_in_the_printed_settings(listed):
    assert "moon" not in repr(load()).lower()
