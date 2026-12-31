"""비슷한 공개 프로젝트 하나를 열어 실제로 쓴 것의 이름만 꺼낸다 (결정 032의 선 안에서, 요청 W127의 REA).

    look(fetcher, 저장소 주소) → {"pypi:rasterio": "requirements.txt", "name:2:U-Net": "README.md", "link:4:https://…": "README.md#이름", …}

공개된 소스와 의존성 파일, 설명서만 읽는다. 디컴파일하지 않는다. 파일의 글은 돌려주지도 적지도 않는다.
처음 값은 적힌 것만 읽는 것이다(MARK). GitHub API 는 파일 목록에 한 번만 쓰고, 파일은 raw 에서 있는 것만 받는다. 그래서 한 곳에 많아야 MAX_FILES + 1 번 묻는다.

FOGMAP_READ_SOURCE=on 이면 소스 안까지 읽는다(DEEP). 파일 목록(GitHub API)과 묶음 파일(codeload)을 한 번씩 묻고, 소스 안까지 훑는다(결정 093, source_names). 묶음에 없는 것만 raw 에서
받으므로 보통은 두 번, 많아도 MAX_ASKED 번이다. 저장소 하나에 SECONDS 초까지이고, 넘으면 읽지 못한 것으로 둔다. 묶음을 받지 못하면 적힌 것만 읽던 때와 같다.
github.com 의 robots 는 묶음을 받는 길을 막지만 codeload.github.com 은 막지 않는다(2026-12-24 확인). 받기 전에 그곳의 규칙을 다시 본다.
"""
import json
import re
import sys
import tarfile
import tomllib
import zlib
from typing import BinaryIO
from urllib.parse import quote, urlsplit

import yaml

from ...settings import load
from . import Blocked, Fetcher, depfiles, github, huggingface, source_arch
from .readme_links import Page
from .source_names import SECRET, Names, clean, closed

MARK, DEEP = "inside:3", "inside:2"  # 적힌 것까지, 소스 안까지 본 저장소의 표시. 꺼내는 법이 바뀌면 숫자를 올려 옛 결과를 다시 쓰지 않게 한다
BEFORE = "inside:1"  # 데이터 링크를 거르기 전(이슈 #456)에 읽은 것의 표시. 하던 조사에서는 그대로 쓰고, 새 조사는 다시 읽는다
WAYS, METHODS, DATA, LIBRARY, MODELS, INFRA = 1, 2, 4, 5, 6, 8  # 꺼낸 것을 넣는 자리
LISTS, CODES = 3, 2  # 의존성 파일, 그것이 없을 때 import 줄을 볼 코드 파일의 수
MAX_FILES = LISTS + CODES + 2  # 설명서 하나, 띄우는 파일 하나를 더한 것
MAX_LINKS = 12
ASIDE = "aside:"  # 설명서에 있으나 그 프로젝트의 자료인지 확인하지 못한 링크의 이름표. 뒤는 link: 와 같다
PACK = "https://codeload.github.com"
MAX_PACK, MAX_UNPACKED, MAX_MEMBERS = 30_000_000, 400_000_000, 60_000  # 받는 묶음, 풀었을 때, 든 파일의 수. 시작값 [추론]
MAX_LISTED, MAX_CODE = 200_000, 2_000_000  # 적힌 파일 하나, import 줄을 보는 코드 하나
MAX_HELD = 8_000_000  # 들고 있는 적힌 파일과 코드의 합(바이트). 의존성 파일이 수천 개인 저장소가 있다
MAX_ASKED = MAX_FILES + 1  # 저장소 하나에 묻는 수. 파일 목록과 묶음까지 모두
SECONDS = 30  # 저장소 하나를 읽는 시간의 위. 넘으면 다 읽지 못한 것으로 둔다
FEW, MORE_CODES = 30, 5  # 묶음이 잘려 소스를 이만큼도 못 봤으면 raw 에서 몇 개를 더 봄. 예전의 물음 횟수를 넘지 않게
MORE_RUNS = 6  # 띄우는 파일을 이만큼까지 더 봄
_PATH = re.compile(r'"path":\s*"([^"\\]+)"')
_README = re.compile(r"readme(?:\.(?:md|rst|txt))?", re.I)
_REQUIRE = re.compile(r"requirements(?!.*(?:dev|test|doc|lint)).*\.txt", re.I)
_SIDE = re.compile(r"(?:^|/)(?:tests?|docs?|examples?|archive|old|vendor|third_party|node_modules|\.\w+)/", re.I)
_TELLING = re.compile(r"(?:^|[/_-])(?:main|app|train|eval|model|predict|simulat|detect|process|pipeline|analy|engine|core|metric|loss|dataset)", re.I)
_IMPORT = re.compile(r'^[\s"]*(?:from\s+([A-Za-z_]\w*)[\w.]*\s+import\b|import\s+([A-Za-z_][\w., ]*))', re.M)
# import 하는 이름과 꾸러미 이름이 다른 것
IMPORTED = {"cv2": "opencv-python", "sklearn": "scikit-learn", "skimage": "scikit-image", "PIL": "pillow", "yaml": "pyyaml", "bs4": "beautifulsoup4",
            "osgeo": "gdal", "serial": "pyserial", "dateutil": "python-dateutil", "dotenv": "python-dotenv", "mpl_toolkits": "matplotlib"}
