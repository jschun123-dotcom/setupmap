"""소스 파일의 글에서 이름만 꺼낸다 (결정 093, 이슈 #432). 글은 돌려주지도 적지도 않는다. 네트워크와 DB 를 모른다.

    gather = Names(paths); gather.add(경로, 글) …; gather.found() → {"name:9:F1 score": "src/eval.py", "link:6:https://huggingface.co/a/b": "train.py#a/b", …}

두 가지로 알아본다.
- 꼴로: 부른 꾸러미, 내려받는 자료와 모델의 이름을 받는 함수, 모델 파일, 주소. 처음 보는 분야에서도 된다
- 표로: source_words 의 이름. 낱말만 같은 것을 줄이려고 두 번 넘게 나오거나 설명서에도 나온 것만 센다
"""
import re
from collections import Counter

from . import source_arch, source_words

METHODS, DATA, LIBRARY, MODELS, METRICS = 2, 4, 5, 6, 9
CODE = frozenset("py ipynb r rmd jl m java kt scala groovy nf smk c h cc cpp cxx hpp rs go cs js jsx ts tsx mjs swift rb php".split())
MAX_FILE, MAX_FILES, MAX_TEXT = 300_000, 1_500, 8_000_000  # 파일 하나, 파일의 수, 모두 합한 글자. 시작값 [추론]
# 남의 코드, 만든 파일, 시험, 문서. 그 프로젝트가 고른 것이 아니다
ASIDE = re.compile(r"(?:^|/)(?:tests?|test[-_]?data|testing|unittests?|specs?|__tests__|e2e|docs?|examples?|demos?|tutorials?|archive|old|legacy|deprecated|vendor(?:ed)?|third[_-]?party|external?s?|extern|contrib|deps|submodules|node_modules|"
                   r"site-packages|venv|env|dist|build|out|target|generated|assets|static|public|locales?|i18n|\.[\w-]+|[\w-]+-\d+\.\d+(?:\.\d+)*)/|(?:^|/)(?:test_[^/]*|(?:fake|mock|smoke|dummy|stub)[-_][^/]*|tests?|[^/]*(?:_tests?|\.test|\.spec|\.min|_pb2|\.generated|\.d))\.\w+$|(?:^|/)(?:setup|conftest|versioneer)\.py$", re.I)
# 비밀값이 들 만한 파일은 열지 않는다
SECRET_FILE = re.compile(r"(?:^|/)(?:\.env[\w.-]*|\.netrc|\.npmrc|\.pypirc|id_[a-z0-9]+(?:\.pub)?|[^/]*(?:secret|credential|passw(?:or)?d|token|api[_-]?keys?|private[_-]?key)s?[^/]*|[^/]*\.(?:pem|key|p12|pfx|jks|keystore|ppk))$", re.I)
# 앞 글자가 붙은 것(workflows 의 rk)과 뒤에 구분 글자가 없는 것(skyscraper)은 열쇠의 머리가 아니다
# 폴더는 이름이 꼭 그것일 때만. tokenizers/ 나 aws/ 는 보통 폴더다
SECRET_FOLDER = re.compile(r"(?:^|/)(?:\.?(?:secrets?|credentials?|creds|passwords?|private[_-]?keys?|api[_-]?keys?|access[_-]?tokens?)|\.(?:ssh|gnupg|aws|kube|docker))/", re.I)
SECRET = re.compile(r"(?<![A-Za-z0-9])hf_[A-Za-z0-9]{20,}|(?<![A-Za-z0-9])(?:(?:sk|pk|rk)[-_]|gh[pousr]_|github_pat_|glpat-|xox[abprs]-|AKIA|ASIA|AIza|ya29\.)[-_A-Za-z0-9]{12,}|[A-Fa-f0-9]{32,}|(?=[A-Za-z0-9+]*\d)(?=[A-Za-z0-9+]*[A-Z])(?=[A-Za-z0-9+]*[a-z])[A-Za-z0-9+]{32,}")


def closed(path: str) -> bool:
    """열지도 묻지도 적지도 않는 파일: 비밀값이 들 만한 것과 그런 폴더에 든 것, 폴더나 파일의 이름에 열쇠처럼 보이는 글이 든 것."""
    return bool(SECRET_FILE.search(path) or SECRET_FOLDER.search(path) or SECRET.search(path))


