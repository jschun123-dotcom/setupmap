"""방법론의 넓은 목록 (M09, 결정 083). 자료는 method_list.json 이고 만든 까닭과 센 수는 docs/research/방법론_넓은목록_2026-12-23.md.

범용은 단계(정리·설계·진행·연구)마다 고르고, 도메인 방법론은 그 도메인의 구상일 때 곁들여 보인다. 목록의 조건은 모두 우리가 이끌어 낸 것(추론)이다.
"""
import json
import re
from pathlib import Path
from typing import NamedTuple

from ..m03_scope import field_places

_DATA = json.loads(Path(__file__).with_name("method_list.json").read_text(encoding="utf-8"))
STAGES = {"plan": ("무엇을 만들지 정리하기", "맨 처음, 만들기 전에"), "design": ("분석하고 설계하기", "정리한 뒤, 만들기 직전에"),
          "run": ("일을 진행하기", "만드는 동안 내내"), "study": ("새로 알아내고 확인하기", "아직 답이 없는 물음이 있을 때")}
# 단계마다 더 묻는 조건. 이름 → (화면 글자, 값 → 화면 글자). 여섯 조건(method_catalog.CONDITIONS)은 어느 단계에나 쓴다
ASKED: dict[str, tuple[str, dict[str, str]]] = {k: (v["label"], v["values"]) for k, v in _DATA["asked"].items()}
STAGE_OF = {k: v["stage"] for k, v in _DATA["asked"].items()}
NOT_ASKED = {k: (v["label"], v["values"]) for k, v in _DATA["not_asked"].items()}  # 묻지 않아 계산에 안 쓰고 '맞는 때'로만 보임
LISTS = _DATA["lists"]
SPACE = "우주"


class Item(NamedTuple):
    key: str
    stage: str
    name: str
    name_en: str
    form: str  # 방법 · 틀 · 분석 순서
    summary: str
    fits: dict[str, list[str]]
    unfits: dict[str, list[str]]
    helper: bool  # 그 단계의 물음에 혼자 답하지 못해 다른 방법에 곁들이는 것. 추천하지 않음 [추론]
    source: str
    direct: bool  # 그 방법을 만든 쪽이나 설명하는 글을 직접 봄. 아니면 모은 목록에서 이름만 봄
    lists: tuple[str, ...] = ()
    seen: int = 0  # 모은 목록들에 나온 횟수
    domain: str | None = None


GENERAL = tuple(Item(**{**x, "lists": tuple(x["lists"])}) for x in _DATA["general"])
DOMAIN = tuple(Item(**x) for x in _DATA["domain"])

_BOOK = re.compile(r"안내서|지침|표준|매뉴얼|핸드북|교과서|규격|백서|handbook|manual|guide ?book|guidelines?\b|standards?\b|specification|textbook|white ?paper|"
                   r"body of knowledge|\b(?:iso|iec|ieee|ecss|nist|prisma)\b", re.I)
_PAPER = re.compile(r"^https?://(?:www\.)?(?:doi\.org|arxiv\.org|openalex\.org|dl\.acm\.org|pubmed\.|pmc\.ncbi|link\.springer\.com|www\.nature\.com|ieeexplore\.)", re.I)

# DDBM 캔버스는 정리하는 틀이지 방법론이 아니다(결정 083, 사람이 정함). 목록에서 뺐으므로 조사에서 찾아도 방법으로 보이지 않는다
_NOT_METHOD = re.compile(r"^\W*ddbm\W*$|(?<![a-z])ddbm(?![a-z]).*(?:캔버스|canvas)|(?:캔버스|canvas).*(?<![a-z])ddbm(?![a-z])|"
                         r"data[- ]driven business model|데이터 ?(?:기반|주도) ?(?:비즈니스|사업) ?모델", re.I)


def is_not_method(name: str) -> bool:
    return bool(_NOT_METHOD.search(name))


def is_reading(name: str, url: str | None) -> bool:
    """방법이 아니라 읽을 글인가. 책과 표준은 이름으로, 논문은 연 주소로 안다."""
    return bool(_BOOK.search(name) or _PAPER.match(url or ""))


def domain_of(inputs: dict[str, str]) -> str | None:
    """구상이 속한 도메인 하나. 우주는 볼 곳 목록과 같은 규칙으로, 나머지는 낱말이 가장 많이 나온 곳."""
    if field_places.is_space(inputs):
        return SPACE
    said = " ".join(v for k, v in inputs.items() if k != "cannot").lower()
    hits = {d: sum(w in said for w in words) for d, words in _DATA["domain_words"].items()}
    best = max(hits, key=hits.get)
    return best if hits[best] else None


def named_in(text: str) -> set[str]:
    """글에 영어 이름이 그대로 나온 방법론의 열쇠. 한 낱말 이름은 흔한 말과 섞여 보지 않는다."""
    said = f" {re.sub(r'[^a-z0-9]+', ' ', text.lower())} "
    return {m.key for m in GENERAL + DOMAIN if " " in (n := re.sub(r"[^a-z0-9]+", " ", m.name_en.lower()).strip()) and f" {n} " in said}
