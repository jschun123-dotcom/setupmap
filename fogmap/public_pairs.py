"""공개 프로젝트 사실 짝(이슈 #141, 결정 032): Papers with Code 보관본에서 우주·천문·웹 3D 시각화 쪽 GitHub 저장소를 고르고,
의존성 파일에서 '쓴 것' 이름만 읽어 (목적, 의존성) 짝을 만듦. 모은 자료는 incoming/runs/q26/ 에만 둠(커밋 안 함).

    python -X utf8 -m fogmap.public_pairs select --block <막을 주소 파일> --out incoming/runs/q26/repos.jsonl [--max 300]
    python -X utf8 -m fogmap.public_pairs fetch incoming/runs/q26/repos.jsonl --out incoming/runs/q26/deps.jsonl [--per-hour 55]
    python -X utf8 -m fogmap.public_pairs pairs incoming/runs/q26/deps.jsonl --out incoming/runs/q26/pairs.jsonl [--seed 0]

고르기(select)
- 보관본: Hugging Face pwc-archive/links-between-paper-and-code(로그인 없음). 통째로 받지 않고 공개 필터 API로 논문 제목에 낱말이 든 줄만 받음
- 낱말(KEYWORDS): 낱말마다 제목 패턴(낱말 경계)과 우리 말 뜻. 낱말마다 받는 줄은 --rows 까지(이름 순 앞쪽)
- github.com/소유자/이름 꼴 주소만. 막을 주소와 같은 저장소는 뺌(개수만 셈, 주소는 어디에도 쓰지 않음)
- 낱말마다 주소 이름 순으로 줄을 세우고, 낱말을 돌아가며 하나씩 담아 --max 까지. 같은 저장소는 먼저 담긴 하나만
- 목적: 제목 낱말을 우리 말로 옮긴 한 줄 + 논문 제목(make_purpose). README·초록은 쓰지 않음
- 이어 고르기(이슈 #159, 결정 035): --skip 에 앞서 고른 파일들을 주면 그 저장소는 다시 고르지 않음. 낱말마다 도메인
  (space 우주 · bio 생명과학·유전자 · webviz 웹 시각화)이 있고 --domains 로 고름. 고른 줄에 domain·arxiv_id 를 남김

읽기(fetch)
- 저장소마다 GitHub API 뿌리 목록 1회, 그 안의 의존성 파일(DEP_FILES 차례) 최대 --files 개를 원문 주소로 1회씩. 인증 없음
- GitHub 요청 전체(API·원문)를 시간당 --per-hour 회 이하로 쉬어 감. 한도(403·429)를 만나면 남은 일을 두고 멈춤. 이어 하기: 이미 적힌 저장소는 건너뜀
- 파일 원문은 저장하지 않고 의존성 이름만(parse_deps). 실패는 status 칸에 기록만
- 구조화 파일(STRUCT: CI·문서·실행·인용 파일)은 뿌리 목록에서 있는지만 적음(요청 늘지 않음)
- 의존성 이름을 하나도 못 읽으면 뿌리의 연구 실행 코드 파일(.py·.ipynb·.R, 이름으로 용도를 나눠 setup·conf·test 는 뺌)을
  --code-files 개까지 읽어 import 이름만 남김(parse_imports). 저장소당 요청은 많아야 1 + --files + --code-files
- --wait: 한도에 닿으면 멈추지 않고 한 시간 쉬고 이어 감(오래 도는 수집용)

출력 자리: select·fetch·pairs 의 --out 은 저장소 뿌리의 incoming/ 아래만(커밋 안 되는 곳, 결정 032). 밖이면 멈춤(check_out)

짝 만들기(pairs)
- 양성: (목적, 그 저장소의 의존성 이름) 하나씩. 음성: 다른 저장소의 의존성 가운데 이 저장소에 없는 이름을 양성 수만큼(--seed 고정)
- 흔한 이름(COMMON: 버전 도구·테스트 도구 등)은 짝에서 뺌
"""

import argparse
import json
import random
import re
import sys
import time
import tomllib
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

HF_FILTER = "https://datasets-server.huggingface.co/filter"
HF_DATASET = "pwc-archive/links-between-paper-and-code"
GH_API = "https://api.github.com/repos/{repo}/contents/"
UA = "fogmap-q26-pilot (research, unauthenticated)"