def clean(found: dict[str, str]) -> dict[str, str]:
    """이름에도 나온 자리에도 열쇠처럼 보이는 글이 없는 것만."""
    return {k: v for k, v in found.items() if not SECRET.search(k) and not SECRET.search(v)}


_LONG = re.compile(r"^.{2000,}$", re.M)
_WORD = re.compile(r"[A-Z]+(?![a-z])\d*|[A-Z]?[a-z]+\d*|\d+[a-zA-Z]*|\n")
_Q = r"""["']([^"'\s\\]{2,120})["']"""
_ID = re.compile(r"[A-Za-z0-9][\w.-]{0,95}/[A-Za-z0-9][\w.-]{0,95}")
_PLAIN = re.compile(r"[A-Za-z0-9][\w.-]{1,59}")
_HF_MODEL = re.compile(r"""(?:\.from_pretrained|\bSentenceTransformer|\bCrossEncoder|\bhf_hub_download|\bsnapshot_download|\bpipeline)\s*\(\s*(?:[^()"']{0,80}?(?:repo_id|model|model_name_or_path)\s*=\s*)?""" + _Q)
_HF_NAME = re.compile(r"""\b(?:model_?(?:name|id|path)?|pretrained_model_name_or_path|checkpoint|base_model|repo_id|MODEL(?:_NAME|_ID)?)\s*[:=]\s*""" + _Q)
_HF_DATA = re.compile(r"""\bload_dataset\s*\(\s*(?:path\s*=\s*)?""" + _Q + r"""|repo_id\s*=\s*["']([^"'\s]{3,120})["']\s*,[^()]{0,80}repo_type\s*=\s*["']dataset["']""")
_HUB = re.compile(r"""\btorch\.hub\.load\s*\(\s*["']([\w.-]+/[\w.-]+)(?::[\w.-]+)?["']\s*,\s*["']([\w.-]+)["']""")
_TIMM = re.compile(r"""\btimm\.create_model\s*\(\s*""" + _Q)
_YOLO = re.compile(r"""\bYOLO\s*\(\s*["'](?:[^"']*/)?(yolo[\w.-]*?|rtdetr[\w.-]*?|sam[\w.-]*?)\.(?:pt|yaml|onnx)["']""", re.I)
_ZOO = re.compile(r"\b(?:torchvision\.)?models\.([a-z]+[a-z0-9_]*)\s*\([^)\n]{0,60}(?:pretrained\s*=\s*True|weights\s*=)")
_KERAS_ZOO = re.compile(r"\b(?:keras\.)?applications(?:\.\w+)*\s+import\s+([A-Z]\w+)|\bapplications\.([A-Z]\w+)\s*\(")
_SPACY = re.compile(r"""\bspacy\.load\s*\(\s*["']([a-z]{2}_[\w]+)["']""")
_WEIGHTS = re.compile(r"""["'/]([\w][\w.-]{3,60}\.(?:pth|onnx|safetensors|tflite|ckpt|caffemodel|gguf))["']""")
_ANY_WEIGHTS = re.compile(r"^(?:best|final|last|my)[_-].*|^(?:(?:my|best|last|final|new|test|tmp|temp|the|trained|saved|output)?[_-]?(?:model|weights?|checkpoint|ckpt|network|net|state|epoch|params?|best|last|final|encoder|decoder|classifier|detector)?[_-]?(?:final|best|last|latest|weights?|state(?:_dict)?|v?\d*)?)\.\w+$", re.I)
_FETCHED = re.compile(r"""https?://[^\s"']*$|(?:hf_hub_download|cached_download|load_state_dict_from_url|download_url\w*|urlretrieve|repo_id|filename)\b[^;]{0,200}$""")  # 받는 주소나 받는 함수 안
_OWN = re.compile(r"export|\bsave|\bdump|write", re.I)  # 스스로 만들어 내보내는 모델 파일
_TOY = re.compile(r"\b(?:sklearn\.datasets|torchvision\.datasets|tf\.keras\.datasets|keras\.datasets)(?:\s+import\s+|\.)(?:fetch_|load_)?([A-Za-z]\w+)")
_TFDS = re.compile(r"""\btfds\.load\s*\(\s*["']([\w/]+)["']""")
_ASTROQUERY = re.compile(r"\bastroquery\.(\w+)")
_URL = re.compile(r"""https?://[^\s"'<>()\[\]{}|\\^`]+""")
_FROM = re.compile(r"^[ \t\"]*from[ \t]+([\w.]+)[ \t]+import[ \t]+(\([^)]{0,1500}\)|(?:[^\n#\\]|\\\n)*)", re.M)
# 코드에 적힌 주소 가운데 자료가 아닌 것: 형식의 이름표, 설명 쪽
_NOT_FROM_CODE = re.compile(r"^https?://(?:www\.)?(?:w3\.org|schemas?\.|java\.sun|apache\.org|purl\.org|xmlns)|/docs?/|/wiki/|/help/|/manual/|/news/|/blog/|\.html?(?:$|#)", re.I)
# 이 자리에서 가져온 클래스는 셈법의 이름이다
_METHOD_HOMES = re.compile(r"^(?:sklearn\.(?:ensemble|svm|linear_model|cluster|neighbors|naive_bayes|tree|decomposition|gaussian_process|discriminant_analysis|manifold|mixture|neural_network)|xgboost|lightgbm|catboost|"
                           r"statsmodels\.tsa|filterpy|photutils|astropy\.timeseries|hmmlearn|imblearn\.over_sampling|imblearn\.under_sampling|segmentation_models_pytorch|monai\.networks\.nets|umap|hdbscan)(?:\.|$)")