IMPORTED_DEEP = IMPORTED | {"imblearn": "imbalanced-learn", "win32gui": "pywin32", "win32api": "pywin32", "win32con": "pywin32", "fitz": "pymupdf", "hydra": "hydra-core", "batman": "batman-package", "tavily": "tavily-python", "win32com": "pywin32", "webview": "pywebview", "airflow": "apache-airflow",
                            "Bio": "biopython", "jwt": "pyjwt", "usb": "pyusb", "git": "gitpython", "docx": "python-docx", "pptx": "python-pptx", "magic": "python-magic", "attr": "attrs", "OpenSSL": "pyopenssl", "Crypto": "pycryptodome"}
_BUILT_IN = frozenset("pypi:distutils pypi:pkg-resources pypi:js pypi:pyodide pypi:imp pypi:idaapi pypi:bpy pypi:idc".split())  # 따로 까는 꾸러미가 아닌 것

# 설명서와 파일 이름에서 알아보는 이름. 여기 없는 것은 논문과 자료의 링크로 찾는다
NAMED = tuple((slot, name, re.compile(rf"(?<![A-Za-z0-9])(?:{like})(?![A-Za-z0-9])", 0 if exact else re.I)) for slot, name, like, exact in (
    (METHODS, "U-Net", r"u-?net", False), (METHODS, "YOLO", r"yolo(?:[- ]?v?\d+[a-z]?|x)?", False), (METHODS, "Mask R-CNN", r"mask[- ]?r-?cnn", False),
    (METHODS, "Faster R-CNN", r"faster[- ]?r-?cnn", False), (METHODS, "ResNet", r"resnet-?\d*", False),
    (METHODS, "Vision Transformer", r"vision transformers?|ViT", True), (METHODS, "Segment Anything", r"segment[- ]anything", False),
    (METHODS, "LSTM", r"(?:bi-?)?lstms?", False), (METHODS, "GRU", r"GRU", True), (METHODS, "Temporal Convolutional Network", r"temporal convolutional networks?|TCNs?", True),
    (METHODS, "Random Forest", r"random[- ]forests?", False), (METHODS, "XGBoost", r"xgboost", False), (METHODS, "LightGBM", r"lightgbm", False),
    (METHODS, "Support Vector Machine", r"support vector machines?|SVMs?", True), (METHODS, "Gaussian Process", r"gaussian process(?:es)?", False),
    (METHODS, "Kalman Filter", r"(?:extended |unscented )?kalman(?: filter(?:ing)?)?", False), (METHODS, "Hough Transform", r"hough", False),
    (METHODS, "RANSAC", r"ransac", False), (METHODS, "Template Matching", r"template[- ]matching", False), (METHODS, "Autoencoder", r"auto-?encoders?", False),
    (METHODS, "Siamese Network", r"siamese", False), (METHODS, "Isolation Forest", r"isolation[- ]forest", False), (METHODS, "ARIMA", r"s?arimax?", False),
    (WAYS, "CRISP-DM", r"crisp[- ]?dm", False), (WAYS, "테스트 주도 개발(TDD)", r"test[- ]driven(?: development)?|TDD", True), (WAYS, "스크럼", r"scrum", False),
    (WAYS, "결정 기록(ADR)", r"architecture decision records?|ADRs?", True), (WAYS, "Conventional Commits", r"conventional commits?", False),
    (WAYS, "모델 카드", r"model cards?", False), (WAYS, "명세 먼저 쓰기(SDD)", r"spec[- ]driven(?: development)?", False)))