# (필터 낱말, 제목 패턴, 우리 말 뜻, 도메인). 필터는 서버의 ILIKE, 패턴은 받은 줄을 다시 거름(낱말 경계)
# 도메인(결정 035): space(우주, 웹 시각화 밖으로 넓힘) · bio(생명과학·유전자) · webviz(웹 시각화, #141 처음 범위)
KEYWORDS = (
    ("galax", r"\bgalax", "은하", "space"),
    ("astronom", r"\bastronom", "천문", "space"),
    ("astrophys", r"\bastrophys", "천체물리", "space"),
    ("telescope", r"\btelescope", "망원경", "space"),
    ("cosmolog", r"\bcosmolog", "우주론", "space"),
    ("exoplanet", r"\bexoplanet", "외계행성", "space"),
    ("stellar", r"\bstellar\b", "별", "space"),
    ("supernova", r"\bsupernova", "초신성", "space"),
    ("solar", r"\bsolar (wind|flare|activity|system|corona|physics|cycle|dynamics|observ|image|magnet|radio|eruption|active)", "태양", "space"),
    ("lunar", r"\blunar\b", "달", "space"),
    ("moon", r"\bmoons?\b", "달", "space"),
    ("mars", r"\bmars\b|\bmartian\b", "화성", "space"),
    ("asteroid", r"\basteroid", "소행성", "space"),
    ("spacecraft", r"\bspacecraft", "우주선", "space"),
    ("satellite", r"\bsatellites?\b", "위성", "space"),
    ("orbit", r"\borbit(s|al)?\b", "궤도", "space"),
    ("dark matter", r"\bdark matter\b", "암흑물질", "space"),
    ("gravitational wave", r"\bgravitational.waves?\b", "중력파", "space"),
    ("planet", r"\bplanet(s|ary)?\b", "행성", "space"),
    ("seismic", r"\bseismic", "지진", "space"),
    ("light curve", r"\blight.curves?\b", "광도곡선", "space"),
    ("sky survey", r"\bsky survey", "하늘 관측조사", "space"),
    ("interactive visualization", r"\binteractive visuali[sz]ation", "대화형 시각화", "webviz"),
    ("webgl", r"\bwebgl\b", "웹 3차원 그리기", "webviz"),
    ("3d visualization", r"\b3d visuali[sz]ation", "3차원 시각화", "webviz"),
    # 이슈 #159: 우주 안 여러 종류(우주 날씨·로켓·우주 쓰레기·천체 관측 자료 처리)
    ("space weather", r"\bspace weather\b", "우주 날씨", "space"),
    ("geomagnetic", r"\bgeomagnetic", "지자기", "space"),
    ("ionospher", r"\bionospher", "전리층", "space"),
    ("magnetospher", r"\bmagnetospher", "자기권", "space"),
    ("rocket", r"\brockets?\b", "로켓", "space"),
    ("space debris", r"\bspace debris\b", "우주 쓰레기", "space"),
    ("pulsar", r"\bpulsars?\b", "펄서", "space"),
    ("quasar", r"\bquasars?\b", "퀘이사", "space"),
    ("black hole", r"\bblack holes?\b", "블랙홀", "space"),
    ("cosmic ray", r"\bcosmic.rays?\b", "우주선 입자", "space"),
    ("sunspot", r"\bsunspots?\b", "흑점", "space"),
    ("photometr", r"\bphotometr", "측광", "space"),
    ("spectroscop", r"\bspectroscop", "분광", "space"),
    # 이슈 #159: 생명과학·유전자(결정 035)
    ("genom", r"\bgenom", "유전체", "bio"),
    ("gene expression", r"\bgene expression\b", "유전자 발현", "bio"),
    ("single-cell", r"\bsingle.cell\b", "단일 세포", "bio"),
    ("rna-seq", r"\brna.seq", "RNA 염기서열", "bio"),
    ("transcriptom", r"\btranscriptom", "전사체", "bio"),
    ("proteom", r"\bproteom", "단백질체", "bio"),
    ("protein structure", r"\bprotein structures?\b", "단백질 구조", "bio"),
    ("protein", r"\bproteins?\b", "단백질", "bio"),
    ("dna", r"\bdna\b", "DNA", "bio"),
    ("sequencing", r"\bsequencing\b", "염기서열 읽기", "bio"),
    ("metagenom", r"\bmetagenom", "메타유전체", "bio"),
    ("microbiom", r"\bmicrobiom", "미생물군", "bio"),
    ("phylogen", r"\bphylogen", "계통", "bio"),
    ("variant call", r"\bvariant call", "변이 찾기", "bio"),
    ("crispr", r"\bcrispr\b", "유전자 가위", "bio"),
    ("epigen", r"\bepigen", "후성유전", "bio"),
    ("bioinformatic", r"\bbioinformatic", "생물정보", "bio"),
)
DOMAINS = ("space", "bio", "webviz")
# 우주 밖에서도 흔히 쓰는 낱말은 제목에 우주 맥락 낱말이 함께 있을 때만 고름(PR #195 검토 1 지적 3: 물체 측광 스테레오·생체 분광)
SPACE_CONTEXT = (r"\b(astro|galax|stell?ar|stars?\b|cosmo|quasar|supernova|exoplanet|planet|telescope|sky\b|solar|sun\b|"
                 r"asteroid|comet|redshift|nebula|spacecraft|satellite|lunar|moon|mars|martian|pulsar|black hole|"
                 r"interstellar|dark matter|sdss|gaia|kepler|tess\b|jwst|hubble|lsst|euclid\b)")
NEEDS_CONTEXT = {"photometr": SPACE_CONTEXT, "spectroscop": SPACE_CONTEXT}


def title_ok(keyword, title):
    """제목이 그 낱말의 패턴에 맞고, 맥락이 필요한 낱말이면 맥락 낱말도 있는지"""
    pat = next((k[1] for k in KEYWORDS if k[0] == keyword), None)
    if pat is None or not re.search(pat, title or "", re.I):
        return False
    ctx = NEEDS_CONTEXT.get(keyword)
    return ctx is None or bool(re.search(ctx, title or "", re.I))

