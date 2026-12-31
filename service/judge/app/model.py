"""구워진 모델 읽기와 확신도 계산. 학습(train.py)과 서빙이 같은 특징·같은 계산을 쓰도록 여기 한 곳에 둔다.

모델은 숫자만 든 JSON 이다. pickle 과 달리 읽을 때 코드가 실행되지 않고 라이브러리 판에 묶이지 않는다.
"""
import base64
import hashlib
import json
import math
import re
from pathlib import Path

import numpy as np

CALC = "columns/2"  # 피처를 세는 법의 판. 아래 셈이 달라지면 올림(옛 모델 파일을 읽지 않게)
# 고를 수 있는 피처(결정 081의 아홉과, R4 재도전의 쓴 연구 프로필 유사도 두 칸). 이름은 견준 코드(fogmap/judge_arena.py)와 같음. 무엇을 쓸지는 model_config.yaml 의 features
FEATURES = {
    "name": "이름 유사도", "near20r": "유사 연구 사용률", "broad_task": "작업 유형 일치", "broad_data": "데이터 유형 일치",
    "line3": "기대 결과 유사도", "broad_result": "결과물 형태 일치", "popular": "분야 내 사용 빈도", "recent": "요즘 사용", "desc": "설명 유사도",
    "users_mean": "쓴 연구들과의 유사도", "users_max": "쓴 연구 가운데 가장 가까운 것과의 유사도",
}
FROM_COUNT, FROM_USERS = ("near20r", "popular", "recent"), ("users_mean", "users_max")
FROM_RECORD = (*FROM_COUNT, *FROM_USERS)  # 쓴 기록에서 옴. 기록이 없으면 함께 없으므로 표시 칸 하나를 나눠 씀
FROM_WORDS = {"broad_task": "task", "broad_data": "data", "broad_result": "result"}
URL_RE = re.compile(r"https?://\S+")
NEAR = 20     # 비슷한 연구를 몇 곳까지 보나. 가까운 차례로 1/순위 무게
# 낱말 규칙: 칸 → 값 → (목적 글, 후보 글). fogmap/judge_broad.py 의 RULES 를 옮긴 것(시험이 견줌)
WORDS = {f: {v: tuple(re.compile(t, re.I) for t in both) for v, both in vs.items()}
         for f, vs in json.loads(Path(__file__).with_name("words.json").read_text(encoding="utf-8")).items()}


class ModelError(Exception):
    pass


def bare_name(text):
    """후보 글에서 주소를 뗀 이름(대소문자는 그대로). 이름 없이 주소뿐이면 그대로 둠.
    서비스는 이름만 보내는데 학습 자료에는 주소가 붙어 있어, 주소에 드러난 종류를 배우지 않게 학습·서빙이 모두 여기를 지남"""
    return " ".join(URL_RE.sub(" ", text).split()) or text


def name_key(text):
    """같은 후보인지 견주는 열쇠: 주소를 떼고 소문자로"""
    return " ".join(URL_RE.sub(" ", text).lower().split())


def lines_of(purpose):
    """목적 글의 세 줄(상황, 하고 싶은 것, 바라는 결과). 줄이 셋이 아니면 None"""
    got = [t.strip() for t in purpose.split("\n") if t.strip()]
    return got if len(got) == 3 else None


def wanted_of(purpose):
    """목적 글에서 뽑은 값들. 결과물 형태는 둘째와 셋째 줄에서만 봄(세 줄이 아니면 빈칸)"""
    said = lines_of(purpose)
    text = {"task": purpose, "data": purpose, "result": " ".join(said[1:]) if said else ""}
    return {f: {v for v, rx in vs.items() if rx[0].search(text[f])} for f, vs in WORDS.items()}


def tags_of(name, about=""):
    """후보의 이름과 공개 설명에서 뽑은 값들"""
    name = bare_name(name)
    text = f"{name} {re.sub('[-_]+', ' ', name)} {about}"
    return {f: sorted(v for v, rx in vs.items() if rx[1].search(text)) for f, vs in WORDS.items()}


def month_number(month):
    return int(month[:4]) * 12 + int(month[5:7])