# 있기만 해도 띄우는 법을 말해 주는 파일
RUNS = tuple((name, re.compile(like, re.I)) for name, like in (
    ("Docker Compose", r"(?:.*/)?(?:docker-)?compose[\w.-]*\.ya?ml"), ("Docker", r"(?:.*/)?Dockerfile[\w.-]*"), ("GitHub Actions", r"\.github/workflows/[^/]+\.ya?ml"),
    ("GitLab CI", r"\.gitlab-ci\.yml"), ("Helm", r"(?:.*/)?Chart\.yaml"), ("Kubernetes", r"(?:.*/)?(?:k8s|kubernetes)/.+\.ya?ml"), ("Vercel", r"vercel\.json"),
    ("Snakemake", r"(?:.*/)?Snakefile"), ("DVC", r"(?:.*/)?dvc\.yaml")))
_IMAGE = re.compile(r"^\s*(?:FROM(?:\s+--\S+)?|image:)\s+[\"']?([a-z0-9][\w./-]*)", re.M)
_PLAIN_IMAGES = frozenset("python node ubuntu debian alpine scratch base builder build miniconda3 miniconda anaconda3 micromamba".split())

_LINK = re.compile(r"(?<!!)\[([^\]\n]{0,200})\]\((https?://[^\s)]+)\)|(https?://[^\s<>()\[\]\"'`|]+)")
_PAPER = re.compile(r"https?://(?:www\.)?(?:arxiv\.org/(?:abs|pdf)/(\d{4}\.\d{4,5})|(?:dx\.)?doi\.org/(?:10\.48550/arXiv\.(\d{4}\.\d{4,5})|(10\.\d{4,9}/[^\s?#]+)))", re.I)
# 자료 하나하나에 주소가 있는 곳 → 그 하나를 가리키는 앞부분
_SHELVES = re.compile(r"https?://(?:www\.)?((?:zenodo\.org/records?/\d+|kaggle\.com/(?:datasets/[\w-]+/[\w-]+|(?:competitions|c)/[\w-]+)|figshare\.com/articles/[^\s?#]+))", re.I)
_ZENODO = re.compile(r"10\.5281/zenodo\.(\d+)", re.I)
_DATA_WORDS = re.compile(r"(?<![a-z])(?:data|datasets?|catalog(?:ue)?s?|archives?|horizons|ephemer\w+)(?![a-z])", re.I)
_NOT_DATA = re.compile(r"(?:^|\.)(?:github\.com|githubusercontent\.com|github\.io|gitlab\.com|shields\.io|badge\.\w+|pypi\.org|readthedocs\.io|orcid\.org|linkedin\.com|twitter\.com|x\.com|"
                       r"youtube\.com|medium\.com|wikipedia\.org|google\.com|localhost|opensource\.org|python\.org|anaconda\.\w+|example\.\w+|tensorflow\.org|pytorch\.org|keras\.io)$", re.I)
_FILE = re.compile(r"\.(?:zip|t?gz|tar|zst|7z|csv|fits?|h5|hdf5|npz|npy|parquet|mp4|png|jpe?g|gif|svg|pdf|exe)$", re.I)
_VAGUE = re.compile(r"(?:url|link|here|this|page|website|site|paper|data|dataset|download|docs?|documentation|source|여기|링크)[.!]?", re.I)