# 제목 낱말 → 우리 말(목적 문장에 덧붙임). 영어 제목만으로는 우리 말 목적과 겹치는 낱말이 없어서
GLOSS = {
    "image": "사진", "images": "사진", "imaging": "사진", "classification": "분류", "classifying": "분류",
    "morphology": "모양", "morphologies": "모양", "detection": "찾기", "detecting": "찾기", "prediction": "예측",
    "predicting": "예측", "forecasting": "예측", "simulation": "모의실험", "simulations": "모의실험",
    "segmentation": "영역 나누기", "tracking": "추적", "survey": "관측조사", "catalog": "목록", "catalogue": "목록",
    "spectra": "스펙트럼", "spectroscopic": "스펙트럼", "time series": "시계열", "neural": "신경망",
    "deep learning": "딥러닝", "machine learning": "기계학습", "visualization": "시각화", "visualisation": "시각화",
    "web": "웹", "3d": "3차원", "earth": "지구", "weather": "날씨", "radio": "전파", "noise": "잡음",
    "estimation": "추정", "inference": "추론", "anomaly": "이상", "photometric": "측광", "redshift": "적색편이",
    "earthquake": "지진", "waveform": "파형", "trajectory": "궤적", "navigation": "항법", "station": "정거장",
    "rendering": "그리기", "point cloud": "점구름", "interactive": "대화형", "dataset": "자료", "data": "자료",
    "gene": "유전자", "genes": "유전자", "cell": "세포", "cells": "세포", "protein": "단백질", "proteins": "단백질",
    "sequence": "서열", "sequences": "서열", "expression": "발현", "clustering": "군집", "annotation": "주석 달기",
    "alignment": "정렬", "differential": "차이", "mutation": "변이", "variant": "변이", "variants": "변이",
    "drug": "약물", "disease": "질병", "cancer": "암", "orbit": "궤도", "debris": "쓰레기", "storm": "폭풍",
    "magnetic": "자기", "spectrum": "스펙트럼", "pipeline": "처리 흐름", "generation": "생성", "generative": "생성",
}

DEP_FILES = ("requirements.txt", "pyproject.toml", "environment.yml", "environment.yaml", "setup.py", "setup.cfg",
             "package.json", "requirements-dev.txt", "description")
# 뿌리 목록에서 있는지만 적는 구조화 파일·폴더(요청 늘지 않음, 이슈 #159·PR #165 ②). 값은 그 파일이 가리키는 용도
STRUCT = {".github": "ci", ".travis.yml": "ci", ".gitlab-ci.yml": "ci", "tox.ini": "ci", "noxfile.py": "ci",
          ".readthedocs.yaml": "docs", ".readthedocs.yml": "docs", "mkdocs.yml": "docs", "docs": "docs",
          "dockerfile": "run", "binder": "run", "environment.yml": "run", "environment.yaml": "run", "snakefile": "run",
          "nextflow.config": "run", "main.nf": "run", "citation.cff": "cite", ".zenodo.json": "cite"}
# 의존성 이름을 못 읽은 저장소에서 import 를 읽을 뿌리 코드 파일. 용도: 이름으로 나눔(연구 실행만 짝에 씀)
CODE_EXT = (".py", ".ipynb", ".r")
CODE_NOT_RUN = {"setup.py": "build", "conf.py": "docs", "noxfile.py": "ci", "__init__.py": "build"}
CODE_PREFER = ("train", "main", "run", "model", "analysis", "analyze", "demo", "predict", "pipeline", "infer")
# import 이름 → 설치 이름(널리 알려진 것만, 나머지는 import 이름 그대로)
IMPORT_TO_PKG = {"sklearn": "scikit-learn", "cv2": "opencv-python", "pil": "pillow", "skimage": "scikit-image",
                 "yaml": "pyyaml", "bs4": "beautifulsoup4", "bio": "biopython", "attr": "attrs", "dateutil": "python-dateutil",
                 "mpl-toolkits": "matplotlib", "google": "google", "tf": "tensorflow"}
COMMON = {"pip", "setuptools", "wheel", "pytest", "flake8", "black", "pylint", "mypy", "isort", "tox", "coverage",
          "pre-commit", "twine", "sphinx", "python", "nose", "pytest-cov", "ipython", "jupyter", "notebook", "ipykernel",
          "typescript", "eslint", "prettier", "webpack", "babel", "@babel/core", "nodemon", "jest", "mocha", "cython"}
REPO_RE = re.compile(r"^https?://(?:www\.)?github\.com/([^/\s]+)/([^/\s#?]+)", re.I)
NAME_RE = re.compile(r"^\s*([A-Za-z0-9@][A-Za-z0-9._/@-]*)")


R_BASE = {"base", "stats", "utils", "methods", "graphics", "grdevices", "datasets", "tools", "parallel", "grid", "splines",
          "stats4", "tcltk", "compiler"}


class PairsError(Exception):
    pass


ROOT = Path(__file__).resolve().parents[1]


def check_out(path, root=ROOT):
    """출력 경로를 해석(.. 와 링크 풀기)해 <root>/incoming/ 아래면 그 경로, 아니면 PairsError"""
    inc = (Path(root) / "incoming").resolve()
    out = Path(path)
    if not out.is_absolute():
        out = Path.cwd() / out
    out = out.resolve()
    if out == inc or inc not in out.parents:
        raise PairsError(f"출력은 {inc} 아래만(모은 자료는 커밋하지 않음): {path}")
    return out


# ---------- 주소 ----------

def repo_key(url):
    """github.com/소유자/이름 → '소유자/이름'(소문자, .git 뗌). GitHub 저장소 주소가 아니면 None"""
    m = REPO_RE.match((url or "").strip())
    if not m:
        return None
    name = m.group(2)
    if name.lower().endswith(".git"):
        name = name[:-4]
    if not name:
        return None
    return f"{m.group(1)}/{name}".lower()


def norm_url(url):
    """GitHub이 아닌 주소 견주기용: 스킴·www·끝 / 뗀 소문자"""
    u = (url or "").strip().lower()
    u = re.sub(r"^https?://", "", u)
    u = re.sub(r"^www\.", "", u)
    return u.rstrip("/")