class Record:
    """어느 연구가 언제 무엇을 썼나. 연구의 이름과 글은 없고 목적 글의 벡터, 나온 달, 도메인, 쓴 것의 이름만 있음
    domains: 연구마다 도메인. 안 주면 모두 하나.
    used: 연구마다 {(종류, 이름 열쇠)}, vectors: (연구 수, 384) 길이 1, months: 연구마다 '2020-01',
    tags: {(종류, 이름 열쇠): 후보 쪽 값들}, about: {(종류, 이름 열쇠): 공개 설명의 벡터}. 뒤의 둘은 그 피처를 쓸 때만"""

    def __init__(self, used, vectors, months, tags=None, about=None, domains=None):
        self.used, self.months, self.tags, self.about = [frozenset(u) for u in used], list(months), tags or {}, about or {}
        self.vectors = np.asarray(vectors, dtype=np.float32).reshape(len(self.used), -1)
        self.domains = list(domains) if domains else [""] * len(self.used)
        names = sorted(set(self.domains))
        self.domain_at = np.array([names.index(d) for d in self.domains], dtype=int)
        self.by_kind, self.by_name = {}, {}  # 종류 → 그 종류를 쓴 연구인가, (종류, 이름) → 쓴 연구의 번호들
        for i, u in enumerate(self.used):
            for key in u:
                self.by_kind.setdefault(key[0], np.zeros(len(self.used), dtype=bool))[i] = True
                self.by_name.setdefault(key, []).append(i)
        self.by_name = {k: np.array(v) for k, v in self.by_name.items()}
        self.when = np.array([month_number(m) for m in self.months])
        self.now = int(self.when.max()) + 1  # 답할 때의 '지금': 기록의 마지막 달 다음. 오늘 날짜를 쓰면 같은 물음의 답이 달마다 달라짐

    def of(self, vector, names, kinds, visible=None, now=None):
        """후보마다 [유사 연구 사용률, 분야 내 사용 빈도, 요즘 사용]. 볼 수 있는 연구가 쓴 적 없으면 셋 다 nan.
        물음의 도메인은 알 수 없어, 비슷한 연구 스무 곳의 도메인 비율로 어림함: 사용 빈도 = 도메인마다 쓴 연구 수를 그 비율로 더한 것,
        요즘 사용 = 그 스무 곳에 있는 도메인의 연구가 마지막에 쓴 때(거기서 쓴 적 없으면 모든 연구에서). 기록이 한 도메인이면 조사 코드의 셈과 같음
        visible: 볼 수 있는 연구의 번호들(학습 때 자신과 나중 연구를 가림). 없으면 모두"""
        close, now = self.vectors @ np.asarray(vector, dtype=np.float32), self.now if now is None else now
        seen = np.arange(len(self.used)) if visible is None else np.asarray(visible, dtype=int)
        shown = np.zeros(len(self.used), dtype=bool)
        shown[seen] = True
        near = seen[np.argsort(-close[seen], kind="stable")]  # 가까운 차례. 똑같이 가까우면 번호가 빠른 것부터
        tops = {k: near[self.by_kind[k][near]][:NEAR] for k in set(kinds) if k in self.by_kind}
        out = np.full((len(names), 3), np.nan)
        for row, name, kind in zip(out, names, kinds, strict=True):
            users = self.by_name.get((kind, name_key(name)), np.zeros(0, dtype=int))
            users = users[shown[users]]
            if len(users):
                top = tops[kind]
                weight = 1 / np.arange(1, len(top) + 1)
                part = np.bincount(self.domain_at[top], minlength=self.domain_at.max() + 1) / len(top)
                inside = users[part[self.domain_at[users]] > 0]
                often = part[self.domain_at[inside]].sum()
                last = int(self.when[inside if len(inside) else users].max())
                row[:] = weight[np.isin(top, users)].sum() / weight.sum(), math.log1p(often), -math.log1p(max(now - last, 0))
        return out

    def profile(self, vector, keys, visible=None):
        """후보마다 [쓴 연구들의 목적 벡터 평균과의 코사인, 쓴 연구 가운데 가장 가까운 것과의 코사인]. 볼 수 있는 연구가 쓴 적 없으면 둘 다 nan.
        견준 코드(eval/judge_candidates/candidate.py 의 users_profile)를 그대로 옮김. keys: 후보마다 (종류, 이름 열쇠). visible 은 of 와 같음"""
        close, shown = self.vectors @ np.asarray(vector, dtype=np.float32), np.ones(len(self.used), dtype=bool)
        if visible is not None:
            shown[:] = False
            shown[np.asarray(visible, dtype=int)] = True
        out = np.full((len(keys), 2), np.nan)
        for row, key in zip(out, keys, strict=True):
            users = self.by_name.get(key, np.zeros(0, dtype=int))
            users = users[shown[users]]
            if len(users):
                row[:] = close[users].mean() / max(float(np.linalg.norm(self.vectors[users].mean(0))), 1e-12), close[users].max()
        return out

    def as_json(self):
        names = sorted({n for u in self.used for n in u} | set(self.tags) | set(self.about))
        at = {n: i for i, n in enumerate(names)}
        about = sorted(self.about)
        return {"names": names, "used": [sorted(at[n] for n in u) for u in self.used], "months": self.months, "domains": self.domains,
                "tags": [[at[n], t] for n, t in sorted(self.tags.items())], "vectors": packed(self.vectors),
                "about": [at[n] for n in about], "about_vectors": packed(np.array([self.about[n] for n in about], dtype=np.float32))}

    @classmethod
    def of_json(cls, d):
        names = [tuple(n) for n in d["names"]]
        if not d["used"] or not len(d["months"]) == len(d["domains"]) == len(d["used"]):
            raise ModelError("쓴 기록의 모양이 맞지 않음")
        about = [names[i] for i in d["about"]]
        return cls([[names[i] for i in u] for u in d["used"]], unpacked(d["vectors"], len(d["used"])), d["months"],
                   {names[i]: t for i, t in d["tags"]}, dict(zip(about, unpacked(d["about_vectors"], len(about)), strict=True)), d["domains"])


