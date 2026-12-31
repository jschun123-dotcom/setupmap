"""비슷한 프로젝트를 소스 안까지 읽는 계약(결정 093, 이슈 #432): 이름과 파일만 나가고, 크기와 횟수의 위를 지키고, 비밀값은 건너뛰고, 못 받으면 예전 깊이로."""
import io
import json
import random
import tarfile

import httpx
import pytest

from fogmap_web.integrations.sources import Blocked, Fetcher, inside, polite, source_names, source_words

URL = "https://github.com/o/r"
README = "# r\nWe report the FWHM.\n"
CODE = '''from sklearn.ensemble import RandomForestClassifier
from sklearn.metrics import f1_score, mean_squared_error
import astropy.units as u
SENTENCE = "아무도 모르는 문장"
model = AutoModel.from_pretrained("org/small-model")
data = load_dataset("org/moon-rocks")
def lomb_scargle(x): return LombScargle(x)
'''


def tar_of(files, extra=()):
    into = io.BytesIO()
    with tarfile.open(fileobj=into, mode="w:gz") as tar:
        for path, text in files.items():
            body = text if isinstance(text, bytes) else text.encode()
            info = tarfile.TarInfo(f"r-main/{path}")
            info.size = len(body)
            tar.addfile(info, io.BytesIO(body))
        for info in extra:
            tar.addfile(info)
    return into.getvalue()


class Web:
    """GitHub 의 세 곳. pack 이 수면 그 답을, None 이면 files 로 만든 묶음을 준다."""

    def __init__(self, files, pack=None, tree=200, extra=(), deep=True):
        self.deep, self.files, self.pack, self.tree, self.extra, self.asked = deep, files, pack, tree, extra, []

    def __call__(self, request):
        host, path = request.headers["host"], request.url.path
        if path == "/robots.txt":
            return httpx.Response(404)
        self.asked.append(f"{host}{path}")
        if host == "api.github.com":
            if self.tree != 200:
                return httpx.Response(self.tree, headers={"x-ratelimit-remaining": "0", "x-ratelimit-reset": "1"}, text="rate limit")
            return httpx.Response(200, text=json.dumps({"tree": [{"path": p, "type": "blob"} for p in self.files]}))
        if host == "codeload.github.com":
            if isinstance(self.pack, int):
                return httpx.Response(self.pack)
            return httpx.Response(200, stream=httpx.ByteStream(self.pack or tar_of(self.files, self.extra)))
        text = self.files.get(path.split("/HEAD/")[1])
        return httpx.Response(404) if text is None else httpx.Response(200, content=text)

    def look(self):
        fetcher = Fetcher(transport=httpx.MockTransport(self), resolve=lambda host: "93.184.216.34")
        fetcher.min_interval = 0
        return inside.look(fetcher, URL, self.deep)


FILES = {"README.md": README, "requirements.txt": "numpy\n", "src/train.py": CODE, "Dockerfile": "FROM postgres:16\n"}


def test_names_come_out_of_the_source_with_their_file():
    web = Web(FILES)
    got = web.look()
    assert got["name:2:Random Forest"] == got["name:9:F1 score"] == got["name:2:Lomb-Scargle"] == got["pypi:astropy"] == "src/train.py"
    assert got["link:6:https://huggingface.co/org/small-model"] == "src/train.py#org/small-model"
    assert got["link:4:https://huggingface.co/datasets/org/moon-rocks"] == "src/train.py#org/moon-rocks" and got["pypi:numpy"] == "requirements.txt" and inside.DEEP in got
    assert web.asked == ["api.github.com/repos/o/r/git/trees/HEAD", "codeload.github.com/o/r/tar.gz/HEAD"]


def test_no_sentence_leaves():
    out = json.dumps(Web(FILES).look(), ensure_ascii=False)
    assert "아무도 모르는" not in out and "We report" not in out and "def " not in out


def test_what_was_found_before_is_still_found():
    before = inside._read(lambda p: FILES[p], list(FILES))
    after = Web(FILES).look()
    assert before.items() <= after.items() and len(after) > len(before) + 1