def load_block(path):
    """막을 주소 파일: 한 줄에 주소 하나(첫 낱말), # 줄·빈 줄 무시. (저장소 키 모음, 그 밖 주소 모음)"""
    repos, others = set(), set()
    for line in Path(path).read_text(encoding="utf-8").splitlines():
        s = line.strip()
        if not s or s.startswith("#"):
            continue
        u = s.split()[0]
        k = repo_key(u)
        if k:
            repos.add(k)
        else:
            others.add(norm_url(u))
    return repos, others


def is_blocked(url, block):
    repos, others = block
    k = repo_key(url)
    if k and k in repos:
        return True
    n = norm_url(url)
    return any(n == o or n.startswith(o + "/") for o in others)


# ---------- 고르기 ----------

def make_purpose(title, gloss):
    """논문 제목 → 우리 말 목적 한 줄. 고른 낱말 뜻 + 제목 낱말 뜻(GLOSS) + 제목"""
    t = title.lower()
    words = [gloss]
    for en, ko in GLOSS.items():
        if re.search(r"\b" + re.escape(en) + r"\b", t) and ko not in words:
            words.append(ko)
    return f"{' '.join(words)} 관련 연구 코드를 만들고 싶다. (논문: {title.strip()})"


def select(rows_by_kw, block, max_repos, skip=frozenset()):
    """rows_by_kw: {필터 낱말: [{paper_title, repo_url, paper_url, paper_arxiv_id}]}. skip: 앞서 고른 저장소 키(이어 고르기,
    다시 고르지 않음). 돌려줌: (고른 줄 목록, 센 것)"""
    queues, seen, n_block, n_skip = [], set(skip), set(), set()
    stats = {"rows": 0, "title_miss": 0, "not_github": 0}
    for kw, pat, gloss, domain in KEYWORDS:
        rows = rows_by_kw.get(kw, [])
        stats["rows"] += len(rows)
        q = []
        for r in sorted(rows, key=lambda r: (r.get("repo_url") or "", r.get("paper_url") or "")):
            title = r.get("paper_title") or ""
            if not title_ok(kw, title):
                stats["title_miss"] += 1
                continue
            k = repo_key(r.get("repo_url"))
            if not k:
                stats["not_github"] += 1
                continue
            if is_blocked(r["repo_url"], block):
                n_block.add(k)
                continue
            if k in skip:
                n_skip.add(k)
                continue
            q.append({"repo": k, "keyword": kw, "domain": domain, "title": title.strip(), "paper_url": r.get("paper_url"),
                      "arxiv_id": r.get("paper_arxiv_id"), "purpose": make_purpose(title, gloss)})
        queues.append(q)
    stats["skipped"] = len(n_skip)
    out = []
    while len(out) < max_repos and any(queues):
        for q in queues:
            while q and q[0]["repo"] in seen:
                q.pop(0)
            if q and len(out) < max_repos:
                r = q.pop(0)
                seen.add(r["repo"])
                out.append(r)
    stats["blocked"] = len(n_block)
    stats["selected"] = len(out)
    # 다 쓴 낱말: 받은 줄에서 고를 것이 더 남지 않음 → 이어 고르기 상태에서 다음 쪽으로 넘어가도 됨
    stats["drained"] = [kw for (kw, *_), q in zip(KEYWORDS, queues)
                        if kw in rows_by_kw and not [r for r in q if r["repo"] not in seen]]
    return out, stats


def hf_rows(keyword, limit, get_json, start=0):
    """링크 표에서 제목에 낱말이 든 줄을 repo_url 순으로 start 번째부터 limit 줄까지"""
    where = f"\"paper_title\" ILIKE '%{keyword}%'"
    rows, off, end = [], start, start + limit
    while off < end:
        q = urllib.parse.urlencode({"dataset": HF_DATASET, "config": "default", "split": "train", "where": where,
                                    "orderby": "\"repo_url\"", "offset": off, "length": min(100, end - off)})
        j = get_json(f"{HF_FILTER}?{q}")
        if j.get("error"):
            raise PairsError(f"보관본 필터 실패({keyword}): {j['error']}")
        got = [x["row"] for x in j.get("rows", [])]
        rows.extend({k: g.get(k) for k in ("paper_title", "repo_url", "paper_url", "paper_arxiv_id")} for g in got)
        if len(got) < min(100, end - off):
            break
        off += len(got)
    return rows


# ---------- 의존성 읽기 ----------

def _req_names(text):
    out = []
    for line in text.splitlines():
        s = line.split("#", 1)[0].strip()
        if not s or s.startswith(("-", "git+", "http:", "https:", "file:", ".", "/")):
            continue
        m = NAME_RE.match(s)
        if m:
            out.append(re.split(r"[\[<>=!~;@ ]", m.group(1))[0])
    return out


def _table(d, key, where):
    v = d.get(key)
    if v is None:
        return {}
    if not isinstance(v, dict):
        raise ValueError(f"pyproject.toml {where}{key} 가 표가 아님")
    return v


def _pyproject_names(text):
    """[project] dependencies(문자열 목록)와 [tool.poetry.dependencies](표). 구조·타입이 다르면 ValueError"""
    d = tomllib.loads(text)
    project = _table(d, "project", "")
    deps = project.get("dependencies") or []
    if not isinstance(deps, list) or not all(isinstance(x, str) for x in deps):
        raise ValueError("pyproject.toml project.dependencies 가 문자열 목록이 아님")
    out = _req_names("\n".join(deps))
    poetry = _table(_table(d, "tool", ""), "poetry", "tool.")
    out += [k for k in _table(poetry, "dependencies", "tool.poetry.") if k.lower() != "python"]
    return out