def packed(vectors):
    return base64.b64encode(np.asarray(vectors).astype("<f4").tobytes()).decode()


def unpacked(text, rows):
    got = np.frombuffer(base64.b64decode(text, validate=True), dtype="<f4")
    if (len(got) % rows if rows else len(got)) or not np.isfinite(got).all():
        raise ModelError("벡터의 모양이 맞지 않음")
    return got.reshape(rows, -1) if rows else got.reshape(0, 1)


def texts_of(features, purpose, names):
    """피처를 세려고 벡터로 바꿔야 하는 글들. 후보는 주소를 뗀 이름으로 봄"""
    said = lines_of(purpose) if "line3" in features else None
    return [purpose, *([said[2]] if said else []), *(map(bare_name, names) if {"name", "line3"} & set(features) else ())]


def values(features, record, vec, purpose, names, kinds, visible=None, now=None):
    """후보마다 고른 피처의 값. 모르면 nan. **학습과 서빙이 모두 여기서 셈.** vec: 글 → 길이 1 벡터(texts_of 의 글이 다 있어야 함)"""
    out, keys = np.full((len(names), len(features)), np.nan), [(k, name_key(n)) for n, k in zip(names, kinds, strict=True)]
    past = {}  # 쓴 기록에서 온 피처 → 후보마다의 값
    if set(features) & set(FROM_COUNT):
        past.update(zip(FROM_COUNT, record.of(vec[purpose], names, kinds, visible, now).T, strict=True))
    if set(features) & set(FROM_USERS):
        past.update(zip(FROM_USERS, record.profile(vec[purpose], keys, visible).T, strict=True))
    words = set(features) & set(FROM_WORDS)
    mine, its = (wanted_of(purpose), [record.tags.get(k) or tags_of(n) for k, n in zip(keys, names)]) if words else (None, None)
    said = lines_of(purpose)
    for j, f in enumerate(features):
        if f in FROM_RECORD:
            out[:, j] = past[f]
        elif f in FROM_WORDS:
            w = FROM_WORDS[f]
            out[:, j] = [float(bool(mine[w] & set(t[w]))) if mine[w] and t[w] else np.nan for t in its]
        elif f == "desc":
            out[:, j] = [float(vec[purpose] @ record.about[k]) if k in record.about else np.nan for k in keys]
        elif f == "name" or said:  # 이름 유사도, 기대 결과 유사도
            v = vec[purpose if f == "name" else said[2]]
            out[:, j] = [float(v @ vec[bare_name(n)]) for n in names]
    return out


