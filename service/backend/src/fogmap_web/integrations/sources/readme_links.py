"""설명서의 링크 가운데 데이터가 아닌 것을 앞뒤 글로 거른다 (이슈 #456). 네트워크와 DB 를 모른다.

    page = Page(설명서의 글); page.is_data("https://a.gov/x/", "Moon archive", 링크의 시작) → True

inside._place 가 데이터 자리라고 본 링크만 받는다. 같은 주소도 프로젝트가 읽느냐, 소개만 하느냐, 스스로 만들어 올렸느냐에 따라 갈리므로 주소만으로 정하지 않는다.
읽을거리와 꾸러미의 주소, 링크를 모은 목록은 먼저 뺀다. 나머지는 자료라는 근거에 점수를 더하고 아니라는 근거에 점수를 빼, ENOUGH 이상이면 데이터로 본다.
그 프로젝트가 스스로 만들어 올린 데이터셋도 데이터다(결정 108). 아니라고 본 것은 버리지 않고 부르는 쪽이 [미확인]으로 내린다.
"""
import re
from bisect import bisect_right
from urllib.parse import urlsplit

from .source_names import NOT_A_SOURCE

NEAR, LEAD = 3, 40  # 앞뒤로 보는 줄, 목록이나 표를 이끄는 줄을 찾아 올라가는 줄. 시작값 [추론]
MANY = 80  # 링크로 시작하는 목록과 표의 줄이 이보다 많으면 링크를 모은 목록으로 본다. 시작값 [추론]
ENOUGH = 3
TITLE = 7  # 보일 이름이 이보다 긴 낱말로 되어 있으면 글의 제목으로 본다. 시작값 [추론]
_HEADING = re.compile(r"^(#{1,6})[ \t]+(.+?)[ \t#]*$")
_FENCE = re.compile(r"^[ \t]*(?:```|~~~)")
_ITEM = re.compile(r"^\s*(?:[-*+]|\d+[.)]|\|)\s*")
_LISTED = re.compile(r"^\s*(?:[-*+]|\d+[.)]|\|)[^\[\n]{0,8}\[[^\]]+\]\(https?://", re.M)
_COLLECTION = re.compile(r"\bawesome\b|\bcurated (?:list|collection)\b|\blist of (?:free|public|awesome|open)\b|\bknow(?:n)? repositor", re.I)

_WEB = re.compile(r"https?://\S+")

# 주소가 자료의 자리를 말하는 것
_SHELF = re.compile(r"^https?://(?:www\.)?(?:huggingface\.co/datasets/|kaggle\.com/(?!code/|learn/|docs/)|data\.mendeley\.com/datasets/|figshare\.com/articles/)|/datasets?(?:[/.?#]|$)|"
                    r"^https?://(?:www\.)?(?:[\w-]+\.)*(?:open)?data(?:bases?|sets?)?\.[\w.-]*(?:gov|gouv|edu|ac|org|int)\b", re.I)
_DATA_PATH = re.compile(r"/(?:open)?data(?:sets?|base)?(?:[/.?#]|$)|/archives?(?:[/.?#]|$)", re.I)
# 데이터셋 하나의 쪽. 누가 올렸든 데이터셋이다
_ONE_SET = re.compile(r"^https?://(?:www\.)?(?:huggingface\.co/datasets/[\w.-]+/[\w.-]+|kaggle\.com/(?:datasets/[\w-]+/[\w-]+|(?:competitions|c)/[\w-]+)|data\.mendeley\.com/datasets/\w+|figshare\.com/articles/dataset/)", re.I)
_FRONT = re.compile(r"^https?://(?:www\.)?(?:huggingface\.co|kaggle\.com)/datasets/?(?:[?#]|$)", re.I)  # 데이터셋을 찾는 첫 화면
_API = re.compile(r"^https?://api\.|/(?:rest|api)(?:[/?#]|$)", re.I)
# data 가 들었지만 자료가 아니라 일이나 물건이나 설명을 이르는 말
_NOT_THE_DATA = re.compile(r"data[ _-]?(?:scien\w+|engineer\w*|analy\w+|pipelines?|platforms?|structures?|cent(?:er|re)s?|intensive|model(?:s|ing|ling)?|manipulation|synchroni\w+|flywheels?|protection|privacy|anonymi\w+|"
                           r"management|ur[il]s?|storage|types?|class(?:es)?|formats?|layers?|warehous\w+|lake(?:s|house)?|visuali\w+|processing|governance|quality|flows?|loaders?|augmentation|extraction|tools?|"
                           r"connect(?:ion|ions|or|ors)?|integration|parallel\w*|frames?|binding|editor|fitness|driven|mining|transfer|labell?ing|annotation|cleaning|validation|versioning|orchestrat\w+|"
                           r"stack|apps?|teams?|strategy|literacy|ethics|security|mesh|catalog(?:ue)?s?|ops|preparation|preprocessing|wrangling|ingestion|architect\w*)|linked data|synthetic data|big data|custom data|metadata|"
                           r"data for (?:ai|llms?|training|finetuning)|(?:service|component|app|model|plugin|image) catalog(?:ue)?s?|train(?:ing)? custom data", re.I)