def _yaml_names(text):
    """environment.yml 의 dependencies 목록(줄 꼴만 읽음, 들여 쓴 pip: 아래도). conda 채널 앞붙이(채널::) 뗌"""
    out, inside = [], False
    for line in text.splitlines():
        if re.match(r"^dependencies\s*:", line):
            inside = True
            continue
        if inside and re.match(r"^\S", line):
            inside = False
        if inside:
            m = re.match(r"^\s*-\s*([^\s:#][^\s#]*)\s*$", line)
            if m:
                out += _req_names(m.group(1).split("::")[-1])
    return out


def _setup_names(text):
    """setup.py·setup.cfg 의 install_requires 목록 안 문자열만"""
    m = re.search(r"install_requires\s*=\s*\[(.*?)\]", text, re.S)
    if m:
        return _req_names("\n".join(re.findall(r"['\"]([^'\"]+)['\"]", m.group(1))))
    m = re.search(r"install_requires\s*=\s*\n((?:[ \t]+\S.*\n?)+)", text)
    return _req_names(m.group(1)) if m else []


def _package_names(text):
    d = json.loads(text)
    if not isinstance(d, dict):
        raise ValueError("package.json 이 객체가 아님")
    out = []
    for k in ("dependencies", "devDependencies"):
        v = d.get(k) or {}
        if not isinstance(v, dict):
            raise ValueError(f"package.json {k} 가 객체가 아님")
        out += list(v)
    return out


def _r_description_names(text):
    """R 패키지 DESCRIPTION 의 Depends·Imports 칸(여러 줄 이어짐). R 자체는 뺌"""
    out, field = [], None
    for line in text.splitlines():
        m = re.match(r"^([A-Za-z@][\w.@/-]*)\s*:(.*)$", line)
        if m:
            field, rest = m.group(1).lower(), m.group(2)
        elif line[:1].isspace() and field:
            rest = line
        else:
            field, rest = None, ""
        if field in ("depends", "imports"):
            for part in rest.split(","):
                n = re.split(r"[\s(]", part.strip(), maxsplit=1)[0]
                if n and n != "R":
                    out.append(n)
    return out


def code_use(filename):
    """뿌리 코드 파일 이름 → 용도: run(연구 실행) · build · docs · ci(테스트)"""
    n = filename.lower()
    if n in CODE_NOT_RUN:
        return CODE_NOT_RUN[n]
    if n.startswith("test") or n.endswith(("_test.py", "_tests.py")):
        return "ci"
    return "run"


R_CALL_BEFORE = re.compile(r"\b(?:library|require|requireNamespace)\(\s*$")
R_STR = re.compile(r"(\"(?:\\.|[^\"\\])*\"|'(?:\\.|[^'\\])*')")


def _r_code_only(text):
    """R 코드에서 주석(# 부터 줄 끝, 문자열 밖)을 지우고, library()·require() 인자가 아닌 문자열은 빈 문자열로 바꿈"""
    out_lines = []
    for line in text.splitlines():
        buf, q = [], None
        for i, ch in enumerate(line):
            if q:
                buf.append(ch)
                if ch == q and line[i - 1] != "\\":
                    q = None
            elif ch in "\"'":
                q = ch
                buf.append(ch)
            elif ch == "#":
                break
            else:
                buf.append(ch)
        out_lines.append("".join(buf))
    code = "\n".join(out_lines)
    parts, last = [], 0
    for m in R_STR.finditer(code):
        parts.append(code[last:m.start()])
        keep = R_CALL_BEFORE.search(code[max(0, m.start() - 40):m.start()])
        parts.append(m.group(0) if keep else '""')
        last = m.end()
    parts.append(code[last:])
    return "".join(parts)


def _r_imports(text):
    code = _r_code_only(text)
    raw = re.findall(r"\b(?:library|require|requireNamespace)\(\s*['\"]?([A-Za-z][\w.]*)", code)
    return raw + re.findall(r"\b([A-Za-z][\w.]*)::", code)


def _py_imports(text):
    """파이썬 import 를 구문 분석으로 읽음(문자열·주석 속 import 는 안 셈). 구문 분석이 안 되면(파이썬 2·노트북 매직)
    문자열·주석 토큰을 지우고 줄 꼴로 읽음. 상대 import 는 뺌"""
    import ast
    import io
    import tokenize
    lines = [ln for ln in text.splitlines() if not ln.lstrip().startswith(("%", "!"))]
    src = "\n".join(lines) + "\n"
    try:
        tree = ast.parse(src)
    except (SyntaxError, ValueError):
        tree = None
    if tree is not None:
        raw = []
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                raw += [a.name for a in node.names]
            elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
                raw.append(node.module)
        return raw
    drop = {tokenize.STRING, tokenize.COMMENT}
    for name in ("FSTRING_START", "FSTRING_MIDDLE", "FSTRING_END", "TSTRING_START", "TSTRING_MIDDLE", "TSTRING_END"):
        if hasattr(tokenize, name):
            drop.add(getattr(tokenize, name))
    kept, cur = [], []
    try:
        for tok in tokenize.generate_tokens(io.StringIO(src).readline):
            if tok.type in (tokenize.NEWLINE, tokenize.NL):
                kept.append(" ".join(cur))
                cur = []
            elif tok.type not in drop and tok.type not in (tokenize.INDENT, tokenize.DEDENT, tokenize.ENDMARKER):
                cur.append(tok.string)
    except (tokenize.TokenError, IndentationError, SyntaxError):
        pass
    kept.append(" ".join(cur))
    raw = []
    for line in kept:
        line = re.sub(r"\s*\.\s*", ".", line)
        m = re.match(r"^\s*from\s+([A-Za-z_][\w.]*)\s+import\b", line)
        if m:
            raw.append(m.group(1))
            continue
        m = re.match(r"^\s*import\s+([A-Za-z_][\w.]*(?:\s+as\s+\w+)?(?:\s*,\s*[A-Za-z_][\w.]*(?:\s+as\s+\w+)?)*)\s*$", line)
        if m:
            raw += [re.split(r"\s+as\s+", x.strip())[0] for x in m.group(1).split(",")]
    return raw