def groups_of(features):
    """[(이름, 피처들의 자리)]. 한 묶음은 '없음' 표시 칸 하나를 나눠 씀. 이름 유사도는 늘 있어 표시 칸이 없음"""
    out = {}
    for j, f in enumerate(features):
        out.setdefault("record" if f in FROM_RECORD else f, []).append(j)
    return list(out.items())


def columns(features, v):
    """값(nan 은 모름) → 모델에 넣는 칸. 묶음마다 ['없음' 표시, 값들]. 모르는 값은 0"""
    parts = []
    for g, at in groups_of(features):
        if g != "name":
            parts.append(np.isnan(v[:, at[:1]]).astype(np.float64))
        parts.append(np.nan_to_num(v[:, at], nan=0.0))
    return np.hstack(parts)


def owners(features):
    """columns 의 칸마다 어느 묶음의 것인가"""
    return [g for g, at in groups_of(features) for _ in range(len(at) + (g != "name"))]


def forward(x, p):
    """작은 신경망(가운데 한 층, ReLU) → (가운데 값, 점수). 학습과 서빙이 함께 씀. p: {w1, b1, w2, b2}"""
    h = np.maximum(x @ p["w1"] + p["b1"], 0)
    return h, h @ p["w2"] + p["b2"]


def score_linear(x, p):
    """로지스틱 회귀와 LDA. 배우는 법만 다르고 점수는 똑같이 계수 × 값의 합"""
    return x @ p["w"] + p["b"]


def score_mlp(x, p):
    """신경망마다 낸 점수의 평균"""
    return sum(forward(x, net)[1] for net in p["nets"]) / len(p["nets"])


def score_trees(x, p):
    """LightGBM 이 배운 나무들의 잎 값의 합. 라이브러리 없이 숫자 배열만 읽음(서빙 이미지에 LightGBM 을 넣지 않음).
    p: 마디를 한 줄로 이은 배열들(train.py 의 flat_trees). 잎은 왼쪽과 오른쪽이 자기 자신"""
    rows = np.atleast_2d(x)
    col, flag, left, right, root = (p[k].astype(int) for k in ("col", "flag", "left", "right", "root"))
    out = np.empty(len(rows))
    for start in range(0, len(rows), 256):  # 여러 줄을 한꺼번에 셀 때(check.py) 배열이 너무 커지지 않게
        part = rows[start:start + 256]
        i, at = np.arange(len(part))[:, None], np.broadcast_to(root, (len(part), len(root)))
        for _ in range(len(col)):
            gone = part[i, flag[at]] > p["flag_cut"][at]  # '없음' 표시가 켜짐. 표시 칸이 없는 피처는 경계가 아주 커서 늘 아님
            to = np.where(np.where(gone, p["gone_left"][at] > 0, part[i, col[at]] <= p["cut"][at]), left[at], right[at])
            if (to == at).all():
                break
            at = to
        out[start:start + 256] = p["value"][at].sum(1)
    return out if np.ndim(x) == 2 else out[0]


# 분류기를 갈아 끼우는 자리: 이름 → 점수 내는 셈. 새 분류기는 여기 하나와 train.py 의 LEARNERS 하나를 더함
SCORES = {"logreg": score_linear, "lda": score_linear, "mlp": score_mlp, "lgbm": score_trees}


def numbers(v, change):
    """params 안의 숫자들을 모두 change 로 바꿈"""
    if isinstance(v, dict):
        return {k: numbers(x, change) for k, x in v.items()}
    if isinstance(v, list) and v and isinstance(v[0], dict):
        return [numbers(x, change) for x in v]
    return change(v)