def marks() -> tuple[str, ...]:
    """지금 설정에서 쓰는 표시들. 첫째가 새로 읽을 때의 것이다. 켠 뒤에는 앞서 적힌 것만 읽은 결과도 버리지 않는다."""
    return (DEEP, MARK, BEFORE) if load().read_source == "on" else (MARK, BEFORE)


def look(fetcher: Fetcher, url: str, deep: bool | None = None, seconds: float = SECONDS) -> dict[str, str] | None:
    """꺼낸 이름 → 적힌 파일. 읽지 못했거나 중간에 막혔으면 None(쓰지 않는다고 세지 않는다). deep: 소스 안까지 읽나. 비우면 설정대로. seconds: 이 안에 못 읽으면 그만둔다."""
    deep = marks()[0] == DEEP if deep is None else deep
    with fetcher.within(min(seconds, SECONDS)):
        got = _look(fetcher, url, deep)
    return got if got is None else clean(got)


def _look(fetcher: Fetcher, url: str, deep: bool) -> dict[str, str] | None:
    m = github.PAGE.fullmatch(url)
    if not m:
        return None
    try:
        paths = _PATH.findall(fetcher.get(f"{github.API}/repos/{m[1]}/git/trees/HEAD?recursive=1", "application/vnd.github+json").text)
        if not paths:
            return depfiles.declared(fetcher, url)
        paths = [p for p in paths if not closed(p)]
        if not deep:
            return {MARK: "", **_read(lambda path: _file(fetcher, m[1], path), paths)}
    except Blocked as b:
        if not (b.limited and b.site == urlsplit(github.API).netloc):
            return None
        if not deep:
            return depfiles.declared(fetcher, url)  # 도구 목록은 지금처럼 raw 에서 바로 묻는다
        paths = []  # API 횟수만 다 쓴 것이면 파일 목록은 묶음에서 안다
    try:
        names, listed = _open(fetcher, m[1], paths)
    except Blocked:
        return None  # 풀고 읽다가 시간이 다 됨
    paths = paths or list(listed)
    if not paths:
        return depfiles.declared(fetcher, url)
    left = MAX_ASKED - 2  # raw 에서 더 받아도 되는 수. 목록과 묶음은 이미 물었다

    def text_of(path: str) -> str:
        nonlocal left
        if path not in listed:
            if left <= 0:
                return ""  # 더 묻지 않는다
            left -= 1
            listed[path] = _file(fetcher, m[1], path)
        return listed[path]

    try:
        lists, _, readme = _picks(paths)
        for path in (*lists, readme):  # 모자라면 띄우는 파일이 빠진다. 앞의 읽기(의존성 파일 셋, 설명서, 코드 둘)는 묶음이 없어도 다 남는다
            text_of(path) if path else None
        found = {DEEP: "", **_read(text_of, paths, _imports_deep)}
    except Blocked:
        return None
    if names.files < FEW:
        _more(fetcher, m[1], names, paths, min(left, MORE_CODES))
    for text in [t for p, t in listed.items() if _README.fullmatch(p)][:1]:
        names.readme(text)
    inner = names.found()
    for path in [p for p in listed if _runs(p)][:MORE_RUNS]:
        inner |= {k: path for k in images(listed[path]) if k not in inner}
    try:
        fetcher.in_time()
    except Blocked:
        return None
    return {**inner, **found}