def parse_imports(filename, text, local=frozenset()):
    """코드 파일 → 바깥 라이브러리 이름(설치 이름, 소문자, 처음 나온 차례). 표준 라이브러리·상대 import·저장소 안 모듈(local) 뺌.
    .ipynb 는 코드 칸만, .R 은 library()·require()·pkg:: 꼴. 깨진 노트북은 ValueError"""
    n = filename.lower()
    if n.endswith(".ipynb"):
        nb = json.loads(text)
        if not isinstance(nb, dict) or not isinstance(nb.get("cells", []), list):
            raise ValueError("노트북 꼴이 아님")
        lines = []
        for c in nb.get("cells", []):
            if isinstance(c, dict) and c.get("cell_type") == "code":
                src = c.get("source", [])
                lines += (src if isinstance(src, list) else [src])
        text = "".join(x if x.endswith("\n") else x + "\n" for x in lines if isinstance(x, str))
    raw = _r_imports(text) if n.endswith(".r") else _py_imports(text)
    std = set(sys.stdlib_module_names) | {"__future__"} | (R_BASE if n.endswith(".r") else set())
    local = {x.lower() for x in local}
    out = []
    is_r = n.endswith(".r")
    for r in raw:
        top = r if is_r else r.split(".")[0]          # R 패키지 이름에는 점이 들어감(data.table), 파이썬만 맨 앞 모듈
        if top in std or top.lower() in std or top.lower() in local:
            continue
        k = top.lower() if is_r else IMPORT_TO_PKG.get(top.lower().replace("_", "-"), top.lower().replace("_", "-"))
        if k not in out:
            out.append(k)
    return out


def parse_deps(filename, text):
    """의존성 파일 이름·내용 → 이름 목록(소문자, _ → -, 겹침 없음, 처음 나온 차례). 모르는 파일이면 PairsError,
    깨진 내용이면 ValueError"""
    name = filename.rsplit("/", 1)[-1].lower()
    if name.startswith("requirements") and name.endswith(".txt"):
        raw = _req_names(text)
    elif name == "pyproject.toml":
        raw = _pyproject_names(text)
    elif name in ("environment.yml", "environment.yaml"):
        raw = _yaml_names(text)
    elif name in ("setup.py", "setup.cfg"):
        raw = _setup_names(text)
    elif name == "package.json":
        raw = _package_names(text)
    elif name == "description":
        raw = _r_description_names(text)
    else:
        raise PairsError(f"모르는 의존성 파일: {filename}")
    out = []
    for r in raw:
        n = r.strip().lower().replace("_", "-")
        if n and n not in out:
            out.append(n)
    return out


class Pacer:
    """GitHub 요청 간격 지킴: 시간당 per_hour 회 → 요청 사이 3600/per_hour 초"""

    def __init__(self, per_hour, clock=time.monotonic, sleep=time.sleep):
        if not 1 <= per_hour <= 60:
            raise PairsError("시간당 요청 수는 1~60(인증 없는 GitHub 한도)")
        self.gap = 3600.0 / per_hour
        self.clock, self.sleep, self.last, self.count = clock, sleep, None, 0

    def wait(self):
        if self.last is not None:
            rest = self.gap - (self.clock() - self.last)
            if rest > 0:
                self.sleep(rest)
        self.last = self.clock()
        self.count += 1


SLEEP = time.sleep
LIMIT_TRIES = 3   # --wait 에서 같은 저장소가 연달아 한도에 걸리는 최대 횟수. 넘으면 rate-limit-repeat 로 적고 건너뜀


def is_rate_limited(code, body):
    """한도 초과만 참: 429, 또는 본문에 rate limit 이 든 403. 그 밖 403(접근 거부·차단 저장소)은 보통 실패로 기록
    (PR #195 검토 1 지적 4: 모든 403 을 한도로 보면 거부된 저장소를 끝없이 다시 시도함)"""
    return code == 429 or (code == 403 and "rate limit" in (body or "").lower())


class RateLimited(Exception):
    pass


def _empty(repo, status, struct=()):
    return {"repo": repo, "status": status, "files": [], "deps": [], "fails": [], "struct": list(struct), "imports": []}


def _pick_code(listing_files):
    """뿌리 코드 파일 가운데 연구 실행 용도만, 이름에 train·main 등이 든 것 먼저, 그다음 이름 순"""
    run = [n for n in listing_files if n.endswith(CODE_EXT) and code_use(n) == "run"]
    return sorted(run, key=lambda n: (not any(w in n for w in CODE_PREFER), n))


