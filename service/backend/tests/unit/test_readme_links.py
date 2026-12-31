"""설명서에서 데이터로 올리는 링크를 앞뒤 글로 거르기 (이슈 #456). 저장소와 자료의 이름은 지어낸 것이다."""
import pytest

from fogmap_web.integrations.sources import inside, readme_links

HF, MOON = "https://huggingface.co/datasets/lab/moon", "https://demo.net/data/moon/"


def data(text):
    return {k.removeprefix("link:4:"): name for k, name in inside.links(text).items() if k.startswith("link:4:")}


def aside(text):
    return {k.removeprefix("aside:4:"): name for k, name in inside.links(text).items() if k.startswith("aside:4:")}


@pytest.mark.parametrize("text", [
    pytest.param("## Data\n\nDownload [Data Structures](https://www.amazon.com/dp/1234567890) dataset", id="책"),
    pytest.param("## Data\n\nDownload [SQL for data](https://www.udemy.com/course/sql-for-data/) dataset", id="강의"),
    pytest.param("## Data\n\nThe dataset is from [our data](https://demo.net/blog/our-data/)", id="블로그의 주소"),
    pytest.param("## Data\n\nThe dataset is from [data](https://demotechblog.com/data)", id="블로그의 집"),
    pytest.param("## Data\n\nThe dataset is from [data](https://docs.demo.net/data)", id="설명 쪽"),
    pytest.param("## Data\n\nThe dataset is under the [Data License Agreement](https://demo.net/data/)", id="이용 허락"),
    pytest.param("## Data\n\nDownload the dataset, [Data 12345](https://www.ncbi.nlm.nih.gov/pubmed/12345)", id="논문 하나"),
    pytest.param("We hire. [Data Science Fellowship](https://demo.net/x/) uses it.", id="data 가 든 일의 이름"),
    pytest.param("We used a [GPU](https://demo.net/en/data/v1/) for it.", id="자료라는 말이 없는 줄"),
    pytest.param("## Data\n\nWe use [Seven Strange Things We Saw When Reading Raw Files](https://demo.net/data/seven)", id="글의 제목"),
    pytest.param("# Tool\n\n## Acknowledgements\n\nThanks to [NASA](https://www.nasa.gov/data/)", id="감사의 절"),
    pytest.param(f"# Tool\n\n## References\n\n- [Moon archive]({MOON})", id="참고 목록의 절"),
    pytest.param("[![DOI](https://zenodo.org/badge/DOI/10.5281/zenodo.123.svg)](https://doi.org/10.5281/zenodo.123)", id="자기 배포물의 배지"),
    pytest.param('# Our Dataset\n\n<a href="https://doi.org/10.5281/zenodo.123"><img src="https://img.shields.io/badge/paper-1"></a>', id="데이터라는 제목 밑의 그림 배지"),
    pytest.param("## Data\n\n```\n@software{x, url = {https://doi.org/10.5281/zenodo.123}}\n```", id="자기 인용"),
    pytest.param("We release our [moon data](https://demo.net/data/moon/)", id="데이터셋의 쪽이 아닌 곳에 스스로 내놓은 것"),
    pytest.param("## Data\n\n[Paper](https://demo.net/p) | [Code](https://demo.net/c) | [Data](https://demo.net/data/)", id="논문, 코드와 나란히 놓인 자기 쪽"),
    pytest.param(f"# Tool\n\n## Related work\n\n- [Moon dataset]({HF})", id="남의 것을 적는 절의 데이터셋"),
    pytest.param("## Data sources\n\n- https://www.kaggle.com/datasets", id="데이터셋을 찾는 첫 화면"),
    pytest.param("## Dataset\n\n* Poster: [doi](https://doi.org/10.5281/zenodo.123)", id="보관처에 올린 발표 자료"),
    pytest.param("The data is ready. Click [here](https://demo.net/data/moon/)", id="받으라는 말 없이 here뿐인 링크"),
    pytest.param(f"# Awesome Moon\n\n## Datasets\n\n- Download the [Moon dataset]({HF})", id="링크를 모은 목록"),
    pytest.param("# Moon\n\n" + "\n".join(f"- [x{n}](https://x{n}.net/)" for n in range(readme_links.MANY + 1)) + f"\n\n## Datasets\n\n- Download the [Moon dataset]({HF})", id="링크가 아주 많은 목록")])
def test_what_is_not_data_is_kept_apart(text, monkeypatch):
    """데이터로 올라가지 않고, 지워지지도 않는다(결정 108)."""
    assert data(text) == {} and len(aside(text)) == 1
    monkeypatch.setattr(readme_links.Page, "is_data", lambda *_: True)
    assert data(text) != {} and aside(text) == {}  # 거르기 앞에서는 데이터로 올라오던 꼴이다