def _open(fetcher: Fetcher, repo: str, paths: list[str]) -> tuple[Names, dict[str, str]]:
    """(소스에서 모은 이름들, 적힌 파일의 경로 → 글). 묶음을 받지 못하면 빈 것, 잘렸으면 거기까지."""
    try:
        pack = fetcher.pull(f"{PACK}/{repo}/tar.gz/HEAD", MAX_PACK)
    except Blocked:
        return Names(paths), {}
    with pack:
        paths = paths or [path for path, _, _ in _members(pack, fetcher) if not closed(path)]
        names, listed, also, held = Names(paths), {}, _codes(paths), 0
        lists, run, readme = _picks(paths)
        # 쓸 것만 들고 있는다. 나머지 의존성 파일은 읽지 않는다
        kept = {*lists, run, readme, *[p for p in paths if _written(p) and _runs(p)][:MORE_RUNS]}
        for path, size, text in _members(pack, fetcher):
            fetcher.in_time()
            if closed(path):
                continue
            if (path in kept and size <= MAX_LISTED or path in also and size <= MAX_CODE) and held + size <= MAX_HELD:
                held += size
                listed[path] = text()
            if _written(path) and path not in also and not source_arch.wants(path):
                continue
            if not names.full() and names.wants(path, size):
                names.add(path, listed.get(path) or text(), _place, _imports_deep)
    return names, listed


def _more(fetcher: Fetcher, repo: str, names: Names, paths: list[str], most: int) -> None:
    """묶음이 잘려 소스를 거의 못 봤을 때 이름이 말해 주는 파일 몇 개를 raw 에서."""
    wanted = [p for p in paths if names.wants(p)]
    if len(wanted) <= names.files:
        return
    for path in sorted(wanted, key=lambda p: (not _TELLING.search(p), p.count("/"), p))[:max(0, most)]:
        try:
            names.add(path, _file(fetcher, repo, path), _place, _imports_deep)
        except Blocked:
            return


def is_readme(path: str) -> bool:
    return bool(_README.fullmatch(path))


def _runs(path: str) -> bool:
    return any(like.fullmatch(path) for name, like in RUNS if name in ("Docker Compose", "Docker"))


def _written(path: str) -> bool:
    """적힌 것: 의존성 파일, 설명서, 띄우는 파일."""
    name = path.rpartition("/")[2]
    return not _SIDE.search(path) and not closed(path) and path.count("/") < 3 and (
        _is_list(name) or bool(_README.fullmatch(path)) or _runs(path))


def _text(tar: tarfile.TarFile, member: tarfile.TarInfo) -> str:
    try:
        return tar.extractfile(member).read().decode("utf-8", "replace")
    except (tarfile.TarError, EOFError, OSError, zlib.error):  # 파일 가운데에서 잘림
        return ""


class _Timed:
    """묶음을 조금씩 읽을 때마다 마감을 본다. 파일 하나가 아주 크게 풀려도 가운데에서 멈춘다."""

    def __init__(self, pack: BinaryIO, fetcher: Fetcher):
        self._pack, self._fetcher = pack, fetcher

    def read(self, size: int = -1) -> bytes:
        self._fetcher.in_time()
        return self._pack.read(size)


def _members(pack: BinaryIO, fetcher: Fetcher):
    """묶음 속 보통 파일마다 (경로, 크기, 글을 읽는 함수). 디스크에 풀지 않는다. 잘렸거나 깨졌으면 거기서 끝난다."""
    pack.seek(0)
    passed = 0
    try:
        with tarfile.open(fileobj=_Timed(pack, fetcher), mode="r|*") as tar:
            for n, member in enumerate(tar):
                tar.members = []  # 읽은 것의 이름표를 쌓아 두지 않는다
                passed += member.size
                if passed > MAX_UNPACKED or n > MAX_MEMBERS:
                    return
                if member.isreg():
                    yield member.name.partition("/")[2], member.size, lambda m=member: _text(tar, m)
    except (tarfile.TarError, EOFError, OSError, zlib.error):
        return


def _file(fetcher: Fetcher, repo: str, path: str) -> str:
    """없는 파일이거나 비밀값이 들 만한 파일이면 빈 글(묻지도 않는다). README 는 뒤에서 그 저장소를 열 때 다시 받지 않게 함께 쓰는 자리에 둔다."""
    if closed(path):
        return ""
    ask = fetcher.get_once if path in github.READMES else fetcher.get
    try:
        return ask(f"{github.RAW}/{repo}/HEAD/{quote(path)}", "text/plain").text
    except Blocked as b:
        if b.gone:
            return ""
        raise