def fetch_repo(repo, get, pacer, max_files=2, code_files=1):
    """저장소 하나 읽기. get(url) → (상태 코드, 본문 str). 돌려줌: {repo, status, files, deps, fails, struct, imports}
    fails: 읽지 못한 의존성·코드 파일마다 {file, why}(no-url · http-코드 · parse: 까닭). 다른 파일에서 이름을 읽어 status 가 ok 여도 남음
    struct: 뿌리 목록에 있는 구조화 파일·폴더 이름(STRUCT, 요청 없음)
    imports: 의존성 이름을 하나도 못 읽었을 때만 뿌리의 연구 실행 코드 파일을 code_files 개까지 읽어 [{file, use, names}].
      이때 status 는 import(이름을 얻음) 또는 그대로"""
    pacer.wait()
    code, body = get(GH_API.format(repo=repo))
    if is_rate_limited(code, body):
        raise RateLimited(repo)
    if code != 200:
        return _empty(repo, f"list-{code}")
    try:
        listing = json.loads(body)
    except ValueError:
        return _empty(repo, "list-bad")
    if not isinstance(listing, list):
        return _empty(repo, "list-bad")
    entries = [x for x in listing if isinstance(x, dict) and isinstance(x.get("name"), str)]
    by_name = {x["name"].lower(): x for x in entries if x.get("type") == "file"}
    struct = sorted({x["name"].lower() for x in entries if x["name"].lower() in STRUCT})
    local = {x["name"].lower().rsplit(".", 1)[0] for x in entries}
    want = [f for f in DEP_FILES if f in by_name][:max_files]
    files, deps, fails = [], [], []

    def read(f):
        url = by_name[f].get("download_url")
        if not url:
            fails.append({"file": f, "why": "no-url"})
            return None
        pacer.wait()
        c, text = get(url)
        if is_rate_limited(c, text):
            raise RateLimited(repo)
        if c != 200:
            fails.append({"file": f, "why": f"http-{c}"})
            return None
        return text

    for f in want:
        text = read(f)
        if text is None:
            continue
        try:
            names = parse_deps(f, text)
        except (ValueError, TypeError, AttributeError) as e:
            fails.append({"file": f, "why": f"parse: {str(e)[:120]}"})
            continue
        files.append(f)
        deps += [n for n in names if n not in deps]
    if deps:
        status = "ok"
    elif not want:
        status = "no-dep-file"
    else:
        status = "parse-fail" if fails else "empty"
    imports = []
    if not deps:
        for f in _pick_code(by_name)[:code_files]:
            text = read(f)
            if text is None:
                continue
            try:
                names = parse_imports(f, text, local)
            except (ValueError, TypeError, AttributeError) as e:
                fails.append({"file": f, "why": f"parse: {str(e)[:120]}"})
                continue
            imports.append({"file": f, "use": code_use(f), "names": names})
        if any(i["names"] for i in imports):
            status = "import"
    return {"repo": repo, "status": status, "files": files, "deps": deps, "fails": fails, "struct": struct,
            "imports": imports}


# ---------- 짝 ----------

def make_pairs(repos, deps, seed=0):
    """repos: 고른 줄, deps: 읽은 줄. 돌려줌: 짝 목록 {repo, group, purpose, candidate, label(1·0)}"""
    purpose = {r["repo"]: r["purpose"] for r in repos}
    have = {}
    for d in deps:
        if d.get("status") == "ok" and d["repo"] in purpose:
            names = [n for n in d["deps"] if n not in COMMON]
            if names:
                have[d["repo"]] = names
    rng = random.Random(seed)
    pool = sorted({n for names in have.values() for n in names})
    out = []
    for repo in sorted(have):
        mine = set(have[repo])
        others = [n for n in pool if n not in mine]
        for n in have[repo]:
            out.append({"repo": repo, "group": repo, "purpose": purpose[repo], "candidate": n, "label": 1})
        for n in rng.sample(others, min(len(mine), len(others))):
            out.append({"repo": repo, "group": repo, "purpose": purpose[repo], "candidate": n, "label": 0})
    return out


# ---------- 실행 ----------

def safe_url(url):
    """파일 이름의 빈칸과 우리말을 주소에 쓸 수 있게 바꿈. 이미 바꾼 것(%20)은 그대로"""
    return urllib.parse.quote(url, safe="%/:=&?~#+!$,;'@()*[]")