# 다른 말로 적은 데이터셋
_ABROAD = r"veri (?:set|kaynağı|taban)\w*|conjuntos? de da[td]os|jeux? de données|datens[aä]tz\w*|набор\w* данных|датасет\w*|bộ dữ liệu"
_DATA = re.compile(r"(?<![a-z])(?:data|datasets?|databases?|catalog(?:ue)?s?|archives?|corpus|corpora|horizons|ephemer\w+|records|recordings|csv|geojson|shapefiles?)(?![a-z])|데이터|자료|数据|數據|資料|データ|" + _ABROAD, re.I)
# 절의 제목이나 이끄는 줄이 자료를 말하는 것
_DATA_PART = re.compile(r"\b(?:data|datasets?|databases?|corpus|corpora|sources|benchmarks|(?:required|input) (?:files?|data)|fonti|fuentes|quellen|données|datos|dados|daten|dati)\b|데이터|자료|数据|數據|資料|データ|" + _ABROAD, re.I)
# 받거나 읽거나 학습하거나 잰다는 말
_USED = re.compile(r"\b(?:download(?:s|ed|ing)?|fetch(?:es|ed)?|trained|training|fine-?tuned|test(?:ed)? on|evaluat\w+|measured on|benchmark(?:s|ed)? on|acquired|collected|obtained|sourced|taken (?:from|by)|extract(?:s|ed|ing)?|"
                   r"data ?sources?|datasets? sources?|sources?|source links?|original|raw|quer(?:y|ies)|search(?:es)?|hits|scrap\w+|ingest\w*|import(?:s|ed)?|index(?:es|ed)?|reads?|reading|pulls?|crawl\w*|pars(?:e|es|ing)|"
                   r"collect\w+|accessed|supports the following|datasets? (?:for|used|are|is)|using|use[sd]?|utili[sz]e[sd]?|from|connects?|based on|dataset)\b|kaynağı|kullanıl|utiliza|utilis[ée]|verwende|использ|sử dụng|출처|내려받|사용|来源|下载|使用|利用", re.I)
# 스스로 만들어 내놓는다는 말, 남이 하는 일이라는 말
_OWN = re.compile(r"\b(?:we (?:release|publish|provide|open-?source)|released?|our (?:data(?:set)?|benchmark|corpus)|this dataset|dataset mirror|mirror(?:ed)?|open-artifact|companion|deposits?|cited|we built|"
                  r"available (?:at|on)|hosted on|published (?:at|on)|archived (?:on|at))\b|🤗 ?HF", re.I)
_OTHERS = re.compile(r"\b(?:alternatives?|similar (?:projects?|tools?)|related (?:work|projects?|tools?)|links|useful|resources|support|funding|sponsors?|grants?|acknowledg\w*|credits?|thanks?|built with|made with|tech stack|"
                     r"references?|bibliograph\w*|citations?|cit(?:e|ing)|publications?|papers?|articles?|blogs?|posts?|(?:further|recommended|additional) reading|read more|learn(?:ing)?|courses?|books?|tutorials?|talks?|"
                     r"press|media|news|careers?|jobs?|internships?|licen[sc]es?|licensing|documentation|community|contribut\w+|badges?)\b|참고 ?(?:문헌|자료)|인용|라이선스|参考|引用|授權", re.I)
# 보일 이름이 읽을거리나 설명이나 이용 허락이라고 스스로 말하는 것
_SAID_READING = re.compile(r"\b(?:how to|how we|guides?|guidelines?|tutorials?|documentation|docs|courses?|books?|lectures?|blog|articles?|papers?|introduction|intro|fundamentals|beginners?|bootcamp|licen[sc]es?|agreement|"
                           r"legal|terms|privacy|website|software|releases?|apply|slides?|videos?|weekly|newsletter|demo|spaces?)\b|條款|授權|라이선스|이용 ?약관|블로그|강의", re.I)