def _read(text_of, paths: list[str], take=None) -> dict[str, str]:
    """take: 부른 꾸러미를 꺼내는 함수. 비우면 예전의 것(imports)."""
    found: dict[str, str] = {}
    lists, run, readme = _picks(paths)
    own: dict[str, str] = {}
    for path in lists:
        text = text_of(path)
        found |= {k: path for k in packages(path.rpartition("/")[2], text) if k not in found}
        own |= dict.fromkeys(depfiles.own(path, text), path)  # 첫 폴더의 것만(폴더가 붙은 이름은 맞지 않는다)
    if not found:
        mine = {part.partition(".")[0] for p in paths for part in p.split("/")}
        for path in _codes(paths):
            found |= {k: path for k in (take or imports)(text_of(path), mine) if k not in found}
    found |= own
    runs = [(name, next((p for p in paths if like.fullmatch(p)), None)) for name, like in RUNS]
    found |= {f"name:{INFRA}:{name}": path for name, path in runs if path}
    if run:
        found |= {k: run for k in images(text_of(run)) if k not in found}
    for path in paths:  # models/unet.py 처럼 파일 이름이 말해 주는 것
        said = re.sub(r"[_/.]", " ", path)
        found |= {f"name:{slot}:{name}": path for slot, name, like in NAMED if slot == METHODS and f"name:{slot}:{name}" not in found and like.search(said)}
    if readme:
        text = text_of(readme)
        found |= {k: readme for k in names(text) if k not in found}
        found |= {k: f"{readme}#{shown}" for k, shown in links(text).items()}
    return found


def _picks(paths: list[str]) -> tuple[list[str], str | None, str | None]:
    """(의존성 파일들, 띄우는 파일 하나, 설명서). 가까운 폴더의 것부터."""
    near = sorted((p for p in paths if not _SIDE.search(p)), key=lambda p: (p.count("/"), p))
    run = next((p for name, like in RUNS if name in ("Docker Compose", "Docker") for p in paths if like.fullmatch(p)), None)
    return [p for p in near if p.count("/") < 3 and _is_list(p.rpartition("/")[2])][:LISTS], run, next((p for p in near if _README.fullmatch(p)), None)


def _codes(paths: list[str]) -> list[str]:
    """의존성 파일이 없을 때 import 줄을 볼 코드 파일들."""
    near = sorted((p for p in paths if not _SIDE.search(p)), key=lambda p: (p.count("/"), p))
    return [p for p in near if p.endswith((".ipynb", ".py")) and not p.endswith("__init__.py") and not closed(p)][:CODES]


def _is_list(name: str) -> bool:
    return name in depfiles.LISTS or bool(_REQUIRE.fullmatch(name)) or name in ("environment.yml", "environment.yaml")


def packages(name: str, text: str) -> set[str]:
    """의존성 파일에 적힌 꾸러미들. conda 의 이름은 PyPI 와 달라 그 안의 pip 목록만 본다. 모양이 틀린 파일은 빈 것."""
    try:
        if name.startswith("environment."):
            items = (yaml.safe_load(text) or {}).get("dependencies") or []
            return depfiles.tools_in("requirements.txt", "\n".join(str(p) for i in items if isinstance(i, dict) for p in i.get("pip") or []))
        return depfiles.tools_in(name if name in depfiles.LISTS else "requirements.txt", text)
    except (ValueError, TypeError, AttributeError, tomllib.TOMLDecodeError, yaml.YAMLError, RecursionError):
        return set()


def imports(text: str, mine: set[str], known: dict[str, str] = IMPORTED) -> set[str]:
    """코드나 노트북의 import 줄에 나온 꾸러미. mine: 그 저장소가 스스로 만든 파일과 폴더의 이름."""
    said = {n.strip().split(" ")[0].split(".")[0] for one, many in _IMPORT.findall(text) for n in ([one] if one else many.split(","))}
    return {depfiles.key("pypi", known.get(n, n)) for n in said if n and n not in mine | {"google"} and n not in sys.stdlib_module_names and not n.startswith("_")}