_METRIC_HOMES = re.compile(r"^(?:sklearn\.metrics|torchmetrics|skimage\.metrics|monai\.metrics|seqeval\.metrics|lifelines\.utils)(?:\.|$)")
_NOT_METRIC = re.compile(r"pairwise|distance|kernel|similarity|^Running|^(?:Mean|Sum|Min|Max|Cat)Metric$|make_scorer|Display|report|get_scorer|check_|Metric(?:Collection)?$|^metrics$")
# 자료를 받는 곳이 아닌 주소: 이름공간, 설명 쪽, 프로그램 꾸러미를 받는 곳, 묻고 답하는 곳, 대화방, 이용 허락
NOT_A_SOURCE = re.compile(r"^https?://(?:docs?|learn|help|support|developers?|blog)\.|vocabular|/netconf|/marc21|/zing/|/ns/|\brdf\b|schemas?\b|licen[sc]e|/nlod|"
                           r"(?:stackexchange|stackoverflow|slack|ubuntu|debian|torproject|discord|telegram)\.(?:com|org)", re.I)
# 그 줄이 받는 줄이 아니라 설명이거나 인용이거나 이름공간인 것
_ONLY_SAID = re.compile(r"^\s*(?://|#|\*|/\*|<!--|--)|\bdoi\b|\bNS_|_NS\b|xmlns|namespace|prefix|\bcit(?:e|ation)", re.I)
_LOSS_FILE = re.compile(r"(?:^|/)[^/]*loss(?:es)?[^/]*$", re.I)  # 학습에 쓰는 손실을 적은 파일. 지표의 이름과 겹친다
_CLASS = re.compile(r"[A-Z][A-Za-z0-9]{2,40}")
_NOT_METHOD = re.compile(r"^(?:Base|Abstract|Pipeline|Dataset|Pool|Booster|DMatrix|Table|Background2D|Circular|Elliptical|Rectangular|Aperture|Test|Q[A-Z]|IRAFStarFinder$)|Mixin|Error|Warning|Callback|Params?$|Aperture$|Annulus$|Catalog$|Finder$")


def _spoken(name: str) -> str:
    """RandomForestClassifier → Random Forest, f1_score → f1 score. 줄임말은 그대로."""
    if "_" in name or name.islower():
        return name.replace("_", " ").strip()
    words = re.findall(r"[A-Z]+(?![a-z])|[A-Z][a-z]+\d*|\d+", name)
    kept = words[:-1] if len(words) > 1 and words[-1] in ("Classifier", "Regressor", "Score", "Metric", "Index") else words
    return " ".join(kept)


def tokens(text: str) -> list[str]:
    return [w.lower() for w in _WORD.findall(text)]


def _glued(text: str) -> tuple[list[str], list[bool]]:
    """(낱말들, 앞 낱말과 붙어 있나)."""
    said, joined, last = [], [], -1
    for m in _WORD.finditer(text):
        said.append(m[0].lower())
        joined.append(m.start() == last)
        last = m.end()
    return said, joined