@pytest.mark.parametrize("pack", [404, 500, 429, b"not a tar at all"])
def test_without_the_archive_the_old_depth_still_comes(pack):
    web = Web(FILES, pack)
    got = web.look()
    assert got["pypi:numpy"] == "requirements.txt" and got["name:8:Docker"] == "Dockerfile" and len(web.asked) <= inside.MAX_FILES + 2


def test_without_the_file_list_the_archive_is_enough():
    got = Web(FILES, tree=403).look()
    assert got["pypi:numpy"] == "requirements.txt" and "name:9:F1 score" in got


def test_a_cut_archive_gives_what_was_read(monkeypatch):
    import random
    noise = random.Random(1).randbytes(200_000)
    files = {"a.py": CODE, "b.bin": noise, "requirements.txt": "numpy\n", "z/train.py": "from xgboost import XGBClassifier\n"}
    monkeypatch.setattr(inside, "MAX_PACK", 50_000)
    web = Web(files)
    got = web.look()
    assert "name:9:F1 score" in got and got["pypi:numpy"] == "requirements.txt" and "name:2:XGBoost" in got  # 뒤의 둘은 raw 에서
    assert len(web.asked) <= inside.MAX_FILES + 1


def test_no_more_questions_than_before(monkeypatch):
    monkeypatch.setattr(inside, "MAX_PACK", 10)
    files = {f"m{n}/train{n}.py": CODE for n in range(40)} | {f"p{n}/requirements.txt": "numpy\n" for n in range(9)} | {"README.md": README, "Dockerfile": "FROM x\n"}
    web = Web(files)
    web.look()
    assert len(web.asked) <= inside.MAX_FILES + 1