def _http_get(url, timeout=30):
    req = urllib.request.Request(safe_url(url), headers={"User-Agent": UA, "Accept": "application/vnd.github+json"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.status, r.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as e:
        try:
            body = e.read(4000).decode("utf-8", "replace")   # 403 이 한도 초과인지 접근 거부인지 가리려고 앞부분만
        except (OSError, ValueError):
            body = ""
        return e.code, body
    except (urllib.error.URLError, TimeoutError, OSError):
        return 0, ""


def _get_json(url, tries=3, wait=(10, 30)):
    """보관본 요청. 실패(시간 초과 0·5xx 등)면 쉬었다가 tries 번까지 다시"""
    for i in range(tries):
        code, body = _http_get(url, timeout=120)
        if code == 200:
            return json.loads(body)
        if i < tries - 1:
            SLEEP(wait[min(i, len(wait) - 1)])
    raise PairsError(f"보관본 요청 실패({code}, {tries}번)")


def read_jsonl(path):
    return [json.loads(x) for x in Path(path).read_text(encoding="utf-8").splitlines() if x.strip()]


def write_jsonl(path, rows, mode="w"):
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    with open(path, mode, encoding="utf-8", newline="\n") as f:
        for r in rows:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")


def main(argv=None):
    ap = argparse.ArgumentParser(prog="python -m fogmap.public_pairs", description=__doc__.split("\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("select", help="보관본에서 저장소 고르기")
    s.add_argument("--block", required=True, help="막을 주소 파일(읽기만)")
    s.add_argument("--max", type=int, default=300)
    s.add_argument("--rows", type=int, default=300, help="낱말마다 받는 보관본 줄 수")
    s.add_argument("--skip", nargs="*", default=[], help="앞서 고른 저장소 파일들(그 저장소는 다시 고르지 않음, 이어 고르기)")
    s.add_argument("--domains", default=",".join(DOMAINS), help="고를 도메인(쉼표로): " + ", ".join(DOMAINS))
    s.add_argument("--state", help="낱말별 조회 위치 파일(incoming/ 아래, 이어 고르기). 주면 지난번 다음 쪽부터 받음")
    s.add_argument("--out", required=True)
    f = sub.add_parser("fetch", help="GitHub에서 의존성 이름 읽기(이어 하기)")
    f.add_argument("repos")
    f.add_argument("--out", required=True)
    f.add_argument("--per-hour", type=int, default=55)
    f.add_argument("--files", type=int, default=2)
    f.add_argument("--code-files", type=int, default=1, help="의존성 이름을 못 읽은 저장소에서 import 를 읽을 뿌리 코드 파일 수")
    f.add_argument("--wait", action="store_true", help="한도에 닿으면 멈추지 않고 한 시간 쉬고 같은 저장소부터 이어 감")
    p = sub.add_parser("pairs", help="(목적, 의존성) 짝 만들기")
    p.add_argument("deps")
    p.add_argument("--repos", required=True)
    p.add_argument("--seed", type=int, default=0)
    p.add_argument("--out", required=True)
    a = ap.parse_args(argv)
    try:
        a.out = str(check_out(a.out))
        if a.cmd == "select":
            if a.max < 1:
                raise PairsError("--max 는 1 이상")
            doms = {d.strip() for d in a.domains.split(",") if d.strip()}
            if not doms or doms - set(DOMAINS):
                raise PairsError(f"--domains 는 {', '.join(DOMAINS)} 가운데서")
            block = load_block(a.block)
            skip = {r["repo"] for f in a.skip for r in read_jsonl(f)}
            state_path = str(check_out(a.state)) if a.state else None
            state = json.loads(Path(state_path).read_text(encoding="utf-8")) if state_path and Path(state_path).exists() else {}
            rows = {}
            for kw, _, _, dom in KEYWORDS:
                if dom in doms:
                    s_kw = state.get(kw, {"offset": 0, "end": False})
                    rows[kw] = [] if s_kw["end"] else hf_rows(kw, a.rows, _get_json, start=s_kw["offset"])
                    time.sleep(1)
            out, st = select(rows, block, a.max, skip)
            write_jsonl(a.out, out)
            if state_path:
                # 다 쓴 낱말만 다음 쪽으로. 덜 쓴 낱말(--max 에 걸림)은 같은 쪽을 다시 받음(--skip 으로 고른 것은 건너뜀)
                for kw in rows:
                    s_kw = state.get(kw, {"offset": 0, "end": False})
                    if not s_kw["end"] and kw in st["drained"]:
                        state[kw] = {"offset": s_kw["offset"] + len(rows[kw]), "end": len(rows[kw]) < a.rows}
                Path(state_path).write_text(json.dumps(state, ensure_ascii=False, indent=1), encoding="utf-8", newline="\n")
            print(f"보관본 줄 {st['rows']} / 제목 낱말 안 맞음 {st['title_miss']} / GitHub 아님 {st['not_github']} / "
                  f"막을 주소로 뺀 저장소 {st['blocked']} / 앞서 고른 저장소 {st['skipped']} / 고른 저장소 {st['selected']} → {a.out}")
        elif a.cmd == "fetch":
            repos = read_jsonl(a.repos)
            done = {d["repo"] for d in read_jsonl(a.out)} if Path(a.out).exists() else set()
            pacer = Pacer(a.per_hour)
            todo = [r["repo"] for r in repos if r["repo"] not in done]
            print(f"읽을 저장소 {len(todo)}(이미 {len(done)})", flush=True)
            n_fail_files = n_partial = 0
            for i, repo in enumerate(todo, 1):
                tries = 0
                while True:
                    try:
                        d = fetch_repo(repo, _http_get, pacer, a.files, a.code_files)
                        break
                    except RateLimited:
                        tries += 1
                        if a.wait and tries >= LIMIT_TRIES:
                            print(f"같은 저장소가 {tries}번 연달아 한도에 걸림, 기록하고 건너뜀", flush=True)
                            d = {**_empty(repo, "rate-limit-repeat"), "fails": [{"file": "", "why": f"limit x{tries}"}]}
                            break
                        if not a.wait:
                            print(f"GitHub 한도에 닿음, 멈춤(남은 {len(todo) - i + 1}). 한 시간 뒤 같은 명령으로 이어 하기",
                                  flush=True)
                            return 3
                        print(f"GitHub 한도에 닿음, 한 시간 쉬고 이어 감(남은 {len(todo) - i + 1})", flush=True)
                        SLEEP(3600)
                write_jsonl(a.out, [d], mode="a")
                n_fail_files += len(d["fails"])
                n_partial += bool(d["status"] == "ok" and d["fails"])
                n_imp = sum(len(x["names"]) for x in d["imports"])
                print(f"{i}/{len(todo)} {d['status']} 의존성 {len(d['deps'])} import {n_imp} 못 읽은 파일 {len(d['fails'])} "
                      f"(요청 {pacer.count})", flush=True)
            print(f"이번에 못 읽은 의존성 파일 {n_fail_files}, 그중 다른 파일은 읽은(부분 성공) 저장소 {n_partial}", flush=True)
        else:
            pairs = make_pairs(read_jsonl(a.repos), read_jsonl(a.deps), a.seed)
            write_jsonl(a.out, pairs)
            pos = sum(p["label"] for p in pairs)
            print(f"짝 {len(pairs)}(양성 {pos}, 음성 {len(pairs) - pos}), 저장소 {len({p['repo'] for p in pairs})} → {a.out}")
    except PairsError as e:
        print(f"멈춤: {e}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
