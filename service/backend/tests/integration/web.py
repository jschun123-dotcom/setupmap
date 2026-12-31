"""가짜 인터넷. 받은 요청과 그때의 시계를 적어 두어 예절을 잴 수 있다."""
import json
import threading
from pathlib import Path

import httpx

from fogmap_web.integrations.sources import Fetcher

SOURCES = Path(__file__).parents[1] / "fixtures" / "sources"

README = """# Plant calendar
[![build](https://img.example.org/b.svg)](https://ci.example.org) <!-- 숨은 말 -->
Reminds you when each plant needs water, using the [weather](https://w.example.org) of the day.
```
pip install secret-command
```
"""
ABSTRACT = {"We": [0], "schedule": [1, 7], "watering": [2], "from": [3], "soil": [4], "readings;": [5], "the": [6], "saves": [8], "water.": [9]}

HUB = {"datasets": [{"id": "demo/pot-moisture", "gated": False, "description": "\n\t\nPot  Moisture for plant watering\n… See the full description on the dataset page: x"},
                    {"id": "demo/locked-pots", "gated": "manual", "description": "신청해야 받음"}],
       "models": [{"id": "demo/plant-leaf-model", "gated": False, "pipeline_tag": "image-classification", "cardData": {"license": "mit"}},
                  {"id": "이상한 이름", "gated": False}]}


# 특허와 일반 웹 검색의 답. 실제 답에서 쓰는 칸만 남긴 모양(2026-12-23)
PATENTS = [{"id": "WO2011066229", "source": "PAT", "title": "PLANT  WATERING SYSTEMS", "pubYear": "2011",
            "abstractText": "<p>A container which waters a plant when its soil turns dry.</p>"},
           {"id": "이상한 번호", "source": "PAT", "title": "x"}]
PAGES = [{"url": "https://pots.example.org/guide", "title": "Pot care\n guide", "content": "발췌 글"},
         {"url": "https://www.pots.example.org/en/guide", "title": "Pot care guide (EN)", "content": "발췌 글"},
         {"url": "ftp://files.example.org/x", "title": "x"}, {"url": "https://[이상한", "title": "x"},
         {"url": "http://water.example.org/", "title": "Water day", "content": "발췌 글"}]


class Clock(threading.Event):
    """기다리면 시간이 바로 흐르는 시계. 종료 신호 자리에 끼운다."""

    def __init__(self):
        super().__init__()
        self.now = 1000.0

    def __call__(self):
        return self.now

    def wait(self, timeout=None):
        self.now += timeout or 0
        return self.is_set()


class Web:
    def __init__(self):
        self.clock, self.asked = Clock(), []
        self.robots: dict[str, str | int] = {}  # 곳 → 글 또는 상태 번호. 없으면 404
        self.pages: dict[str, httpx.Response] = {}
        self.pypi: dict[str, dict | int] = {}  # 꾸러미 이름 → project_urls 또는 상태 번호
        self.files: dict[str, str] = {}  # 깃허브 저장소의 첫 폴더에 있는 의존성 파일
        self.works: list[dict] = []  # 논문 목록의 답에 더할 것
        self.papers: list[dict] = []  # Hugging Face 의 논문 검색 결과
        self.patents, self.results = PATENTS, PAGES

    def fetcher(self, interval: float | None = 1.0) -> Fetcher:
        f = Fetcher(httpx.MockTransport(self), resolve=lambda host: "93.184.216.34", stop=self.clock, clock=self.clock)
        f.min_interval = interval
        return f

    def urls(self, robots=False) -> list[str]:
        return [u for u, _ in self.asked if robots or not u.endswith("/robots.txt")]

    def tree(self, repo: str) -> list[str]:
        """그 저장소에 있는 파일들. pages 에 따로 넣은 것도 함께."""
        raw = f"https://raw.githubusercontent.com/{repo}/HEAD/"
        return list(dict.fromkeys(["README.md", *self.files, *(u[len(raw):] for u, r in self.pages.items() if u.startswith(raw) and r.status_code == 200)]))

    def registry(self, request):
        """PyPI 의 공개 API(m11_scan 이 부름)."""
        got = self.pypi.get(request.url.path.split("/")[2], 404)
        return httpx.Response(got) if isinstance(got, int) else httpx.Response(200, json={"info": {"version": "1.0", "project_urls": got}})

    def __call__(self, request):
        host = request.headers["host"]
        url = f"{request.url.scheme}://{host}{request.url.raw_path.decode()}"
        self.asked.append((url, self.clock.now))
        assert request.url.host == "93.184.216.34" and request.extensions["sni_hostname"] == host.partition(":")[0]
        if url.endswith("/robots.txt"):
            rule = self.robots.get(host, 404)
            return httpx.Response(rule) if isinstance(rule, int) else httpx.Response(200, text=rule)
        if url in self.pages:
            return self.pages[url]
        path = url.split(host, 1)[1]
        if host == "raw.githubusercontent.com":
            name = path.rpartition("/")[2]
            text = README if name == "README.md" else self.files.get(name)
            return httpx.Response(200, text=text) if text is not None else httpx.Response(404)
        if host == "huggingface.co" and path.startswith("/api/papers/search?"):
            return httpx.Response(200, json=self.papers)
        if host == "huggingface.co" and path.startswith("/api/"):
            kind = path.split("/")[2].partition("?")[0]
            if path.startswith(f"/api/{kind}?"):
                return httpx.Response(200, json=HUB[kind])
            return httpx.Response(200, json={"id": path.partition("?")[0].split("/", 3)[3], "gated": False, "description": "화분 자료"})
        if host == "huggingface.co" and path.endswith("/raw/main/README.md"):
            return httpx.Response(200, text="---\nlicense: mit\n---\n# Card\nSoil moisture readings of forty pots over one year.")
        if host == "www.ebi.ac.uk":
            return httpx.Response(200, json={"resultList": {"result": self.patents}})
        if host == "api.mwmbl.org":
            return httpx.Response(200, json={"results": self.results})
        if host == "api.openalex.org":
            if path.startswith("/works/W"):
                return httpx.Response(200, json={"id": "https://openalex.org/W1", "display_name": "Watering Plants On Time",
                                                 "publication_year": 2024, "type": "article", "abstract_inverted_index": ABSTRACT})
            got = json.loads((SOURCES / "openalex.json").read_text(encoding="utf-8"))
            return httpx.Response(200, json={"results": got["results"] + self.works})
        if host == "api.github.com" and "/git/trees/" in path:
            return httpx.Response(200, json={"tree": [{"path": n, "type": "blob"} for n in self.tree(path.split("/git/")[0][7:])], "truncated": False})
        if host == "api.github.com" and path.endswith("/contents/"):
            return httpx.Response(200, json=[{"name": n, "type": "file"} for n in ["README.md", *self.files]] + [{"name": "src", "type": "dir"}])
        if host == "api.github.com":
            if path.startswith("/repos/"):
                return httpx.Response(200, json={"full_name": path[7:], "description": "한 줄"})
            return httpx.Response(200, content=(SOURCES / "github.json").read_bytes())
        return httpx.Response(200, html=(SOURCES / "page.html").read_text(encoding="utf-8"))