def words_in(text: str) -> Counter:
    """표의 (자리, 이름) → 나온 횟수. 줄을 넘어 이어 붙이지 않는다."""
    found: Counter = Counter()
    doubted: Counter = Counter()
    (said, joined_to), forms, longest = _glued(text), source_words.FORMS, source_words.LONGEST
    at, end = 0, len(said)
    while at < end:
        step = 1
        if said[at] != "\n":
            most = next((n for n in range(1, longest) if at + n >= end or said[at + n] == "\n"), longest)
            for n in range(most, 0, -1):  # 긴 것부터: random forest classifier 가 random forest 두 번이 되지 않게
                joined = "".join(said[at:at + n])
                hit = forms.get(joined) or (forms.get(joined[:-1]) if joined.endswith("s") else None)
                if hit and (n == 1 or hit[3] or not joined_to[at] and all(joined_to[at + 1:at + n])):  # MongoDBScan 은 DBSCAN 이 아니다
                    (doubted if hit[2] else found)[hit[:2]] += 1
                    step = n
                    break
        at += step
    return found + doubted if found else found


class Names:
    def __init__(self, paths: list[str]):
        self.mine = {part.partition(".")[0].lower() for p in paths for part in p.split("/")}
        self._shape: dict[str, str] = {}
        self._arch: dict[str, str] = {}
        self._words: Counter = Counter()
        self._at: dict[tuple[int, str], str] = {}
        self._said: set[tuple[int, str]] = set()  # 설명서에도 나온 것
        self.files = self.text = 0

    @staticmethod
    def wants(path: str, size: int = 0) -> bool:
        return (path.rpartition(".")[2].lower() in CODE or source_arch.wants(path)) and size <= MAX_FILE and not ASIDE.search(path) and not closed(path)

    def full(self) -> bool:
        return self.files >= MAX_FILES or self.text >= MAX_TEXT

    def readme(self, text: str) -> None:
        self._said |= set(words_in(text))

    def add(self, path: str, text: str, place=None, imports=None) -> None:
        """place: 주소를 자리로 가르는 함수, imports: 부른 꾸러미를 꺼내는 함수. 둘 다 inside 가 준다(서로 부르지 않게).
        크기를 모르고 받은 글(raw)도 묶음에서 온 것과 같은 위를 지킨다."""
        if self.full() or len(text) > MAX_FILE or SECRET.search(path):
            return
        self.files += 1
        self.text += len(text)
        if path.endswith(".ipynb"):  # 노트북의 출력(그림을 글로 바꾼 것)은 보지 않는다
            text = _cells(text)
        text = _LONG.sub("", text)  # 한 줄에 몰아넣은 자료와 줄인 코드
        for key in sorted(source_arch.parts(path, text)):  # 위를 넘으면 앞의 것이 남는다. 돌릴 때마다 같게
            self._arch.setdefault(key, path)
        if source_arch.wants(path):
            return  # 약속과 구조만 적힌 파일이라 낱말은 보지 않는다
        for key in _shapes(text):
            self._shape.setdefault(key, f"{path}#{_shown(key)}" if key.startswith("link:") else path)
        if imports and path.endswith((".py", ".ipynb")):
            for key in imports(text, self.mine):
                self._shape.setdefault(key, path)
        for m in _URL.finditer(text) if place else ():
            url = m[0]
            if "@" not in url and not _NOT_FROM_CODE.search(url) and not SECRET.search(url) and (at := place(url.rstrip(".,;:*"), "")):
                slot, home = at
                if slot == DATA and (NOT_A_SOURCE.search(url) or _ONLY_SAID.search(text[text.rfind("\n", 0, m.start()) + 1:m.start()])):
                    continue
                if slot != METHODS:  # 코드의 주석에 적힌 논문은 그 줄의 셈 하나를 말할 때가 많다
                    self._shape.setdefault(f"link:{slot}:{home}", f"{path}#{_shown(home)}")
        for key, n in words_in(text).items():
            if key[0] == METRICS and _LOSS_FILE.search(path):
                continue
            self._words[key] += n
            self._at.setdefault(key, path)

    def found(self) -> dict[str, str]:
        out = clean(self._shape)
        for (slot, name), n in self._words.items():
            if n >= 2 or (slot, name) in self._said:
                out.setdefault(f"name:{slot}:{name}", self._at[slot, name])
        return out | source_arch.kept(clean(self._arch))