# 글, 강의, 책, 영상, 논문을 두는 곳과 꾸러미를 받는 곳
_READING = re.compile(r"(?:^|\.)(?:youtu\.be|vimeo\.com|udemy\.com|udacity\.com|coursera\.org|edx\.org|datacamp\.com|oreilly\.com|manning\.com|packtpub\.com|amazon\.(?:com|co\.\w+|de|in)|springer\.com|sciencedirect\.com|ieee\.org|"
                      r"acm\.org|mdpi\.com|wiley\.com|nature\.com|frontiersin\.org|openreview\.net|researchgate\.net|semanticscholar\.org|ssrn\.com|archives-ouvertes\.fr|substack\.com|dev\.to|towards\w+\.\w+|\w*techblog\.com|"
                      r"reddit\.com|devpost\.com|notion\.\w+|feishu\.cn|web\.archive\.org|w3\.org|ietf\.org|crates\.io|npmjs\.com|metacpan\.org|rubygems\.org|packagist\.org|nuget\.org|maven\.org|jfrog\.org|docker\.com|"
                      r"f-droid\.org|play\.google\.com)$", re.I)
_READING_HOST = re.compile(r"^(?:blogs?|engineering|news|press|medium|careers?|jobs|academy|courses?|learning|status|forum|community|docs|developers?|wiki)\.", re.I)
_READING_PATH = re.compile(r"/(?:blogs?|posts?|articles?|news|newsletter|courses?|learn|lessons?|tutorials?|training|books?|publications?|docs|documentation|guides?|manual|jobs?|careers?|"
                           r"about|contact|account|login|signup|pricing|products?|solutions|legal|terms|privacy|licen[sc]e|software[\w-]*|apps?|containers?|spaces|project_info[\w.]*|vuln/detail|pmc|artifactory|fdroid|[\w-]*releases|leaderboard)(?:[/?#]|$)|"
                           r"/pubmed/\d+|pubmed\.ncbi\.nlm\.nih\.gov/\d+|\.(?:ipynb|deb|dmg|msi|apk)\b", re.I)
_GOV = re.compile(r"(?:\.gov|esa\.int|jaxa\.jp)$", re.I)
# 논문, 코드, 모델, 자료를 한 줄에 늘어놓은 것은 자기가 내놓은 것들이다
_ARTIFACTS = re.compile(r"\[[^\]]*\b(?:paper|arxiv|code|models?|website|project page|docs|spaces?|demo)\b[^\]]*\]\(", re.I)
# 이름이 말해 주는 것이 없으면(here) 앞뒤 글이 말한다
_VAGUE = re.compile(r"\W*(?:here|links?|this(?: link| page)?|download|page|site|website|여기|링크|这里|此处|aquí|ici|hier|buradan?|здесь)\W*", re.I)
_NOT_A_SET = re.compile(r"\b(?:posters?|slides?|papers?|preprints?|checkpoints?|weights|software)\b", re.I)  # 보관처에 올린 것이 데이터셋이 아니라는 말
_CALLED_SET = re.compile(r"\bdata ?sets?\b|데이터 ?셋|数据集|" + _ABROAD, re.I)
_ELSEWHERE = re.compile(r"\b(?:alternatives?|similar|related|acknowledg\w*|credits?|thanks?|licen[sc]\w*)\b", re.I)  # 남의 것을 적는 절
_STRONG = re.compile(r"\b(?:download(?:ed)?|fetch(?:ed|es)?|trained on|tested on|training|acquired|data ?sources?|dataset sources?)\b|下载|数据集|내려받", re.I)
_LAW = re.compile(r"\blicen[sc]e|\bagreement\b|\blegal\b|\bterms\b|條款|授權|라이선스", re.I)
_CITED = re.compile(r"\b(?:doi|url|howpublished|note)\s*=\s*[{\"']|\\url\{|@\w+\{|\bet al\b|concept doi", re.I)
_OWNER = re.compile(r"(?:huggingface\.co/(?:datasets/|spaces/)?|github\.com/|kaggle\.com/datasets/)([\w.-]+)/?([\w.-]*)", re.I)
_BADGE = re.compile(r"img\.shields\.io|/badge[/.]|badge\.svg|<img", re.I)