def model_bytes(learner, features, params, mu, sd, encoder_ident, record):
    """계수는 float32 로 줄여 적음(파일 크기, 스레드 수에 따라 다른 끝자리를 없앰). 평균과 표준편차, 나무는 줄이지 않음: 나무의 경계는 아주 가까운 두 값 사이에도 놓여서, float32 로 줄이면 같은 입력이 반대쪽 가지로 감(#404)"""
    def short(v):
        v = np.asarray(v, dtype=np.float32)
        return [short(r) for r in v] if v.ndim else float(str(v))

    def whole(v):
        return np.asarray(v, dtype=np.float64).tolist()
    return json.dumps({"calc": CALC, "features": list(features), "learner": learner, "encoder": encoder_ident, "record": record.as_json(),
                       "mu": whole(mu), "sd": whole(sd), "params": numbers(params, whole if learner == "lgbm" else short)}, ensure_ascii=False).encode("utf-8")


def version_of(data):
    """모델 판: 모델 파일 내용의 sha256 앞 12자. 같은 모델이면 이미지가 바뀌어도 같음"""
    return hashlib.sha256(data).hexdigest()[:12]


class Predictor:
    def __init__(self, data, encoder):
        m = json.loads(data)
        if m.get("calc") != CALC or m["encoder"] != encoder.ident or m["learner"] not in SCORES or not m["features"] or set(m["features"]) - set(FEATURES):
            raise ModelError("모델을 학습한 피처나 분류기, 임베딩이 서빙 코드와 다름")
        self.features, self.learner, self.encoder, self.version = m["features"], m["learner"], encoder, version_of(data)
        self.mu, self.sd = (np.array(m[k], dtype=np.float64) for k in ("mu", "sd"))
        self.params, self.record = numbers(m["params"], lambda v: np.array(v, dtype=np.float64)), Record.of_json(m["record"])
        n = len(owners(self.features))
        if self.mu.shape != (n,) or self.sd.shape != (n,):
            raise ModelError("모델 파일의 모양이 맞지 않음")
        try:
            tried = SCORES[self.learner](np.zeros(n), self.params)
        except (KeyError, ValueError, TypeError) as e:
            raise ModelError("모델 파일의 모양이 맞지 않음") from e
        if np.shape(tried) or not (np.isfinite([*self.mu, *self.sd, tried]).all() and (self.sd > 0).all()):
            raise ModelError("모델 파일의 숫자가 깨짐")

    def table(self, purpose, names, kinds=None):
        """후보마다 모델에 넣는 칸(평균 0, 표준편차 1). kinds: 후보마다 종류(package, method, task). 없거나 모르는 종류면 쓴 기록은 '없음'"""
        texts = list(dict.fromkeys(texts_of(self.features, purpose, names)))
        vec = dict(zip(texts, self.encoder.encode(texts), strict=True))
        v = values(self.features, self.record, vec, purpose, names, kinds or [None] * len(names))
        return (columns(self.features, v) - self.mu) / self.sd

    def scores(self, x):
        # 여러 줄을 한 번에 곱하면 줄의 자리에 따라 끝자리가 달라져 같은 후보의 점수가 어긋남. 한 줄씩 셈
        # 나무는 줄마다 따로 더하므로 함께 세어도 같음
        return score_trees(x, self.params) if self.learner == "lgbm" else np.array([SCORES[self.learner](row, self.params) for row in x])

    def confidence(self, purpose, names, kinds=None, x=None):
        """x: 이미 센 table 이 있으면 다시 세지 않음"""
        x = self.table(purpose, names, kinds) if x is None else x
        return (1 / (1 + np.exp(-np.clip(self.scores(x), -30, 30)))).tolist()

    def rank(self, purpose, names, kinds=None, x=None):
        """[(넣은 자리, 확신도)] 높은 것부터. 점수가 같으면 넣은 순서"""
        return sorted(enumerate(self.confidence(purpose, names, kinds, x)), key=lambda t: (-t[1], t[0]))


def load(folder, encoder):
    """(Predictor, card). 모델 파일과 카드가 짝이 아니면 거부"""
    data = (Path(folder) / "model.json").read_bytes()
    card = json.loads((Path(folder) / "card.json").read_text(encoding="utf-8"))
    if card["model_sha256"] != hashlib.sha256(data).hexdigest():
        raise ModelError("모델 파일의 sha256 이 카드와 다름")
    return Predictor(data, encoder), card