def _shown(address: str) -> str:
    """주소를 사람에게 보일 이름으로."""
    return address.partition("://")[2].removeprefix("huggingface.co/").removeprefix("datasets/").strip("/")


def _cells(text: str) -> str:
    import json
    try:
        got = json.loads(text)
        return "\n".join("".join(c.get("source") or []) for c in got["cells"] if isinstance(c, dict))
    except (ValueError, KeyError, TypeError, AttributeError, RecursionError):
        return ""


def _hub(kind: str, name: str) -> str | None:
    """허깅페이스의 이름이면 link 열쇠. 폴더 경로나 파일은 아니다."""
    if not _ID.fullmatch(name) or name.startswith(("./", "../")) or re.search(r"\.(?:py|ya?ml|json|pth?|onnx|h5|txt|csv|bin|ckpt|zip|gz|png|jpg)$|^(?:data|models?|checkpoints?|weights?|outputs?|results?|src|path|your|saved?|runs|config|application|text|image)[\w-]*/|^(?:some|tests?|fake|dummy|smoke[\w-]*|example|user(?:name)?|foo|me|m)/|/(?:free|auto)$|^openai/(?:gpt|o\d|text-)|^(?:anthropic|google/gemini)|^owner/", name, re.I):
        return None
    home = f"https://huggingface.co/{'datasets/' if kind == 'data' else ''}{name}"
    return f"link:{DATA if kind == 'data' else MODELS}:{home}"


def _shapes(text: str) -> set[str]:
    out: set[str | None] = set()
    data = {a or b for a, b in _HF_DATA.findall(text)}
    out |= {_hub("data", n) for n in data}
    for n in {*_HF_MODEL.findall(text), *_HF_NAME.findall(text)} - data:
        out.add(_hub("model", n))
    for repo, name in _HUB.findall(text):
        out.add(f"name:{MODELS}:{name}")
    out |= {f"name:{MODELS}:{n}" for n in _TIMM.findall(text) if _PLAIN.fullmatch(n)}
    out |= {f"name:{MODELS}:{n.lower()}" for n in _YOLO.findall(text)}
    out |= {f"name:{MODELS}:{n}" for n in _ZOO.findall(text)}
    if re.search(r"\bkeras|tensorflow\b", text):
        out |= {f"name:{MODELS}:{a or b}" for a, b in _KERAS_ZOO.findall(text)}
    out |= {f"name:{MODELS}:{n}" for n in _SPACY.findall(text)}
    out |= {f"name:{MODELS}:{m[1]}" for m in _WEIGHTS.finditer(text) if not _ANY_WEIGHTS.match(m[1]) and _FETCHED.search(text[max(0, m.start() - 300):m.start() + 1])
            and not _OWN.search(text, max(0, m.start() - 200), m.start())}
    out |= {f"name:{DATA}:{n}" for n in _TOY.findall(text) if not re.match(r"(?:make_|ImageFolder|VisionDataset|DatasetFolder|base|utils)", n)}
    out |= {f"name:{DATA}:{n.split('/')[0]}" for n in _TFDS.findall(text)}
    out |= {_table(DATA, n, f"astroquery {n}") for n in _ASTROQUERY.findall(text) if n not in ("query", "utils", "exceptions", "log", "vue", "py")}
    for home, names in _FROM.findall(text):
        method, metric = _METHOD_HOMES.match(home), _METRIC_HOMES.match(home)
        if not (method or metric):
            continue
        for n in re.findall(r"[A-Za-z_]\w*", re.sub(r"\bas\s+\w+|\\n", " ", names)):
            if metric and not _NOT_METRIC.search(n):
                out.add(_table(METRICS, n))
            elif method and _CLASS.fullmatch(n) and not _NOT_METHOD.search(n):
                out.add(_table(METHODS, n))
    return {k for k in out if k}


def _table(slot: int, name: str, other: str = "") -> str:
    """표에 있는 것이면 표의 이름으로. 같은 것이 두 이름으로 나오지 않게."""
    hit = next((source_words.FORMS[j] for j in ("".join(tokens(name)), "".join(tokens(_spoken(name)))) if j in source_words.FORMS and source_words.FORMS[j][0] == slot), None)
    return f"name:{slot}:{hit[1] if hit else other or _spoken(name)}"