@pytest.mark.parametrize("text, home", [
    pytest.param(f"Trained on [moon]({HF}).", HF, id="자료를 두는 곳"),
    pytest.param(f"We release our dataset at [moon]({HF})", HF, id="스스로 만들어 올린 데이터셋"),
    pytest.param(f"[Paper](https://demo.net/p) | [Code](https://demo.net/c) | [Dataset]({HF})", HF, id="논문, 코드와 나란히 올린 데이터셋"),
    pytest.param(f"A new [moon]({HF}) set. Try the [app](https://huggingface.co/spaces/lab/moon-app)", HF, id="올린 이의 다른 것도 있는 데이터셋"),
    pytest.param("### Videos\n\n* Download videos and splits [here](https://demo.net/data/moon.php)", "https://demo.net/data/", id="이름이 here뿐이면 앞뒤 글을 봄"),
    pytest.param("# Araç\n\n[Ay](https://demo.net/data/ay) veri seti kullanılmıştır.", "https://demo.net/data/", id="영어가 아닌 설명"),
    pytest.param("## Start\n\n```\n# Free key: https://api.demo.gov/\nrun app\n```", "https://api.demo.gov/", id="주석에 적힌 정부 기관의 API"),
    pytest.param("# Tool\n\n## References\n\n* [Crater data set](https://demo.net/data/crater.html)", "https://demo.net/data/", id="참고의 절에 적힌 데이터셋"),
    pytest.param("| Competition | Tech |\n|---|---|\n| **[Moon 6](https://www.kaggle.com/c/moon-6)** | PyTorch |", "https://kaggle.com/c/moon-6", id="대회를 모은 표"),
    pytest.param(f"We release our models. Download the [moon]({HF}) dataset first, also see [app](https://huggingface.co/spaces/lab/a)", HF, id="받으라고 적으면 남음"),
    pytest.param("# Tool\n\n## Datasets\n\n#### school: https://eric.ed.gov/?id=1", "https://eric.ed.gov/", id="위 제목이 데이터"),
    pytest.param("The tool supports the following sources:\n\n- PDF\n- [PubMed XML](https://pubmed.ncbi.nlm.nih.gov/download/)", "https://pubmed.ncbi.nlm.nih.gov/download/", id="목록을 이끄는 줄"),
    pytest.param("- Datasets:\n    - [Small](https://demo.net/data/small/)", "https://demo.net/data/", id="덜 들여 쓴 윗줄"),
    pytest.param("# Tool\n\n## Discovery: eight sources\n\n- **[Trials](https://trials.demo.gov/)** — registered studies", "https://trials.demo.gov/", id="읽는 곳을 늘어놓은 절"),
    pytest.param("# Tool\n\n## Citation\n\n[2] Open Data Portal, Trips. Accessed: 2026. https://data.demo.gov/Trips/x", "https://data.demo.gov/Trips/", id="인용의 절에 적힌 원자료"),
    pytest.param("# Tool\n\n## Acknowledgements\n\n- the [Net Archive](https://archive.org),\n  whose open data the app reads", "https://archive.org/", id="감사의 절이어도 읽는다고 적음"),
    pytest.param("The gunshot dataset\n([Zenodo record 123](https://zenodo.org/records/123)) has to be\ndownloaded by hand", "https://zenodo.org/records/123", id="문단의 앞뒤 줄"),
    pytest.param(f"# Tool\n\n```\n## References\n```\n[Moon archive]({MOON})", "https://demo.net/data/", id="코드 속의 #은 제목이 아님")])
def test_what_is_data_stays(text, home):
    assert set(data(text)) == {home} and aside(text) == {}


def test_neighbours_in_a_list_speak_for_themselves():
    text = "- downloads the dataset nightly\n- [Moon](https://demo.net/data/moon/)\n- trained on raw data"
    assert data(text) == {}


def test_one_good_mention_is_enough():
    """같은 자료가 배지로 한 번, 받는 곳으로 한 번 나오면 남는다. 이름은 남은 쪽의 것."""
    text = "[![DOI](https://zenodo.org/badge/DOI/10.5281/zenodo.123.svg)](https://doi.org/10.5281/zenodo.123)\n\nDownload [Crater dataset](https://zenodo.org/records/123)."
    assert data(text) == {"https://zenodo.org/records/123": "Crater dataset"} and aside(text) == {}
    assert data("\n\n".join(reversed(text.split("\n\n")))) == data(text) and aside("\n\n".join(reversed(text.split("\n\n")))) == {}


def test_other_slots_are_as_before():
    """거른 것도 상한에 센다. 논문과 모델은 거르지도 새로 들이지도 않는다."""
    books = "\n".join(f"[Data {n}](https://demo{n}.net/blog/data)" for n in range(inside.MAX_LINKS - 1))
    text = f"## References\n\n{books}\nhttps://arxiv.org/abs/2401.00001\nhttps://huggingface.co/a/b"
    assert len(aside(text)) == inside.MAX_LINKS - 1
    assert {k: v for k, v in inside.links(text).items() if k.startswith("link:")} == {"link:2:https://arxiv.org/abs/2401.00001": "arxiv.org/abs/2401.00001"}
    assert set(inside.links("## References\n\nhttps://huggingface.co/a/b")) == {"link:6:https://huggingface.co/a/b"}


def test_what_was_read_before_is_kept_but_not_used_again():
    assert inside.marks() == (inside.MARK, inside.BEFORE) and inside.MARK != inside.BEFORE == "inside:1"