class Page:
    def __init__(self, text: str):
        self.lines, self.starts, self.titles = text.split("\n"), [0], []
        chain: list[tuple[int, str]] = []
        fenced = False
        for line in self.lines:
            self.starts.append(self.starts[-1] + len(line) + 1)
            fenced ^= bool(_FENCE.match(line))
            if not fenced and (m := _HEADING.match(line)):
                chain = [x for x in chain if x[0] < len(m[1])] + [(len(m[1]), m[2])]
            # 맨 위의 제목은 프로젝트의 이름이라 보지 않는다. 그것뿐이면 본다
            self.titles.append(" / ".join([title for _, title in chain][1:][-2:] or [title for _, title in chain]))
        self.owned: dict[str, set[str]] = {}  # 올린 이 → 이 설명서에 나오는 그 사람의 것들
        for owner, name in _OWNER.findall(text):
            self.owned.setdefault(owner.lower(), set()).add(name.lower())
        self.collection = len(_LISTED.findall(text)) > MANY or bool(_COLLECTION.search(" ".join(self.lines[:15])))

    def _leading(self, n: int) -> str:
        """목록이나 표의 줄을 이끄는 줄들: 덜 들여 쓴 윗줄과, 목록 바로 위의 글."""
        found, deep = [], _indent(self.lines[n])
        for line in reversed(self.lines[max(0, n - LEAD):n]):
            if _HEADING.match(line):
                break
            if not line.strip():
                continue
            if _ITEM.match(line):
                if _indent(line) < deep:
                    found, deep = [*found, line], _indent(line)
            elif _indent(line) <= deep:
                return " ".join([*found, line])
        return " ".join(found)

    def _around(self, n: int) -> tuple[str, str]:
        """(그 줄과 이어진 줄, 이끄는 줄). 빈 줄이나 제목을 넘지 않는다."""
        item = bool(_ITEM.match(self.lines[n]))
        near = [self.lines[n]]
        for step in (1,) if item else (-1, 1):
            for i in range(n + step, n + step * (NEAR + 1), step):
                if not 0 <= i < len(self.lines) or not self.lines[i].strip() or _HEADING.match(self.lines[i]) or item and _ITEM.match(self.lines[i]):
                    break  # 목록의 이웃 줄은 저마다 다른 것을 말한다
                near.append(self.lines[i])
        return " ".join(near), self._leading(n) if item else ""

    def is_data(self, url: str, shown: str, start: int) -> bool:
        parts, n = urlsplit(url), bisect_right(self.starts, start) - 1
        host, line = (parts.hostname or "").removeprefix("www."), self.lines[n]
        shelf = bool(_SHELF.search(url))
        one_set = bool(_ONE_SET.search(url))
        if _FRONT.search(url) or self.collection or _LAW.search(shown) or _READING.search(host) or _READING_PATH.search(url) or not shelf and (_READING_HOST.search(host) or NOT_A_SOURCE.search(url)):
            return False
        if _CITED.search(line[:start - self.starts[n]][-80:]) or _BADGE.search(line) and not (one_set or shelf and "dataset" in line.lower()):
            return False
        near, lead = (_WEB.sub(" ", x).replace("_", " ") for x in self._around(n))
        called = bool(_CALLED_SET.search(shown))
        if "zenodo" in url and _NOT_A_SET.search(near) and not called and not _CALLED_SET.search(near):
            return False
        title, name = self.titles[n].replace("_", " "), _NOT_THE_DATA.sub(" ", shown.replace("_", " "))
        if one_set:
            return not _ELSEWHERE.search(title)
        named = bool(_DATA.search(name))
        if not (named or shelf) and (_SAID_READING.search(shown) or len(shown.split()) > TITLE):
            return False
        address = 3 if shelf else 1 if _DATA_PATH.search(parts.path) or _GOV.search(host) and (host.count(".") > 1 or parts.path.strip("/")) or "zenodo" in url else 0
        if address and not named:
            if _GOV.search(host):
                named = 2 * bool(_API.search(url))  # 정부 기관의 API 는 코드나 주석에 주소만 적혀 있어도 자료를 받는 곳이다
            else:
                named = bool(_VAGUE.fullmatch(shown) and _STRONG.search(near))
        section = bool(_DATA_PART.search(_NOT_THE_DATA.sub(" ", f"{title} {lead}")))
        told = bool(_DATA.search(_NOT_THE_DATA.sub(" ", near)))
        used = bool(_USED.search(f"{near} {lead}"))
        score = address + named + 2 * section + told + used
        if not _STRONG.search(f"{near} {lead}"):
            owner = _OWNER.search(url)
            score -= 4 * bool(_OWN.search(f"{near} {lead}") or len(_ARTIFACTS.findall(line)) > 1 or owner and len(self.owned.get(owner[1].lower(), ())) > 1)
        apart = bool(_OTHERS.search(title)) and not section and not (told and used) and not (address and called)  # 감사나 참고의 절. 자료를 받는다고 적은 줄이면 상관없다
        return score - 2 * apart >= ENOUGH


def _indent(line: str) -> int:
    return len(line) - len(line.lstrip())