def _imports_deep(text: str, mine: set[str]) -> set[str]:
    """소스 안까지 읽을 때의 것. 자기 파일은 큰 글자와 줄표가 달라도 자기 것으로 본다."""
    own = {re.sub(r"[-_.]+", "-", m).lower() for m in mine}
    return {k for k in imports(text, mine, IMPORTED_DEEP) if k not in _BUILT_IN and k.removeprefix("pypi:") not in own}


def images(text: str) -> set[str]:
    """도커 파일이 가져다 쓰는 것들. 파이썬이나 우분투 같은 바탕은 뺀다."""
    said = {i.rstrip("./") for i in _IMAGE.findall(text)}
    return {f"name:{INFRA}:{i}" for i in said if i.rpartition("/")[2] not in _PLAIN_IMAGES and not re.search(rf"\bAS\s+{re.escape(i)}\b", text, re.I)}


def names(text: str) -> set[str]:
    return {f"name:{slot}:{name}" for slot, name, like in NAMED if like.search(text)}


def links(text: str) -> dict[str, str]:
    """설명서가 가리키는 논문, 자료, 모델 → 보일 이름. 같은 것은 하나로 모은다.
    그 프로젝트의 자료인지 앞뒤 글로 확인하지 못한 링크(readme_links)는 버리지 않고 이름표를 link: 대신 ASIDE 로 적는다(결정 108). 그것도 MAX_LINKS 에 센다."""
    found: dict[str, str] = {}
    met: set[str] = set()
    page = Page(text)
    for m in _LINK.finditer(text):
        shown, linked, bare = m[1] or "", m[2], m[3]
        url = (linked or bare).rstrip(".,;:*")
        if len(url) > 500 or not (at := _place(url, shown)):
            continue
        slot, home = at
        key = f"link:{slot}:{home}"
        if key not in met and len(met) >= MAX_LINKS:
            continue
        met.add(key)
        aside = ASIDE + key.removeprefix("link:")
        if key in found:
            continue
        sure = slot != DATA or page.is_data(url, shown, m.start())
        if not sure and aside in found:
            continue
        shown = " ".join(re.sub(r"[*_`#]", "", shown).split())[:100]
        name = shown if len(shown) > 2 and "://" not in shown and not _VAGUE.fullmatch(shown) else home.partition("://")[2].removeprefix("huggingface.co/").removeprefix("datasets/")
        if sure:
            found.pop(aside, None)  # 앞에서는 확인 못 했어도 한 번 확인되면 자료다
        found[key if sure else aside] = name
    return found


def _place(url: str, shown: str) -> tuple[int, str] | None:
    """(넣을 자리, 하나로 모은 주소). 논문도 자료도 모델도 아니면 None."""
    try:
        parts = urlsplit(url)
        host = (parts.hostname or "").removeprefix("www.")
        if parts.username or parts.password or SECRET.search(url):
            return None  # 주소에 붙은 열쇠를 옮기지 않는다
    except ValueError:
        return None
    if m := huggingface.PAGE.match(url):
        kind = "datasets/" if m[1] else ""
        full = huggingface.PAGE.fullmatch(url.partition("?")[0].partition("#")[0])
        return (DATA if m[1] else MODELS, f"{huggingface.HOST}/{kind}{full[2]}") if full else None
    if m := _ZENODO.search(url):
        return DATA, f"https://zenodo.org/records/{m[1]}"
    if m := _PAPER.match(url):
        number = m[1] or m[2]
        return METHODS, f"https://arxiv.org/abs/{number}" if number else f"https://doi.org/{m[3].rstrip('.')}"
    if m := _SHELVES.match(url):
        return DATA, "https://" + m[1]
    if not host or _NOT_DATA.search(host) or _FILE.search(parts.path):
        return None
    if host.endswith((".gov", "esa.int", "jaxa.jp")) or _DATA_WORDS.search(f"{host} {parts.path} {shown}".replace("_", " ")):
        first = parts.path.strip("/").partition("/")[0]
        return DATA, f"https://{parts.netloc}/" + (f"{first}/" if first and "." not in first else "")
    return None