def test_archive_is_not_unpacked_and_has_limits(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    link = tarfile.TarInfo("r-main/evil.py")
    link.type, link.linkname = tarfile.SYMTYPE, "/etc/passwd"
    up = tarfile.TarInfo("r-main/../../up.py")
    got = Web(FILES, extra=(link, up)).look()
    assert "name:9:F1 score" in got and not list(tmp_path.rglob("*"))
    monkeypatch.setattr(inside, "MORE_CODES", 0)  # raw 에서 더 받는 길을 닫고 묶음만
    monkeypatch.setattr(inside, "MAX_UNPACKED", 100)
    assert "name:9:F1 score" not in Web({"big.txt": "x" * 200, **FILES}).look()


def test_size_limits_of_the_scan(monkeypatch):
    names = source_names.Names([])
    assert not names.wants("a.py", source_names.MAX_FILE + 1) and names.wants("a.py", source_names.MAX_FILE)
    monkeypatch.setattr(source_names, "MAX_FILES", 1)
    names.add("a.py", CODE)
    assert names.full()


@pytest.mark.parametrize("path", [".env", "app/.env.local", "config/secrets.py", "credentials.py", "src/api_key.py", "deploy/id_rsa", "x/server.pem", "my_password.py",
                                  "tests/test_a.py", "docs/a.py", "vendor/x/a.py", "node_modules/a/b.js", "a.min.js", "setup.py", "a.png"])
def test_files_that_are_not_opened(path):
    assert not source_names.Names.wants(path)


def test_things_that_look_secret_are_left_out():
    key = "ghp_" + "a1B2" * 9
    code = f'm = AutoModel.from_pretrained("org/{key}")\nurl = "https://user:pw@data.example.gov/data/"\nother = "https://data.example.gov/{key}/data"\nurl2 = "https://data.example.gov/data/?key={key}"\n'
    out = json.dumps(Web({**FILES, "src/keys_used.py": code}).look())
    assert key not in out and "pw@" not in out and "user:" not in out


def test_same_word_with_another_meaning():
    def seen(text):
        return {name for _, name in source_names.words_in(text)}

    assert seen("a pass over the data, a pass") == set() and "APASS" in seen("APASS catalog")
    assert "Lomb-Scargle" in seen("LombScargle") and "Lomb-Scargle" in seen("lomb_scargle") and "Lomb-Scargle" not in seen("lomb\nscargle")
    assert "RTK 측위" not in seen("rtk") and {"RTK 측위", "RINEX"} <= seen("rtk with rinex")


def test_a_word_seen_once_needs_the_readme():
    one = {"README.md": "nothing", "a.py": "x = fwhm\n"}
    assert "name:9:FWHM" not in Web(one).look() and "name:9:FWHM" in Web({**one, "README.md": README}).look()


def test_notebook_output_is_not_read():
    book = json.dumps({"cells": [{"cell_type": "code", "source": ["import rasterio\n"], "outputs": [{"text": ["celestrak celestrak kalman kalman"]}]}]})
    got = Web({"a.ipynb": book}).look()
    assert "pypi:rasterio" in got and "name:4:CelesTrak" not in got


def test_word_table_is_well_formed():
    slots = {slot for slot, *_ in source_words.FORMS.values()}
    assert slots == {1, 2, 4, 9, 12} and all(form.isascii() and form == form.lower() and " " not in form for form in source_words.FORMS)


def test_only_the_written_files_are_read_unless_it_is_turned_on(monkeypatch):
    """엔진의 앞뒤를 견주기 전에는 적힌 것만 읽는다: 묶음을 묻지 않고, 표시도 적힌 것까지의 것이다(PR #441 검토 1. 표시의 숫자는 이슈 #456에서 올림)."""
    monkeypatch.delenv("FOGMAP_READ_SOURCE", raising=False)
    web = Web(FILES, deep=None)
    got = web.look()
    assert got == {inside.MARK: "", **inside._read(lambda p: FILES[p], list(FILES))} and inside.marks() == (inside.MARK, inside.BEFORE)
    assert web.asked == ["api.github.com/repos/o/r/git/trees/HEAD", *(f"raw.githubusercontent.com/o/r/HEAD/{p}" for p in ("requirements.txt", "Dockerfile", "README.md"))]
    monkeypatch.setenv("FOGMAP_READ_SOURCE", "on")
    web = Web(FILES, deep=None)
    assert "inside:2" in web.look() and "codeload.github.com/o/r/tar.gz/HEAD" in web.asked


def test_without_the_list_the_written_reading_never_asks_for_the_archive():
    web = Web(FILES, tree=403, deep=False)
    assert "pypi:numpy" in web.look() and not [a for a in web.asked if "codeload" in a]


@pytest.mark.parametrize("deep", [True, False])
@pytest.mark.parametrize("pack", [None, 404])
def test_a_file_that_may_hold_secrets_is_never_asked_nor_read(pack, deep):
    """의존성 파일이 없으면 코드의 import 를 본다. 이름이 열쇠를 말하는 파일은 그때도 열지 않는다(PR #441 검토 1)."""
    web = Web({"credentials.py": "import numpy\n", "api_key.py": "import torch\n", "z.py": "import scipy\n"}, pack, deep=deep)
    got = web.look()
    assert "pypi:scipy" in got and not {"pypi:numpy", "pypi:torch"} & set(got)
    assert not [a for a in web.asked if "credential" in a or "api_key" in a]


def test_text_of_unknown_size_keeps_the_same_limits():
    names = source_names.Names([])
    names.add("big.py", CODE + "#" * source_names.MAX_FILE)
    assert names.files == 0 and not names.found()
    names.text = source_names.MAX_TEXT
    names.add("late.py", CODE)
    assert names.files == 0 and not names.found()


@pytest.mark.parametrize("url, kept", [("https://aws.amazon.com/blogs/big-data/centralize-apache-spark-observability-on-emr/", True), ("https://a.gov/data/workflows-at-large-scale/", True), ("https://a.gov/data/skyscraper-heights-2020/", True),
                                       ("https://huggingface.co/Trelis/Llama-2-7b-chat-hf-function-calling-v2", True), ("https://a.gov/data/hf_abcdefghijklmnop1234", False),
                                       ("https://a.gov/data/sk-" + "abcdefghijklmnop1234", False), ("https://a.gov/data?key=ghp_abcdefghijklmnop1234", False), ("https://me:pw@a.gov/data/", False)])
def test_words_that_only_contain_a_key_prefix_are_not_keys(url, kept):
    assert bool(inside._place(url, "data")) is kept


@pytest.mark.parametrize("path, text, gone", [
    ("src/llm.py", "Perplexity = 1\nperplexity_key = 2\nsnr = 3\nsnr2 = snr\n", {"name:9:Perplexity", "name:9:신호 대 잡음비"}),
    ("src/losses.py", "mean_squared_error(a)\nmean_squared_error(b)\n", {"name:9:MSE"}),
    ("src/a.py", "from sklearn.metrics.pairwise import cosine_similarity, linear_kernel\nfrom torchmetrics.aggregation import RunningMean\n", {"name:9:cosine similarity", "name:9:linear kernel", "name:9:Running Mean"}),
    ("src/a.py", "label_map = 1\nlabel_map = 2\nredshift = 1\nredshift = 2\nnext_pass()\nnext_pass()\ntelemetry\ntelemetry\n", {"name:12:분할 마스크", "name:12:적색편이", "name:12:위성 통과(AOS/LOS)", "name:12:텔레메트리"}),
    ("src/Mongo.java", "MongoDBScan a; MongoDBScan b; canny canny; HFR HFR;\n", {"name:2:DBSCAN", "name:2:Canny 경계", "name:9:HFR"}),
    ("lib/opus-1.2.1/a.c", "least squares\nleast squares\n", {"name:2:최소제곱"}),
    ("src/ns.py", 'NS_MARC = "http://www.loc.gov/MARC21/slim"\nDATA_1 = "http://www.hp.com/netconf/data:1.0"\n# https://a.gov/data/x\nx = {"doi": "https://zenodo.org/records/123"}\nu = "https://docs.a.com/data-types"\n',
     {"link:4:https://www.loc.gov/MARC21/", "link:4:https://www.hp.com/netconf/", "link:4:https://a.gov/data/", "link:4:https://zenodo.org/records/123", "link:4:https://docs.a.com/data-types/"}),
    ("src/a.kt", "context.camera; Context camera; imagenet_mean imagenet_std pubmed pubmed", {"name:4:CTX", "name:4:ImageNet", "name:4:PubMed"}),
    ("src/a.py", 'pipeline("x", model="openai/gpt-6-luna")\n', {"link:6:https://huggingface.co/openai/gpt-6-luna"}),
    ("eslint.config.mjs", "import drizzle from 'eslint-plugin-drizzle'\n", {"name:2:드리즐"}),
    ("src/a.py", 'torch.load("runs/covid_161.pth")\nx = "demo-thing.gguf"\n', {"name:6:covid_161.pth", "name:6:demo-thing.gguf"}),
    ("src/search/tests.rs", 'load("https://huggingface.co/acme/thing")\n', {"link:6:https://huggingface.co/acme/thing"}),
    ("scripts/fake-server.mjs", 'load("https://huggingface.co/acme/thing")\n', {"link:6:https://huggingface.co/acme/thing"}),
    ("src/a.py", 'pipeline("x", model="test/model")\n', {"link:6:https://huggingface.co/test/model"}),
    ("app/main.py", "import distutils\nimport pkg_resources\nimport CaptureImage\n", {"pypi:distutils", "pypi:pkg-resources", "pypi:captureimage"})])
def test_words_that_were_wrong_in_the_sample_stay_out(path, text, gone):
    """373곳의 표본에서 틀린 것으로 갈린 꼴들(eval/inside/README.md)."""
    assert not gone & set(Web({path: text, "app/captureImage.py": ""}).look())


def test_the_right_neighbours_of_those_words_still_come():
    got = Web({"src/a.py": 'import fitz\nfrom sklearn.metrics import f1_score\nperplexity = 1\nperplexity += 1\n'
                           'w = "https://a.org/weights/vit_b16-af8d.pth"\nURL = "https://data.b.net/daily/x"\nhf_hub_download(repo_id="a/b", filename="part_x.gguf")\n'}).look()
    assert {"pypi:pymupdf", "name:9:Perplexity", "name:9:F1 score", "name:6:vit_b16-af8d.pth", "name:6:part_x.gguf", "link:4:https://data.b.net/daily/"} <= set(got)


# --- PR #441 검토 2 -------------------------------------------------------------------

def test_a_repository_full_of_dependency_files_does_not_pile_up_in_memory(monkeypatch):
    """의존성 파일이 아무리 많아도 쓰는 몇 개만 들고 있는다(더 쓰는 메모리 100MB 아래라는 약속). 큰 코드까지 겹쳐도 MAX_HELD 안."""
    held, real = [], inside._open

    def spy(*a):
        got = real(*a)
        held.append(sum(len(t) for t in got[1].values()))
        return got
    monkeypatch.setattr(inside, "_open", spy)
    big = "numpy\n" + "# " + "x" * 189_000 + "\n"
    web = Web({"README.md": README, **{f"a{n}/requirements.txt": big for n in range(100)}, **{f"b{n}/Dockerfile": big for n in range(20)}})
    assert "pypi:numpy" in web.look() and held[0] < 3_000_000
    monkeypatch.setattr(inside, "MAX_HELD", 400_000)
    web.look()
    assert held[1] <= 400_000


@pytest.mark.parametrize("deep", [True, False])
def test_a_token_in_a_folder_name_never_leaves(deep):
    token = "ghp_" + "a1B2" * 9
    files = {f"{token}/train.py": CODE, f"{token}/unet.py": "x = 1\n", f"{token}/Dockerfile": "FROM postgres:16\n", f"{token}/requirements.txt": "rasterio\n",
             "README.md": f"[{token}](https://zenodo.org/records/123) https://a.gov/data/{token}\n", "src/a.py": "import astropy\n"}
    web = Web(files, deep=deep)
    got = web.look()
    assert "a1B2a1B2" not in json.dumps(got) and "pypi:astropy" in got  # 보일 이름에서는 밑줄이 지워지므로 뒤쪽 글자로 본다
    assert not [a for a in web.asked if token in a]


def test_a_secret_can_be_neither_a_key_nor_a_place():
    names = source_names.Names([])
    names.add("glpat-abcdefghijklmnop/train.py", CODE)
    assert "glpat" not in json.dumps(names.found())


@pytest.mark.parametrize("pack", ["잘림", 404])
def test_a_cut_archive_and_empty_lists_still_keep_the_number_of_questions(pack):
    """빈 의존성 파일 셋, 코드 둘, 띄우는 파일, 설명서가 모두 묶음 밖에 있어도 저장소 하나에 여덟 번까지. 설명서는 남긴다."""
    files = {"requirements.txt": "", "a/requirements.txt": "", "b/requirements.txt": "", "main.py": "import scipy\n", "run.py": "import torch\n", "Dockerfile": "FROM postgres:16\n",
             "README.md": "# r\n[달 자료](https://a.gov/data/moon)\n"}
    web = Web(files, tar_of({"LICENSE": "x"}) if pack == "잘림" else pack)
    got = web.look()
    assert len(web.asked) <= 8 and "link:4:https://a.gov/data/" in got and "pypi:scipy" in got


class Slow(Web):
    """물을 때마다 시계가 seconds 만큼 간다."""

    def __init__(self, files, seconds, **more):
        super().__init__(files, **more)
        self.seconds, self.now = seconds, 0.0

    def __call__(self, request):
        self.now += self.seconds
        return super().__call__(request)

    def look(self):
        fetcher = Fetcher(transport=httpx.MockTransport(self), resolve=lambda host: "93.184.216.34", clock=lambda: self.now)
        fetcher.min_interval = 0
        return inside.look(fetcher, URL, self.deep)


@pytest.mark.parametrize("deep", [True, False])
def test_a_slow_repository_is_left_at_its_time_limit(deep):
    """한 번 묻는 데 9초인 저장소. 30초가 되면 더 묻지 않고, 다 읽지 못한 것으로 둔다."""
    files = {"requirements.txt": "", "a/requirements.txt": "", "b/requirements.txt": "", "main.py": "import scipy\n", "README.md": README}
    web = Slow(files, 9, pack=404, deep=deep)
    assert web.look() is None and web.now <= inside.SECONDS + 9 and len(web.asked) <= 4


def test_the_time_limit_ends_with_the_repository():
    web = Slow(FILES, 1, deep=False)
    fetcher = Fetcher(transport=httpx.MockTransport(web), resolve=lambda host: "93.184.216.34", clock=lambda: web.now)
    fetcher.min_interval = 0
    assert inside.look(fetcher, URL, False)
    web.now += 1000
    assert fetcher.get("https://raw.githubusercontent.com/o/r/HEAD/README.md", "text/plain").text == README


def test_a_slow_drip_is_cut_too():
    """답은 바로 오지만 몸통이 조금씩 오는 곳."""
    now = [0.0]

    class Drip(httpx.SyncByteStream):
        def __iter__(self):
            for _ in range(1000):
                now[0] += 5
                yield b"x"
    fetcher = Fetcher(transport=httpx.MockTransport(lambda r: httpx.Response(404) if r.url.path == "/robots.txt" else httpx.Response(200, stream=Drip())),
                      resolve=lambda host: "93.184.216.34", clock=lambda: now[0])
    fetcher.min_interval = 0
    with pytest.raises(Blocked), fetcher.within(30):
        fetcher.get("https://a.org/x", "text/plain")
    assert now[0] <= 40


def test_our_own_time_limit_does_not_shut_the_site_for_the_next_one():
    """마감에 걸려 robots 를 못 받은 것을 "규칙을 주지 않는 곳"으로 기억하면 다음 저장소까지 막힌다."""
    web = Slow(FILES, 40)
    fetcher = Fetcher(transport=httpx.MockTransport(lambda r: (_ for _ in ()).throw(httpx.ReadTimeout("늦음")) if web.now < 41 and not setattr(web, "now", web.now + 41) else web(r)),
                      resolve=lambda host: "93.184.216.34", clock=lambda: web.now)
    fetcher.min_interval = 0
    with pytest.raises(Blocked), fetcher.within(30):
        fetcher.get("https://a.org/x", "text/plain")
    assert "https://a.org" not in fetcher._robots


@pytest.mark.parametrize("deep, pack", [(True, None), (True, 404), (False, None)])
@pytest.mark.parametrize("folder", ["secrets", ".ssh", "config/credentials", "private_keys", "app/.aws"])
def test_nothing_in_a_secret_folder_is_opened(folder, deep, pack):
    web = Web({f"{folder}/main.py": "import torch\n", f"{folder}/requirements.txt": "rasterio\n", f"{folder}/compose.yml": "services: {vault: {image: 'redis:7'}}\n", "z.py": "import scipy\n"}, pack, deep=deep)
    got = json.dumps(web.look())
    assert "scipy" in got and not [w for w in ("torch", "rasterio", "redis", "vault", folder) if w in got] and not [a for a in web.asked if folder in a]


def test_ordinary_folders_are_still_read():
    got = Web({"tokenizers/fast.py": "import scipy\n", "infra/aws/a.py": "import astropy\n"}).look()
    assert {"pypi:scipy", "pypi:astropy"} <= set(got)


# --- PR #441 검토 3 -------------------------------------------------------------------

EMPTY_LISTS = {"requirements.txt": "", "a/requirements.txt": "", "b/requirements.txt": "", "main.py": "import scipy\n", "run.py": "import torch\n", "Dockerfile": "FROM postgres:16\n",
               "README.md": "# r\n[달 자료](https://a.gov/data/moon)\n"}


@pytest.mark.parametrize("pack", ["잘림", 404])
def test_the_old_reading_is_whole_within_the_eight_questions(pack):
    """묶음을 못 받아도 앞의 읽기(의존성 파일 셋, 설명서, 코드 둘)는 다 남고, 모두 여덟 번 안이다. 모자라면 띄우는 파일이 빠진다."""
    web = Web(EMPTY_LISTS, tar_of({"LICENSE": "x"}) if pack == "잘림" else pack)
    got = web.look()
    assert {"pypi:scipy", "pypi:torch", "link:4:https://a.gov/data/", "name:8:Docker"} <= set(got) and len(web.asked) == 8


def test_the_reading_that_is_on_now_loses_nothing():
    web = Web(EMPTY_LISTS, deep=False)
    assert {"pypi:scipy", "pypi:torch", "link:4:https://a.gov/data/", "name:8:Docker", "name:8:postgres"} <= set(web.look()) and len(web.asked) == 8


def timed(handler, now):
    fetcher = Fetcher(transport=httpx.MockTransport(handler), resolve=lambda host: "93.184.216.34", clock=lambda: now[0])
    fetcher.min_interval = 0
    return fetcher


def test_the_archive_keeps_the_first_time_limit():
    """이을 때 기다린 25초를 빼고 몸통은 5초만 더. 마감을 머리말 뒤에 다시 세면 20초를 더 받는다."""
    now = [0.0]

    class Drip(httpx.SyncByteStream):
        def __iter__(self):
            for _ in range(1000):
                now[0] += 1
                yield b"x"

    def answer(request):
        if request.url.path == "/robots.txt":
            return httpx.Response(404)
        now[0] += 25
        return httpx.Response(200, stream=Drip())
    fetcher = timed(answer, now)
    with fetcher.within(30):
        fetcher.pull("https://codeload.github.com/o/r/tar.gz/HEAD", 10**9).close()
    assert now[0] <= 32


def test_a_wait_longer_than_the_time_left_is_not_waited(monkeypatch):
    """다시 물을 때까지 40초를 기다리라는 곳. 30초 안의 일이면 기다리지 않고 막힘으로 둔다."""
    now, waited = [0.0], []
    fetcher = timed(lambda r: httpx.Response(404), now)
    monkeypatch.setattr(fetcher, "_once", lambda *a: (_ for _ in ()).throw(polite._Later(40)))
    monkeypatch.setattr(fetcher._stop, "wait", lambda seconds: waited.append(seconds) or True)
    with pytest.raises(Blocked), fetcher.within(30):
        fetcher.get("https://a.org/x", "text/plain")
    assert not waited


def test_a_search_limit_longer_than_the_time_left_is_not_waited(monkeypatch):
    now, waited = [0.0], []
    fetcher = timed(lambda r: httpx.Response(404), now)
    fetcher._cool[polite.WAITED[0]] = (50.0, "횟수 제한")
    monkeypatch.setattr(fetcher._stop, "wait", lambda seconds: waited.append(seconds) or True)
    with pytest.raises(Blocked), fetcher.within(30):
        fetcher.get("https://api.github.com/search/repositories?q=x", "text/plain")
    assert not waited


@pytest.mark.parametrize("where", ["훑기", "풀기"])
def test_the_time_limit_holds_while_unpacking_and_reading_too(monkeypatch, where):
    """받는 것은 빨라도 풀거나 이름을 뽑는 데 오래 걸리는 저장소."""
    web, seen = Slow({"requirements.txt": "numpy\n", **{f"src/a{n}.py": CODE for n in range(100)}}, 0), []
    if where == "훑기":
        monkeypatch.setattr(source_names.Names, "add", lambda self, *a: (seen.append(1), setattr(web, "now", web.now + 5)))
    else:
        web.files = {**web.files, "big.bin": bytes(3_000_000)}
        web.pack = tar_of({"requirements.txt": "numpy\n", **{f"b{n}.bin": random.Random(n).randbytes(40_000) for n in range(60)}})
        real = inside._Timed.read
        monkeypatch.setattr(inside._Timed, "read", lambda self, *a: (seen.append(1), setattr(web, "now", web.now + 5), real(self, *a))[2])
    assert web.look() is None and web.now <= inside.SECONDS + 5 and len(seen) <= 7
